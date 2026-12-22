"""Collect real picks: which of two cars suits this buyer better?

Run:  python3 src/make_picks.py
Every answer is added to data/picks.csv straight away, so you can stop any time.
Then run prepare_data.py to turn the picks into training_pairs.csv.
"""
import csv
import random
from datetime import datetime
from pathlib import Path

import pandas as pd

from prepare_data import load_provinces

DATA = Path(__file__).resolve().parent.parent / "data"
COLUMNS = ["time", "picker", "buyer_id", "car_a", "car_b", "winner"]

SHOW = [("Variant", "variant"), ("Body", "body_type"), ("Fuel", "fuel_type"),
        ("Price (R)", "price"), ("L/100 km", "fuel_l_100km"), ("Seats", "seats"),
        ("Boot (litres)", "boot_litres"), ("Clearance (mm)", "clearance_mm"),
        ("Driven wheels", "driven_wheels"), ("Airbags", "airbags"),
        ("Crash stars", "crash_stars"), ("Warranty (years)", "warranty_years"),
        ("Service plan (km)", "service_plan_km"), ("On a hijack list", "hijack_list")]


def possible_cars(cars, buyer):
    """Within budget and with enough seats: the model only ranks cars that pass."""
    return cars[(cars["price"] <= buyer["budget"]) & (cars["seats"] >= buyer["seats"])]


def show(value):
    if pd.isna(value):
        return "not known"
    if isinstance(value, str):
        return value
    return f"{value:,.1f}".removesuffix(".0")


def main():
    cars = pd.read_csv(DATA / "cars_clean.csv")
    buyers = pd.read_csv(DATA / "buyers.csv")
    # "not listed", not "no": a car that isn't on a list isn't proven safe
    cars["hijack_list"] = cars["on_hijack_list"].map({True: "YES", False: "not listed"})
    provinces = load_provinces()
    rates = provinces.set_index("province")["carjackings_per_100k"]
    average = (provinces["carjackings_apr_sep_2026"].sum()
               / provinces["population_2026"].sum() * 100_000)
    picker = input("Your initials: ").strip().upper()

    picks_file = DATA / "picks.csv"
    is_new = not picks_file.exists()
    with open(picks_file, "a", newline="") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(COLUMNS)
        done = 0
        while True:
            # Families and gravel drivers come up twice as often, so their
            # interactions get enough picks to learn from
            often = (buyers["who_for"] == "Family") | (buyers["area"] == "Gravel/farm")
            buyer = buyers.iloc[random.choices(range(len(buyers)), weights=1 + often)[0]]
            choices = possible_cars(cars, buyer)
            if len(choices) < 2:
                continue
            i, j = random.sample(range(len(choices)), 2)
            a, b = choices.iloc[i], choices.iloc[j]

            print(f"\n=== {buyer['description']} ===")
            print(f"Budget R{buyer['budget']:,}, {buyer['seats']} seats, {buyer['area']}, "
                  f"{buyer['use']}, {buyer['km_month']:,} km a month")
            print(f"{buyer['province']}: {rates[buyer['province']]:.1f} carjackings per 100,000 "
                  f"people in 6 months (South Africa: {average:.1f})\n")
            print(f"{'':18}{'A: ' + a['make'] + ' ' + a['model']:38}B: {b['make']} {b['model']}")
            for label, column in SHOW:
                print(f"{label:18}{show(a[column])[:36]:38}{show(b[column])[:36]}")

            answer = ""
            while answer not in ("a", "b", "s", "q"):
                answer = input("\nBetter for this buyer? a / b / s = skip / q = quit: ").strip().lower()
            if answer == "q":
                break
            if answer == "s":
                continue
            writer.writerow([datetime.now().isoformat(timespec="seconds"), picker,
                             buyer["buyer_id"], a["car_id"], b["car_id"], answer.upper()])
            f.flush()
            done += 1
    print(f"Saved {done} picks to {picks_file}")


if __name__ == "__main__":
    main()
