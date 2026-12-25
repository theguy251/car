"""Choose the pairs of cars for the game, and write them to content/pairs.json.

Run:  python3 game/tools/build_content.py
      python3 game/tools/build_content.py --daily 14 --endless 26     a small file for testing
      python3 game/tools/build_content.py --keep game/server/data/backups/<newest copy>
--keep is for a game that is online: the pairs of today and yesterday in that copy stay in the game, so that
the daily doesn't change while people are playing it.

Reads ../data through the code in ../src, and changes nothing there. The same data and the same
SEED always give the same file.

The picks train the pairs model (src/train.py), so most pairs are ones the model is unsure about.
A few clear ones stay in, because a game of only coin flips is no fun.
"""
import argparse
import hashlib
import itertools
import json
import random
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

GAME = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GAME.parent / "src"))
from charging import charging_access, charging_band  # noqa: E402
from luxury import TIER_NAMES  # noqa: E402
from make_picks import (MIXED_PAIRS, PREMIUM_TIER, SAME_PRICE, add_fuel_cost, bakkie_buyers,  # noqa: E402
                        can_go_electric, can_go_premium, choose_electric_pair, choose_pair,
                        commuters, load_choices, possible_cars, premium_cars, random_car)
from makers import MAKER_SALES  # noqa: E402
from monthly_cost import PLUGS_IN, load_rates  # noqa: E402
from predict import score_cars  # noqa: E402
from risk import DATA, area_risk, risk_band  # noqa: E402

OUTPUT = GAME / "content" / "pairs.json"
SEED = 1930
DAILY, ENDLESS = 840, 1500
ROUNDS = 7

# How sure the model may be about a pair: the chance of its favourite, from and to
UNSURE, CLOSE_CALL, CLEAR = (0.5, 0.7), (0.5, 0.6), (0.7, 0.95)
ANY_CHANCE = (0.5, 0.95)
# The first round of a day: clear enough to get into the game with
EASY = (0.68, 0.8)

# A day has one of each. Only the first has a fixed place, plan_day puts the others in order
FIRST = ("easy", EASY)
DAY = [("close price", CLOSE_CALL), ("bakkies", UNSURE), ("electric", UNSURE), ("premium", ANY_CHANCE),
       ("any", CLOSE_CALL), ("any", CLEAR)]

# The guess is higher or lower than the last share. The line starts at 50 and no share is closer than
# MIN_STEP to the one before it, or the guess is a coin flip. Above BIG_STEP it is too easy
FIRST_LINE, MIN_STEP, BIG_STEP = 50, 6, 30
NEAR_50 = 10            # here "back towards 50" is no better a guess than the other way
GOOD_PLANS = 40

# What the endless pairs are, and which share of them the model is unsure about
ENDLESS_MIX = {"any": 0.36, "close price": 0.28, "bakkies": 0.13, "electric": 0.13, "premium": 0.1}
ENDLESS_UNSURE = 0.8

# The model is sure about nearly every premium pair of one body type and price, and there are only
# about 100 of those. So a game pair may have two body types, but not a bakkie. Nor does the model
# have to be unsure: it learned about luxury from only 130 picks
PREMIUM_PRICE = 0.15

# Pairs that would look silly
CHEAPEST_SHARE = 0.35       # nobody with R1.5 million is choosing between two R250,000 cars
PRICE_RATIO = 2.2           # the dearer car costs at most this many times the other one
VAN_SEATS = 8               # vans for eight or more, if the buyer needs five seats
BUS_SEATS = 10
BUSES = ["Quantum", "Hiace"]                        # also sold with fewer seats
LOW_CARS = ["Hatchback", "Sedan", "Fastback"]       # for work, towing, camping and fishing

# One model comes up at most this often, or cars that suit everybody would be everywhere
MAX_PER_MODEL = 90
# "Easy" pairs only have makes that sell at least this many a month, so most people know them
WELL_KNOWN = 1200

