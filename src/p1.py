import numpy as np
import pandas as pd
import sqlite3

from prepare_data import DATA
#Questions for users -simple

# Not cars that a private buyer looks for
NOT_PRIVATE = ["Panel van", "Minibus"]

# How much each mark counts
WEIGHTS = {"price_score": 0.6, "fuel_score": 0.4}

FUEL_TYPES = {
    "Petrol": ["Petrol"],
    "Diesel": ["Diesel", "Diesel mild hybrid"],
    "Hybrid": ["Hybrid", "Plug-in hybrid"],
}

# Each province's code in the risk files
PROVINCES = {
    "Gauteng": "GP", "Western Cape": "WC", "KZN": "KZN", "Eastern Cape": "EC",
    "Free State": "FS", "Limpopo": "LP", "Mpumalanga": "MP", "North West": "NW",
    "Northern Cape": "NC",
}

METROS = {
    "Gauteng": "Johannesburg, Pretoria or Ekurhuleni", "Western Cape": "Cape Town",
    "KZN": "Durban", "Eastern Cape": "Gqeberha or East London", "Free State": "Bloemfontein",
}

RISK_FILES = {
    "Hijacking": "area_risk_carjackings.csv",
    "Car theft": "area_risk_vehicle_thefts.csv",
}

HIJACK_LEVELS = {
    "targeted more": "named on a published list of the models hijackers go for",
    "fewer signs": "sells a lot but isn't on the published lists. That doesn't make it safe",
    "not enough info": "not on the published lists, but it may just be too rare to show up",
}


def load_cars():
    """Every new car on sale that a private buyer might want, one row per variant."""
    cars = pd.read_csv(DATA / "market_cars_clean.csv", low_memory=False)
    return cars[~cars["body_type"].isin(NOT_PRIVATE)]


def lower_is_better(column):
    """Mark from 0 to 1: the lowest value gets 1, the highest gets 0."""
    spread = column.max() - column.min()
    if spread == 0:
        # Only one value to compare (e.g. a single car): avoid dividing by zero
        spread = 1
    return 1 - (column - column.min()) / spread


def not_ruled_out(df, answers):
    """True for cars that pass budget, fuel type and safety, as far as we know."""
    ok = df["price"] <= answers["budget"]
    if answers["fuel"] != "No preference":
        ok &= df["fuel_type"].isin(FUEL_TYPES[answers["fuel"]])
    # Only a rating we know can rule a car out. A blank is not zero stars.
    return ok & ~(df["crash_stars"] < answers["min_safety"])


def score_car(df, answers, weights):
    """Return the cars that fit the buyer, best first. Does not change df.

    safety_ok is False for cars with no usable crash rating, if the buyer set a minimum.
    """
    # Keep only the cars that are possible for this buyer
    cars = df.loc[not_ruled_out(df, answers) & (df["seats"] >= answers["seats"])].copy()
    cars["safety_ok"] = cars["crash_stars"].notna() | (answers["min_safety"] == 0)

    # Mark each feature from 0 to 1, where 1 is best
    cars["price_score"] = lower_is_better(cars["price"])
    cars["fuel_score"] = lower_is_better(cars["fuel_l_100km"])

    # Weighted score, using only the marks each car has
    weights = pd.Series(weights)
    marks = cars[weights.index]
    total = (marks * weights).sum(axis=1)          # sum() skips blanks
    used = (marks.notna() * weights).sum(axis=1)   # weight of the marks it has
    cars["score"] = total / used

    # Be honest about what we could not score
    cars["note"] = ""
    cars.loc[cars["fuel_status"] == "electric or plug-in", "note"] = "fuel can't be compared (plugs in)"
    cars.loc[cars["fuel_status"] == "not verified", "note"] = "fuel use not verified"

    return cars.sort_values("score", ascending=False)


def one_per_model(cars):
    """The first variant of each model, so the list isn't five versions of the same car."""
    return cars.drop_duplicates(["make", "model"])


def unknown_seats(df, answers, already_shown):
    """Models left out only because we don't know their seats, cheapest variant first."""
    fits = not_ruled_out(df, answers) & df["seats"].isna()
    if answers["seats"] > 3:        # a single-cab bakkie has 2 or 3
        fits &= ~df["body_detail"].str.contains("Single Cab")
    cars = df.loc[fits].sort_values("price")
    known = already_shown["make"] + " " + already_shown["model"]
    return one_per_model(cars[~(cars["make"] + " " + cars["model"]).isin(known)])


def area_risk(province, metro):
    """Risk where the buyer lives, for each crime. 1.0 is the average for South Africa."""
    risks = {}
    for crime, file in RISK_FILES.items():
        places = pd.read_csv(DATA / file)
        places = places[(places["province"] == PROVINCES[province]) & (places["metro"] == metro)]
        # Weighted, so a district counts by how many people live there
        risks[crime] = np.average(places["relative_risk"], weights=places["population"])
    return risks


def risk_band(risk):
    """A word, not the number: the risk is per resident, so the exact figure would mislead."""
    if risk < 0.5:
        return "low"
    return "medium" if risk <= 1 else "high"


