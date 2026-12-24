"""Tests for the monthly cost. Run from the main folder:  python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import monthly_cost as mc

# Fixed rates, so the tests still pass after cost_rates.csv is updated
RATES = {"prime_rate": 10.75, "loan_months": 72, "km_month": 1667,
         "petrol_95_inland": 26.72, "petrol_95_coast": 25.85,
         "diesel_50ppm_inland": 30.66, "diesel_50ppm_coast": 29.79, "electricity_home": 3.4361,
         "phev_electric_share": 0.45, "phev_kwh_100km": 20.8,
         "insurance_low_factor": 0.555, "insurance_high_factor": 1.292}
# The Corolla Cross example in the project plan
COROLLAS = pd.DataFrame({"fuel_type": ["Petrol", "Hybrid"], "price": [420700, 501100],
                         "fuel_l_100km": [6.8, 4.3], "kwh_100km": [float("nan")] * 2,
                         "battery_empty_l_100km": [float("nan")] * 2})
# An electric car, a plug-in hybrid with every figure, one without kWh and one without litres
PLUG_INS = pd.DataFrame({"fuel_type": ["Electric"] + ["Plug-in hybrid"] * 3,
                         "fuel_l_100km": [float("nan")] * 4, "kwh_100km": [15, 20, None, 20],
                         "battery_empty_l_100km": [None, 5, 5, None]})


class MonthlyCost(unittest.TestCase):
    def test_example_in_the_plan(self):
        loan = mc.instalment(COROLLAS["price"], 10.75, 72, deposit=COROLLAS["price"] * 0.1)
        for km, answer in [(1000, [8975, 9676]), (3000, [12609, 11973])]:
            total = loan + mc.fuel_cost(COROLLAS, RATES, km)
            self.assertEqual(total.round().tolist(), answer)

    def test_cars_that_plug_in(self):
        cost = mc.fuel_cost(PLUG_INS, RATES, 1000)
        # 150 kWh; then 450 km at 20 kWh and 550 km at 5 litres; then the same at 20.8 kWh
        self.assertEqual(cost[:3].round().tolist(), [515, 1044, 1056])
        self.assertTrue(pd.isna(cost[3]))
        litres = mc.comparable_litres(PLUG_INS, RATES)
        self.assertAlmostEqual(litres[0] * 10 * RATES["petrol_95_inland"], cost[0])
        self.assertEqual(mc.comparable_litres(COROLLAS, RATES).tolist(), [6.8, 4.3])

    def test_no_plug_in_hybrid_has_flattering_litres(self):
        cars = mc.load_cars()
        plug_in = cars["fuel_type"].eq("Plug-in hybrid")
        self.assertGreaterEqual(cars.loc[plug_in, "battery_empty_l_100km"].min(), 4)
        self.assertTrue(cars.loc[~plug_in, "battery_empty_l_100km"].isna().all())

    def test_loan_is_paid_off(self):
        payment, owed = mc.instalment(300000, 10.75, 72), 300000
        for _ in range(72):
            owed = owed * (1 + 0.1075 / 12) - payment
        self.assertAlmostEqual(owed, 0, places=4)

    def test_deposit_above_the_price(self):
        self.assertEqual(mc.instalment(200000, 10.75, 72, deposit=250000), 0)

    def test_sars_limits(self):
        price = pd.Series([115000, 115001, 920000, 920001])
        self.assertEqual(mc.maintenance_cost(price, 100).round(1).tolist(), [49.1, 61.4, 126.9, 126.9])

    def test_fuel_area(self):
        self.assertEqual(mc.fuel_area("KZN", 1), "coast")
        self.assertEqual(mc.fuel_area("KZN", 0), "inland")
        self.assertEqual(mc.fuel_area("Gauteng", 1), "inland")

    def test_whole_market(self):
        cars = mc.load_cars()
        cost = mc.monthly_cost(cars, RATES, 1500, "coast", deposit=30000)
        self.assertEqual(len(cost), len(cars))
        no_litres = cars["fuel_type"].eq("Plug-in hybrid") & cars["battery_empty_l_100km"].isna()
        self.assertTrue(cost.loc[no_litres, "total"].isna().all())
        known = cost.dropna(subset=["total"])
        self.assertTrue((known["total_low"] < known["total"]).all())
        self.assertTrue((known["total"] < known["total_high"]).all())
        gap = known["total"] - known["instalment"] - known["fuel"] - known["insurance"]
        self.assertLessEqual(gap.abs().max(), 2)      # only rounding

    def test_negative_distance(self):
        with self.assertRaises(ValueError):
            mc.monthly_cost(mc.load_cars(), RATES, -5)


if __name__ == "__main__":
    unittest.main()