PROVINCE_NAMES = {"KZN": "KwaZulu-Natal"}
# Only cars with a real photograph take part (tools/merge_pictures.py): "Suzuki Swift" -> slug and credit
PICTURES = json.loads((GAME / "content" / "cars.json").read_text(encoding="utf-8"))
WHEELS = {"front": "Front wheels", "rear": "Rear wheels", "all": "All four wheels"}
# "not enough info" must not sound safe
HIJACK = {"targeted more": "Often targeted", "some signs": "Some signs of it",
          "fewer signs": "Fewer signs of it", "not enough info": "Not enough info to say"}


def sensible_cars(cars, buyer):
    """Leaves out cars that this buyer would laugh at."""
    keep = (cars["price"] >= CHEAPEST_SHARE * buyer["budget"]) & (cars["seats"] < BUS_SEATS)
    keep &= cars["fuel_month"].notna() & (cars["body_type"] != "Coupe") & cars["name"].isin(PICTURES)
    # The pictures show double cabs and the five-door Jimny, and doors that aren't there would sway the pick
    keep &= ~cars["variant"].str.contains("single cab|3-door", case=False)
    if buyer["seats"] <= 5:
        keep &= (cars["seats"] < VAN_SEATS) & ~cars["model"].isin(BUSES)
        if buyer["use"] != "Family":
            keep &= cars["body_type"] != "MPV"
    if buyer["use"] in ["Work/towing", "Adventure"]:
        keep &= ~cars["body_type"].isin(LOW_CARS)
    return cars[keep]


def easy_to_confuse(a, b):
    """Two versions of one model, such as Haval Jolion and Haval Jolion Pro, or BMW X1 and iX1."""
    if a["make"] != b["make"]:
        return False
    one, two = a["model"].lower(), b["model"].lower()
    return one in two or two in one or one.split()[0] == two.split()[0]


def cars_for(buyer, all_cars, rates):
    """The cars that can come up for this buyer, with their fuel cost and the model's score."""
    cars = add_fuel_cost(possible_cars(all_cars, buyer), buyer, rates)
    scores = score_cars(cars, buyer).set_index("car_id")["score"]
    return sensible_cars(cars.assign(score=cars["car_id"].map(scores)), buyer)


def close_price_pair(cars):
    """Two models that cost about the same, so the price can't decide."""
    a = random_car(cars)
    others = cars[(cars["name"] != a["name"])
                  & ((cars["price"] - a["price"]).abs() <= SAME_PRICE * a["price"])]
    return None if others.empty else (a, random_car(others))


def easy_pair(cars, mixed):
    """Two well-known makes, and nothing that plugs in."""
    known = cars[(cars["make"].map(MAKER_SALES["a_month"]) >= WELL_KNOWN)
                 & ~cars["fuel_type"].isin(PLUGS_IN)]
    return choose_pair(known, mixed) if known["name"].nunique() > 1 else None


def premium_pair(cars):
    """A premium car and a mainstream one that cost about the same."""
    cars = cars[~cars["bakkie"]]
    premium, others = premium_cars(cars), cars[cars["tier"] < PREMIUM_TIER]
    if premium.empty:
        return None
    a = random_car(premium)
    others = others[(others["price"] - a["price"]).abs() <= PREMIUM_PRICE * a["price"]]
    return None if others.empty else (a, random_car(others))


def draw(kind, cars, buyer):
    """Two cars, chosen in the way that fits the kind of pair."""
    # Commuters nearly always turn a bakkie down, so don't ask for extra ones (see make_picks.py)
    mixed = 0 if commuters(pd.DataFrame([buyer])).iloc[0] else MIXED_PAIRS
    if kind == "easy":
        return easy_pair(cars, mixed)
    if kind == "close price":
        return close_price_pair(cars)
    if kind == "bakkies":
        return choose_pair(cars[cars["bakkie"]])
    if kind == "electric":
        return choose_electric_pair(cars)
    if kind == "premium":
        return premium_pair(cars)
    return choose_pair(cars, mixed)


def chance_a(a, b):
    """How likely this buyer is to prefer A, according to the model."""
    return 1 / (1 + np.exp(b["score"] - a["score"]))


