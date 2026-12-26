"""The answers that rule cars out."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import p1

BUYER = {"budget": 300000, "seats": 5, "fuel": "No preference", "area": "City",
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


class Fuel(unittest.TestCase):
    def test_each_choice_shows_only_that_fuel(self):
        cars = p1.load_cars()
        for choice, kinds in p1.FUEL_TYPES.items():
            found = set(p1.score_car(cars, {**BUYER, "budget": 700000, "fuel": choice})["fuel_type"])
            self.assertTrue(found and found <= set(kinds), choice)

    def test_every_fuel_can_be_chosen(self):
        known = {kind for kinds in p1.FUEL_TYPES.values() for kind in kinds}
        self.assertEqual(set(p1.load_cars()["fuel_type"]), known)


class DrivenWheelsAndBody(unittest.TestCase):
    def setUp(self):
        self.cars = p1.load_cars()

    def fits(self, **answer):
        return p1.score_car(self.cars, {**BUYER, "budget": 900000, "seats": 2, **answer})

    def test_four_by_four(self):
        self.assertEqual(set(self.fits(four_by_four="Yes")["driven_wheels"]), {"all"})
        self.assertGreater(len(set(self.fits(four_by_four="No")["driven_wheels"])), 1)

    def test_every_cab_can_be_chosen(self):
        for cab in p1.CABS:
            found = self.fits(bakkie=cab)
            self.assertGreater(len(found), 0)
            self.assertTrue(found["body_detail"].str.contains(cab, case=False).all())

    def test_bakkie_or_not(self):
        self.assertEqual(set(self.fits(bakkie="Any bakkie")["body_type"]), {"Bakkie"})
        self.assertNotIn("Bakkie", set(self.fits(bakkie="Not a bakkie")["body_type"]))
        for answer in [{"bakkie": "No preference"}, {}]:
            self.assertTrue({"Bakkie", "SUV"} <= set(self.fits(**answer)["body_type"]))

    def test_no_car_fits(self):
        self.assertTrue(self.fits(budget=100000, four_by_four="Yes").empty)


class WholeConversation(unittest.TestCase):
    def test_from_the_first_question_to_the_list(self):
        # Budget, area, seats, luxury, use, km, fuel, automatic, 4x4, bakkie, province, big city
        replies = ["R550 000", "1", "5", "1", "2", "1100", "5", "2", "2", "1", "4", "2"]
        text = io.StringIO()
        with mock.patch("builtins.input", side_effect=replies), contextlib.redirect_stdout(text):
            p1.main()
        shown = text.getvalue()
        self.assertEqual(shown.count("Beats a typical car"), 5)
        self.assertIn("Public chargers for electric cars where you live: few", shown)
        self.assertNotIn("crash", shown.lower())


if __name__ == "__main__":
    unittest.main()
