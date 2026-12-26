"""The web page, filled in as a visitor would. It has to show the same cars as the terminal."""
import contextlib
import html
import io
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from streamlit.testing.v1 import AppTest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
import p1
import picker

BUYERS = pd.read_csv(SRC.parent / "data" / "test_buyers.csv").to_dict("records")
REST = {"luxury": 1, "four_by_four": "No", "bakkie": "No preference"}       # test_buyers.csv doesn't say


def answers_of(buyer, **changes):
    answers = {q["id"]: {**REST, **buyer, **changes}[q["id"]] for q in p1.QUESTIONS}
    return {**answers, "metro": int({**buyer, **changes}["metro"])}


def in_the_terminal(answers):
    """[grade, name and version, price] of every car that p1.py prints for these answers."""
    replies = []
    for q in p1.QUESTIONS:
        answer = answers[q["id"]]
        replies.append(str(q["options"].index(answer) + 1) if q["type"] == "choice" else str(answer))
    if answers["province"] in p1.METROS:
        replies.append("1" if answers["metro"] else "2")
    text = io.StringIO()
    with mock.patch("builtins.input", side_effect=replies), contextlib.redirect_stdout(text):
        p1.main()
    found = re.findall(r"^(A\+|A|B\+|B|C) +(.+) \([^()]+\), R([\d,]+)$", text.getvalue(), re.M)
    return [[grade, name, int(price.replace(",", ""))] for grade, name, price in found]


def open_page():
    page = AppTest.from_file(str(SRC / "page.py"), default_timeout=30).run()
    if page.exception:
        raise AssertionError(page.exception[0].message)
    return page


def press(page, text):
    next(b for b in page.button if b.label.startswith(text)).click().run()
    if page.exception:
        raise AssertionError(page.exception[0].message)


def fill_in(page, answers, deposit=None):
    """Go through the three steps to the cars."""
    page.number_input(key="budget").set_value(int(answers["budget"]))
    if deposit is not None:
        page.number_input(key="deposit").set_value(deposit)
    page.button_group(key="luxury").set_value(answers["luxury"])
    press(page, "Next")
    page.button_group(key="use").set_value(answers["use"])
    page.button_group(key="area").set_value(answers["area"])
    page.number_input(key="km_month").set_value(int(answers["km_month"]))
    page.button_group(key="province").set_value(answers["province"]).run()
    if answers["province"] in p1.METROS:
        page.button_group(key="metro").set_value(answers["metro"])
    press(page, "Next")
    for key in ["seats", "fuel", "auto", "four_by_four", "bakkie"]:
        page.button_group(key=key).set_value(answers[key])
    press(page, "Show my cars")
    return page


def all_html(page):
    return html.unescape("".join(e.proto.body for e in page.get("html")))


def cards(page):
    """Each car on the page: its text by part, without the tags."""
    def strip(markup):
        return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", markup)).replace("\u00a0", " ").strip()
    found = []
    for card in re.findall(r"<article.*?</article>", all_html(page), re.S):
        lists = [[strip(item) for item in re.findall("<li>(.*?)</li>", part, re.S)] for part in re.findall("<ul>(.*?)</ul>", card, re.S)]
        rows = {strip(name): strip(value) for name, value in re.findall("<dt>(.*?)</dt><dd>(.*?)</dd>", card, re.S)}
        found.append({"why": lists[0], "watch_out": lists[1], "rows": rows,
                      "month": strip(re.search('<p class="price">.*?<span>(.*?)</span>', card, re.S)[1])})
    return found


def rand(amount, nearest):
    return "R" + f"{round(amount / nearest) * nearest:,}".replace(",", " ")


def on_the_page(page):
    """The same as in_the_terminal, from what a visitor sees."""
    cars = re.findall(r'aria-label="Grade (.*?)">.*?<span class="place">\d</span> (.*?)</h3>\s*<p class="version">(.*?)</p>'
                      r'\s*<p class="price"><b>R(.*?)</b>', all_html(page), re.S)
    return [[grade, f"{name} {version}", int(price.replace("\u00a0", ""))] for grade, name, version, price in cars]