def show_area_risk(answers):
    bands = {crime: risk_band(risk) for crime, risk
             in area_risk(answers["province"], answers["metro"]).items()}
    print("\nVehicle crime where you live, compared with the rest of South Africa:")
    for crime, band in bands.items():
        print(f"- {crime}: {band}")
    print("Low is less than half the average, high is above average. Based on police reports\n"
          "per resident up to September 2025, so low does not mean no risk.")
    if "high" in bands.values():
        print("Budget for a tracker and safe overnight parking, and get an insurance quote "
              "before you buy.")


def show_top(cars):
    top = cars.head(5)
    table = pd.DataFrame({
        "Car": top["make"] + " " + top["model"], "Variant": top["variant"].str[:28],
        "Fuel": top["fuel_type"], "Price (R)": top["price"].map("{:,}".format),
        "Crash stars": top["crash_stars"], "Hijack target": top["hijack_target"],
        "Score": top["score"].round(2), "Note": top["note"]})
    print(table.to_string(index=False, na_rep="none"))


def explain_hijack_levels(shown):
    print("\nWhat Hijack target means (about the model, not your area):")
    for level, meaning in HIJACK_LEVELS.items():
        if level in shown["hijack_target"].values:
            print(f"- {level}: {meaning}")


def ask_number(text, highest=float("inf")):
    """Keep asking until we get a number. Accepts 300000, 300 000, 300,000 and R300 000."""
    while True:
        reply = input(text + " ").upper().replace("R", "").replace(",", "")
        reply = "".join(reply.split())   # removes every kind of space
        if reply.replace(".", "", 1).isdecimal() and float(reply) <= highest:
            return float(reply)
        print("Please type a number, for example 300000." if highest == float("inf")
              else f"Please type a number from 0 to {highest}.")


def ask_choice(text, options):
    """Keep asking until we get one of the option numbers."""
    for i, option in enumerate(options, 1):
        print(f"{i}. {option}")
    while True:
        reply = input(text + " ").strip()
        if reply.isdecimal() and 1 <= int(reply) <= len(options):
            return options[int(reply) - 1]
        print(f"Please type a number from 1 to {len(options)}.")


def main():
    df = load_cars()

    QUESTIONS = [
        {"id": "budget", "text": "What's your max budget (R)?", "type": "number"},
        {"id": "area", "text": "Where do you mostly drive?", "type": "choice",
        "options": ["City", "Highway", "Gravel/farm"]},
        {"id": "seats", "text": "How many seats do you need?", "type": "number"},
        {"id": "luxury", "text": "Luxury level (1-3)?", "type": "number"},
        {"id": "use", "text": "Main use?", "type": "choice",
        "options": ["Commuting", "Family", "Work/towing", "Adventure", "E-hailing"]},
        {"id": "km_month", "text": "Roughly how many km per month?", "type": "number"},
        {"id": "fuel", "text": "Fuel preference?", "type": "choice",
        "options": ["Petrol", "Diesel", "Hybrid", "No preference"]},
        {"id": "auto", "text": "Need an automatic?", "type": "choice", "options": ["Yes", "No"]},
        {"id": "min_safety", "text": "Minimum safety stars (0-5)?", "type": "number",
        "highest": 5},
        {"id": "province", "text": "Province?", "type": "choice",
        "options": list(PROVINCES)},
    ]

    answers = {}
    for q in QUESTIONS:
        if q["type"] == "choice":
            answers[q["id"]] = ask_choice(q["text"], q["options"])
        else:
            answers[q["id"]] = ask_number(q["text"], q.get("highest", float("inf")))

    answers["metro"] = 0
    if answers["province"] in METROS:
        city = ask_choice(f"Do you live in {METROS[answers['province']]}?", ["Yes", "No"])
        answers["metro"] = int(city == "Yes")

    print(answers)
    show_area_risk(answers)

    cars = score_car(df, answers, WEIGHTS)
    confirmed = one_per_model(cars[cars["safety_ok"]])
    unrated = one_per_model(cars[~cars["safety_ok"]])
    if confirmed.empty:
        print("\nNo car in the table is confirmed to fit all of those answers.")
    else:
        print("\nYour best matches:")
        show_top(confirmed)
    if not unrated.empty:
        print(f"\nCars that otherwise fit, but have no crash rating we can use ({len(unrated)} models):")
        show_top(unrated)

    shown = pd.concat([confirmed.head(5), unrated.head(5)])
    if not shown.empty:
        explain_hijack_levels(shown)
    if shown["body_type"].eq("Bakkie").any():
        print("\nBakkies are hijacked about 1.6 times as often as cars and SUVs in South Africa.")

    unknown = unknown_seats(df, answers, cars)
    if not unknown.empty:
        print(f"\n{len(unknown)} more models might fit, but we don't know how many seats they have. "
              "The cheapest:")
        for _, car in unknown.head(5).iterrows():
            print(f"- {car['make']} {car['model']} ({car['fuel_type']}), from R{car['price']:,}")


if __name__ == "__main__":
    main()
