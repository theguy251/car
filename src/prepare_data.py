"""Turn the raw car table into clean files for the model.

Run from anywhere:  python3 src/prepare_data.py
Reads the Excel table (never changes it), data/spec_fills.csv, data/provinces.csv
data/picks.csv and data/market_cars_clean.csv (made by prepare_market.py).
Writes to data/:
  cars_clean.csv      one row per car, real units, blank = not known
  marks.csv           the same cars, each feature scaled 0 to 1 (1 is best)
  practice_pairs.csv  made-up picks with known weights, to test your model
  training_pairs.csv  your real picks, once make_picks.py has saved some
  similar_cars.csv    the cars with no blanks, for clustering and nearest neighbours
"""
from pathlib import Path

import numpy as np
import pandas as pd

from risk import area_risk, body_risk

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EXCEL = Path(__file__).parent / "SA-top-50-car-spec-table-v2-fuel-types.xlsx"

PRICE = "Price of that variant (R)"
FUEL = "Fuel use (L/100km, claimed) or EV battery/range"

# The weights hidden inside practice_pairs.csv
SECRET_WEIGHTS = {"price": 6.0, "fuel": 4.0}

# Models named in the two hijack lists quoted in the research notes (2025 top 10,
# early 2026 list). Lists follow popularity, so False does NOT mean safe.
# Kept as it was, because it is what the screen showed for the first 377 picks. The labels that
# buyers see now come from car_risk.py.
HIJACK_LIST = {
    ("Toyota", "Hilux"), ("Volkswagen", "Polo Vivo"), ("Toyota", "Fortuner"),
    ("Ford", "Ranger"), ("Toyota", "Corolla Cross"), ("Isuzu", "D-Max"),
    ("Volkswagen", "Polo"), ("Hyundai", "Grand i10"), ("Suzuki", "Ertiga"),
    # Only in the whole-market table, spelled as it does
    ("Hyundai", "H-100"), ("Kia", "Picanto"), ("BMW", "3-Series"), ("Nissan", "NP200"),
    ("Nissan", "Almera"), ("Toyota", "Quantum"), ("Hyundai", "Venue"),
}

# Cars the lists count under another name: the HiAce Ses'fikile is the older Quantum. They are not
# in HIJACK_LIST, because the first 129 picks were made with a screen that didn't show them as listed.
LISTED_UNDER_OTHER_NAME = {
    ("Toyota", "HiAce"), ("Toyota", "Hiace"), ("Volkswagen", "Polo Sedan"),
    ("Isuzu", "D-Max Gen 6"),
}

# Models that the top-50 table names differently from car_risk.csv
OTHER_SPELLINGS = {
    "toyota land cruiser 70 series": "toyota land cruiser 79", "gwm p-series": "gwm p300",
    "chery tiggo 4 / tiggo cross": "chery tiggo cross", "chery q (ev)": "chery q",
    "gwm haval jolion": "haval jolion",
}

# What picks.csv says in "screen" now. The lists say since when the screen shows the levels of
# car_risk.py, and what fuel or electricity costs this buyer a month
NEW_SCREEN = "brand facts"
SHOWED_FUEL_COST = ["fuel cost", NEW_SCREEN]
SOURCED_LEVELS = ["sourced levels", *SHOWED_FUEL_COST]

# Crash ratings are known for few cars, so they are out of the app and the pick screen for now.
# True brings back the question, the rating of each car and the row on the pick screen
SHOW_CRASH_STARS = False

# Selling at least this many a month without being on a list is a (weak) good sign.
# Our own cut-off: below it, a car may just be too rare to show up.
SELLS_WELL = 1250

# Crash tests done on an older version of the car than the one in the table
OLD_SPEC_TESTS = r"earlier 2-airbag car|earlier spec"


# Field names used in spec_fills.csv
FILL_COLUMNS = {"fuel": FUEL, "airbags": "Airbags", "clearance": "Ground clearance (mm)",
                "boot": "Boot (litres)", "crash": "Crash-test rating (model)",
                "seats": "Seats", "warranty": "Warranty", "service_plan": "Service plan"}


def car_ids(raw):
    text = raw.astype(str)
    return (text["Make"] + " " + text["Model"] + " " + text["Fuel type"]).str.lower() \
        .str.replace(r"[^a-z0-9]+", "-", regex=True).str.strip("-")


