"""What the pick screen shows, and that only picks who saw the fuel cost teach the model about it."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import make_picks
import monthly_cost as mc
import train

BUYER = {"province": "Gauteng", "metro": 1, "km_month": 1000}
CARS = ["jaecoo-j5-ev", "byd-sealion-5-comfort-dm-i", "suzuki-fronx-1-5-gl-auto"]


class FuelCost(unittest.TestCase):
    def setUp(self):
        cars = mc.load_cars()
        self.cars = cars[cars["car_id"].isin(CARS)]

    def test_shown_for_every_kind_of_car(self):
        rates = mc.load_rates()
        shown = make_picks.add_fuel_cost(self.cars, BUYER, rates).set_index("car_id")
        petrol = shown.loc["suzuki-fronx-1-5-gl-auto"]
        self.assertAlmostEqual(petrol["fuel_month"], petrol["fuel_l_100km"] * 10 * rates["petrol_95_inland"],
                               delta=5)
        self.assertEqual(petrol["litres_shown"], petrol["fuel_l_100km"])
        self.assertEqual(shown.loc["jaecoo-j5-ev", "litres_shown"], "plugs in")
        self.assertTrue(shown.loc["jaecoo-j5-ev", "fuel_month"]
                        < shown.loc["byd-sealion-5-comfort-dm-i", "fuel_month"] < petrol["fuel_month"])

    def test_only_picks_that_saw_the_cost_use_it(self):
        picks = pd.DataFrame({"screen": ["sourced levels", "fuel cost", "brand facts", make_picks.NEW_SCREEN],
                              "province": "Gauteng", "metro": 1,
                              "car_a": "jaecoo-j5-ev", "car_b": "suzuki-fronx-1-5-gl-auto",
                              "fuel_l_100km_a": float("nan"), "fuel_l_100km_b": 5.0})
        after = train.add_fuel_costs_shown(picks)["fuel_l_100km_a"]
        self.assertTrue(pd.isna(after[0]))
        self.assertTrue(after[1:].between(1, 3).all())


class MakeFacts(unittest.TestCase):
    def test_shown_for_every_make(self):
        cars = make_picks.add_make_facts(pd.DataFrame({
            "make": ["Toyota", "Haval", "Geely"], "model": ["Corolla Cross", "Jolion", "E2"],
            "fuel_type": ["Petrol", "Petrol", "Electric"]}))
        self.assertRegex(cars["sold_a_month"][0], r"^\d+,\d+$")
        self.assertIn("all of GWM", cars["sold_a_month"][1])
        self.assertEqual(cars["sold_a_month"][2], "not known")
        self.assertRegex(cars["reliability"][0], r"^above average \(\d studies\)$")
        self.assertEqual(cars["reliability"][1], "not known")
        self.assertRegex(cars["resale"][0], r"^\d\d%$")
        self.assertEqual(cars["resale"][2], "not known")

    def test_every_row_exists(self):
        # load_choices is what the screen is really built from, so the rows must exist there
        cars = make_picks.add_fuel_cost(make_picks.load_choices(), BUYER, mc.load_rates())
        self.assertEqual([column for _, column in make_picks.SHOW if column not in cars], [])
        self.assertLess(max(len(label) for label, _ in make_picks.SHOW), 18)     # the width of that column


if __name__ == "__main__":
    unittest.main()
