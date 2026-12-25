"""Collect real picks: which of two cars suits this buyer better?

Run:  python3 src/make_picks.py
      python3 src/make_picks.py --city-families     only families who drive in the city
      python3 src/make_picks.py --commuters         only commuters, e-hailing and highway drivers
      python3 src/make_picks.py --bakkies           two bakkies, for buyers who work or go camping
      python3 src/make_picks.py --electric          an electric car against a petrol or diesel one
      python3 src/make_picks.py --luxury            a premium make against a mainstream one
Every answer is added to data/picks.csv straight away, so you can stop any time.
Then run prepare_data.py to turn the picks into training_pairs.csv.
"""
import argparse
import csv
import random
from datetime import datetime

import pandas as pd

from charging import charging_access, charging_band
from luxury import TIER_NAMES, brand_tier, class_prices, luxury_text, price_above_class
from makers import reliability_text, resale_text, sales_text
from monthly_cost import PLUGS_IN, fuel_area, fuel_cost, load_cars, load_rates
from prepare_data import NEW_SCREEN
from risk import DATA, area_risk, body_risk, risk_band

# screen says what the picker could see: "hijack list" (first 129 picks), "risk" (area risk, and
# bakkies against other cars), "levels" (the same plus the first version of hijack_target),
# "sourced levels" (the same with the hijack_target of car_risk.py), "fuel cost" (the same plus what
# fuel or electricity costs this buyer a month), "brand facts" (the same plus how many the maker
# sells, how reliable the make is, the resale value and the public chargers near the buyer) or "range
# and power" (the same plus the range of cars that plug in, and for two bakkies the gearbox, power
# and torque) or "luxury" (the same plus how luxurious each car is, and the luxury level the buyer
# asked for). The screens before "brand facts" also had crash stars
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

# With --electric and --luxury, both cars cost about the same: at most this share more or less
SAME_PRICE = 0.1

# How many electric cars to try before giving up on one that a petrol or diesel car is like
TRIES = 20

# With --luxury, the premium car is from a tier-2 make. Tier 3 (Porsche, Ferrari, AMG and the
# rest) can't come up: not one of those 110 cars has an airbag count, so MUST_KNOW drops them all,
# and only two cost less than the highest budget in buyers.csv
PREMIUM_TIER = 2

SHOW = [("Variant", "variant"), ("Body", "body_type"), ("Fuel", "fuel_type"),
        ("Price (R)", "price"), ("L/100 km", "litres_shown"),
        ("Fuel (R a month)", "fuel_month"), ("Electric range", "range_shown"), ("Seats", "seats"),
        ("Boot (litres)", "boot_litres"), ("Gearbox", "gearbox"), ("Power (kW)", "power_kw"),
        ("Torque (Nm)", "torque_nm"), ("Clearance (mm)", "clearance_mm"),
        ("Driven wheels", "driven_wheels"), ("Airbags", "airbags"),
        ("Warranty (years)", "warranty_years"), ("Service plan (km)", "service_plan_km"),
        ("Make sold a month", "sold_a_month"), ("Make reliability", "reliability"),
        ("Resale (3 years)", "resale"), ("Luxury", "luxury_shown"),
        ("Hijack target", "hijack_target")]
# Rows that only some pairs need
IF_ONE_PLUGS_IN = ["range_shown"]
FOR_TWO_BAKKIES = ["gearbox", "power_kw", "torque_nm"]
NOT_FOR_TWO_BAKKIES = ["boot_litres"]           # they have a load bin

KEY = """
Fuel (R a month) is petrol, diesel or electricity for this buyer's distance. Electricity is at the
home price. Plug-in hybrids are counted as driving 45% of the way on electricity.
Electric range is what the maker promises on a full battery. Expect less on the highway.
Public chargers are for electric cars: FEW means that most people there don't have 3 charging places
within 25 km, so the buyer would depend on charging at home.
Make sold a month is every car and bakkie the maker sells in South Africa. Make reliability comes from
studies abroad. Resale is the share of its price that a car still fetches after 3 years.
Luxury is the make's tier and how dear the car is for its body type, where 1.0x is the middle
model of its kind. A premium badge and a dear car are not the same thing.
Torque is pulling power, for heavy loads and towing.
Hijack target is about the model, for hijackings:
- targeted more: at least two companies (insurers, trackers, security) name it
- some signs: one company names it
- not enough info: nobody names it, but it may be too rare to show up. It doesn't mean safe
It matters most when "Where they live" says hijacking HIGH."""


def good_for_picks(cars):
    """Private cars with their main figures known. Boot may still be blank."""
    known = cars[MUST_KNOW].notna().all(axis=1) & (cars["fuel_status"] != "not verified")
    return cars[known & ~cars["body_type"].isin(NOT_PRIVATE)]


def add_luxury(cars, middle):
    """The make's tier, how dear the car is for its body type, and both of them as words."""
    cars = cars.assign(tier=brand_tier(cars), price_above_class=price_above_class(cars, middle))
    return cars.assign(luxury_shown=[luxury_text(car) for _, car in cars.iterrows()])


