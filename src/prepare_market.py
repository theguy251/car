"""Clean the whole new-car market the same way prepare_data.py cleans the top-50 table.

Run from anywhere:  python3 src/prepare_market.py
Reads data/market_variants_raw.csv (from scrape_topauto.py), data/market_spec_sheets.csv,
data/market_african_crash.csv, data/market_overseas_crash.csv and data/cars_clean.csv. Changes none of them.
Writes to data/:
  market_cars_clean.csv   one row per variant, real units, blank = not known
  market_marks.csv        the same cars, on the same scale as marks.csv
"""
import re

import numpy as np
import pandas as pd

from prepare_data import DATA, HIJACK_LIST, hijack_target, make_marks
from risk import body_risk

BODY_TYPES = {"Hatch": "Hatchback", "Cross-over": "Crossover", "Cabriolet": "Convertible",
              "Minibus Taxi": "Minibus"}

# TopAuto calls every hybrid "Petrol-electric Hybrid". These names are the ones you plug in.
PLUG_IN = re.compile(
    r"PHEV|Plug-In|REEV|\bDM-[ip]\b|\bDMO\b|i-DM|EM-i|e-?hybrid|\bxDrive30e|\b30e\b|M760e|BMW M5|BMW XM"
    r"|\bP\d{3}e\b|450h\+|\bT8\b|S580e|AMG E53|AMG GT63|Bentley|Lamborghini|Ferrari|Audi RS5", re.I)

# Plug-in hybrids whose "Combined" litres count on a charged battery, though TopAuto doesn't say so
FLATTERING_LITRES = re.compile(r"Audi RS5|M760e", re.I)

# Fields that are the same for every grade of a model, so the top-50 table can fill them
SAME_FOR_MODEL = ["seats", "boot_litres", "warranty_years", "service_plan_km"]
# Fields that change between grades, so they are only copied to the very same variant
SAME_VARIANT_ONLY = ["airbags", "clearance_mm", "electric_range_km"]
WORK_BODIES = ["Panel van", "Bakkie", "Minibus"]

# Who a figure in market_spec_sheets.csv comes from, most trusted first. The South African maker
# always wins. The top-50 table comes next, and the others only fill cells still blank after that.
MAKER = "maker"
FILLERS = ["maker overseas", "crash test", "article", "spec site"]

# How the top-50 table names a model -> how TopAuto does
TABLE_NAMES = {("Chery", "Tiggo 4 / Tiggo Cross"): [("Chery", "Tiggo Cross")],
               ("GWM", "Haval Jolion"): [("Haval", "Jolion Pro")],
               ("GWM", "P-Series"): [("GWM", "P300")],
               ("Chery", "Q (EV)"): [("Chery", "Q")],
               ("Toyota", "HiAce"): [("Toyota", "Hiace")],
               ("Suzuki", "Dzire"): [("Suzuki", "DZire")],
               ("Volkswagen", "Polo Sedan"): [("Volkswagen", "Polo Sedan")],
               ("Toyota", "Land Cruiser 70 Series"): [("Toyota", "Land Cruiser 79")]}


def slug(text):
    return text.str.lower().str.replace("+", " plus ").str.replace(r"[^a-z0-9]+", "-", regex=True).str.strip("-")


def names(raw):
    """Make, model and variant. The model is taken from the title where it can be, because
    the web address turns every space into a hyphen ("CR-V" but also "Land-Cruiser")."""
    makes, models, variants = [], [], []
    for title, make_path, model_path in zip(raw["title"], raw["make_path"], raw["model_path"]):
        make = make_path if make_path.startswith("Mercedes") else make_path.replace("-", " ")
        rest = re.sub("^" + re.escape(make) + r"\s+", "", title)
        pattern = "[- ]".join(re.escape(part) for part in model_path.split("-"))
        found = re.search(r"(?<!\w)" + pattern + r"(?!\w)", rest, re.I)
        # Model names that TopAuto itself writes with a hyphen, for titles that leave them out
        model = found[0] if found else (model_path if "Class" in model_path or "Series" in model_path
                                        else model_path.replace("-", " "))
        if found and found.start() == 0:
            rest = rest[found.end():].strip() or "base"
        # The top-50 table counts the Polo sedan as its own model, and so do the makers
        if (make, model) == ("Volkswagen", "Polo") and rest.startswith("sedan"):
            model, rest = "Polo Sedan", rest[len("sedan"):].strip()
        makes.append(make)
        models.append(model)
        variants.append(rest)
    return makes, models, variants