def load_raw():
    """The Excel table, with its blank cells filled from data/spec_fills.csv."""
    raw = pd.read_excel(EXCEL)
    ids = car_ids(raw)
    # The table gives these two with the third row folded or removed. Boot means the
    # space with every seat in use, so theirs come from spec_fills.csv instead.
    raw.loc[raw["Model"].isin(["Rumion", "Triber"]), "Boot (litres)"] = "Not verified"
    fills = pd.read_csv(DATA / "spec_fills.csv", dtype={"value": str})
    for fill in fills.itertuples():
        row = raw.index[ids == fill.car_id]
        column = FILL_COLUMNS[fill.field]
        if len(row) != 1:
            raise ValueError(f"spec_fills.csv: no car called {fill.car_id}")
        # Never overwrite a figure the table already has
        # (the crash column writes its blanks as "No ... found")
        current = str(raw.at[row[0], column])
        if current == "Not verified" or (current.startswith("No ") and current.endswith("found")):
            raw.at[row[0], column] = fill.value
    return raw


def number(text, pattern):
    """First number matching pattern, as a float (commas removed)."""
    return pd.to_numeric(text.str.extract(pattern)[0].str.replace(",", ""), errors="coerce")


def count_airbags(text):
    """'6 + ESP' -> 6. A list such as 'Driver, passenger, side, curtain' is added up."""
    if text == "Not verified":
        return np.nan
    stated = pd.Series([text]).str.extract(r"^(?:At least )?(\d+)")[0].iloc[0]
    if pd.notna(stated):
        return float(stated)
    words = text.split("(")[0].lower()              # ignore notes about other grades
    total = 2                                       # driver and passenger
    total += 2 if "side" in words else 0
    total += 2 if "curtain" in words else 0
    total += 1 if "knee" in words else 0
    return float(total)


def gearbox(variant, fuel_type):
    if fuel_type == "Electric":
        return "automatic"
    if pd.Series([variant]).str.contains(r"\b\d*MT\b").iloc[0]:
        return "manual"
    if pd.Series([variant]).str.contains(r"\b\d*(?:AT|DCT|CVT|DSG)\b").iloc[0]:
        return "automatic"
    return ""


def hijack_target(cars):
    """The level and the reason for each car, from car_risk.py. A clue, not a measured risk."""
    risk = pd.read_csv(DATA / "car_risk.csv")
    risk.index = (risk["make"] + " " + risk["model"]).str.lower()
    names = (cars["make"] + " " + cars["model"]).str.lower()        # HiAce here, Hiace there
    names = names.replace(OTHER_SPELLINGS)
    missing = set(names) - set(risk.index)
    if missing:
        raise ValueError(f"not in car_risk.csv, so run car_risk.py first: {missing}")
    return [names.map(risk[column]) for column in ["hijack_target", "hijack_reason"]]


def first_hijack_target(cars):
    """The level that the screen showed for the first 377 picks. Only for learning from those."""
    listed = HIJACK_LIST | LISTED_UNDER_OTHER_NAME
    targeted = [name in listed for name in zip(cars["make"], cars["model"])]
    return np.select([targeted, cars["units_sold_model"] >= SELLS_WELL],
                     ["targeted more", "fewer signs"], default="not enough info")


