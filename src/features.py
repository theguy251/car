"""Turn a car and a buyer into the numbers the pairs model learns from."""
import numpy as np
import pandas as pd

from charging import charging_access
from luxury import brand_tier
from makers import MAKER_SALES, RELIABILITY, RESALE, UNPROVEN, percent_kept
from risk import area_risk, body_risk

# Short name -> column in cars_clean.csv and market_cars_clean.csv
CAR_COL_MAP = {
    "make": "make",
    "model": "model",
    "price": "price",
    "fuel": "fuel_l_100km",
    "fuel_type": "fuel_type",
    "service_plan": "service_plan_km",
    "clearance": "clearance_mm",
    "airbags": "airbags",
    "boot": "boot_litres",
    "body_type": "body_type",
}

# Limits found in the picks, because a straight line fits badly there:
NEARLY_ALL = 0.9            # a car starts to lose points once it costs this share of the budget
ENOUGH_PLAN_KM = 60_000     # a longer service plan than this earns nothing extra
HIGH_MM = 210               # clearance only helps above this, except on gravel: there it counts from 0 mm
# The pickers never saw a boot above 705 litres, and only once a car above 250 mm on gravel. Without
# these limits the model guesses there: a nine-seat van came first for a doctor because of its 1,890 litres
ENOUGH_BOOT_LITRES = 600
ENOUGH_MM = 250

# One column for each make. Its weight is how much the pickers like the make beyond its figures
MAKE_COLS = [f"likes_{make}" for make in MAKER_SALES.index]

# What the score of a car is made of. "x" means that it only counts for those buyers. The model learns
# a weight for each from the picks, except for the ones we set by hand (FIXED_WEIGHTS in train.py).
# data/README.md lists what was tested and left out. build_car_features also makes hijack_exposure,
# which is left out because it raises the error on buyers the model hasn't seen. try_features.py tests
# it again whenever there are more picks
FEATURE_COLS = [
    "budget_margin",
    "near_budget_limit",
    "service_plan",
    "city_family_x_service_plan",
    "airbags",
    "family_x_airbags",
    "boot",
    "high_clearance",
    "gravel_x_clearance",
    "is_bakkie",
    "work_x_bakkie",
    "adventure_x_bakkie",
    "family_x_suv",
    "commuter_x_fuel_cost",
    "commuter_x_maker_sales",
    "family_x_maker_sales",
    "reliability",
    "unproven_make",
    "resale",
    "electric_x_no_chargers",
    "luxury_match",
    *MAKE_COLS,
]


def clean_cars(cars_df):
    """Only the columns the model needs. The car tables also have a seats column, which would
    clash with the buyer's seats when they are merged."""
    return cars_df[["car_id"] + list(CAR_COL_MAP.values())].copy()


def for_each_buyer(buyer_df, find):
    """find(province, metro) for every row, looked up once per place."""
    places = list(zip(buyer_df["province"], buyer_df["metro"]))
    found = {place: find(*place) for place in set(places)}
    return pd.Series([found[place] for place in places], index=buyer_df.index)