def fuel_types(raw):
    plug_in = raw["title"].str.contains(PLUG_IN)
    kind = raw["Fuel Type"]
    return np.select(
        [kind.eq("Electric"), kind.str.contains("Hybrid") & plug_in,
         kind.eq("Diesel-electric Hybrid"), kind.str.contains("Hybrid")],
        ["Electric", "Plug-in hybrid", "Diesel mild hybrid", "Hybrid"], default=kind)


def middle(text, pattern):
    """'5.3-5.6 Combined' -> 5.45. Blank if the pattern isn't there."""
    found = text.fillna("").str.extract(pattern)
    return found.apply(pd.to_numeric, errors="coerce").mean(axis=1)


def plug_in_hybrid_use(use, titles):
    """Litres per 100 km with an empty battery, and kWh per 100 km on electricity.

    "Combined" means two things on TopAuto: petrol only (4.8) or mostly electric (1.4). No plug-in
    hybrid uses under 4 litres on petrol, so lower figures are the second kind and stay blank.
    """
    litres = r"(\d+\.?\d*)(?:-(\d+\.?\d*))?(?: L/100km)?"
    combined = middle(use, litres + " Combined")
    combined = combined.where(combined.ge(4) & ~titles.str.contains(FLATTERING_LITRES))
    empty = middle(use, litres + r" When (?:Hybrid Battery )?Discharged").fillna(combined)
    kwh = middle(use, r"(\d+\.?\d*) ?[Kk]Wh")
    return empty, kwh.where(kwh < 100, kwh / 10)        # Chery's 163 is a typing error for 16.3


def matching(cars, line, file):
    """The cars one line of a hand-made file is about."""
    fits = [bool(re.search(line.variant_pattern, title, re.I)) for title in cars["title"]]
    hit = cars["make_path"].eq(line.make) & np.array(fits)
    if line.model != "*":
        hit &= cars["model_path"].eq(line.model)
    if not hit.any():
        raise ValueError(f"{file}: nothing matches {line.make} {line.model} {line.variant_pattern}")
    return hit


def add_note(cars, rows, note):
    if note:
        old = cars.loc[rows, "notes"]
        cars.loc[rows, "notes"] = np.where(old.eq(""), note, old + ". " + note)


def add_maker_figures(cars, sheets):
    """Put the makers' own figures in. A later line in the file beats an earlier one, so
    a general line for the model can be followed by exceptions for one grade."""
    for line in sheets[sheets["source_type"].eq(MAKER)].itertuples():
        hit = matching(cars, line, "market_spec_sheets.csv")
        if line.field == "stability_control":
            cars.loc[hit, line.field] = "yes"
        else:
            cars.loc[hit, line.field] = pd.to_numeric(line.value) if line.value else np.nan
        add_note(cars, hit, line.note)
    return cars


def fill_blanks(cars, sheets):
    """Fill what is still blank from the less trusted sources. Nothing already there changes,
    so the first line in the file that fits a cell is the one that counts."""
    unknown = set(sheets["source_type"]) - {MAKER, *FILLERS}
    if unknown:
        raise ValueError(f"market_spec_sheets.csv: unknown source_type {unknown}")
    for source_type in FILLERS:
        for line in sheets[sheets["source_type"].eq(source_type)].itertuples():
            blank = matching(cars, line, "market_spec_sheets.csv") & cars[line.field].isna()
            cars.loc[blank, line.field] = pd.to_numeric(line.value)
            cars.loc[blank, "from_other_sources"] += f"{line.field} ({source_type}) "
            add_note(cars, blank, line.note)
    return cars


def add_crash_tests(cars, tests, prefix, file):
    """Put crash results in the columns that start with prefix, where they are still blank.
    Euro NCAP, ANCAP, ASEAN NCAP and Indian stars go in "overseas" columns and give no marks: the
    cars sold here can be built differently. The Haval Jolion has 5 stars in Australia and 2 in
    Africa. African results that are only for some grades of a model go in the "crash" columns."""
    for line in tests.itertuples():
        hit = matching(cars, line, file)
        hit &= ~cars["body_type"].eq("Panel van") & cars[prefix + "_stars"].isna()
        for field in ["stars", "programme", "year", "detail"]:
            cars.loc[hit, prefix + "_" + field] = getattr(line, field)
    return cars


