"""Learn from the picks what makes a car suit a buyer.

Run from anywhere:  python3 src/train.py
Reads data/training_pairs.csv and both car tables, prints how well the model does on buyers
it hasn't seen, and saves its weights to data/model.json.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from features import FEATURE_COLS, build_training_pairs, clean_cars
from monthly_cost import comparable_litres, fuel_area, load_cars, load_rates
from prepare_data import NEW_SCREEN

DATA = Path(__file__).resolve().parent.parent / "data"
# How much a higher price may add. The score moves by 0.1 at most when a car costs a quarter of the
# budget more: about 2 points on the chance of beating a typical car, too little to change much
MAX_PRICE_BONUS = 0.1 / 0.25
C_VALUES = [0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0]


def make_pipeline(C):
    return Pipeline([
        # A figure that isn't known for one of the cars counts as no difference
        ("imputer", SimpleImputer(strategy="constant", fill_value=0.0)),
        # No centring and no intercept, so swapping A and B always gives the opposite answer
        ("scaler", StandardScaler(with_mean=False)),
        ("model", LogisticRegression(fit_intercept=False, C=C, max_iter=1000)),
    ])


def add_fuel_costs_shown(merged):
    """Picks made with the fuel cost on the screen get the same fuel figures as the app's ranking,
    also for cars that plug in. For older picks those stay blank: the picker saw "not known"."""
    cars, rates = load_cars(), load_rates()
    showed = merged["screen"].eq(NEW_SCREEN)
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
    """The C with the lowest log-loss on held-out buyers, and the loss of every C."""
    losses = {}
    for C in C_VALUES:
        chance = cross_val_predict(make_pipeline(C), X, y, groups=groups, cv=GroupKFold(n_splits=5),
                                   method="predict_proba")[:, 1]
        losses[C] = log_loss(y, chance)
    return min(losses, key=losses.get), losses


def raw_weights(pipe):
    """The weights for the features as they are. Dividing by the scale means that whoever uses them
    can skip the scaling step."""
    weights = pipe.named_steps["model"].coef_[0] / pipe.named_steps["scaler"].scale_
    return pd.Series(weights, index=FEATURE_COLS)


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
    """Choose C, fit and apply the price rule. Returns the weights and the loss of every C."""
    best_C, losses = choose_C(X, y, groups)
    weights = raw_weights(make_pipeline(best_C).fit(X, y))
    return limit_price_bonus(weights, X, y, best_C), losses


def predict_new_buyers(X, y, groups):
    """Chance that A wins, for each buyer in turn, from a model that never saw that buyer.
    C is chosen without them too: otherwise the score comes out too good."""
    chance = np.zeros(len(y))
    for train_rows, test_rows in LeaveOneGroupOut().split(X, y, groups):
        weights, _ = fit_picks(X.iloc[train_rows], y.iloc[train_rows], groups.iloc[train_rows])
        chance[test_rows] = 1 / (1 + np.exp(-(X.iloc[test_rows].fillna(0) @ weights)))
    return chance


def save_weights(weights, path=DATA / "model.json"):
    """Save the weights as plain numbers. A saved scikit-learn model only opens in the version
    that made it."""
    path.write_text(json.dumps(weights.to_dict(), indent=2) + "\n")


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
    print(f"  Always the cheaper {cheaper_right.mean():.1%} right\n")
    print(pd.DataFrame({"model": model_right, "cheaper": cheaper_right})
          .groupby(merged["picker"]).mean().map("{:.0%}".format).to_string())

    weights, losses = fit_picks(X, y, groups)
    best_C = min(losses, key=losses.get)
    print(f"\n{'C':>6} | {'CV Log-Loss':>11}")
    print("-" * 20)
    for C, loss in losses.items():
        print(f"{C:>6} | {loss:>11.4f}{'  <- best' if C == best_C else ''}")

    print("\nLearned weights (times the usual size of each difference):")
    print((weights * X.fillna(0).std()).sort_values(ascending=False).round(3).to_string())

    save_weights(weights)
    print("\nSaved final model to data/model.json")


if __name__ == "__main__":
    train()
