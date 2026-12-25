"""Run with:  python3 -m unittest discover game/tests"""
import contextlib
import json
import math
import sqlite3
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import pandas as pd

GAME = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(GAME / "tools"), str(GAME.parent / "src")]
import build_content as build  # noqa: E402
from monthly_cost import load_cars  # noqa: E402
from risk import DATA  # noqa: E402

PAIR_KEYS = {"id", "pool", "buyer_id", "ask", "modelChanceA", "buyer", "cars"}
BUYER_KEYS = {"description", "budget", "seats", "area", "use", "km_month", "province", "place",
              "luxury", "hijacking", "theft", "chargers"}
CAR_KEYS = {"id", "name", "make", "model", "variant", "body", "img", "fuelType", "facts"}
FACTS = ["price", "fuel_month", "seats", "boot", "airbags", "clearance", "service_plan", "warranty",
         "drive", "popularity", "luxury", "hijack"]
# Which column of the data each number comes from
COLUMNS = {"price": "price", "seats": "seats", "boot": "boot_litres", "airbags": "airbags",
           "clearance": "clearance_mm", "service_plan": "service_plan_km", "warranty": "warranty_years",
           "range": "electric_range_km", "power": "power_kw", "torque": "torque_nm"}


class Content(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = json.loads((GAME / "content" / "pairs.json").read_text(encoding="utf-8"))
        cls.pairs = cls.content["pairs"]
        cls.daily = [pair for pair in cls.pairs if pair["pool"] == "daily"]
        cls.endless = [pair for pair in cls.pairs if pair["pool"] == "endless"]
        cls.cars = load_cars().set_index("car_id")
        cls.buyers = pd.read_csv(DATA / "buyers.csv").set_index("buyer_id")

    def each_car(self):
        for pair in self.pairs:
            for car in pair["cars"].values():
                yield pair, car

    def test_schema(self):
        for pair in self.pairs:
            self.assertEqual(set(pair), PAIR_KEYS)
            self.assertEqual(set(pair["buyer"]), BUYER_KEYS)
            self.assertIn(pair["pool"], ["daily", "endless"])
            self.assertIn(pair["ask"], ["A", "B"])
            self.assertTrue(0 < pair["modelChanceA"] < 1)
            self.assertEqual(list(pair["cars"]), ["A", "B"])
            for car in pair["cars"].values():
                self.assertEqual(set(car), CAR_KEYS)
                self.assertTrue((GAME / "public" / "cars" / f"{car['img']}.png").exists(), car["name"])
                for fact in car["facts"]:
                    self.assertEqual(set(fact), {"key", "label", "value", "number", "better"})
                    self.assertIn(fact["better"], ["high", "low", None])
                    self.assertTrue(fact["value"])
                    self.assertNotIn("nan", fact["value"].lower().split())

    def test_the_version_has_the_doors_in_the_picture(self):
        for _, car in self.each_car():
            self.assertNotRegex(car["variant"].lower(), "single cab|3-door")

    def test_every_photographer_is_credited(self):
        credits = json.loads((GAME / "public" / "credits.json").read_text(encoding="utf-8"))
        credited = {car["name"]: car for car in credits["cars"]}
        for _, car in self.each_car():
            self.assertIn(car["name"], credited)
        for photo in credits["cars"] + credits["places"]:
            self.assertTrue(photo["title"] and photo["artist"], photo)
            self.assertTrue(photo["page"].startswith("https://commons.wikimedia.org/"), photo)
            self.assertRegex(photo["license"], r"^(CC BY(-SA)? \d\.\d.*|CC0.*|Public domain)$")

    def test_both_cars_have_the_same_rows_in_the_right_order(self):
        for pair in self.pairs:
            a, b = pair["cars"]["A"], pair["cars"]["B"]
            self.assertEqual([(f["key"], f["label"]) for f in a["facts"]],
                             [(f["key"], f["label"]) for f in b["facts"]])
            extra = []
            if {a["fuelType"], b["fuelType"]} & {"Electric", "Plug-in hybrid"}:
                extra.append("range")
            if a["body"] == b["body"] == "Bakkie":
                extra += ["gearbox", "power", "torque"]
            self.assertEqual([f["key"] for f in a["facts"]], FACTS + extra)

    def test_the_buyer_can_afford_both_cars_and_has_enough_seats(self):
        for pair, car in self.each_car():
            buyer, real = self.buyers.loc[pair["buyer_id"]], self.cars.loc[car["id"]]
            self.assertLessEqual(real["price"], buyer["budget"])
            self.assertGreaterEqual(real["seats"], buyer["seats"])

    def test_figures_are_those_of_the_data(self):
        for _, car in self.each_car():
            real = self.cars.loc[car["id"]]
            self.assertEqual(car["name"], f"{real['make']} {real['model']}")
            self.assertEqual(car["variant"], real["variant"])
            for fact in car["facts"]:
                if fact["key"] not in COLUMNS or fact["value"] in ["Load bin", "Doesn't plug in"]:
                    continue
                figure = real[COLUMNS[fact["key"]]]
                if pd.isna(figure):
                    self.assertEqual((fact["value"], fact["number"]), ("Not known", None))
                else:
                    self.assertEqual(fact["number"], figure)
                    if fact["value"] != "None included":
                        digits = "".join(c for c in fact["value"] if c.isdigit() or c == ".")
                        self.assertEqual(float(digits), figure)

    def test_not_enough_info_does_not_sound_safe(self):
        for _, car in self.each_car():
            shown = next(f["value"] for f in car["facts"] if f["key"] == "hijack")
            self.assertEqual(shown, build.HIJACK[self.cars.loc[car["id"], "hijack_target"]])
        self.assertIn("Not enough info", build.HIJACK["not enough info"])

    def test_nothing_gives_the_model_away(self):
        """The server only takes modelChanceA, ask and pool out of a pair."""
        for pair in self.pairs:
            rest = json.dumps([pair["buyer"], pair["cars"]]).lower()
            for word in ["chance", "score", "reliab", "resale", "ej"]:
                self.assertNotIn(f'"{word}', rest)

    def test_ids_and_pairs_are_unique(self):
        ids = [pair["id"] for pair in self.pairs]
        for pair in self.pairs:
            cars = pair["cars"]
            self.assertEqual(pair["id"], build.pair_id(pair["buyer_id"], cars["A"]["id"], cars["B"]["id"]))
        self.assertEqual(len(set(ids)), len(ids))
        same = {(p["buyer_id"], frozenset(c["name"] for c in p["cars"].values())) for p in self.pairs}
        self.assertEqual(len(same), len(self.pairs))

    def test_pairs_in_play_are_those_of_the_last_two_days(self):
        with tempfile.TemporaryDirectory() as folder:
            with contextlib.closing(sqlite3.connect(Path(folder) / "copy.sqlite")) as db, db:
                db.execute("CREATE TABLE daily_pairs (day INTEGER, position INTEGER, pair_id TEXT)")
                db.executemany("INSERT INTO daily_pairs VALUES (?, ?, ?)",
                               [(day, i, self.daily[7 * day + i]["id"]) for day in [2, 3, 4] for i in range(7)])
            found = build.pairs_in_play(Path(folder) / "copy.sqlite")
        self.assertEqual({pair["id"] for pair in found}, {pair["id"] for pair in self.daily[21:35]})

    def test_every_buyer_comes_up(self):
        self.assertEqual({pair["buyer_id"] for pair in self.pairs}, set(self.buyers.index))

    def days(self):
        return [self.daily[start:start + 7] for start in range(0, len(self.daily), 7)]

    def test_there_are_120_days_with_seven_buyers_each(self):
        self.assertEqual(len(self.daily), 120 * 7)
        for day in self.days():
            self.assertEqual(len({pair["buyer_id"] for pair in day}), 7)

    def test_a_small_budget_does_not_repeat_a_pair_in_the_daily(self):
        """b01 and b04 can only afford a few cars."""
        for buyer in ["b01", "b04"]:
            pairs = [frozenset(car["name"] for car in pair["cars"].values())
                     for pair in self.daily if pair["buyer_id"] == buyer]
            self.assertGreater(len(pairs), 5)
            self.assertEqual(len(set(pairs)), len(pairs))

    def test_no_simple_trick_wins_the_daily(self):
        """With the shares that the server shows before anybody has voted."""
        higher, back, steps = [], [], []
        for day in self.days():
            line = 50
            for pair in day:
                chance = pair["modelChanceA"] if pair["ask"] == "A" else 1 - pair["modelChanceA"]
                share = min(97, max(3, math.floor(100 * chance + 0.5)))
                steps.append(abs(share - line))
                higher.append(share > line)
                if line != 50:
                    back.append((share > line) == (line < 50))
                line = share
        self.assertGreaterEqual(min(steps), 6)
        self.assertGreater(sum(step <= 30 for step in steps) / len(steps), 0.75)
        for wins in [higher, [not win for win in higher], back]:
            self.assertLess(sum(wins) / len(wins), 0.58)
        # Nor is there a round where one of them does
        for number in range(7):
            self.assertTrue(0.4 < sum(higher[number::7]) / 120 < 0.6)

    def test_a_day_starts_easy_and_has_close_calls_and_no_car_twice(self):
        for day in self.days():
            self.assertGreater(abs(day[0]["modelChanceA"] - 0.5), 0.17)
            self.assertGreaterEqual(sum(0.4 <= p["modelChanceA"] <= 0.6 for p in day), 2)
            names = [car["name"] for pair in day for car in pair["cars"].values()]
            self.assertEqual(len(set(names)), 14)

    def test_the_model_is_unsure_about_most_pairs_but_not_all(self):
        for pool in [self.daily, self.endless]:
            unsure = sum(0.3 <= pair["modelChanceA"] <= 0.7 for pair in pool) / len(pool)
            self.assertTrue(0.55 < unsure < 0.9, unsure)

    def test_the_asked_car_says_nothing(self):
        for pool in [self.daily, self.endless]:
            groups = Counter((pair["ask"], pair["modelChanceA"] >= 0.5) for pair in pool)
            for count in groups.values():
                self.assertAlmostEqual(count / len(pool), 0.25, delta=0.04)

    def test_no_silly_pairs(self):
        for pair in self.pairs:
            a, b = pair["cars"].values()
            self.assertFalse(build.easy_to_confuse(a, b), (a["name"], b["name"]))
            if pair["buyer"]["seats"] == 5:
                for car in (a, b):
                    self.assertLess(self.cars.loc[car["id"], "seats"], 8)

    def test_all_kinds_of_pair_are_there(self):
        kinds = Counter()
        for pair in self.pairs:
            cars = pair["cars"].values()
            kinds["bakkies"] += all(car["body"] == "Bakkie" for car in cars)
            kinds["electric"] += sum(car["fuelType"] == "Electric" for car in cars) == 1
            kinds["premium"] += len({f["value"] for car in cars for f in car["facts"]
                                     if f["key"] == "luxury"}) == 2
            prices = [car["facts"][0]["number"] for car in cars]
            kinds["close price"] += max(prices) <= 1.1 * min(prices)
        for kind in ["bakkies", "electric", "premium", "close price"]:
            self.assertGreater(kinds[kind], 0.08 * len(self.pairs), kind)

    def test_chance_is_that_of_the_model(self):
        """For two buyers, because scoring all of them takes long. Fails after a retrain: then run
        build_content.py again."""
        choices, rates = build.load_choices(), build.load_rates()
        for buyer_id in ["b03", "b20"]:
            buyer = pd.read_csv(DATA / "buyers.csv").set_index("buyer_id", drop=False).loc[buyer_id]
            cars = build.cars_for(buyer, choices, rates).set_index("car_id")
            for pair in self.pairs:
                if pair["buyer_id"] == buyer_id:
                    a, b = (cars.loc[car["id"]] for car in pair["cars"].values())
                    self.assertAlmostEqual(pair["modelChanceA"], build.chance_a(a, b), delta=0.001)
                    for car, real in zip(pair["cars"].values(), [a, b]):
                        self.assertEqual(car["facts"][1]["number"], real["fuel_month"])


if __name__ == "__main__":
    unittest.main()