def load_choices():
    """Every car that can come up, with the facts that are the same for all buyers."""
    whole_market = load_cars()
    # the class middles come from the whole market, not from the cars that are good for picks,
    # so that "1.5x its class" means the same thing here as it does in data/market_cars_clean.csv
    cars = add_luxury(add_make_facts(good_for_picks(whole_market)), class_prices(whole_market))
    return cars.assign(name=cars["make"] + " " + cars["model"],
                       bakkie=cars["body_type"].str.contains("Bakkie"))


def add_fuel_cost(choices, buyer, rates):
    """What fuel or electricity costs this buyer a month, to the nearest R10."""
    area = fuel_area(buyer["province"], buyer["metro"])
    plugs_in = choices["fuel_type"].isin(PLUGS_IN)
    range_text = choices["electric_range_km"].map(lambda km: f"{km:.0f} km", na_action="ignore")
    return choices.assign(fuel_month=fuel_cost(choices, rates, buyer["km_month"], area).round(-1),
                          litres_shown=choices["fuel_l_100km"].astype(object).mask(plugs_in, "plugs in"),
                          range_shown=range_text.astype(object).where(plugs_in, "-"))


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


def bakkie_buyers(buyers):
    """The buyers that the app recommends bakkies to."""
    return buyers["use"].isin(["Work/towing", "Adventure"])


def electric_cars(cars):
    """Only those with a known range: nobody can judge an electric car without it."""
    return cars[cars["fuel_type"].eq("Electric") & cars["electric_range_km"].notna()]


def can_go_electric(cars, buyers):
    """The buyers who can afford an electric car that has enough seats."""
    return [len(electric_cars(possible_cars(cars, buyer))) > 0 for _, buyer in buyers.iterrows()]


def premium_cars(cars):
    """Cars from a premium make. Only tier 2: see PREMIUM_TIER."""
    return cars[cars["tier"].eq(PREMIUM_TIER)]


def can_go_premium(cars, buyers):
    """The buyers who can afford a premium car that has enough seats."""
    return [len(premium_cars(possible_cars(cars, buyer))) > 0 for _, buyer in buyers.iterrows()]


def even_over_luxury(buyers):
    """How often each buyer comes up, so that every luxury level gets about the same number of
    picks. Otherwise the level the model is meant to learn barely varies."""
    levels = buyers["luxury"].reset_index(drop=True)
    return (1 / levels.map(levels.value_counts())).tolist()


def even_over_chargers(buyers):
    """How often each buyer comes up, so that places with many, some and few chargers each get a
    third of the picks. The picks can then tell how much the chargers matter."""
    bands = pd.Series([charging_band(charging_access(*place))
                       for place in zip(buyers["province"], buyers["metro"])])
    return (1 / bands.map(bands.value_counts())).tolist()


def random_car(cars):
    """A model first and then one of its variants, so a model with 30 variants doesn't come up more."""
    variants = cars[cars["name"] == random.choice(list(cars["name"].unique()))]
    return variants.iloc[random.randrange(len(variants))]


def choose_pair(choices, mixed_pairs=MIXED_PAIRS):
    """Two different models. Bakkies are hijacked more, so bakkie against car comes up more often."""
    bakkies, others = choices[choices["bakkie"]], choices[~choices["bakkie"]]
    if len(bakkies) and len(others) and random.random() < mixed_pairs:
        pair = [random_car(bakkies), random_car(others)]
        random.shuffle(pair)        # so the bakkie isn't always car A
        return pair
    a = random_car(choices)
    return [a, random_car(choices[choices["name"] != a["name"]])]


def choose_electric_pair(choices):
    """An electric car and one that doesn't plug in. Both are the same kind of car and cost about the
    same, so the pick is about electric or not, and less about everything else. If nothing is like the
    electric car, try another one. For a buyer with few cars there may be none."""
    electrics, others = electric_cars(choices), choices[~choices["fuel_type"].isin(PLUGS_IN)]
    for _ in range(TRIES):
        electric = random_car(electrics)
        alike = alike_cars(electric, others)
        if not alike.empty:
            break
    pair = [electric, random_car(others if alike.empty else alike)]
    random.shuffle(pair)            # so the electric car isn't always car A
    return pair


def alike_cars(car, others):
    """The cars of the same body type that cost about the same as this one."""
    same_price = (others["price"] - car["price"]).abs() <= SAME_PRICE * car["price"]
    return others[same_price & (others["body_type"] == car["body_type"])]


def choose_luxury_pair(choices):
    """A premium car against a mainstream one of the same kind and about the same price, so the
    pick is about the badge and not about getting a bigger or dearer car.

    The premium car is drawn only from those that have such a match. Picking one first and then
    looking for a match leaves 44% of pairs with a different body type or price, which are the very
    things this mode is meant to hold still."""
    others = choices[choices["tier"].lt(PREMIUM_TIER)]
    premium = premium_cars(choices)
    has_match = premium.apply(lambda car: not alike_cars(car, others).empty, axis=1)
    if has_match.any():
        premium = premium[has_match]
    car = random_car(premium)
    matches = alike_cars(car, others)
    pair = [car, random_car(matches if not matches.empty else others)]
    random.shuffle(pair)            # so the premium car isn't always car A
    return pair


