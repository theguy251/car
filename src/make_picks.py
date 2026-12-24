"""Collect real picks: which of two cars suits this buyer better?

Run:  python3 src/make_picks.py
      python3 src/make_picks.py --city-families     only families who drive in the city
      python3 src/make_picks.py --commuters         only commuters, e-hailing and highway drivers
Every answer is added to data/picks.csv straight away, so you can stop any time.
Then run prepare_data.py to turn the picks into training_pairs.csv.
"""
import argparse
import csv
import random
from datetime import datetime

import pandas as pd

from charging import charging_access, charging_band
from makers import reliability_text, resale_text, sales_text
from monthly_cost import PLUGS_IN, fuel_area, fuel_cost, load_cars, load_rates
from prepare_data import NEW_SCREEN
from risk import DATA, area_risk, body_risk, risk_band

# screen says what the picker could see: "hijack list" (first 129 picks), "risk" (area risk, and
# bakkies against other cars), "levels" (the same plus the first version of hijack_target),
# "sourced levels" (the same with the hijack_target of car_risk.py), "fuel cost" (the same plus what
# fuel or electricity costs this buyer a month) or "brand facts" (the same plus how many the maker
# sells, how reliable the make is, the resale value and the public chargers near the buyer). The
# screens before "brand facts" also had crash stars
COLUMNS = ["time", "picker", "buyer_id", "car_a", "car_b", "winner", "screen"]

# Not cars that a private buyer looks for
NOT_PRIVATE = ["Panel van", "Minibus"]

# A pick only teaches the model something if the picker could see these
MUST_KNOW = ["seats", "airbags", "clearance_mm", "warranty_years", "service_plan_km"]

# How often a pair is one bakkie and one other car, if the buyer can afford both
MIXED_PAIRS = 0.5

# How many times as often city, family and commuting buyers come up as gravel and work buyers.
# The model already does well for gravel and work, but for the others it is no better than
# "always the cheaper car" (src/train.py on the first 276 picks)
EVERYDAY_BUYERS = 3

# With --city-families, this share of the pairs has service plans at least this many km apart.
# The picks so far can't tell whether these buyers care about service plans
PLAN_PAIRS = 0.5
PLAN_GAP = 30_000

SHOW = [("Variant", "variant"), ("Body", "body_type"), ("Fuel", "fuel_type"),
        ("Price (R)", "price"), ("L/100 km", "litres_shown"),
        ("Fuel (R a month)", "fuel_month"), ("Seats", "seats"),
        ("Boot (litres)", "boot_litres"), ("Clearance (mm)", "clearance_mm"),
        ("Driven wheels", "driven_wheels"), ("Airbags", "airbags"),
        ("Warranty (years)", "warranty_years"), ("Service plan (km)", "service_plan_km"),
        ("Make sold a month", "sold_a_month"), ("Make reliability", "reliability"),
        ("Resale (3 years)", "resale"), ("Hijack target", "hijack_target")]

KEY = """
Fuel (R a month) is petrol, diesel or electricity for this buyer's distance. Electricity is at the
home price. Plug-in hybrids are counted as driving 45% of the way on electricity.
Public chargers are for electric cars: FEW means that most people there don't have 3 charging places
within 25 km, so the buyer would depend on charging at home.
Make sold a month is every car and bakkie the maker sells in South Africa. Make reliability comes from
studies abroad. Resale is the share of its price that a car still fetches after 3 years.
Hijack target is about the model, for hijackings:
- targeted more: at least two companies (insurers, trackers, security) name it
- some signs: one company names it
- not enough info: nobody names it, but it may be too rare to show up. It doesn't mean safe
It matters most when "Where they live" says hijacking HIGH."""


def good_for_picks(cars):
    """Private cars with their main figures known. Boot may still be blank."""
    known = cars[MUST_KNOW].notna().all(axis=1) & (cars["fuel_status"] != "not verified")
    return cars[known & ~cars["body_type"].isin(NOT_PRIVATE)]


def add_fuel_cost(choices, buyer, rates):
    """What fuel or electricity costs this buyer a month, to the nearest R10."""
    area = fuel_area(buyer["province"], buyer["metro"])
    litres = choices["fuel_l_100km"].astype(object).mask(choices["fuel_type"].isin(PLUGS_IN), "plugs in")
    return choices.assign(fuel_month=fuel_cost(choices, rates, buyer["km_month"], area).round(-1),
                          litres_shown=litres)


def add_make_facts(cars):
    resale = [resale_text(*car) for car in zip(cars["make"], cars["model"], cars["fuel_type"])]
    return cars.assign(sold_a_month=cars["make"].map(sales_text),
                       reliability=cars["make"].map(reliability_text), resale=resale)


def possible_cars(cars, buyer):
    """Within budget and with enough seats: the model only ranks cars that pass."""
    return cars[(cars["price"] <= buyer["budget"]) & (cars["seats"] >= buyer["seats"])]


def city_families(buyers):
    return (buyers["area"] == "City") & (buyers["use"] == "Family")


def commuters(buyers):
    """City and highway drivers who aren't families and don't work with the car."""
    return buyers["area"].isin(["City", "Highway"]) & ~buyers["use"].isin(["Family", "Work/towing"])