def build_car_features(cars_df, buyer_df):
    """One row per car, for the buyer in the same row of buyer_df."""
    buyer = buyer_df.reset_index(drop=True)
    car = pd.DataFrame({name: cars_df[column].to_numpy() for name, column in CAR_COL_MAP.items()})

    # 1 for the buyers a feature is about, 0 for everyone else
    family = (buyer["use"] == "Family").astype(float)
    city_family = family * (buyer["area"] == "City")
    work = (buyer["use"] == "Work/towing").astype(float)
    adventure = (buyer["use"] == "Adventure").astype(float)
    gravel = (buyer["area"] == "Gravel/farm").astype(float)
    commuter = (buyer["use"].isin(["Commuting", "E-hailing"]) & (gravel == 0)).astype(float)

    is_bakkie = car["body_type"].str.contains("Bakkie").astype(float)
    is_suv = car["body_type"].str.contains("SUV|Crossover").astype(float) * (1 - is_bakkie)
    is_electric = (car["fuel_type"] == "Electric").astype(float)
    plan = car["service_plan"].clip(upper=ENOUGH_PLAN_KM)
    clearance = car["clearance"].clip(upper=ENOUGH_MM)

    feats = pd.DataFrame()
    feats["budget_margin"] = (buyer["budget"] - car["price"]) / buyer["budget"]
    feats["near_budget_limit"] = (car["price"] / buyer["budget"] - NEARLY_ALL).clip(lower=0)
    feats["service_plan"] = plan
    # Families who drive in the city get their own service plan weight, on top of the general one
    feats["city_family_x_service_plan"] = city_family * plan
    feats["airbags"] = car["airbags"]
    feats["family_x_airbags"] = family * car["airbags"]
    feats["boot"] = car["boot"].clip(upper=ENOUGH_BOOT_LITRES)
    feats["high_clearance"] = (clearance - HIGH_MM).clip(lower=0)
    feats["gravel_x_clearance"] = gravel * clearance
    feats["is_bakkie"] = is_bakkie
    feats["work_x_bakkie"] = work * is_bakkie
    feats["adventure_x_bakkie"] = adventure * is_bakkie
    feats["family_x_suv"] = family * is_suv
    # Litres a month for every R1,000 of the budget: fuel hurts more on a small budget
    litres_month = car["fuel"] * buyer["km_month"] / 100
    feats["commuter_x_fuel_cost"] = commuter * litres_month / (buyer["budget"] / 1000)
    # A log scale, so Toyota doesn't drown out the rest: selling twice as many always counts the same
    maker_sales = np.log(car["make"].map(MAKER_SALES["for_score"]))
    feats["commuter_x_maker_sales"] = commuter * maker_sales
    feats["family_x_maker_sales"] = family * maker_sales
    feats["reliability"] = car["make"].map(RELIABILITY)
    feats["unproven_make"] = car["make"].isin(UNPROVEN).astype(float)
    # Points above the average of the models we know. A model without a figure counts as average
    feats["resale"] = (percent_kept(car) - RESALE.mean()).fillna(0)
    feats["electric_x_no_chargers"] = is_electric * (1 - for_each_buyer(buyer, charging_access))
    # A premium make is a plus for buyers who want luxury (level 2 or 3) and a minus for those who don't.
    # The picks have no tier 3 makes yet, so those count the same as tier 2
    wants_luxury = buyer["luxury"] >= 2 if "luxury" in buyer else pd.Series(False, index=buyer.index)
    feats["luxury_match"] = (brand_tier(car) >= 2).astype(float) * np.where(wants_luxury, 1.0, -1.0)
    feats["hijack_exposure"] = (for_each_buyer(buyer, lambda *place: area_risk(*place)["Hijacking"])
                                * car["body_type"].map(body_risk))
    likes = {f"likes_{make}": (car["make"] == make).astype(float) for make in MAKER_SALES.index}
    return pd.concat([feats, pd.DataFrame(likes)], axis=1)


def build_training_pairs(merged_df):
    """Features of car A minus car B, and whether A won. Blank = not known for one of the cars."""
    raw_cols = list(CAR_COL_MAP.values())
    cars_a = merged_df[[f"{c}_a" for c in raw_cols]].rename(columns=lambda s: s[:-2])
    cars_b = merged_df[[f"{c}_b" for c in raw_cols]].rename(columns=lambda s: s[:-2])

    diff = build_car_features(cars_a, merged_df) - build_car_features(cars_b, merged_df)
    not_shown = (merged_df["screen"] == "hijack list").to_numpy()
    diff.loc[not_shown, "hijack_exposure"] = 0.0
    # The game doesn't show these two, so its picks can't say anything about them
    in_game = (merged_df["screen"] == "game").to_numpy()
    diff.loc[in_game, ["reliability", "resale"]] = 0.0

    return diff[FEATURE_COLS], merged_df["a_won"].astype(int)