def add_table_figures(cars, table):
    """Copy what the checked top-50 table knows into cells that are still blank."""
    for known in table.itertuples():
        for make, model in TABLE_NAMES.get((known.make, known.model), [(known.make, known.model)]):
            same_model = cars["make"].eq(make) & cars["model"].eq(model)
            if not same_model.any():
                raise ValueError(f"cars_clean.csv: TopAuto has no {make} {model}")
            cars.loc[same_model, "units_sold_model"] = known.units_sold_model
            same_fuel = same_model & cars["fuel_type"].eq(known.fuel_type)
            same_car = same_fuel & cars["price"].eq(known.price)
            cars.loc[same_car, "top50_car_id"] = known.car_id
            # A bakkie or van differs too much between body styles to share figures
            shared = same_fuel & (~cars["body_type"].isin(WORK_BODIES) | same_car)
            groups = [(shared, SAME_FOR_MODEL), (same_car, SAME_VARIANT_ONLY)]
            for rows, fields in groups:
                for field in fields:
                    blank = rows & cars[field].isna()
                    if pd.notna(getattr(known, field)) and blank.any():
                        cars.loc[blank, field] = getattr(known, field)
                        cars.loc[blank, "from_top50_table"] += field + " "
            # A crash test is for the model, but not for its panel van. Where the rating
            # says it depends on the airbags, it only counts for grades with as many.
            tested = same_model & ~cars["body_type"].eq("Panel van")
            if "airbag" in known.crash_detail:
                tested &= cars["airbags"].eq(known.airbags)
            if pd.notna(known.crash_stars):
                for field in ["crash_stars", "crash_programme", "crash_year", "crash_detail"]:
                    cars.loc[tested, field] = getattr(known, field)
    # The Polo Vivo's 4-star result is for the car with side airbags
    vivo = cars["model"].eq("Polo Vivo") & cars["airbags"].gt(2)
    cars.loc[vivo, "crash_stars"] = 4
    cars.loc[vivo, "crash_detail"] = "4 stars adult / 3 child, Global NCAP Africa (Dec 2024), with side airbags"
    cars.loc[vivo, "crash_programme"] = "Global NCAP Africa"
    cars.loc[vivo, "crash_year"] = 2024
    return cars


