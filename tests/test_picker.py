"""The page must show what the terminal shows, and never a made-up figure."""
import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import monthly_cost as mc
import p1
import picker
from charging import WARNINGS
from makers import MAKER_SALES, RELIABILITY, percent_kept
from predict import REASONS, one_version_per_model
from risk import DATA

BUYER = {"budget": 450000, "area": "City", "seats": 2, "luxury": 1, "use": "Commuting", "km_month": 1200,
         "fuel": "No preference", "auto": "No", "four_by_four": "No", "bakkie": "No preference",
         "province": "Gauteng", "metro": 1}

# "A+ Toyota Hilux 2.4GD S (aircon) (Diesel), R426,300", and the line below it
PRINTED_CAR = re.compile(r"^([A-C]\+?) +(.+) \(([^()]+)\), R([\d,]+)\n +Beats a typical car.*: (\d+)%$", re.M)


def saved_buyers():
    """The 20 in data/test_buyers.csv. They weren't asked about luxury, a 4x4 or a bakkie."""
    unasked = {"luxury": 1, "four_by_four": "No", "bakkie": "No preference"}
    for buyer in pd.read_csv(DATA / "test_buyers.csv").to_dict("records"):
        yield {key: {**buyer, **unasked}[key] for key in BUYER}


def other_buyers():
    """BUYER with other answers, so that every option of every question gets its turn."""
    options = {q["id"]: q["options"] for q in p1.QUESTIONS if q["type"] == "choice"}
    for question in ["fuel", "bakkie", "four_by_four"]:
        for option in options[question]:
            if option != BUYER[question]:
                # No extended cab costs less than R450 000
                budget = 600000 if question == "bakkie" else BUYER["budget"]
                yield {**BUYER, "budget": budget, question: option}
    for i, province in enumerate(options["province"]):
        yield {**BUYER, "seats": 5, "province": province, "metro": int(province in p1.METROS and i % 2 == 0),
               **{question: options[question][i % len(options[question])] for question in ["area", "use"]}}
    yield {**BUYER, "budget": 900000, "seats": 5, "luxury": 3}
    yield {**BUYER, "budget": 100000, "four_by_four": "Yes"}      # nothing is this cheap


def terminal(answers):
    """What p1.py prints for these answers, and the answers with the first option for any new question."""
    answers, replies = dict(answers), []
    for q in p1.QUESTIONS:
        if q["type"] == "choice":
            answers.setdefault(q["id"], q["options"][0])
            replies.append(str(q["options"].index(answers[q["id"]]) + 1))
        else:
            answers.setdefault(q["id"], 1)
            replies.append(str(answers[q["id"]]))
    if answers["province"] in p1.METROS:
        replies.append("1" if answers["metro"] else "2")
    text = io.StringIO()
    with mock.patch("builtins.input", side_effect=replies), contextlib.redirect_stdout(text):
        p1.main()
    return text.getvalue(), answers


def as_printed(match):
    """The lines under a car in the terminal, made from what the page gets."""
    lines = [f"Why: {', '.join(match['why']) or '-'}",
             f"Watch out: {', '.join(match['watch_out']) or '-'}",
             f"{match['make']} sales a month: {match['sales'] or 'not known'}. "
             f"Reliability: {match['reliability'] or 'not known'}"]
    if match["resale"]:
        lines.append(f"Resale value: about {match['resale']} of its price after 3 years")
    lines += [f"Hijack target: {match['hijack_level']} ({match['hijack_reason']})",
              f"Not known: {', '.join(match['not_known']) or '-'}"]
    return "\n".join("   " + line for line in lines) + "\n"


def values_in(result):
    """Every single value in a result, however deep."""
    if isinstance(result, (dict, list)):
        for part in result.values() if isinstance(result, dict) else result:
            yield from values_in(part)
    else:
        yield result


class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cars = p1.load_cars()

    def assert_plain(self, result):
        json.dumps(result, allow_nan=False)
        # json accepts numpy's float64, so look at the types too
        self.assertLessEqual({type(value) for value in values_in(result)}, {str, int, float, bool, type(None)})


