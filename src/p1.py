import numpy as np
import pandas as pd
import sqlite3
from pathlib import Path
#Questions for users -simple

PRICE = "Price of that variant (R)"
FUEL = "Fuel use (L/100km, claimed) or EV battery/range"

WEIGHTS = {"price_score": 0.6, "fuel_score": 0.4}


def lower_is_better(column):
    """Mark from 0 to 1: the lowest value gets 1, the highest gets 0."""
    spread = column.max() - column.min()
    if spread == 0:
        # Only one value to compare (e.g. a single car): avoid dividing by zero
        spread = 1
    return 1 - (column - column.min()) / spread


def score_car(df, answers, weights):
    """Return the cars that fit the buyer, best first. Does not change df."""
    # Turn text into numbers ("Not verified" becomes blank)
    seats = pd.to_numeric(df["Seats"], errors="coerce")

    cars = df.loc[(df[PRICE] <= answers["budget"]) & (seats >= answers["seats"])].copy()

    # Mark each feature from 0 to 1, where 1 is best
    fuel = pd.to_numeric(cars[FUEL], errors="coerce")
    cars["price_score"] = lower_is_better(cars[PRICE])
    cars["fuel_score"] = lower_is_better(fuel)

    # Weighted score, using only the marks each car has
    weights = pd.Series(weights)
    marks = cars[weights.index]
    total = (marks * weights).sum(axis=1)          # sum() skips blanks
    used = (marks.notna() * weights).sum(axis=1)   # weight of the marks it has
    cars["score"] = total / used

    # Be honest about what we could not score
    cars["note"] = ""
    cars.loc[fuel.isna(), "note"] = "fuel use can't be compared (electric or plug-in)"
    cars.loc[cars[FUEL] == "Not verified", "note"] = "fuel use not verified"

    return cars.sort_values("score", ascending=False)


def main():
    df = pd.read_excel(Path(__file__).parent / "SA-top-50-car-spec-table-v2-fuel-types.xlsx")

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
        {"id": "min_safety", "text": "Minimum safety stars (0-5)?", "type": "number"},
        {"id": "province", "text": "Province?", "type": "choice",
        "options": ["Gauteng", "Western Cape", "KZN", "Eastern Cape", "Other"]},
    ]

    answers = {}
    for q in QUESTIONS:
        if q["type"] == "choice":
            for i, opt in enumerate(q["options"], 1):
                print(f"{i}. {opt}")
            answers[q["id"]] = q["options"][int(input(q["text"] + " ")) - 1]
        else:
            answers[q["id"]] = float(input(q["text"] + " "))

    print(answers)

    cars = score_car(df, answers, WEIGHTS)
    if cars.empty:
        print("No car in the table fits that budget and number of seats.")
    else:
        top = cars[["Make", "Model", "Fuel type", PRICE, "score", "note"]].head(5)
        print(top.to_string(index=False))


if __name__ == "__main__":
    main()