def clean_market(raw, sheets, table, african, overseas):
    # A few cars are listed twice with nothing different but the web address
    raw["title"] = raw["title"].str.replace("slngle cab", "single cab")      # typo on the site
    raw = raw.drop_duplicates([c for c in raw.columns if c != "url"]).reset_index(drop=True)
    cars = pd.DataFrame({"car_id": slug(raw["title"])})
    cars["make"], cars["model"], cars["variant"] = names(raw)
    body = raw["Body Shape"]
    cars["body_type"] = np.where(body.str.startswith("Pick-up"), "Bakkie",
                                 np.where(body.str.startswith("Panel Van"), "Panel van",
                                          body.replace(BODY_TYPES)))
    cars["body_detail"] = body
    cars["fuel_type"] = fuel_types(raw)
    cars["price"] = pd.to_numeric(raw["Price"].str.replace(r"[R,\s]", "", regex=True))
    cars["starting_price"] = cars.groupby(["make", "model", "fuel_type"])["price"].transform("min")
    cars["units_sold_model"] = np.nan
    # Some names say how many seats there are
    cars["seats"] = pd.to_numeric(raw["title"].str.extract(r"(\d+)-seater")[0])

    # Fuel: only plain L/100 km figures can be compared with each other
    use = raw["Fuel Consumption (Average)"]
    plug = cars["fuel_type"].isin(["Electric", "Plug-in hybrid"])
    cars["fuel_l_100km"] = middle(use, r"^(\d+\.?\d*)(?:-(\d+\.?\d*))?(?: Combined)?$").where(~plug)
    cars["fuel_status"] = np.where(plug, "electric or plug-in",
                                   np.where(cars["fuel_l_100km"].notna(), "ok", "not verified"))
    cars["kwh_100km"] = middle(use, r"^(\d+\.?\d*)(?:\s*-\s*(\d+\.?\d*))? KWh").where(cars["fuel_type"].eq("Electric"))
    empty, plug_in_kwh = plug_in_hybrid_use(use, raw["title"])
    hybrid = cars["fuel_type"].eq("Plug-in hybrid")
    cars["kwh_100km"] = cars["kwh_100km"].fillna(plug_in_kwh.where(hybrid))
    cars["battery_empty_l_100km"] = empty.where(hybrid)
    cars["fuel_as_listed"] = use
    cars["electric_range_km"] = np.nan

    cars["load_bin"] = cars["body_type"].eq("Bakkie")
    cars["boot_litres"] = np.nan
    cars["clearance_mm"] = np.nan
    cars["driven_wheels"] = raw["Driven Wheels"].str.lower()
    cars["awd_available"] = cars["driven_wheels"].eq("all").groupby([cars["make"], cars["model"]]).transform("any")
    cars["gearbox"] = raw["Gearshift"].str.lower()
    cars["engine"] = raw["Engine Detail"]
    cars["power_kw"] = pd.to_numeric(raw["Power Maximum Total"], errors="coerce")
    cars["torque_nm"] = pd.to_numeric(raw["Torque Maximum Total"], errors="coerce")
    cars["doors"] = raw["Doors"]

    cars["airbags"] = np.nan
    cars["stability_control"] = ""
    cars["crash_stars"] = np.nan
    cars["crash_programme"] = ""
    cars["crash_year"] = np.nan
    cars["crash_detail"] = ""
    cars["overseas_stars"] = np.nan
    cars["overseas_programme"] = ""
    cars["overseas_year"] = np.nan
    cars["overseas_detail"] = ""
    cars["warranty_years"] = np.nan
    cars["service_plan_km"] = np.nan
    cars["plan_type"] = raw["Service Plan"]
    cars["on_hijack_list"] = [pair in HIJACK_LIST or pair == ("Volkswagen", "Polo Sedan")
                              for pair in zip(cars["make"], cars["model"])]
    cars["hijack_target"], cars["hijack_reason"] = hijack_target(cars)
    cars["hijack_body_rate"] = cars["body_type"].map(body_risk).round(2)
    cars["date_introduced"] = raw["Date Introduced"]
    cars["date_checked"] = raw["date_fetched"]
    cars["top50_car_id"] = ""
    cars["from_top50_table"] = ""
    cars["from_other_sources"] = ""
    cars["notes"] = ""
    cars["source"] = raw["url"]

    helpers = raw[["title", "make_path", "model_path"]]
    cars = add_maker_figures(pd.concat([cars, helpers], axis=1), sheets)
    cars = add_table_figures(cars, table)
    cars = fill_blanks(cars, sheets)
    cars = add_crash_tests(cars, african, "crash", "market_african_crash.csv")
    cars = add_crash_tests(cars, overseas, "overseas", "market_overseas_crash.csv")

    # The service plan: TopAuto says per variant whether one is included. 0 km = none included.
    plan = cars["plan_type"].fillna("")
    # "opt Without" is how Ford lists a plan that you pay extra for, so 0 agrees with that
    included = plan.str.match("Service|Maintenance") & ~plan.str.contains("opt Without")
    cars.loc[plan.str.startswith("Opt"), "service_plan_km"] = 0
    disagree = included & cars["service_plan_km"].eq(0)
    cars.loc[disagree, "service_plan_km"] = np.nan         # the two sources disagree: not known
    for column in ["from_top50_table", "from_other_sources"]:
        cars[column] = cars[column].str.strip()
    if cars["car_id"].duplicated().any():
        raise ValueError("two different cars have the same car_id")
    return cars.drop(columns=list(helpers))


def main():
    raw = pd.read_csv(DATA / "market_variants_raw.csv")
    sheets = pd.read_csv(DATA / "market_spec_sheets.csv", dtype=str, keep_default_na=False)
    african = pd.read_csv(DATA / "market_african_crash.csv", keep_default_na=False)
    overseas = pd.read_csv(DATA / "market_overseas_crash.csv", keep_default_na=False)
    table = pd.read_csv(DATA / "cars_clean.csv")
    cars = clean_market(raw, sheets, table, african, overseas)
    marks = make_marks(cars, table)
    cars.to_csv(DATA / "market_cars_clean.csv", index=False)
    marks.round(4).to_csv(DATA / "market_marks.csv", index=False)
    print(f"{len(cars)} variants of {cars.groupby(['make', 'model']).ngroups} models "
          f"from {cars['make'].nunique()} makes. Marks known, out of {len(cars)}:")
    print(marks.drop(columns="car_id").notna().sum().to_string())


if __name__ == "__main__":
    main()