def clean_cars(raw):
    text = raw.astype(str)
    cars = pd.DataFrame()
    cars["car_id"] = car_ids(raw)
    cars["make"] = raw["Make"]
    cars["model"] = raw["Model"]
    cars["variant"] = raw["Specs shown for (variant)"]
    cars["body_type"] = raw["Body type"]
    cars["fuel_type"] = raw["Fuel type"]
    cars["price"] = raw[PRICE]
    cars["starting_price"] = raw["Starting price, this fuel type (R)"]
    cars["units_sold_model"] = raw["Units sold, all fuel types (Nov 2026)"]
    cars["seats"] = pd.to_numeric(raw["Seats"], errors="coerce")

    # Fuel: only plain L/100 km figures can be compared with each other
    cars["fuel_l_100km"] = pd.to_numeric(raw[FUEL], errors="coerce")
    cars["fuel_status"] = np.where(
        cars["fuel_l_100km"].notna(), "ok",
        np.where(text[FUEL] == "Not verified", "not verified", "electric or plug-in"))
    cars["electric_range_km"] = number(text[FUEL], r"(\d+) km")

    # Boot: space with every seat in use
    cars["load_bin"] = text["Boot (litres)"].str.contains("Load bin")
    cars["boot_litres"] = number(text["Boot (litres)"], r"^(\d+)")

    cars["clearance_mm"] = pd.to_numeric(raw["Ground clearance (mm)"], errors="coerce")
    cars["driven_wheels"] = np.select(
        [text["Drive"].str.contains("Front"), text["Drive"].str.contains("4x4|AWD"),
         text["Drive"].str.contains("Rear|rear"), text["Drive"].str.startswith("4x2")],
        ["front", "all", "rear", "two (unspecified)"], default="")
    cars["awd_available"] = raw["4x4/AWD available in range?"] == "Yes"
    cars["gearbox"] = [gearbox(v, f) for v, f in zip(cars["variant"], cars["fuel_type"])]

    # Safety
    cars["airbags"] = text["Airbags"].map(count_airbags)
    cars["stability_control"] = np.where(text["Airbags"].str.contains("ESC|ESP"), "yes", "")
    crash = text["Crash-test rating (model)"]
    cars["crash_stars"] = number(crash, r"^(\d) star")
    old = crash.str.contains(OLD_SPEC_TESTS)
    cars.loc[old, "crash_stars"] = np.nan
    # The Polo Vivo's 4 stars need side airbags; this variant has 2 airbags
    vivo = raw["Model"].eq("Polo Vivo") & cars["airbags"].eq(2)
    cars.loc[vivo, "crash_stars"] = 2
    tested = cars["crash_stars"].notna()
    programme = crash.str.extract(r"(Latin NCAP|Global NCAP Africa|Global NCAP India|Global NCAP)")[0]
    cars["crash_programme"] = programme.where(tested)
    cars["crash_year"] = number(crash, r"\((?:[A-Z][a-z]{2} )?(20\d\d)").where(tested)
    cars["crash_detail"] = crash

    cars["warranty_years"] = number(text["Warranty"], r"^(\d+) yr")
    service = text["Service plan"]
    cars["service_plan_km"] = number(service, r"([\d,]+) km")
    cars.loc[service.str.contains("^None standard|^Optional"), "service_plan_km"] = 0

    cars["on_hijack_list"] = [pair in HIJACK_LIST for pair in zip(raw["Make"], raw["Model"])]
    cars["hijack_target"], cars["hijack_reason"] = hijack_target(cars)
    cars["hijack_body_rate"] = cars["body_type"].map(body_risk).round(2)
    cars["date_checked"] = raw["Date checked"]
    cars["notes"] = raw["Notes / caveats"]
    return cars


def scale(column, measured_by, higher_is_better=True):
    mark = (column - measured_by.min()) / (measured_by.max() - measured_by.min())
    return mark if higher_is_better else 1 - mark


def make_marks(cars, top50=None):
    """0 is the worst of the top-50 table and 1 is the best, so a mark means the same in every
    file. Leave top50 out when cars IS that table. Other cars can fall outside 0 to 1: a
    R2 million car is worse on price than anything in the table."""
    top50 = cars if top50 is None else top50
    marks = cars[["car_id"]].copy()
    # log: R50,000 matters more between cheap cars than between expensive ones
    marks["price"] = scale(np.log(cars["price"]), np.log(top50["price"]), higher_is_better=False)
    marks["fuel"] = scale(cars["fuel_l_100km"], top50["fuel_l_100km"], higher_is_better=False)
    marks["airbags"] = scale(cars["airbags"], top50["airbags"])
    marks["crash_stars"] = cars["crash_stars"] / 5
    marks["clearance"] = scale(cars["clearance_mm"], top50["clearance_mm"])
    marks["boot"] = scale(cars["boot_litres"], top50["boot_litres"])
    marks["warranty"] = scale(cars["warranty_years"], top50["warranty_years"])
    marks["service_plan"] = scale(cars["service_plan_km"], top50["service_plan_km"])
    return marks


BODY_GROUPS = {"Hatchback": "small car", "Sedan": "small car",
               "Bakkie": "bakkie", "Bakkie / SUV": "bakkie",
               "MPV (7-seat)": "people carrier", "Large MPV / van": "people carrier",
               "Minibus": "people carrier"}                     # everything else is an SUV