class Chooser:
    """Draws pairs and remembers what has been used."""

    def __init__(self):
        self.buyers = pd.read_csv(DATA / "buyers.csv")
        all_cars, rates = load_choices(), load_rates()
        rows = {buyer["buyer_id"]: buyer for _, buyer in self.buyers.iterrows()}
        self.rows = rows
        self.cars = {name: cars_for(buyer, all_cars, rates) for name, buyer in rows.items()}
        ids = self.buyers["buyer_id"]
        both_bakkies = [cars["name"][cars["bakkie"]].nunique() > 1 for cars in self.cars.values()]
        self.can = {
            "bakkies": set(ids[bakkie_buyers(self.buyers) & np.array(both_bakkies)]),
            "electric": {i for i in ids if can_go_electric(self.cars[i], self.buyers[ids == i])[0]},
            "premium": {i for i in ids if can_go_premium(self.cars[i], self.buyers[ids == i])[0]}}
        self.seen, self.buyer_used, self.model_used = set(), Counter(), Counter()
        self.failed = Counter()         # no pair found for this buyer, kind and chance

    def fits(self, a, b, buyer_id, sure, not_models):
        names = {a["name"], b["name"]}
        favourite = max(chance_a(a, b), 1 - chance_a(a, b))
        # The server rounds to whole percents. Half a percent could go up here and down there
        half = round(1000 * favourite) % 10 == 5
        return (len(names) == 2 and not half and not easy_to_confuse(a, b)
                and sure[0] <= round(favourite, 3) <= sure[1]
                and max(a["price"], b["price"]) <= PRICE_RATIO * min(a["price"], b["price"])
                and (buyer_id, frozenset(names)) not in self.seen
                and not names & not_models
                and all(self.model_used[name] < MAX_PER_MODEL for name in names))

    def next_pair(self, kind, sure, not_buyers=(), not_models=frozenset()):
        """A new pair, for the buyer who has had the fewest so far."""
        can = [i for i in self.rows if i in self.can.get(kind, self.rows) and i not in not_buyers
               and self.failed[i, kind, sure] < 3]
        random.shuffle(can)
        for buyer_id in sorted(can, key=lambda i: self.buyer_used[i]):
            for _ in range(60):
                pair = draw(kind, self.cars[buyer_id], self.rows[buyer_id])
                if pair is None or not self.fits(*pair, buyer_id, sure, not_models):
                    continue
                a, b = random.sample(list(pair), 2)
                self.seen.add((buyer_id, frozenset([a["name"], b["name"]])))
                self.buyer_used[buyer_id] += 1
                self.model_used.update([a["name"], b["name"]])
                return {"kind": kind, "buyer_id": buyer_id, "a": a, "b": b}
            self.failed[buyer_id, kind, sure] += 1
        raise ValueError(f"No pair left of the kind {kind} with a chance of {sure}")

    def keep(self, pair):
        """A pair that is already in the game, with today's figures and score. None if a car is gone."""
        cars = self.cars.get(pair["buyer_id"], pd.DataFrame({"car_id": []})).set_index("car_id", drop=False)
        ids = [pair["cars"][side]["id"] for side in "AB"]
        if not set(ids) <= set(cars.index):
            return None
        a, b = (cars.loc[car_id] for car_id in ids)
        self.seen.add((pair["buyer_id"], frozenset([a["name"], b["name"]])))
        return {"kind": "kept", "buyer_id": pair["buyer_id"], "a": a, "b": b, "ask": pair["ask"]}

    def put_back(self, pairs):
        """The buyers and models count as unused again. The pairs themselves stay out of the game."""
        for pair in pairs:
            self.buyer_used[pair["buyer_id"]] -= 1
            self.model_used.subtract([pair["a"]["name"], pair["b"]["name"]])


def shares_shown(chance):
    """What the server says before anybody has voted: crowdShare in server/game.mjs."""
    return np.clip(np.floor(100 * np.asarray(chance) + 0.5), 3, 97).astype(int)


