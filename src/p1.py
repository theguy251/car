import numpy as np
import pandas as pd
import sqlite3

import monthly_cost
from charging import charging_access, charging_band
from makers import reliability_text, sales_text
from predict import one_version_per_model, score_cars
from prepare_data import DATA, SHOW_CRASH_STARS
from risk import BODY_RISK
#Questions for users -simple

# Not cars that a private buyer looks for
NOT_PRIVATE = ["Panel van", "Minibus"]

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
    "targeted more": "at least two insurers, tracking or security companies name this model",
    "some signs": "one of those companies names it",
    "fewer signs": "nobody names it, though many are on the road. That doesn't make it safe",
    "not enough info": "nobody names it, but it may just be too rare to show up",
}


def load_cars():
    """Every new car on sale that a private buyer might want, one row per variant."""
    cars = monthly_cost.load_cars()
    return cars[~cars["body_type"].isin(NOT_PRIVATE)]


def not_ruled_out(df, answers):
    """True for cars that pass budget, fuel type, gearbox and safety, as far as we know."""
    ok = df["price"] <= answers["budget"]
    if answers["fuel"] != "No preference":
        ok &= df["fuel_type"].isin(FUEL_TYPES[answers["fuel"]])
    # "No" means an automatic isn't needed, so it keeps both
    if answers.get("auto") == "Yes":
        ok &= df["gearbox"] == "automatic"
    # Only a rating we know can rule a car out. A blank is not zero stars.
    return ok & ~(df["crash_stars"] < answers.get("min_safety", 0))


def score_car(df, answers):
    """Return the cars that fit the buyer, best first. Does not change df.

    The score, grade and reasons come from the trained model (see predict.py).
    safety_ok is False for cars with no usable crash rating, if the buyer set a minimum.
    """
    # Keep only the cars that are possible for this buyer
    cars = df.loc[not_ruled_out(df, answers) & (df["seats"] >= answers["seats"])].copy()
    cars["safety_ok"] = cars["crash_stars"].notna() | (answers.get("min_safety", 0) == 0)
    if cars.empty:
        return cars
    return score_cars(cars, answers)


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
          "per resident up to September 2026, so low does not mean no risk.")
    if "high" in bands.values():
        print("Budget for a tracker and safe overnight parking, and get an insurance quote "
              "before you buy.")


def show_charging(answers):
    access = charging_access(answers["province"], answers["metro"])
    people = "Almost nobody there has" if access < 0.01 else f"About {access:.0%} of people there have"
    print(f"\nPublic chargers for electric cars where you live: {charging_band(access)}. {people}\n"
          "at least 3 charging places within 25 km.")
    if charging_band(access) == "few":
        print("So electric cars score lower here. If you can always charge at home, look at them anyway.")


def show_top(cars):
    for car in cars.head(5).itertuples():
        print(f"\n{car.grade:3}{car.make} {car.model} {car.variant} ({car.fuel_type}), R{car.price:,}")
        print(f"   Beats a typical car that fits your answers: {car.beats_typical_pct}%")
        print(f"   Why: {car.why}")
        print(f"   Watch out: {car.watch_out}")
        print(f"   {car.make} sales a month: {sales_text(car.make)}. "
              f"Reliability: {reliability_text(car.make)}")
        print(f"   Hijack target: {car.hijack_target} ({car.hijack_reason})")
        if SHOW_CRASH_STARS:
            print("   Crash stars: " + ("not known" if pd.isna(car.crash_stars) else f"{car.crash_stars:.0f}"))
        print(f"   Not known: {car.not_known}")


def explain_make_figures():
    print("\nSales a month are all the cars and bakkies the maker sells in South Africa. Popular makes are\n"
          "easier to sell again. Reliability is what owners in the UK say about the make's cars of up to\n"
          "5 years old (What Car?, 2026). South Africa has no such survey, and the cars can differ.\n"
          "Our pickers are the people who compared cars for us. They chose some makes more or less\n"
          "often than the figures explain.")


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
        if q["id"] == "min_safety" and not SHOW_CRASH_STARS:
            continue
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
    show_charging(answers)

    cars = score_car(df, answers)
    confirmed = one_version_per_model(cars[cars["safety_ok"]])
    unrated = one_version_per_model(cars[~cars["safety_ok"]])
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
        explain_make_figures()
        explain_hijack_levels(shown)
    if shown["body_type"].eq("Bakkie").any():
        times = BODY_RISK["bakkie"] / BODY_RISK["car or SUV"]
        print(f"\nBakkies are hijacked about {times:.1f} times as often as cars and SUVs in South Africa.")

    unknown = unknown_seats(df, answers, cars)
    if not unknown.empty:
        print(f"\n{len(unknown)} more models might fit, but we don't know how many seats they have. "
              "The cheapest:")
        for _, car in unknown.head(5).iterrows():
            print(f"- {car['make']} {car['model']} ({car['fuel_type']}), from R{car['price']:,}")


if __name__ == "__main__":
    main()