def make_similar_cars(cars):
    """Features for comparing cars with each other, in real units and with no blanks.

    A blank becomes the median of its body group, or of all cars if the whole group
    is blank (boot space of bakkies). The filled column names every figure that was
    filled in: use those for distances only, never show them to a customer."""
    features = ["price", "fuel_l_100km", "seats", "boot_litres", "clearance_mm",
                "airbags", "warranty_years", "service_plan_km"]
    table = cars[["car_id", "make", "model", "fuel_type"]].copy()
    table["body_group"] = cars["body_type"].map(BODY_GROUPS).fillna("SUV")
    values = cars[features].astype(float)
    blank = values.isna()
    values = values.fillna(values.groupby(table["body_group"]).transform("median"))
    values = values.fillna(cars[features].median())
    # log: R50,000 is a bigger gap between cheap cars than between expensive ones
    table["log_price"] = np.log(values.pop("price"))
    table = pd.concat([table, values], axis=1)
    table["is_bakkie"] = (table["body_group"] == "bakkie").astype(int)
    table["plugs_in"] = cars["fuel_type"].isin(["Electric", "Plug-in hybrid"]).astype(int)
    table["filled"] = [", ".join(blank.columns[row]) for row in blank.to_numpy()]
    return table


def make_practice_pairs(marks, n=2000, seed=42):
    """Random pairs of real cars, with made-up picks that follow SECRET_WEIGHTS."""
    rng = np.random.default_rng(seed)
    names = list(SECRET_WEIGHTS)
    full = marks.dropna(subset=names).reset_index(drop=True)
    a = rng.integers(0, len(full), n)
    b = (a + rng.integers(1, len(full), n)) % len(full)     # never the same car twice
    diff = full.loc[a, names].to_numpy() - full.loc[b, names].to_numpy()
    chance = 1 / (1 + np.exp(-diff @ np.array(list(SECRET_WEIGHTS.values()))))
    pairs = pd.DataFrame({"car_a": full.loc[a, "car_id"].to_numpy(),
                          "car_b": full.loc[b, "car_id"].to_numpy()})
    for i, name in enumerate(names):
        pairs[name + "_diff"] = diff[:, i]
    pairs["a_won"] = (rng.random(n) < chance).astype(int)
    return pairs


def interaction(buyer_value, diff):
    """Buyer value times a car difference. Zero if it doesn't apply to this buyer,
    even when the car difference is unknown."""
    return (buyer_value * diff).where(buyer_value != 0, 0.0)


def add_interactions(pairs, provinces):
    """A buyer's own details cancel out in A minus B, so they only count multiplied by a mark."""
    # 1 = the province with the highest rate, so it is on the same 0 to 1 scale as the marks
    crime = pairs["carjackings_per_100k"] / provinces["carjackings_per_100k"].max()
    family = (pairs["who_for"] == "Family").astype(float)
    gravel = (pairs["area"] == "Gravel/farm").astype(float)
    pairs["crime_x_hijack_list_diff"] = interaction(crime, pairs["hijack_list_diff"])
    pairs["family_x_airbags_diff"] = interaction(family, pairs["airbags_diff"])
    pairs["gravel_x_clearance_diff"] = interaction(gravel, pairs["clearance_diff"])
    return pairs


