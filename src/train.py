"""Learn from the picks what makes a car suit a buyer.

Run from anywhere:  python3 src/train.py
Reads data/training_pairs.csv (the experts' picks), data/game_totals.csv (the public game's) and both
car tables, prints how well the model does on buyers it hasn't seen, and saves its weights to
data/model.json.

Anyone can play the game, so its picks count for less: see MOST_PER_PAIR and MOST_GAME_SHARE. The
score is always about the experts' picks, and the game's are only used if they don't make it worse.
"""
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from features import MAKE_COLS, build_training_pairs, clean_cars
from monthly_cost import comparable_litres, fuel_area, load_cars, load_rates
from prepare_data import GAME_SCREEN, SHOWED_FUEL_COST, count_picks, load_game_totals

DATA = Path(__file__).resolve().parent.parent / "data"
# How much a higher price may add. The score moves by 0.1 at most when a car costs a quarter of the
# budget more: about 2 points on the chance of beating a typical car, too little to change much
MAX_PRICE_BONUS = 0.1 / 0.25
# Weights we set by hand. With 0.1, a make that sells ten times as many gains about 6 points with
# families. The picks prove that commuters want popular makes (they get about 0.3), but for families
# they only allow it: at 0.1 the error stays the same, above that it rises. The same goes for resale
# value: at 0.02, a model that keeps 10% more of its price after 3 years gains about 5 points.
# A new or rare make that no reliability study covers loses about 5 points. The picks agree: such makes
# won 39% of the picks against others, and up to 0.2 the error goes down. Above that it rises
FIXED_WEIGHTS = {"family_x_maker_sales": 0.1, "resale": 0.02, "unproven_make": -0.2}
C_VALUES = [0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0]
# A lower C keeps the weights smaller. Losses this close to the lowest are a tie, and then the lowest C
# wins: otherwise a make with a handful of picks can get a bigger weight than any other
SAME_LOSS = 0.005
# Limits for the picks from the public game. A pair that hundreds of people judged counts as this many
# picks, and the whole game as at most this share of the experts' picks, so bots can't take over
MOST_PER_PAIR = 12
MOST_GAME_SHARE = 0.25


class Game(NamedTuple):
    """The picks from the public game, with how much each row counts."""
    X: pd.DataFrame
    y: pd.Series
    buyers: pd.Series
    weight: pd.Series

    def without(self, buyers):
        keep = ~self.buyers.isin(buyers)
        return Game(*(part[keep] for part in self))

    def limited_weight(self, experts):
        """At most MOST_GAME_SHARE of the number of experts' picks, all together."""
        total = self.weight.sum()
        return self.weight * min(1, MOST_GAME_SHARE * experts / total) if total else self.weight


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


def add_cars(picks):
    """The picks with the figures of both cars (ending in _a and _b)."""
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


def load_pairs():
    """Every pick by the experts, with the buyer and both cars."""
    return add_cars(pd.read_csv(DATA / "training_pairs.csv"))


def load_game(totals=None):
    """The game's picks. Each pair of cars is two rows, one for the people who chose A and one for B."""
    totals = load_game_totals() if totals is None else totals
    votes = totals["a_picks"] + totals["b_picks"]
    totals = totals.assign(screen=GAME_SCREEN, scale=(MOST_PER_PAIR / votes).clip(upper=1))
    rows = pd.concat([totals.assign(a_won=1, picks=totals["a_picks"]),
                      totals.assign(a_won=0, picks=totals["b_picks"])])
    rows = rows[rows["picks"] > 0].merge(pd.read_csv(DATA / "buyers.csv"), on="buyer_id", how="left",
                                         validate="many_to_one")
    if rows["budget"].isna().any():
        raise ValueError("game_totals.csv has a buyer who is not in buyers.csv")
    merged = add_cars(rows)
    X, y = build_training_pairs(merged)
    return Game(X, y, merged["buyer_id"], (merged["picks"] * merged["scale"]).astype(float))


def fit(C, X, y, game):
    """Learn from both. The usual size of each difference comes from the experts' picks only, so
    without picks from the game this is the same as a plain fit."""
    pipe = make_pipeline(C)
    pipe["prepare"].fit(X)
    both = pd.concat([X, game.X[X.columns]], ignore_index=True)
    weight = np.concatenate([np.ones(len(X)), game.limited_weight(len(X))])
    pipe["model"].fit(pipe["prepare"].transform(both), pd.concat([y, game.y]).to_numpy(dtype=int),
                      sample_weight=weight)
    return pipe


def choose_C(X, y, groups, game=None):
    """The lowest C whose log-loss on held-out buyers is about the lowest, and the loss of every C.
    Judged on the experts' picks only."""
    game = no_game(X) if game is None else game
    folds = [(train_rows, test_rows, game.without(groups.iloc[test_rows].unique()))
             for train_rows, test_rows in GroupKFold(n_splits=5).split(X, y, groups)]
    losses = {}
    for C in C_VALUES:
        chance = np.zeros(len(y))
        for train_rows, test_rows, others in folds:
            pipe = fit(C, X.iloc[train_rows], y.iloc[train_rows], others)
            chance[test_rows] = pipe.predict_proba(X.iloc[test_rows])[:, 1]
        losses[C] = log_loss(y, chance)
    return cautious_C(losses), losses