class SameAsTheTerminal(PageTest):
    def compare(self, answers):
        text, answers = terminal(answers)
        found = picker.find_cars(self.cars, answers, deposit=40000)
        printed = [(grade, car, fuel, int(price.replace(",", "")), int(percent))
                   for grade, car, fuel, price, percent in PRINTED_CAR.findall(text)]
        self.assertEqual(printed, [
            (match["grade"], f"{match['name']} {match['variant']}", match["fuel_type"], match["price"],
             match["percent"]) for match in found["matches"]])
        self.assertEqual(len(printed), text.count("Beats a typical car"))
        self.assertEqual("No car in the table" in text, not printed)
        for match in found["matches"]:
            self.assertIn(as_printed(match), text)
            self.assertIn(f"- {match['hijack_level']}: {match['hijack_meaning']}\n", text)
        for crime, band in found["crime"].items():
            self.assertIn(f"- {crime}: {band}\n", text)
        self.assertIn(f"cars where you live: {found['chargers']['band']}. ", text)
        self.assertEqual(re.findall(r"about ([\d.]+) times", text),
                         [f"{found['bakkie_times']:.1f}"] if found["bakkie_times"] else [])
        unknown = found["seats_unknown"]
        self.assertEqual(re.findall(r"^(\d+) more models", text, re.M),
                         [str(unknown["count"])] if unknown["count"] else [])
        self.assertEqual(re.findall(r"^- (.+) \((.+)\), from R([\d,]+)$", text, re.M),
                         [(car["name"], car["fuel_type"], f"{car['price']:,}") for car in unknown["cheapest"]])
        self.assert_plain(found)
        return len(printed)

    def test_the_test_buyers(self):
        for answers in saved_buyers():
            with self.subTest(answers):
                self.assertEqual(self.compare(answers), 5)

    def test_every_other_answer(self):
        shown = []
        for answers in other_buyers():
            with self.subTest(answers):
                shown.append(self.compare(answers))
        # So the test can't pass on empty lists. Only the last buyer can't afford anything
        self.assertGreater(min(shown[:-1]), 0)
        self.assertEqual(shown[-1], 0)


class NoCarFits(PageTest):
    def test_the_rest_is_still_filled_in(self):
        found = picker.find_cars(self.cars, {**BUYER, "budget": 100000, "four_by_four": "Yes"})
        self.assertEqual((found["matches"], found["models_that_fit"], found["bakkie_times"]), ([], 0, None))
        self.assertEqual(found["seats_unknown"], {"count": 0, "cheapest": []})
        self.assertEqual(set(found["crime"]), {"Hijacking", "Car theft"})
        self.assertEqual(found["chargers"]["band"], "many")
        self.assertNotIn(None, found["assumes"].values())
        self.assert_plain(found)

    def test_only_cars_with_unknown_seats(self):
        found = picker.find_cars(self.cars, {**BUYER, "budget": 180000, "bakkie": "Single cab"})
        self.assertEqual(found["matches"], [])
        self.assertGreater(found["seats_unknown"]["count"], 0)


class Costs(PageTest):
    def costs(self, deposit, **answers):
        return [match["cost"] for match in self.find(deposit, **answers)["matches"]]

    def find(self, deposit, **answers):
        return picker.find_cars(self.cars, {**BUYER, "budget": 800000, "seats": 5, **answers}, deposit)

    def test_same_as_the_whole_market(self):
        """Also with the vans in the table, and at the coast."""
        found = self.find(60000, province="KZN")
        whole = mc.monthly_cost(mc.load_cars(), mc.load_rates(), 1200, "coast", 60000).set_index("car_id")
        self.assertTrue(found["assumes"]["coast"])
        for match in found["matches"]:
            for part, value in match["cost"].items():
                self.assertEqual(value, whole.loc[match["car_id"], part], part)

    def test_the_parts_add_up(self):
        for deposit in [0, 100000]:
            for cost in self.costs(deposit):
                for end in ["low", "high"]:
                    parts = cost["instalment"] + cost["fuel"] + cost[f"insurance_{end}"]
                    self.assertAlmostEqual(parts, cost[f"total_{end}"], delta=2)      # only rounding

    def test_the_deposit_only_changes_the_instalment(self):
        without = self.find(0)
        prices = [match["price"] for match in without["matches"]]
        # One of these pays for some of the cars but not for all of them
        for deposit in [50000, sorted(prices)[2], 5000000]:
            found = self.find(deposit)
            self.assertEqual(found["assumes"]["deposit"], deposit)
            for before, after in zip(without["matches"], found["matches"], strict=True):
                self.assertEqual({**before, "cost": None}, {**after, "cost": None})
                for part in ["fuel", "insurance_low", "insurance_high", "insurance_is_a_guess"]:
                    self.assertEqual(before["cost"][part], after["cost"][part])
                if deposit >= before["price"]:
                    self.assertEqual(after["cost"]["instalment"], 0)
                else:
                    self.assertLess(0, after["cost"]["instalment"])
                    self.assertLess(after["cost"]["instalment"], before["cost"]["instalment"])

    def test_no_deposit(self):
        rates = mc.load_rates()
        for match in self.find(0)["matches"]:
            full_loan = mc.instalment(match["price"], rates["prime_rate"], rates["loan_months"])
            self.assertEqual(match["cost"]["instalment"], round(full_loan))
        with self.assertRaises(ValueError):
            self.find(-1)

    def test_insurance_beyond_the_dearest_example(self):
        dearest = mc.insurance_line(self.cars)[2]
        flags = {}
        for budget in [300000, 3000000]:
            for match in self.find(0, budget=budget)["matches"]:
                flags[match["price"]] = match["cost"]["insurance_is_a_guess"]
        self.assertEqual(flags, {price: price > dearest for price in flags})
        self.assertEqual(set(flags.values()), {True, False})

    def test_what_the_costs_are_based_on(self):
        rates = mc.load_rates()
        for province, metro, area in [("KZN", 1, "coast"), ("KZN", 0, "inland"), ("Gauteng", 1, "inland")]:
            assumes = self.find(0, budget=250000, province=province, metro=metro)["assumes"]
            self.assertEqual(assumes["coast"], area == "coast")
            self.assertEqual(assumes["petrol"], rates[f"petrol_95_{area}"])
            self.assertEqual(assumes["diesel"], rates[f"diesel_50ppm_{area}"])
        for name, value in {"prime_rate": rates["prime_rate"], "months": rates["loan_months"],
                            "electricity": rates["electricity_home"], "km_month": 1200}.items():
            self.assertEqual(assumes[name], value)
        for date in [assumes["rates_checked"], assumes["prices_checked"]]:
            self.assertRegex(date, r"^20\d\d-\d\d-\d\d$")