def make_training_pairs(picks, cars, marks, buyers, provinces):
    """One row per real pick: marks of A minus marks of B, the buyer, and who won."""
    names = [c for c in marks.columns if c != "car_id"]
    lookup = marks.set_index("car_id")[names]
    diff = (lookup.loc[picks["car_a"]].to_numpy() - lookup.loc[picks["car_b"]].to_numpy())
    pairs = picks[["picker", "screen", "buyer_id", "car_a", "car_b"]].reset_index(drop=True)
    pairs = pd.concat([pairs, pd.DataFrame(diff, columns=[n + "_diff" for n in names])], axis=1)
    listed = cars.set_index("car_id")["on_hijack_list"].astype(int)
    pairs["hijack_list_diff"] = (listed.loc[picks["car_a"]].to_numpy()
                                 - listed.loc[picks["car_b"]].to_numpy())
    # how="left" keeps the picks in order. Some versions of pandas sort them otherwise, and then
    # the columns filled in from picks below, such as who won, land on the wrong rows
    pairs = pairs.merge(buyers.drop(columns="description"), on="buyer_id", how="left",
                        validate="many_to_one")
    pairs = pairs.merge(provinces[["province", "carjackings_per_100k"]], on="province",
                        how="left", validate="many_to_one")
    assert (pairs["car_a"].to_numpy() == picks["car_a"].to_numpy()).all(), "the picks changed order"
    assert pairs["budget"].notna().all(), "a pick has a buyer who is not in buyers.csv"
    pairs = add_interactions(pairs, provinces)

    # Area risk is the same for both cars, so it only counts multiplied by the car's risk
    body = cars.set_index("car_id")["body_type"]
    bakkie = body.str.contains("Bakkie").astype(int)
    pairs["bakkie_diff"] = bakkie.loc[picks["car_a"]].to_numpy() - bakkie.loc[picks["car_b"]].to_numpy()
    car_risk = body.map(body_risk)
    risks = {b.buyer_id: area_risk(b.province, b.metro) for b in buyers.itertuples()}
    hijack_area = pairs["buyer_id"].map({buyer: risk["Hijacking"] for buyer, risk in risks.items()})
    theft_area = pairs["buyer_id"].map({buyer: risk["Car theft"] for buyer, risk in risks.items()})
    pairs["hijack_risk_diff"] = hijack_area * (
        car_risk.loc[picks["car_a"]].to_numpy() - car_risk.loc[picks["car_b"]].to_numpy())
    # People can only react to what they saw, so each pick keeps the levels of its own screen
    now = pd.Series((cars["hijack_target"] == "targeted more").astype(int).to_numpy(), cars["car_id"])
    first = pd.Series((first_hijack_target(cars) == "targeted more").astype(int), cars["car_id"])
    pairs["targeted_diff"] = np.where(
        picks["screen"].isin(SOURCED_LEVELS),
        now.loc[picks["car_a"]].to_numpy() - now.loc[picks["car_b"]].to_numpy(),
        first.loc[picks["car_a"]].to_numpy() - first.loc[picks["car_b"]].to_numpy())
    pairs["area_x_targeted_diff"] = hijack_area * pairs["targeted_diff"]
    # Nobody publishes how often bakkies are stolen compared with cars, so this is bakkie or
    # not, without a size: the model learns how much it matters to buyers
    pairs["theft_x_bakkie_diff"] = theft_area * pairs["bakkie_diff"]
    pairs["theft_x_targeted_diff"] = theft_area * pairs["targeted_diff"]
    pairs["a_won"] = (picks["winner"] == "A").astype(int).to_numpy()
    return pairs


def load_provinces():
    provinces = pd.read_csv(DATA / "provinces.csv")
    provinces["carjackings_per_100k"] = (
        provinces["carjackings_apr_sep_2026"] / provinces["population_2026"] * 100_000)
    return provinces


def main():
    cars = clean_cars(load_raw())
    assert cars["car_id"].is_unique, "two rows share the same make, model and fuel type"
    marks = make_marks(cars)
    cars.to_csv(DATA / "cars_clean.csv", index=False)
    marks.round(4).to_csv(DATA / "marks.csv", index=False)
    make_similar_cars(cars).round(4).to_csv(DATA / "similar_cars.csv", index=False)
    make_practice_pairs(marks).round(4).to_csv(DATA / "practice_pairs.csv", index=False)

    picks_file = DATA / "picks.csv"
    if picks_file.exists():
        # The first 161 picks use the car_ids of the top-50 table, later ones the whole market's
        all_cars, all_marks = cars, marks
        market_file = DATA / "market_cars_clean.csv"
        if market_file.exists():
            market = pd.read_csv(market_file, low_memory=False)
            all_cars = pd.concat([cars, market], ignore_index=True)
            all_marks = pd.concat([marks, make_marks(market, cars)], ignore_index=True)
            assert all_cars["car_id"].is_unique, "a car_id is in both car tables"
        pairs = make_training_pairs(pd.read_csv(picks_file), all_cars, all_marks,
                                    pd.read_csv(DATA / "buyers.csv"), load_provinces())
        pairs.round(4).to_csv(DATA / "training_pairs.csv", index=False)
        print(f"{len(pairs)} real picks -> training_pairs.csv")
    print(f"{len(cars)} cars cleaned. Marks known, out of {len(cars)}:")
    print(marks.drop(columns="car_id").notna().sum().to_string())


if __name__ == "__main__":
    main()
