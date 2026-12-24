"""Test whether a new feature helps the model predict the picks. Changes nothing.

Run from anywhere:  python3 src/try_features.py
Each feature is judged by a rule set before the first run. Keep it only if
  1. the error (log-loss) is lower with it in at least 16 of 20 runs, and
  2. its weight is clearly above or below 0 (the middle 95% of 500 resamples leaves out 0).
In every run the buyers are split into 5 new groups, and each group is predicted by a model that
never saw those buyers. With and without the feature always use the same groups.
Judge on the picks only, never on test_buyers.csv: those are for one final check.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import log_loss

from features import build_training_pairs
from prepare_data import SOURCED_LEVELS
from train import DATA, choose_C, load_pairs, make_pipeline, raw_weights, MAX_PRICE_BONUS

RUNS = 20
MUST_WIN = 16
RESAMPLES = 500


def popularity(merged):
    """Sales of A minus sales of B, on a log scale so the Hilux doesn't drown out the rest.

    We only have sales for 50 models. The others count as selling like the lowest of the 50,
    and no_sales_figure lets the model correct for that.
    """
    tables = [pd.read_csv(DATA / name, low_memory=False)[["car_id", "units_sold_model"]]
              for name in ["cars_clean.csv", "market_cars_clean.csv"]]
    sold = pd.concat(tables).set_index("car_id")["units_sold_model"]
    log_sold = np.log(sold.fillna(sold.min()))
    unknown = sold.isna().astype(float)
    return pd.DataFrame({
        "log_sales": merged["car_a"].map(log_sold) - merged["car_b"].map(log_sold),
        "no_sales_figure": merged["car_a"].map(unknown) - merged["car_b"].map(unknown)})


def targeted_where_they_live(merged):
    """Hijack target of A minus B, times the hijacking risk where the buyer lives. Only the picks
    whose screen showed the level can say anything about it."""
    showed = merged["screen"].isin(["levels", *SOURCED_LEVELS])
    return pd.DataFrame({"area_x_targeted": merged["area_x_targeted_diff"] * showed})


def bakkie_hijackings(merged):
    """Hijacking risk of the area, times how often that kind of car is hijacked."""
    showed = merged["screen"] != "hijack list"
    return pd.DataFrame({"hijack_risk": merged["hijack_risk_diff"] * showed})


def reliability(merged):
    """Reliability score of A's brand minus B's. No pick screen has shown it, so this only tests
    what pickers already think of a brand."""
    score = pd.read_csv(DATA / "brand_reliability.csv").set_index("make")["score"]
    return pd.DataFrame({"reliability": merged["make_a"].map(score) - merged["make_b"].map(score)})


def resale(merged):
    """Percent of the price kept after 3 years, A minus B. Known for few models, and not for
    electric cars: the figures are for the petrol and diesel ones."""
    kept = pd.read_csv(DATA / "resale_values.csv").set_index(["make", "model"])["percent_kept_3_years"]
    sides = []
    for side in ["a", "b"]:
        names = pd.MultiIndex.from_frame(merged[[f"make_{side}", f"model_{side}"]])
        known = pd.Series(kept.reindex(names).to_numpy(), index=merged.index)
        sides.append(known.where(merged[f"fuel_type_{side}"] != "Electric"))
    return pd.DataFrame({"resale": sides[0] - sides[1]})


def add_names(merged):
    """The make, model and fuel type of both cars, which the model itself doesn't need."""
    names = pd.concat([pd.read_csv(DATA / name, low_memory=False)[["car_id", "make", "model", "fuel_type"]]
                       for name in ["cars_clean.csv", "market_cars_clean.csv"]]).set_index("car_id")
    for side in ["a", "b"]:
        for column in names:
            merged[f"{column}_{side}"] = merged[f"car_{side}"].map(names[column])
    return merged


def error(X, y, buyers, C, seed):
    """Log-loss on buyers the model hasn't seen."""
    names = np.random.default_rng(seed).permutation(buyers.unique())
    group = buyers.map({name: i % 5 for i, name in enumerate(names)}).to_numpy()
    chance = np.zeros(len(y))
    for held_out in range(5):
        test = group == held_out
        chance[test] = make_pipeline(C).fit(X[~test], y[~test]).predict_proba(X[test])[:, 1]
    return log_loss(y, chance)


def resampled_weights(X, y, C):
    """The weights from many random redraws of the picks, to see how sure they are."""
    rng = np.random.default_rng(0)
    rows = [rng.integers(0, len(y), len(y)) for _ in range(RESAMPLES)]
    return pd.DataFrame([make_pipeline(C).fit(X.iloc[r], y.iloc[r])[-1].coef_[0] for r in rows],
                        columns=X.columns)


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
    shift = (make_pipeline(C).fit(with_it, y)[-1].coef_[0][:X.shape[1]]
             - make_pipeline(C).fit(X, y)[-1].coef_[0])
    biggest = np.abs(shift).argmax()
    print(f"  Other weight that moves the most: {X.columns[biggest]}, by {shift[biggest]:+.2f}")
    print(f"  Verdict: {'KEEP' if wins >= MUST_WIN and clear else 'LEAVE OUT'}")


def main():
    merged = add_names(load_pairs())
    X, y = build_training_pairs(merged)
    buyers = merged["buyer_id"]
    C, _ = choose_C(X, y, buyers)
    # The real model limits what a higher price can add. Leaving the price out is close to that
    if raw_weights(make_pipeline(C).fit(X, y))["budget_margin"] < -MAX_PRICE_BONUS:
        X = X.assign(budget_margin=0.0)
    city_families = ((merged["area"] == "City") & (merged["use"] == "Family")).sum()
    print(f"{len(y)} picks, {city_families} of them for city families")
    judge("Popularity (November 2026 sales)", popularity(merged), X, y, buyers, C)
    judge("Hijack target times area risk", targeted_where_they_live(merged), X, y, buyers, C)
    judge("Body type's hijack rate times area risk", bakkie_hijackings(merged), X, y, buyers, C)
    judge("Reliability of the brand", reliability(merged), X, y, buyers, C)
    judge("Resale value after 3 years", resale(merged), X, y, buyers, C)


if __name__ == "__main__":
    main()
