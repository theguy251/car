"""Learn from the picks what makes a car suit a buyer.

Run from anywhere:  python3 src/train.py
Reads data/training_pairs.csv and both car tables, prints how well the model does on buyers
it hasn't seen, and saves its weights to data/model.json.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from features import MAKE_COLS, build_training_pairs, clean_cars
from monthly_cost import comparable_litres, fuel_area, load_cars, load_rates
from prepare_data import SHOWED_FUEL_COST

DATA = Path(__file__).resolve().parent.parent / "data"
# How much a higher price may add. The score moves by 0.1 at most when a car costs a quarter of the
# budget more: about 2 points on the chance of beating a typical car, too little to change much
MAX_PRICE_BONUS = 0.1 / 0.25
# Weights we set by hand. With 0.1, a make that sells ten times as many gains about 6 points with
# families. The picks prove that commuters want popular makes (they get about 0.3), but for families
# they only allow it: at 0.1 the error stays the same, above that it rises. The same goes for resale
# value: at 0.02, a model that keeps 10% more of its price after 3 years gains about 5 points
FIXED_WEIGHTS = {"family_x_maker_sales": 0.1, "resale": 0.02}
C_VALUES = [0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0]
# A lower C keeps the weights smaller. Losses this close to the lowest are a tie, and then the lowest C
# wins: otherwise a make with a handful of picks can get a bigger weight than any other
SAME_LOSS = 0.005


def make_pipeline(C):
    figures = Pipeline([
        # A figure that isn't known for one of the cars counts as no difference
        ("imputer", SimpleImputer(strategy="constant", fill_value=0.0)),
        # No centring and no intercept, so swapping A and B always gives the opposite answer
        ("scaler", StandardScaler(with_mean=False)),
    ])
    return Pipeline([
        # The make columns stay 1 or 0. Then a make with few picks hardly gets a weight. Scaled, it
        # would get as much as a make with many
        ("prepare", ColumnTransformer([("makes", "passthrough", MAKE_COLS)], remainder=figures)),
        ("model", LogisticRegression(fit_intercept=False, C=C, max_iter=1000)),
    ])


def add_fuel_costs_shown(merged):
    """Picks made with the fuel cost on the screen get the same fuel figures as the app's ranking,
    also for cars that plug in. For older picks those stay blank: the picker saw "not known"."""
    cars, rates = load_cars(), load_rates()
    showed = merged["screen"].isin(SHOWED_FUEL_COST)
    areas = pd.Series([fuel_area(*place) for place in zip(merged["province"], merged["metro"])],
                      index=merged.index)
    for area in ["inland", "coast"]:
        litres = pd.Series(comparable_litres(cars, rates, area).to_numpy(), index=cars["car_id"])
        rows = showed & areas.eq(area)
        for side in ["a", "b"]:
            shown = merged[f"car_{side}"].map(litres)
            merged[f"fuel_l_100km_{side}"] = merged[f"fuel_l_100km_{side}"].mask(rows, shown)
    return merged


def load_pairs():
    """Every pick with the buyer and the figures of both cars (ending in _a and _b)."""
    picks = pd.read_csv(DATA / "training_pairs.csv")
    # The first 161 picks use the car_ids of the 70-car table, later ones the whole market's
    cars = pd.concat([clean_cars(pd.read_csv(DATA / name, low_memory=False))
                      for name in ["cars_clean.csv", "market_cars_clean.csv"]])
    merged = (picks
              .merge(cars, left_on="car_a", right_on="car_id", how="left", validate="many_to_one")
              .merge(cars, left_on="car_b", right_on="car_id", how="left", validate="many_to_one",
                     suffixes=("_a", "_b")))
    lost = merged["car_id_a"].isna() | merged["car_id_b"].isna()
    if lost.any():
        raise ValueError(f"{lost.sum()} picks have a car that is in neither car table")
    return add_fuel_costs_shown(merged)


def choose_C(X, y, groups):
    """The lowest C whose log-loss on held-out buyers is about the lowest, and the loss of every C."""
    losses = {}
    for C in C_VALUES:
        chance = cross_val_predict(make_pipeline(C), X, y, groups=groups, cv=GroupKFold(n_splits=5),
                                   method="predict_proba")[:, 1]
        losses[C] = log_loss(y, chance)
    return cautious_C(losses), losses


def cautious_C(losses):
    return min(C for C, loss in losses.items() if loss <= min(losses.values()) + SAME_LOSS)


def raw_weights(pipe):
    """The weights for the features as they are, so that whoever uses them can skip the scaling step.
    The score is a straight line through 0. So the weight of a feature is the score of a car that is
    1 higher on that feature and the same on all the others."""
    names = pipe.feature_names_in_
    one_higher = pd.DataFrame(np.eye(len(names)), columns=names)
    return pd.Series(pipe.decision_function(one_higher), index=names)


def limit_price_bonus(weights, X, y, C):
    """Our rule: a higher price may earn a car points, but only a few (see MAX_PRICE_BONUS).

    If the picks ask for more, mix this model with one that never saw the price, just enough to
    bring the bonus down to the limit. The other weights then move along with it.
    """
    bonus = -weights["budget_margin"]
    if bonus <= MAX_PRICE_BONUS:
        return weights
    no_price = raw_weights(make_pipeline(C).fit(X.assign(budget_margin=0.0), y))
    share = MAX_PRICE_BONUS / bonus
    return share * weights + (1 - share) * no_price


def fit_picks(X, y, groups):
    """Choose C, fit and apply our own rules. Returns the weights and the loss of every C."""
    to_learn = X.drop(columns=list(FIXED_WEIGHTS))
    best_C, losses = choose_C(to_learn, y, groups)
    weights = raw_weights(make_pipeline(best_C).fit(to_learn, y))
    weights = limit_price_bonus(weights, to_learn, y, best_C)
    return pd.concat([weights, pd.Series(FIXED_WEIGHTS)])[X.columns], losses


def predict_new_buyers(X, y, groups):
    """Chance that A wins, for each buyer in turn, from a model that never saw that buyer.
    C is chosen without them too: otherwise the score comes out too good."""
    chance = np.zeros(len(y))
    for train_rows, test_rows in LeaveOneGroupOut().split(X, y, groups):
        weights, _ = fit_picks(X.iloc[train_rows], y.iloc[train_rows], groups.iloc[train_rows])
        chance[test_rows] = 1 / (1 + np.exp(-(X.iloc[test_rows].fillna(0) @ weights)))
    return chance


def save_weights(weights, picks, path=DATA / "model.json"):
    """Save the weights as plain numbers. A saved scikit-learn model only opens in the version
    that made it. The number of picks lets predict.py notice an old model."""
    model = {"trained_on_picks": picks, "weights": weights.to_dict()}
    path.write_text(json.dumps(model, indent=2) + "\n")


def train():
    merged = load_pairs()
    X, y = build_training_pairs(merged)
    groups = merged["buyer_id"]

    chance = predict_new_buyers(X, y, groups)
    model_right = (chance > 0.5) == y
    cheaper_right = (merged["price_a"] < merged["price_b"]) == y
    print(f"{len(y)} picks, {groups.nunique()} buyers. Each buyer predicted without seeing them:")
    print(f"  Model              {accuracy_score(y, chance > 0.5):.1%} right, "
          f"log-loss {log_loss(y, chance):.4f} (guessing = {np.log(2):.4f})")
    print(f"  Always the cheaper {cheaper_right.mean():.1%} right")
    print("The features were chosen with these same picks, so expect 2 or 3 points less on new ones.\n")
    print(pd.DataFrame({"model": model_right, "cheaper": cheaper_right})
          .groupby(merged["picker"]).mean().map("{:.0%}".format).to_string())

    weights, losses = fit_picks(X, y, groups)
    best_C = cautious_C(losses)
    print(f"\n{'C':>6} | {'CV Log-Loss':>11}")
    print("-" * 20)
    for C, loss in losses.items():
        print(f"{C:>6} | {loss:>11.4f}{'  <- used' if C == best_C else ''}")

    print("\nWeights (times the usual size of each difference):")
    print((weights * X.fillna(0).std()).drop(MAKE_COLS).sort_values(ascending=False).round(3).to_string())
    print("\nHow much the pickers like each make beyond its figures (makes with 10 picks or more):")
    enough = [column for column in MAKE_COLS if (X[column] != 0).sum() >= 10]
    print(weights[enough].sort_values(ascending=False).round(2).to_string())

    save_weights(weights, len(y))
    print("\nSaved final model to data/model.json")


if __name__ == "__main__":
    train()
