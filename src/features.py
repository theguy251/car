"""Turn a car and a buyer into the numbers the pairs model learns from."""
import pandas as pd

from risk import area_risk, body_risk

# Short name -> column in cars_clean.csv and market_cars_clean.csv
CAR_COL_MAP = {
    "price": "price",
    "fuel": "fuel_l_100km",
    "warranty": "warranty_years",
    "service_plan": "service_plan_km",
    "clearance": "clearance_mm",
    "body_type": "body_type",
}

# What the model learns a weight for. build_car_features also makes two that are left out:
#   fuel             0.94 correlated with km_x_fuel. With both, the model decided that people who
#                    drive the most don't care about fuel
#   hijack_exposure  too few picks so far: its weight is as likely to come out above 0 as below.
#                    Add it here again once there are more bakkie-against-car picks
FEATURE_COLS = [
    "budget_margin",
    "warranty",
    "service_plan",
    "clearance",
    "is_bakkie",
    "km_x_fuel",
    "gravel_x_clearance",
    "work_x_bakkie",
    "city_family_x_service_plan",
]


def clean_cars(cars_df):
    """Only the columns the model needs. The car tables also have a seats column, which would
    clash with the buyer's seats when they are merged."""
    return cars_df[["car_id"] + list(CAR_COL_MAP.values())].copy()


def get_risk_area(buyer_df):
    """Hijacking risk where each buyer lives (1.0 = average), from the risk model's files."""
    places = list(zip(buyer_df["province"], buyer_df["metro"]))
    risks = {place: area_risk(*place)["Hijacking"] for place in set(places)}
    return pd.Series([risks[place] for place in places], index=buyer_df.index)


def build_car_features(cars_df, buyer_df):
    """One row per car, for the buyer in the same row of buyer_df."""
    cars_df = cars_df.reset_index(drop=True)
    buyer_df = buyer_df.reset_index(drop=True)

    price = cars_df[CAR_COL_MAP["price"]]
    fuel = cars_df[CAR_COL_MAP["fuel"]]
    clearance = cars_df[CAR_COL_MAP["clearance"]]
    body_type = cars_df[CAR_COL_MAP["body_type"]]
    is_bakkie = body_type.str.contains("Bakkie").astype(float)

    feats = pd.DataFrame()
    feats["budget_margin"] = (buyer_df["budget"] - price) / buyer_df["budget"]
    feats["fuel"] = fuel
    feats["warranty"] = cars_df[CAR_COL_MAP["warranty"]]
    feats["service_plan"] = cars_df[CAR_COL_MAP["service_plan"]]
    feats["clearance"] = clearance
    feats["is_bakkie"] = is_bakkie
    feats["km_x_fuel"] = (buyer_df["km_month"] / 1000.0) * fuel
    feats["gravel_x_clearance"] = (buyer_df["area"] == "Gravel/farm").astype(float) * clearance
    feats["work_x_bakkie"] = (buyer_df["use"] == "Work/towing").astype(float) * is_bakkie
    # Families who drive in the city get their own service plan weight, on top of the general one
    city_family = (buyer_df["area"] == "City") & (buyer_df["use"] == "Family")
    feats["city_family_x_service_plan"] = city_family.astype(float) * feats["service_plan"]
    feats["hijack_exposure"] = get_risk_area(buyer_df) * body_type.map(body_risk)
    return feats


def build_training_pairs(merged_df):
    """Features of car A minus car B, and whether A won. Blank = not known for one of the cars."""
    raw_cols = list(CAR_COL_MAP.values())
    cars_a = merged_df[[f"{c}_a" for c in raw_cols]].rename(columns=lambda s: s[:-2])
    cars_b = merged_df[[f"{c}_b" for c in raw_cols]].rename(columns=lambda s: s[:-2])

    diff = build_car_features(cars_a, merged_df) - build_car_features(cars_b, merged_df)
    not_shown = (merged_df["screen"] == "hijack list").to_numpy()
    diff.loc[not_shown, "hijack_exposure"] = 0.0

    return diff[FEATURE_COLS], merged_df["a_won"].astype(int)
