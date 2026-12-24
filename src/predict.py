"""Recommend cars for one buyer, using the trained pairs model.

Run from anywhere:  python3 src/predict.py    (after python3 src/train.py)
In other code: recommend(user), or score_cars(cars, user) if you have filtered the cars yourself.
user needs budget, seats, province, metro, area, use and km_month, worded as in data/buyers.csv.
"""
import json

import numpy as np
import pandas as pd

from features import CAR_COL_MAP, FEATURE_COLS, build_car_features
from make_picks import NOT_PRIVATE, possible_cars
from monthly_cost import comparable_litres, fuel_area, load_cars, load_rates
from risk import DATA, area_risk, risk_band

MODEL_PATH = DATA / "model.json"

# Features about the same thing are added up, so one reason isn't given twice, and a bakkie's plus
# for work is set off against its minus: features, words if it helps, words if it hurts
REASONS = [
    (["budget_margin"], "cheaper than most you can afford", "pricier than most you can afford"),
    (["service_plan", "city_family_x_service_plan"], "long service plan", "short or no service plan"),
    (["warranty"], "long warranty", "short warranty"),
    (["clearance", "gravel_x_clearance"], "high ground clearance", "low ground clearance"),
    (["fuel", "km_x_fuel"], "low fuel or power use for your km", "high fuel or power use for your km"),
    (["is_bakkie", "work_x_bakkie"], "body type suits you", "body type suits you less"),
    (["hijack_exposure"], "hijacked less often", "hijacked more often"),
]
# Leave out reasons that move the chance by less than about 2 points
MIN_EFFECT = 0.1

# Versions of one model whose chances are this close count as equally good
SAME_CHANCE = 0.02

CAN_BE_BLANK = {"clearance": "clearance", "service_plan": "service plan", "warranty": "warranty",
                "fuel": "fuel use"}


def score_to_grade(chance):
    """From the chance to beat a typical car, not from the rank: a rank gives the best car an A+
    even when nothing suits the buyer."""
    if chance >= 0.90:
        return "A+"
    if chance >= 0.75:
        return "A"
    if chance >= 0.65:
        return "B+"
    if chance >= 0.50:
        return "B"
    return "C"


def hard_filter(cars_df, user):
    """The kind of cars the model learned from: private, within budget and with enough seats.
    Cars with an unknown number of seats are left out."""
    private = cars_df[~cars_df["body_type"].isin(NOT_PRIVATE)]
    return possible_cars(private, user).reset_index(drop=True)


def explain_car(contrib_row):
    """The two biggest strengths and the biggest weakness, compared with a typical car."""
    effects = []
    for features, helps, hurts in REASONS:
        effect = contrib_row.reindex(features).sum()     # a feature the model doesn't use adds 0
        if abs(effect) >= MIN_EFFECT:
            effects.append((effect, helps if effect > 0 else hurts))
    effects.sort(reverse=True)
    strengths = [text for effect, text in effects if effect > 0][:2]
    weaknesses = [text for effect, text in effects if effect < 0][-1:]
    return ", ".join(strengths) or "close to a typical car", ", ".join(weaknesses) or "-"


def missing_figures(car):
    """What we couldn't score, so the buyer can check it."""
    names = [name for key, name in CAN_BE_BLANK.items() if pd.isna(car[CAR_COL_MAP[key]])]
    if car["fuel_status"] == "electric or plug-in" and "fuel use" in names:
        names[names.index("fuel use")] = "running cost (it plugs in)"
    return ", ".join(names) or "-"


def score_cars(cars, user):
    """Every car in the table with its score, grade and reasons, best first.

    cars is from monthly_cost.load_cars(). Cars that plug in are scored on what their energy costs,
    in litres of petrol. The model only learns from that where the pick screen showed the cost.
    """
    weights = pd.Series(json.loads(MODEL_PATH.read_text()))
    cars = cars.reset_index(drop=True)
    buyer_df = pd.DataFrame([user] * len(cars))
    fuel = comparable_litres(cars, load_rates(), fuel_area(user["province"], user["metro"]))
    to_score = cars.assign(**{CAR_COL_MAP["fuel"]: fuel})
    X = build_car_features(to_score, buyer_df)[FEATURE_COLS]

    # The model learned from differences between two cars, so compare each car with a typical one:
    # the median of the cars this buyer can choose from. A blank then counts as typical, not as 0 mm
    diff = X - X.median()

    # How much each feature adds to the score. Together they are exactly the score
    contribs = diff.fillna(0) * weights[FEATURE_COLS]
    chance = (1 / (1 + np.exp(-contribs.sum(axis=1)))).round(2)    # so 75% is always an A

    # If the picks leaned towards dearer cars, a high price adds to the score. The words for a plus are
    # "cheaper than most", which would then be false, so leave the price out of the reasons
    to_explain = contribs.drop(columns="budget_margin") if weights["budget_margin"] < 0 else contribs

    out = cars.copy()
    out["score"] = contribs.sum(axis=1)
    out["grade"] = chance.map(score_to_grade)
    # At most 95: when the model was over 90% sure of a pick it hadn't seen, it was right just under 9 times in 10
    out["beats_typical_pct"] = (chance * 100).round().clip(upper=95).astype(int)
    out[["why", "watch_out"]] = [explain_car(row) for _, row in to_explain.iterrows()]
    out["not_known"] = [missing_figures(car) for _, car in to_score.iterrows()]
    return out.sort_values("score", ascending=False, kind="stable").reset_index(drop=True)


def one_version_per_model(scored):
    """One row per model, best first. If versions of a model score about the same, take the cheapest:
    a tiny difference in score is no reason to spend more."""
    chance = 1 / (1 + np.exp(-scored["score"]))
    best = chance.groupby([scored["make"], scored["model"]]).transform("max")
    close = scored[best - chance <= SAME_CHANCE]
    cheapest = close.sort_values("price", kind="stable").drop_duplicates(["make", "model"])
    return cheapest.sort_values("score", ascending=False, kind="stable")


def recommend(user, top_n=5):
    """One version of each of the top_n models (see one_version_per_model)."""
    cars = load_cars()
    eligible = hard_filter(cars, user)
    if eligible.empty:
        raise ValueError("No cars found within your budget/constraints.")
    return one_version_per_model(score_cars(eligible, user)).head(top_n)


if __name__ == "__main__":
    sample_user = {
        "budget": 400000,
        "seats": 5,
        "province": "Western Cape",
        "metro": 1,
        "area": "City",
        "use": "Family",
        "km_month": 1200,
    }

    risks = area_risk(sample_user["province"], sample_user["metro"])
    print("Where you live: " + ", ".join(f"{crime.lower()} {risk_band(risk).upper()}"
                                         for crime, risk in risks.items()) + "\n")
    for car in recommend(sample_user).itertuples():
        print(f"{car.grade:3}{car.make} {car.model} {car.variant}, R{car.price:,}")
        print(f"   Beats a typical car you can afford: {car.beats_typical_pct}%")
        print(f"   Why: {car.why}\n   Watch out: {car.watch_out}\n   Not known: {car.not_known}\n")
