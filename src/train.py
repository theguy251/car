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

DATA = Path(__file__).resolve().parent.parent / "data"
C_VALUES = [0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0]


def make_pipeline(C):
    return Pipeline([
        # A figure that isn't known for one of the cars counts as no difference
        ("imputer", SimpleImputer(strategy="constant", fill_value=0.0)),
        # No centring and no intercept, so swapping A and B always gives the opposite answer
        ("scaler", StandardScaler(with_mean=False)),
        ("model", LogisticRegression(fit_intercept=False, C=C, max_iter=1000)),
    ])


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
    return merged


def choose_C(X, y, groups):
    """The C with the lowest log-loss on held-out buyers, and the loss of every C."""
    losses = {}
    for C in C_VALUES:
        chance = cross_val_predict(make_pipeline(C), X, y, groups=groups, cv=GroupKFold(n_splits=5),
                                   method="predict_proba")[:, 1]
        losses[C] = log_loss(y, chance)
    return min(losses, key=losses.get), losses


def predict_new_buyers(X, y, groups):
    """Chance that A wins, for each buyer in turn, from a model that never saw that buyer.
    C is chosen without them too: otherwise the score comes out too good."""
    chance = np.zeros(len(y))
    for train_rows, test_rows in LeaveOneGroupOut().split(X, y, groups):
        X_train, y_train, g_train = X.iloc[train_rows], y.iloc[train_rows], groups.iloc[train_rows]
        best_C, _ = choose_C(X_train, y_train, g_train)
        pipe = make_pipeline(best_C).fit(X_train, y_train)
        chance[test_rows] = pipe.predict_proba(X.iloc[test_rows])[:, 1]
    return chance


def save_weights(pipe, path=DATA / "model.json"):
    """Save the weights as plain numbers. A saved scikit-learn model only opens in the version
    that made it. Dividing by the scale here means predict.py can skip the scaling step."""
    weights = pipe.named_steps["model"].coef_[0] / pipe.named_steps["scaler"].scale_
    path.write_text(json.dumps(dict(zip(FEATURE_COLS, weights.tolist())), indent=2) + "\n")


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

    best_C, losses = choose_C(X, y, groups)
    print(f"\n{'C':>6} | {'CV Log-Loss':>11}")
    print("-" * 20)
    for C, loss in losses.items():
        print(f"{C:>6} | {loss:>11.4f}{'  <- best' if C == best_C else ''}")

    final_pipe = make_pipeline(best_C).fit(X, y)
    weights = pd.Series(final_pipe.named_steps["model"].coef_[0], index=FEATURE_COLS)
    print("\nLearned weights (standardized):")
    print(weights.sort_values(ascending=False).round(3).to_string())

    save_weights(final_pipe)
    print("\nSaved final model to data/model.json")


if __name__ == "__main__":
    train()
