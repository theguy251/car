"""Checks on the cleaned whole-market table that one wrong spec-sheet line could break."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prepare_data import DATA

PLUGS_IN = ["Electric", "Plug-in hybrid"]


class MarketCars(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cars = pd.read_csv(DATA / "market_cars_clean.csv", low_memory=False)

    def test_only_cars_that_plug_in_have_a_range(self):
        """A pattern like EV in market_spec_sheets.csv must not also hit HEV."""
        has_range = self.cars[self.cars["electric_range_km"].notna()]
        wrong = has_range[~has_range["fuel_type"].isin(PLUGS_IN)]
        self.assertEqual(wrong["car_id"].tolist(), [])
        self.assertGreater(len(has_range), 100)         # and the ranges that belong are still there