class SameAsTheTerminal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = open_page()       # one visitor for all buyers, because opening a page takes seconds

    def check(self, answers):
        self.page.query_params["step"], self.page.session_state["seen_results"] = "1", False
        self.page.run()
        terminal = in_the_terminal(answers)
        self.assertEqual(on_the_page(fill_in(self.page, answers)), terminal)
        self.check_the_rest(answers)
        return terminal

    def check_the_rest(self, answers, deposit=0):
        """The reasons, the costs and the place, against what picker.py found."""
        found = picker.find_cars(p1.load_cars(), answers, deposit)
        shown = cards(self.page)
        self.assertEqual(len(shown), len(found["matches"]))
        for card, car in zip(shown, found["matches"]):
            cost, rows = car["cost"], card["rows"]
            for part in ["why", "watch_out"]:
                for reason in car[part]:
                    if "pickers" not in reason:     # the page has other words for that one
                        self.assertIn(reason.lower(), [line.lower() for line in card[part]], car["name"])
            self.assertEqual(any("hijack target" in line for line in card["watch_out"]), car["hijack_level"] == "targeted more")
            few_chargers = car["fuel_type"] == "Electric" and found["chargers"]["band"] == "few"
            self.assertEqual(sum("few public chargers where you live" in line.lower() for line in card["watch_out"]), few_chargers)
            self.assertIn(f"{car['percent']}%", rows[f"Why grade {car['grade']}"])
            self.assertEqual(rows["Instalment"], rand(cost["instalment"], 10))
            self.assertIn(f"{rand(cost['insurance_low'], 10)} to {rand(cost['insurance_high'], 10)}", rows["Insurance"])
            if cost["total_low"] is None:
                self.assertEqual(card["month"], "Monthly cost not known")
            else:
                self.assertEqual(card["month"], f"about {rand(cost['total_low'], 100)} to {rand(cost['total_high'], 100)} a month")
                self.assertIn(rand(cost["fuel"], 10), rows.values())
        place = dict(re.findall("<dt>(.*?)</dt><dd>(.*?)</dd>", all_html(self.page).split("</article>")[-1]))
        self.assertEqual({name: band.capitalize() for name, band in found["crime"].items()},
                         {name: place[name] for name in found["crime"]})
        self.assertTrue(place["Public chargers"].startswith(found["chargers"]["band"].capitalize()))

    def test_all_twenty_test_buyers(self):
        self.assertEqual(len(BUYERS), 20)
        for buyer in BUYERS:
            with self.subTest(buyer["buyer_id"]):
                self.assertEqual(len(self.check(answers_of(buyer))), 5)

    def test_answers_that_the_test_buyers_do_not_give(self):
        for change in [{"luxury": 3, "budget": 900000}, {"four_by_four": "Yes", "budget": 700000},
                       {"bakkie": "Double cab", "budget": 600000}, {"bakkie": "Not a bakkie"}, {"fuel": "Diesel", "budget": 500000},
                       {"fuel": "Electric", "budget": 500000},
                       {"fuel": "Electric", "budget": 500000, "province": "Limpopo", "metro": 0}]:
            with self.subTest(change):
                self.assertGreater(len(self.check(answers_of(BUYERS[0], auto="No", **change))), 0)


class Questions(unittest.TestCase):
    def test_every_question_and_option_of_the_terminal_is_on_the_page(self):
        page, seen = open_page(), {}
        answers = answers_of(BUYERS[0])
        for step in range(3):
            seen |= {w.key: getattr(w, "options", None) for w in [*page.number_input, *page.button_group]}
            if step == 0:
                page.number_input(key="budget").set_value(300000)
            if step == 1:
                page.button_group(key="use").set_value(answers["use"])
                page.button_group(key="area").set_value(answers["area"])
                page.number_input(key="km_month").set_value(900)
                page.button_group(key="province").set_value("Limpopo").run()
            if step < 2:
                press(page, "Next")
        for q in p1.QUESTIONS:
            self.assertIn(q["id"], seen)
            if q["type"] == "choice":
                self.assertEqual(len(seen[q["id"]]), len(q["options"]), q["id"])

    def test_a_missing_answer_keeps_you_in_the_step(self):
        page = open_page()
        press(page, "Next")
        self.assertIn("Still to answer: highest price", all_html(page))
        # What someone can pay a month is not the price of a car
        page.number_input(key="budget").set_value(5000)
        press(page, "Next")
        self.assertIn("Step 1 of 3", all_html(page))
        self.assertIn("not what you can pay a month", all_html(page))
        page.number_input(key="budget").set_value(300000)
        press(page, "Next")
        self.assertIn("Step 2 of 3", all_html(page))
        press(page, "Next")
        self.assertIn("main use, mostly drives, distance, province", all_html(page))

    def test_the_big_city_is_only_asked_where_there_is_one(self):
        page = open_page()
        page.number_input(key="budget").set_value(300000)
        press(page, "Next")
        for province in p1.PROVINCES:
            page.button_group(key="province").set_value(province).run()
            asked = any(w.key == "metro" for w in page.button_group)
            self.assertEqual(asked, province in p1.METROS, province)