class DayPlanner:
    """Puts the pairs of a day in order and chooses which car is asked about, so that no simple trick
    wins: not always higher, not always lower, not always back towards 50 and no pattern by round.
    Far from 50 going back stays the better guess, because a share can't go beyond 97.

    Tries every order and every choice of cars, and takes the one that best evens out the days so far."""

    def __init__(self):
        rest = np.array(list(itertools.permutations(range(1, ROUNDS))))
        orders = np.hstack([np.zeros((len(rest), 1), int), rest])
        asks = np.array(list(itertools.product([True, False], repeat=ROUNDS)))
        self.orders = np.repeat(orders, len(asks), axis=0)
        self.asks_a = np.tile(asks, (len(orders), 1))       # in the order of play
        self.balance = 0            # one number for each trick, 0 = right half the time so far

    def plan(self, pairs):
        """The pairs in order, each with its "ask", or None if some step is always too small."""
        chances = np.array([round(float(chance_a(pair["a"], pair["b"])), 3) for pair in pairs])
        chances = chances[self.orders]
        shares = shares_shown(np.where(self.asks_a, chances, 1 - chances))
        lines = np.hstack([np.full((len(shares), 1), FIRST_LINE), shares[:, :-1]])
        steps = shares - lines
        fine = (np.abs(steps) >= MIN_STEP).all(axis=1)
        if not fine.any():
            return None
        steps, lines = steps[fine], lines[fine]
        up = np.sign(steps)
        back = up * np.sign(FIRST_LINE - lines)     # 1 = back towards 50, -1 = away from it
        near = back * (np.abs(lines - FIRST_LINE) <= NEAR_50)
        # How each trick did on this day: right minus wrong, per round and then in total
        tricks = np.column_stack([
            up, back, up.sum(axis=1), back.sum(axis=1), near.sum(axis=1),
            (up[:, 1:] * up[:, :-1]).sum(axis=1),           # the same way as the round before
            (back[:, 2:] * back[:, 1:-1]).sum(axis=1)])     # back, if the last share was a step back
        total = ((self.balance + tricks) ** 2).sum(axis=1)
        total = total + 4 * (np.abs(steps) > BIG_STEP).sum(axis=1)
        # Not always the very best, or every day would have the same mix
        best = random.choice(np.argsort(total, kind="stable")[:GOOD_PLANS].tolist())
        self.balance = self.balance + tricks[best]
        row = np.flatnonzero(fine)[best]
        return [{**pairs[i], "ask": "A" if ask_a else "B"}
                for i, ask_a in zip(self.orders[row], self.asks_a[row])]


def daily_pairs(chooser, count):
    """Each day has seven different buyers, and no model comes up twice."""
    pairs, planner = [], DayPlanner()
    while len(pairs) < count:
        day, models = [], set()
        for kind, sure in [FIRST, *DAY]:
            pair = chooser.next_pair(kind, sure, {pair["buyer_id"] for pair in day}, models)
            models |= {pair["a"]["name"], pair["b"]["name"]}
            day.append(pair)
        planned = planner.plan(day)
        if planned is None:
            chooser.put_back(day)
        else:
            pairs += planned
    return swap_sides(pairs)


def swap_sides(pairs):
    """Turns pairs around until the asked car is A half the time, whether or not it is the model's
    favourite. The guess stays the same."""
    groups = {}
    for pair in pairs:
        favourite = "A" if chance_a(pair["a"], pair["b"]) >= 0.5 else "B"
        groups.setdefault(pair["ask"] == favourite, []).append(pair)
    for group in groups.values():
        for pair, ask in zip(group, half_and_half(len(group))):
            if pair["ask"] != ask:
                pair["a"], pair["b"], pair["ask"] = pair["b"], pair["a"], ask
    return pairs


def endless_pairs(chooser, count):
    kinds = [kind for kind, share in ENDLESS_MIX.items() for _ in range(round(share * count))]
    kinds = (kinds + ["any"] * count)[:count]
    random.shuffle(kinds)
    pairs = []
    for kind in kinds:
        sure = UNSURE if random.random() < ENDLESS_UNSURE else CLEAR
        pairs.append(chooser.next_pair(kind, ANY_CHANCE if kind == "premium" else sure))
    return choose_asks(pairs)


def half_and_half(count):
    asks = (["A", "B"] * count)[:count]
    random.shuffle(asks)
    return asks