class EveryModel(PageTest):
    """Each model once, also those that never reach a top five."""
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        everyone = {**BUYER, "budget": float("inf"), "seats": 0, "province": "Limpopo", "metro": 0}
        models = one_version_per_model(p1.score_car(cls.cars, everyone))
        costs = mc.monthly_cost(cls.cars, mc.load_rates()).set_index("car_id")
        cls.models = models
        cls.matches = [picker.describe(car, costs.loc[car.car_id]) for car in models.itertuples()]

    def test_a_blank_is_none(self):
        self.assertGreater(len(self.matches), 300)
        self.assert_plain(self.matches)
        for column, known in [("sales", self.models["make"].map(MAKER_SALES["a_month"]).notna()),
                              ("reliability", self.models["make"].isin(RELIABILITY.index)),
                              ("resale", percent_kept(self.models).notna())]:
            shown = [match[column] is not None for match in self.matches]
            self.assertEqual(shown, known.tolist(), column)
            self.assertEqual(set(shown), {True, False}, column)
        for match in self.matches:
            texts = [value for value in values_in(match) if isinstance(value, str)]
            self.assertFalse({"-", "", "nan", "not known"} & set(texts), match["name"])

    def test_no_fuel_figure_means_no_total(self):
        columns = ["fuel_l_100km", "kwh_100km", "battery_empty_l_100km"]
        blank = self.cars.assign(**dict.fromkeys(columns, float("nan")))
        for match in picker.find_cars(blank, BUYER)["matches"]:
            cost = match["cost"]
            self.assertEqual((cost["fuel"], cost["total_low"], cost["total_high"]), (None, None, None))
            self.assertGreater(min(cost["instalment"], cost["insurance_low"]), 0)

    def test_every_reason_is_whole(self):
        """A reason with ", " in it would be cut in two."""
        helps = {helps for _, helps, _ in REASONS} | {"close to a typical car"}
        hurts = {hurts for _, _, hurts in REASONS} | set(WARNINGS.values())
        self.assertFalse([text for text in helps | hurts if ", " in text])
        self.assertLessEqual({text for match in self.matches for text in match["why"]}, helps)
        self.assertLessEqual({text for match in self.matches for text in match["watch_out"]}, hurts)
        self.assertGreater(max(len(match["why"]) for match in self.matches), 1)


class TheTable(PageTest):
    def test_it_is_not_changed(self):
        before = self.cars.copy(deep=True)
        for answers in [BUYER, {**BUYER, "budget": 100000}, {**BUYER, "bakkie": "Single cab"}]:
            picker.find_cars(self.cars, answers, 30000)
        pd.testing.assert_frame_equal(self.cars, before)


class WhatWouldHelp(unittest.TestCase):
    """What to change when no car fits."""
    def setUp(self):
        self.cars = p1.load_cars()

    def test_each_change_really_gives_cars(self):
        nobody = {**BUYER, "budget": 300000, "seats": 5, "four_by_four": "Yes"}
        self.assertTrue(p1.score_car(self.cars, nobody).empty)
        helps = {help_["key"]: help_ for help_ in picker.what_would_help(self.cars, nobody)}
        self.assertEqual(set(helps), {"budget", "four_by_four"})
        for key, change in [("budget", {"budget": helps["budget"]["price"]}), ("four_by_four", {"four_by_four": "No"})]:
            found = p1.score_car(self.cars, {**nobody, **change})
            self.assertGreater(len(found), 0)
            self.assertEqual(found["price"].min(), helps[key]["price"])
        self.assertEqual(len(one_version_per_model(found)), helps["four_by_four"]["models"])
        self.assertTrue(p1.score_car(self.cars, {**nobody, "budget": helps["budget"]["price"] - 1}).empty)

    def test_more_than_one_change_needed(self):
        nobody = {**BUYER, "budget": 100000, "seats": 5, "bakkie": "Single cab"}
        self.assertEqual(picker.what_would_help(self.cars, nobody), [])


if __name__ == "__main__":
    unittest.main()