def no_game(X):
    """As if nobody had played."""
    return Game(X.iloc[:0], pd.Series(dtype=int), pd.Series(dtype=str), pd.Series(dtype=float))


def cautious_C(losses):
    return min(C for C, loss in losses.items() if loss <= min(losses.values()) + SAME_LOSS)


def raw_weights(pipe):
    """The weights for the features as they are, so that whoever uses them can skip the scaling step.
    The score is a straight line through 0. So the weight of a feature is the score of a car that is
    1 higher on that feature and the same on all the others."""
    names = pipe.feature_names_in_
    one_higher = pd.DataFrame(np.eye(len(names)), columns=names)
    return pd.Series(pipe.decision_function(one_higher), index=names)


def limit_price_bonus(weights, X, y, C, game):
    """Our rule: a higher price may earn a car points, but only a few (see MAX_PRICE_BONUS).

    If the picks ask for more, mix this model with one that never saw the price, just enough to
    bring the bonus down to the limit. The other weights then move along with it.
    """
    bonus = -weights["budget_margin"]
    if bonus <= MAX_PRICE_BONUS:
        return weights
    no_price = raw_weights(fit(C, X.assign(budget_margin=0.0), y,
                               game._replace(X=game.X.assign(budget_margin=0.0))))
    share = MAX_PRICE_BONUS / bonus
    return share * weights + (1 - share) * no_price


def fit_picks(X, y, groups, game):
    """Choose C, fit and apply our own rules. Returns the weights and the loss of every C."""
    to_learn = X.drop(columns=list(FIXED_WEIGHTS))
    best_C, losses = choose_C(to_learn, y, groups, game)
    weights = raw_weights(fit(best_C, to_learn, y, game))
    weights = limit_price_bonus(weights, to_learn, y, best_C, game)
    return pd.concat([weights, pd.Series(FIXED_WEIGHTS)])[X.columns], losses


def predict_new_buyers(X, y, groups, game):
    """Chance that A wins each of the experts' picks, for each buyer in turn, from a model that never
    saw that buyer, not in the game either. C is chosen without them too: otherwise the score comes
    out too good."""
    chance = np.zeros(len(y))
    for buyer in groups.unique():
        test = (groups == buyer).to_numpy()
        weights, _ = fit_picks(X[~test], y[~test], groups[~test], game.without([buyer]))
        chance[test] = 1 / (1 + np.exp(-(X[test].fillna(0) @ weights)))
    return chance


def save_weights(weights, picks, game_picks, use_game, path=DATA / "model.json"):
    """Save the weights as plain numbers. A saved scikit-learn model only opens in the version
    that made it. The numbers of picks let predict.py notice an old model."""
    model = {"trained_on_picks": picks, "game_picks_tested": game_picks,
             "game_picks_used": game_picks if use_game else 0, "weights": weights.to_dict()}
    path.write_text(json.dumps(model, indent=2) + "\n")


def game_helps(loss_without, loss_with):
    """The game's picks stay in unless they clearly make the model worse for the experts' picks."""
    return loss_with <= loss_without + SAME_LOSS


def train():
    merged = load_pairs()
    X, y = build_training_pairs(merged)
    groups = merged["buyer_id"]
    game, game_picks = load_game(), count_picks(load_game_totals())

    chance = predict_new_buyers(X, y, groups, no_game(X))
    use_game = False
    if game_picks:
        with_game = predict_new_buyers(X, y, groups, game)
        use_game = game_helps(log_loss(y, chance), log_loss(y, with_game))
        share = game.limited_weight(len(y)).sum() / len(y)
        print(f"{game_picks} picks from the game count as {share:.0%} of the experts' "
              f"(at most {MOST_GAME_SHARE:.0%}). On the experts' picks:")
        for name, result in [("without them", chance), ("with them", with_game)]:
            print(f"  {name:13} {accuracy_score(y, result > 0.5):.1%} right, log-loss {log_loss(y, result):.4f}")
        print("  Used: the score stays about the same or gets better\n" if use_game else
              "  NOT used: they make the score worse. Look at the picks before you go on\n")
        chance = with_game if use_game else chance
    if not use_game:
        game = no_game(X)
    model_right = (chance > 0.5) == y
    cheaper_right = (merged["price_a"] < merged["price_b"]) == y
    print(f"{len(y)} picks by the experts, {groups.nunique()} buyers. Each buyer predicted without seeing them:")
    print(f"  Model              {accuracy_score(y, chance > 0.5):.1%} right, "
          f"log-loss {log_loss(y, chance):.4f} (guessing = {np.log(2):.4f})")
    print(f"  Always the cheaper {cheaper_right.mean():.1%} right")
    print("The features were chosen with these same picks, so expect 2 or 3 points less on new ones.\n")
    print(pd.DataFrame({"model": model_right, "cheaper": cheaper_right})
          .groupby(merged["picker"]).mean().map("{:.0%}".format).to_string())

    weights, losses = fit_picks(X, y, groups, game)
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

    save_weights(weights, len(y), game_picks, use_game)
    print("\nSaved final model to data/model.json")


if __name__ == "__main__":
    train()