def choose_asks(pairs):
    """Which car of an endless pair the guess is about: A or B, and the model's favourite or not,
    each half the time."""
    groups = {}
    for pair in pairs:
        groups.setdefault(chance_a(pair["a"], pair["b"]) >= 0.5, []).append(pair)
    for group in groups.values():
        for pair, ask in zip(group, half_and_half(len(group))):
            pair["ask"] = ask
    return pairs


def spaced(number):
    """349900 -> "349 900", as South Africans write it."""
    return f"{number:,.0f}".replace(",", " ")


def fact(key, label, number, text="{}", better=None):
    """One row of the card. text says how to show the number. Blank = not known."""
    if pd.isna(number):
        return {"key": key, "label": label, "value": "Not known", "number": None, "better": better}
    number = int(number) if float(number).is_integer() else float(number)
    shown = spaced(number) if isinstance(number, int) else str(number)
    return {"key": key, "label": label, "value": text.format(shown), "number": number, "better": better}


def words(key, label, text):
    """A row that isn't a number."""
    return {"key": key, "label": label, "value": text, "number": None, "better": None}


def popularity_fact(car):
    """Sales of the make, rounded in the same way as makers.sales_text. Some companies only report
    all their makes together, and then it says so."""
    sales, company = MAKER_SALES["a_month"].get(car["make"]), MAKER_SALES["sold_by"].get(car["make"])
    if not pd.isna(sales):
        sales = int(round(sales, -1) if sales >= 100 else round(sales))
    whole_company = "" if pd.isna(sales) or company == car["make"] else f" (all of {company})"
    return fact("popularity", "Sales of the make", sales, "{} a month" + whole_company)


def range_fact(car):
    if car["fuel_type"] not in PLUGS_IN:
        return words("range", "Range on battery", "Doesn't plug in")
    return fact("range", "Range on battery", car["electric_range_km"], "{} km", "high")


def facts(car, plugs_in, two_bakkies, rough_roads):
    """What the player sees, in the order of SPEC.md. The same rows for both cars of a pair."""
    boot = words("boot", "Boot", "Load bin") if car["load_bin"] else \
        fact("boot", "Boot", car["boot_litres"], "{} litres", "high")
    plan = fact("service_plan", "Service plan", car["service_plan_km"], "{} km", "high")
    if plan["number"] == 0:
        plan["value"] = "None included"
    rows = [
        fact("price", "Price", car["price"], "R{}", "low"),
        fact("fuel_month", "Fuel or electricity" if plugs_in else "Fuel", car["fuel_month"],
             "R{} a month", "low"),
        fact("seats", "Seats", car["seats"], "{} seats"),
        boot,
        fact("airbags", "Airbags", car["airbags"], "{} airbags", "high"),
        fact("clearance", "Ground clearance", car["clearance_mm"], "{} mm", "high" if rough_roads else None),
        plan,
        fact("warranty", "Warranty", car["warranty_years"], "{} years", "high"),
        words("drive", "Driven wheels", WHEELS[car["driven_wheels"]]),
        popularity_fact(car),
        words("luxury", "Kind of make", TIER_NAMES[car["tier"]].capitalize()),
        words("hijack", "Hijacking target", HIJACK[car["hijack_target"]])]
    if plugs_in:
        rows.append(range_fact(car))
    if two_bakkies:
        rows += [words("gearbox", "Gearbox", car["gearbox"].capitalize()),
                 fact("power", "Power", car["power_kw"], "{} kW", "high"),
                 fact("torque", "Pulling power", car["torque_nm"], "{} Nm", "high")]
    return rows


def car_card(car, *about_pair):
    return {"id": car["car_id"], "name": car["name"], "make": car["make"], "model": car["model"],
            "variant": car["variant"], "body": car["body_type"],
            "img": PICTURES[car["name"]]["slug"], "fuelType": car["fuel_type"], "facts": facts(car, *about_pair)}


