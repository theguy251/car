"""What the pick screen shows about fuel, and that only picks who saw it teach the model."""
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
        blank = [float("nan")] * 2
        picks = pd.DataFrame({"screen": ["sourced levels", "fuel cost"], "province": "Gauteng", "metro": 1,
                              "car_a": "jaecoo-j5-ev", "car_b": "suzuki-fronx-1-5-gl-auto",
                              "fuel_l_100km_a": blank, "fuel_l_100km_b": [5.0, 5.0]})
        after = train.add_fuel_costs_shown(picks)["fuel_l_100km_a"]
        self.assertTrue(pd.isna(after[0]))
        self.assertGreater(after[1], 1)
        self.assertLess(after[1], 3)


if __name__ == "__main__":
    unittest.main()
