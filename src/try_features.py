"""Test whether a new feature helps the model predict the picks. Changes nothing.

Run from anywhere:  python3 src/try_features.py
Each feature is judged by a rule set before the first run. Keep it only if
  1. the error (log-loss) is lower with it in at least 16 of 20 runs, and
  2. its weight is clearly above or below 0 (the middle 95% of 500 resamples leaves out 0).
In every run the buyers are split into 5 new groups, and each group is predicted by a model that
never saw those buyers. With and without the feature always use the same groups.
Judge on the picks only, never on test_buyers.csv: those are for one final check.

Try few ideas at a time. About 90 have been tried on the first 876 picks, and by luck alone some of
those will pass (see data/README.md). A pass is only convincing on picks made since.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import log_loss

from features import build_training_pairs
from makers import MAKER_SALES, percent_kept
from prepare_data import SOURCED_LEVELS
from train import FIXED_WEIGHTS, MAX_PRICE_BONUS, choose_C, load_pairs, make_pipeline, raw_weights

RUNS = 20
MUST_WIN = 16
RESAMPLES = 500


def popularity(merged, buyers):
    """Sales of A's maker against B's, on a log scale, for these buyers only."""
    log_sales = np.log(MAKER_SALES["for_score"])
    difference = merged["make_a"].map(log_sales) - merged["make_b"].map(log_sales)
    return pd.DataFrame({"log_sales": difference * buyers})


def targeted_where_they_live(merged):
    """Hijack target of A minus B, times the hijacking risk where the buyer lives. Only the picks
    whose screen showed the level can say anything about it."""
    showed = merged["screen"].isin(["levels", *SOURCED_LEVELS])
    return pd.DataFrame({"area_x_targeted": merged["area_x_targeted_diff"] * showed})


def bakkie_hijackings(merged):
    """Hijacking risk of the area, times how often that kind of car is hijacked."""
    showed = merged["screen"] != "hijack list"
    return pd.DataFrame({"hijack_risk": merged["hijack_risk_diff"] * showed})


def resale(merged):
    """Percent of the price kept after 3 years, A minus B, for the picks where both are known."""
    a, b = [percent_kept(merged[[f"make_{side}", f"model_{side}", f"fuel_type_{side}"]]
                         .rename(columns=lambda name: name[:-2])) for side in ["a", "b"]]
    return pd.DataFrame({"resale_known": a - b})


def error(X, y, buyers, C, seed):
    """Log-loss on buyers the model hasn't seen."""
    names = np.random.default_rng(seed).permutation(buyers.unique())
    group = buyers.map({name: i % 5 for i, name in enumerate(names)}).to_numpy()
    chance = np.zeros(len(y))
    for held_out in range(5):
        test = group == held_out
        chance[test] = make_pipeline(C).fit(X[~test], y[~test]).predict_proba(X[test])[:, 1]
    return log_loss(y, chance)


def fit_weights(X, y, C):
    """Weights times the usual size of each difference, so that they can be compared."""
    return raw_weights(make_pipeline(C).fit(X, y)) * X.fillna(0).std()


def resampled_weights(X, y, C):
    """The weights from many random redraws of the picks, to see how sure they are."""
    rng = np.random.default_rng(0)
    rows = [rng.integers(0, len(y), len(y)) for _ in range(RESAMPLES)]
    return pd.DataFrame([fit_weights(X.iloc[r], y.iloc[r], C) for r in rows])


def judge(title, extra, X, y, buyers, C):
    with_it = pd.concat([X, extra], axis=1)
    before = np.array([error(X, y, buyers, C, seed) for seed in range(RUNS)])
    after = np.array([error(with_it, y, buyers, C, seed) for seed in range(RUNS)])
    wins = (after < before).sum()
    weights = resampled_weights(with_it, y, C)
    low, high = weights.quantile(0.025), weights.quantile(0.975)
    main = extra.columns[0]
    clear = low[main] > 0 or high[main] < 0

    print(f"\n{title}")
    print(f"  Error without {before.mean():.4f}, with {after.mean():.4f}. "
          f"Lower in {wins} of {RUNS} runs (needs {MUST_WIN})")
    for name in extra:
        print(f"  Weight of {name}: {weights[name].median():.2f}, 95% range {low[name]:.2f} to {high[name]:.2f}")
    shift = fit_weights(with_it, y, C)[X.columns] - fit_weights(X, y, C)
    biggest = shift.abs().idxmax()
    print(f"  Other weight that moves the most: {biggest}, by {shift[biggest]:+.2f}")
    print(f"  Verdict: {'KEEP' if wins >= MUST_WIN and clear else 'LEAVE OUT'}")


def main():
    merged = load_pairs()
    X, y = build_training_pairs(merged)
    X = X.drop(columns=list(FIXED_WEIGHTS))        # not learned from the picks
    buyers = merged["buyer_id"]
    C, _ = choose_C(X, y, buyers)
    # The real model limits what a higher price can add. Leaving the price out is close to that
    if raw_weights(make_pipeline(C).fit(X, y))["budget_margin"] < -MAX_PRICE_BONUS:
        X = X.assign(budget_margin=0.0)
    family = merged["use"] == "Family"
    others = ~family & (merged["use"].isin(["Work/towing", "Adventure"]) | (merged["area"] == "Gravel/farm"))
    print(f"{len(y)} picks, {family.sum()} of them for families")
    judge("Popular makes, for families (a weight set by hand now)", popularity(merged, family), X, y, buyers, C)
    judge("Popular makes, for work, adventure and gravel", popularity(merged, others), X, y, buyers, C)
    judge("Warranty", merged[["warranty_diff"]], X, y, buyers, C)
    judge("Hijack target times area risk", targeted_where_they_live(merged), X, y, buyers, C)
    judge("Body type's hijack rate times area risk", bakkie_hijackings(merged), X, y, buyers, C)
    judge("Resale value (a weight set by hand now)", resale(merged), X, y, buyers, C)


if __name__ == "__main__":
    main()
