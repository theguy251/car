"""Tests for the area risk pipeline. Run from the main folder:  python3 -m unittest discover tests

They read the area files, so run  python3 src/risk_pipeline.py  first if those are out of date.
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import risk_pipeline as rp

SETTINGS = {**rp.NOTEBOOK, "half_life": 12, "similar": "municipality", "extra": ["other_crime"]}


class RiskPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stations, cls.counts = rp.load_data()
        cls.newest = rp.newest_month(cls.counts)

    def test_smoothing_check_from_the_notebook(self):
        table = pd.read_csv(rp.DATA / "area_theft_training.csv")
        year = table[table["period_end"] == "2025-09"].dropna(subset=["carjackings_last_year"])
        airport = year[year["station_name"] == "OR Tambo Intl Airport"].iloc[0]
        metros = year[year["metro"] == 1]
        rate = airport["carjackings_last_year"] / airport["population"]
        similar = metros["carjackings_last_year"].sum() / metros["population"].sum()
        smoothed = rp.smooth_rate(rate, airport["population"], similar, K=3000)
        self.assertEqual([round(rate * 100_000), round(smoothed * 100_000)], [1718, 215])

    def test_notebook_scores_are_reproduced(self):
        scores, areas = rp.notebook_baseline("carjackings")
        self.assertEqual([scores["same_risk_everywhere"], scores["same_as_last_year"],
                          scores["notebook_model"]], [24.89, 3.38, 3.26])
        self.assertEqual(areas["PD798033"], 18.917)       # Sandringham, the riskiest

    def test_features_ignore_the_target_year(self):
        start = self.newest - 11
        changed = {crime: table.copy() for crime, table in self.counts.items()}
        for table in changed.values():
            table.loc[:, start:] = table.loc[:, start:] * 7 + 100
        for crime in rp.CRIMES:
            pd.testing.assert_frame_equal(
                rp.make_features(crime, self.counts, self.stations, start, SETTINGS),
                rp.make_features(crime, changed, self.stations, start, SETTINGS))

    def test_training_ignores_the_target_year(self):
        last_end = self.newest - 12
        changed = {crime: table.copy() for crime, table in self.counts.items()}
        for table in changed.values():
            table.loc[:, last_end + 1:] = 100
        pd.testing.assert_frame_equal(
            rp.training_rows("carjackings", self.counts, self.stations, last_end, SETTINGS),
            rp.training_rows("carjackings", changed, self.stations, last_end, SETTINGS))

    def test_new_station_is_not_scored_on_the_years_before_it_opened(self):
        new = rp.new_stations(self.counts, self.stations, self.newest)
        self.assertEqual([new["Cosmo City"], new["Makhaza"]], ["2022-10", "2024-06"])
        self.assertNotIn("Hankey", new)                   # rural: a few crimes, so real zeros

    def test_later_months_need_no_code_change(self):
        later = {crime: table.copy() for crime, table in self.counts.items()}
        for table in later.values():
            for month in range(1, 4):
                table[self.newest + month] = table[self.newest + month - 12]
        self.assertEqual(rp.newest_month(later), self.newest + 3)
        rows = rp.predict_year("carjackings", later, self.stations, self.newest + 3, rp.NOTEBOOK)
        self.assertGreater(len(rows), 1150)

    def test_area_files(self):
        for crime in rp.CRIMES:
            areas = pd.read_csv(rp.DATA / f"area_risk_{crime}.csv")
            self.assertEqual(areas.columns.tolist(), rp.AREA_COLUMNS)
            self.assertGreaterEqual(len(areas), 1166)
            self.assertEqual(set(areas["station_code"]), set(self.stations.index))
            self.assertFalse(areas.isna().any().any())
            average = np.average(areas["relative_risk"], weights=areas["population"])
            self.assertAlmostEqual(average, 1, places=2)
            self.assertTrue((areas["relative_risk_low"] <= areas["relative_risk"]).all())
            self.assertTrue((areas["relative_risk"] <= areas["relative_risk_high"]).all())


if __name__ == "__main__":
    unittest.main()
