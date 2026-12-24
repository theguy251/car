"""The answers that rule cars out."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import p1

BUYER = {"budget": 300000, "seats": 5, "fuel": "No preference", "min_safety": 0, "area": "City",
         "use": "Commuting", "km_month": 900, "province": "KZN", "metro": 1}


class Automatic(unittest.TestCase):
    def setUp(self):
        self.cars = p1.load_cars()

    def gearboxes(self, **answer):
        return set(p1.score_car(self.cars, {**BUYER, **answer})["gearbox"])

    def test_yes_leaves_only_automatics(self):
        self.assertEqual(self.gearboxes(auto="Yes"), {"automatic"})

    def test_no_or_no_answer_keeps_both(self):
        for answer in [{"auto": "No"}, {"auto": None}, {}]:
            self.assertEqual(self.gearboxes(**answer), {"automatic", "manual"})

    def test_cars_with_unknown_seats(self):
        buyer = {**BUYER, "auto": "Yes"}
        shown = p1.unknown_seats(self.cars, buyer, p1.score_car(self.cars, buyer))
        self.assertEqual(set(shown["gearbox"]) - {"automatic"}, set())

    def test_every_gearbox_is_known(self):
        self.assertEqual(set(self.cars["gearbox"]), {"automatic", "manual"})


class CrashStars(unittest.TestCase):
    def run_app(self, replies):
        text = io.StringIO()
        with mock.patch("builtins.input", side_effect=replies), contextlib.redirect_stdout(text):
            p1.main()
        return text.getvalue()

    def test_switched_off_the_app_never_mentions_them(self):
        # Budget, area, seats, luxury, use, km, fuel, automatic, province, metro
        replies = ["380000", "1", "5", "1", "2", "1100", "4", "2", "4", "2"]
        with mock.patch.object(p1, "SHOW_CRASH_STARS", False):
            shown = self.run_app(replies)
        self.assertIn("Your best matches", shown)
        self.assertNotIn("crash", shown.lower())
        self.assertNotIn("stars", shown.lower())

    def test_switched_on_they_come_back(self):
        replies = ["380000", "1", "5", "1", "2", "1100", "4", "2", "1", "4", "2"]    # at least 1 star
        with mock.patch.object(p1, "SHOW_CRASH_STARS", True):
            shown = self.run_app(replies)
        self.assertIn("Crash stars: ", shown)
        self.assertIn("no crash rating we can use", shown)

    def test_no_answer_means_no_minimum(self):
        cars = p1.load_cars()
        without = {name: answer for name, answer in BUYER.items() if name != "min_safety"}
        self.assertEqual(p1.score_car(cars, without)["car_id"].tolist(),
                         p1.score_car(cars, BUYER)["car_id"].tolist())


if __name__ == "__main__":
    unittest.main()