def buyer_card(buyer):
    risk = area_risk(buyer["province"], buyer["metro"])
    return {"description": buyer["description"], "budget": int(buyer["budget"]),
            "seats": int(buyer["seats"]), "area": buyer["area"], "use": buyer["use"],
            "km_month": int(buyer["km_month"]),
            "province": PROVINCE_NAMES.get(buyer["province"], buyer["province"]),
            "place": "Big city" if buyer["metro"] else "Outside the big cities",
            "luxury": TIER_NAMES[buyer["luxury"]], "hijacking": risk_band(risk["Hijacking"]),
            "theft": risk_band(risk["Car theft"]),
            "chargers": charging_band(charging_access(buyer["province"], buyer["metro"]))}


def pair_id(buyer_id, car_a, car_b):
    return "p_" + hashlib.sha256(f"{buyer_id}|{car_a}|{car_b}".encode()).hexdigest()[:10]


def pair_card(pair, pool, buyer, buyer_text):
    a, b = pair["a"], pair["b"]
    about_pair = (bool({a["fuel_type"], b["fuel_type"]} & set(PLUGS_IN)),
                  bool(a["bakkie"] and b["bakkie"]),
                  buyer["area"] == "Gravel/farm" or buyer["use"] == "Adventure")
    return {"id": pair_id(pair["buyer_id"], a["car_id"], b["car_id"]), "pool": pool,
            "buyer_id": pair["buyer_id"], "ask": pair["ask"],
            "modelChanceA": round(float(chance_a(a, b)), 3), "buyer": buyer_text,
            "cars": {"A": car_card(a, *about_pair), "B": car_card(b, *about_pair)}}


def pairs_in_play(copy, content=OUTPUT):
    """The pairs of the last two days that people have played. A daily can be finished the day after."""
    connection = sqlite3.connect(f"{Path(copy).resolve().as_uri()}?mode=ro", uri=True)
    try:
        ids = {row[0] for row in connection.execute(
            "SELECT pair_id FROM daily_pairs WHERE day >= (SELECT MAX(day) FROM daily_pairs) - 1")}
    finally:
        connection.close()
    return [pair for pair in json.loads(content.read_text(encoding="utf-8"))["pairs"] if pair["id"] in ids]


def build(daily, endless, in_play=()):
    """All pairs as they go into the file, and the chooser with what it used."""
    random.seed(SEED)
    chooser = Chooser()
    kept = [pair for pair in map(chooser.keep, in_play) if pair]
    # The new days have their own pairs, so the kept ones go to the endless game
    pools = {"daily": daily_pairs(chooser, daily), "endless": endless_pairs(chooser, endless) + kept}
    buyers = {name: buyer_card(buyer) for name, buyer in chooser.rows.items()}
    cards = []
    for pool, pairs in pools.items():
        cards += [pair_card(pair, pool, chooser.rows[pair["buyer_id"]], buyers[pair["buyer_id"]])
                  for pair in pairs]
    return cards, chooser


def to_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--daily", type=int, default=DAILY, help="a multiple of 7")
    parser.add_argument("--endless", type=int, default=ENDLESS)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--keep", type=Path, help="a copy of the online game's database")
    options = parser.parse_args()
    if options.daily % ROUNDS:
        parser.error("--daily must be a multiple of 7")

    in_play = pairs_in_play(options.keep) if options.keep else []
    cards, chooser = build(options.daily, options.endless, in_play)
    version = hashlib.sha256(to_json(cards).encode()).hexdigest()[:10]
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(to_json({"version": version, "pairs": cards}) + "\n", encoding="utf-8")

    if options.keep:
        still = {card["id"] for card in cards} & {pair["id"] for pair in in_play}
        print(f"Kept {len(still)} of the {len(in_play)} pairs that people are playing now")
    unsure = np.mean([0.3 <= card["modelChanceA"] <= 0.7 for card in cards])
    print(f"Saved {len(cards)} pairs to {options.output}, version {version}")
    print(f"The model is unsure (30 to 70%) about {unsure:.0%}")
    print("Pairs for each buyer:", dict(sorted(chooser.buyer_used.items())))
    print(f"{len(chooser.model_used)} models, most often:", chooser.model_used.most_common(8))


if __name__ == "__main__":
    main()