def choose_pair(choices, mixed_pairs=MIXED_PAIRS):
    """Two different models, then one variant of each, so a model with 30 variants doesn't
    come up more. Bakkies are hijacked more, so bakkie against car comes up more often."""
    bakkies = list(choices.loc[choices["bakkie"], "name"].unique())
    others = list(choices.loc[~choices["bakkie"], "name"].unique())
    if bakkies and others and random.random() < mixed_pairs:
        pair = [random.choice(bakkies), random.choice(others)]
        random.shuffle(pair)        # so the bakkie isn't always car A
    else:
        pair = random.sample(bakkies + others, 2)
    variants = [choices[choices["name"] == name] for name in pair]
    return [group.iloc[random.randrange(len(group))] for group in variants]


def choose_plan_pair(choices):
    """A pair like choose_pair, but with clearly different service plans if there is one."""
    for _ in range(200):
        a, b = choose_pair(choices)
        if abs(a["service_plan_km"] - b["service_plan_km"]) >= PLAN_GAP:
            break
    return a, b


def bakkie_text(a, b):
    """What to show under each car if one is a bakkie and the other a car or SUV, else None."""
    risk_a, risk_b = body_risk(a["body_type"]), body_risk(b["body_type"])
    if pd.isna(risk_a) or pd.isna(risk_b) or risk_a == risk_b:
        return None
    higher = f"hijacked about {max(risk_a, risk_b) / min(risk_a, risk_b):.1f}x as often"
    return (higher, "less often") if risk_a > risk_b else ("less often", higher)


def show(value):
    if pd.isna(value):
        return "not known"
    if isinstance(value, str):
        return value
    return f"{value:,.1f}".removesuffix(".0")


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--city-families", action="store_true",
                       help="only show families who drive in the city")
    group.add_argument("--commuters", action="store_true",
                       help="only show commuters, e-hailing and highway drivers")
    only = parser.parse_args()

    cars = add_make_facts(good_for_picks(load_cars()))
    rates = load_rates()
    cars["name"] = cars["make"] + " " + cars["model"]
    buyers = pd.read_csv(DATA / "buyers.csv")
    if only.city_families:
        buyers = buyers[city_families(buyers)]
    elif only.commuters:
        buyers = buyers[commuters(buyers)]
    cars["bakkie"] = cars["body_type"].str.contains("Bakkie")
    risks = {b.buyer_id: area_risk(b.province, b.metro) for b in buyers.itertuples()}

    gravel_or_work = (buyers["area"] == "Gravel/farm") | (buyers["use"] == "Work/towing")
    how_often = [1 if known else EVERYDAY_BUYERS for known in gravel_or_work]
    picker = input("Your initials: ").strip().upper()
    print(KEY)

    picks_file = DATA / "picks.csv"
    is_new = not picks_file.exists()
    if not is_new:
        old = pd.read_csv(picks_file)
        if "screen" not in old:         # made before this column existed
            old.assign(screen="hijack list").to_csv(picks_file, index=False)
    with open(picks_file, "a", newline="") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(COLUMNS)
        done = 0
        while True:
            buyer = buyers.iloc[random.choices(range(len(buyers)), weights=how_often)[0]]
            choices = add_fuel_cost(possible_cars(cars, buyer), buyer, rates)
            if choices["name"].nunique() < 2:
                continue
            if only.city_families and random.random() < PLAN_PAIRS:
                a, b = choose_plan_pair(choices)
            elif only.commuters:
                # Commuters turned the bakkie down in 16 of the first 17 bakkie-against-car picks,
                # so don't ask for extra ones
                a, b = choose_pair(choices, mixed_pairs=0)
            else:
                a, b = choose_pair(choices)

            print(f"\n=== {buyer['description']} ===")
            print(f"Budget R{buyer['budget']:,}, {buyer['seats']} seats, {buyer['area']}, "
                  f"{buyer['use']}, {buyer['km_month']:,} km a month")
            chargers = charging_band(charging_access(buyer["province"], buyer["metro"]))
            print("Where they live: " + ", ".join(f"{crime.lower()} {risk_band(risk).upper()}"
                  for crime, risk in risks[buyer["buyer_id"]].items())
                  + f", public chargers {chargers.upper()}\n")
            print(f"{'':18}{'A: ' + a['name']:38}B: {b['name']}")
            for label, column in SHOW:
                print(f"{label:18}{show(a[column])[:36]:38}{show(b[column])[:36]}")
            if bakkie_text(a, b):
                risk_a, risk_b = bakkie_text(a, b)
                print(f"{'Bakkie or car':18}{risk_a:38}{risk_b}")

            answer = ""
            while answer not in ("a", "b", "s", "q"):
                answer = input("\nBetter for this buyer? a / b / s = skip / q = quit: ").strip().lower()
            if answer == "q":
                break
            if answer == "s":
                continue
            writer.writerow([datetime.now().isoformat(timespec="seconds"), picker,
                             buyer["buyer_id"], a["car_id"], b["car_id"], answer.upper(), NEW_SCREEN])
            f.flush()
            done += 1
    print(f"Saved {done} picks to {picks_file}")


if __name__ == "__main__":
    main()
