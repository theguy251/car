"""The answers that rule cars out. Needs scikit-learn, like the app itself."""
import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