class ComingBack(unittest.TestCase):
    def test_change_one_answer_and_go_straight_back_to_the_cars(self):
        answers = answers_of(BUYERS[2])
        page = fill_in(open_page(), answers, deposit=50000)
        page.button(key="change_1").click().run()
        self.assertEqual(page.number_input(key="budget").value, answers["budget"])
        self.assertEqual(page.number_input(key="deposit").value, 50000)
        page.number_input(key="budget").set_value(250000)
        press(page, "Show my cars")
        self.assertEqual(on_the_page(page), in_the_terminal({**answers, "budget": 250000}))

    def test_the_back_button_of_the_browser(self):
        """It changes the address, and the page has to follow."""
        page = fill_in(open_page(), answers_of(BUYERS[2]))
        self.assertEqual(page.query_params["step"], "cars")
        for step, text in [("3", "Step 3 of 3"), ("2", "Step 2 of 3"), ("cars", "Why it suits you")]:
            page.query_params["step"] = step
            page.run()
            self.assertIn(text, all_html(page))
        for step in ["cars", "3", "nonsense"]:      # a visitor without answers starts at the beginning
            page = AppTest.from_file(str(SRC / "page.py"), default_timeout=30)
            page.query_params["step"] = step
            self.assertIn("Step 1 of 3", all_html(page.run()))

    def test_yes_for_one_city_is_not_yes_for_another(self):
        page = fill_in(open_page(), answers_of(BUYERS[0]))          # in Durban
        page.button(key="change_2").click().run()
        self.assertEqual(page.button_group(key="metro").value, 1)
        page.button_group(key="province").set_value("Gauteng").run()
        self.assertIsNone(page.button_group(key="metro").value)
        # Going back without an answer must not reach the cars, where it would crash
        press(page, "Back")
        press(page, "Show my cars")
        self.assertIn("Step 2 of 3", all_html(page))
        self.assertIn("Still to answer: in a big city", all_html(page))

    def test_a_deposit_changes_the_monthly_cost_but_not_the_cars(self):
        answers = answers_of(BUYERS[2])
        without, with_deposit = fill_in(open_page(), answers), fill_in(open_page(), answers, deposit=100000)
        self.assertEqual(on_the_page(without), on_the_page(with_deposit))
        self.assertNotEqual(cards(without)[0]["month"], cards(with_deposit)[0]["month"])
        found = picker.find_cars(p1.load_cars(), answers, 100000)["matches"]
        self.assertEqual([card["rows"]["Instalment"] for card in cards(with_deposit)],
                         [rand(car["cost"]["instalment"], 10) for car in found])
        self.assertIn("no deposit", all_html(without))
        self.assertIn("R100\u00a0000 deposit", all_html(with_deposit))

    def test_no_car_fits(self):
        page = fill_in(open_page(), answers_of(BUYERS[0], four_by_four="Yes"))
        self.assertEqual(on_the_page(page), [])
        self.assertIn("No new car fits all of that", [h.value for h in page.header])
        # One press on a suggestion shows cars
        cheaper = picker.what_would_help(p1.load_cars(), answers_of(BUYERS[0], four_by_four="Yes"))
        self.assertEqual({b.key for b in page.button if "loosen" in b.key}, {f"loosen_{h['key']}" for h in cheaper})
        page.button(key="loosen_four_by_four").click().run()
        self.assertEqual(on_the_page(page), in_the_terminal(answers_of(BUYERS[0])))


if __name__ == "__main__":
    unittest.main()