def choose_plan_pair(choices):
    """A pair like choose_pair, but with clearly different service plans if there is one."""
    for _ in range(200):
        a, b = choose_pair(choices)
        if abs(a["service_plan_km"] - b["service_plan_km"]) >= PLAN_GAP:
            break
    return a, b


def draw_pair(choices, only):
    """Two cars, chosen in the way that fits the mode."""
    if only.electric:
        return choose_electric_pair(choices)
    if only.luxury:
        return choose_luxury_pair(choices)
    if only.city_families and random.random() < PLAN_PAIRS:
        return choose_plan_pair(choices)
    # Commuters turned the bakkie down in 16 of the first 17 bakkie-against-car picks, so don't ask
    # for extra ones
    return choose_pair(choices, mixed_pairs=0 if only.commuters else MIXED_PAIRS)


def judged_before(picks, picker, cars):
    """What this picker has already judged: which two models, for which buyer."""
    names = cars.set_index("car_id")["name"]
    return {(pick.buyer_id, frozenset([names.get(pick.car_a), names.get(pick.car_b)]))
            for pick in picks[picks["picker"] == picker].itertuples()}


def new_pair(draw, buyer_id, seen):
    """A pair this picker hasn't seen for this buyer. After 50 tries it may be an old one, because a
    small budget leaves few pairs."""
    for _ in range(50):
        a, b = draw()
        pair = (buyer_id, frozenset([a["name"], b["name"]]))
        if pair not in seen:
            break
    seen.add(pair)
    return a, b


def bakkie_text(a, b):
    """What to show under each car if one is a bakkie and the other a car or SUV, else None."""
    risk_a, risk_b = body_risk(a["body_type"]), body_risk(b["body_type"])
    if pd.isna(risk_a) or pd.isna(risk_b) or risk_a == risk_b:
        return None
    higher = f"hijacked about {max(risk_a, risk_b) / min(risk_a, risk_b):.1f}x as often"
    return (higher, "less often") if risk_a > risk_b else ("less often", higher)


def rows_for(a, b):
    """The rows of SHOW that say something about this pair."""
    hide = [] if {a["fuel_type"], b["fuel_type"]} & set(PLUGS_IN) else IF_ONE_PLUGS_IN
    hide = hide + (NOT_FOR_TWO_BAKKIES if a["bakkie"] and b["bakkie"] else FOR_TWO_BAKKIES)
    return [(label, column) for label, column in SHOW if column not in hide]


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
    group.add_argument("--bakkies", action="store_true",
                       help="always show two bakkies, for buyers who work or go camping")
    group.add_argument("--electric", action="store_true",
                       help="always show an electric car against a petrol or diesel one")
    group.add_argument("--luxury", action="store_true",
                       help="always show a premium make against a mainstream one of the same price")
    only = parser.parse_args()

    cars, rates = load_choices(), load_rates()
    buyers = pd.read_csv(DATA / "buyers.csv")
    if only.city_families:
        buyers = buyers[city_families(buyers)]
    elif only.commuters:
        buyers = buyers[commuters(buyers)]
    elif only.bakkies:
        buyers = buyers[bakkie_buyers(buyers)]
        cars = cars[cars["bakkie"]]
    elif only.electric:
        buyers = buyers[can_go_electric(cars, buyers)]
    elif only.luxury:
        buyers = buyers[can_go_premium(cars, buyers)]
    risks = {b.buyer_id: area_risk(b.province, b.metro) for b in buyers.itertuples()}

    gravel_or_work = (buyers["area"] == "Gravel/farm") | (buyers["use"] == "Work/towing")
    how_often = [1 if known else EVERYDAY_BUYERS for known in gravel_or_work]
    if only.bakkies:
        how_often = [1] * len(buyers)
    elif only.electric:
        how_often = even_over_chargers(buyers)
    elif only.luxury:
        how_often = even_over_luxury(buyers)
    picker = input("Your initials: ").strip().upper()
    print(KEY)

    picks_file = DATA / "picks.csv"
    is_new = not picks_file.exists()
    seen = set()
    if not is_new:
        old = pd.read_csv(picks_file)
        seen = judged_before(old, picker, cars)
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
            a, b = new_pair(lambda: draw_pair(choices, only), buyer["buyer_id"], seen)

            print(f"\n=== {buyer['description']} ===")
            print(f"Budget R{buyer['budget']:,}, {buyer['seats']} seats, {buyer['area']}, "
                  f"{buyer['use']}, {buyer['km_month']:,} km a month, "
                  f"wants {TIER_NAMES[buyer['luxury']]}")
            chargers = charging_band(charging_access(buyer["province"], buyer["metro"]))
            print("Where they live: " + ", ".join(f"{crime.lower()} {risk_band(risk).upper()}"
                  for crime, risk in risks[buyer["buyer_id"]].items())
                  + f", public chargers {chargers.upper()}\n")
            print(f"{'':18}{'A: ' + a['name']:38}B: {b['name']}")
            for label, column in rows_for(a, b):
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