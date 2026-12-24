"""The labels must follow the evidence, and old picks must keep the labels their screen showed."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import car_risk
import prepare_data as prep
from risk import BODY_RISK, body_risk


class CarRisk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.risk = pd.read_csv(prep.DATA / "car_risk.csv")
        cls.market = pd.read_csv(prep.DATA / "market_cars_clean.csv", low_memory=False)

    def level(self, make, model):
        row = self.risk[(self.risk["make"] == make) & (self.risk["model"] == model)]
        return row["hijack_target"].item()

    def test_labels_follow_the_number_of_companies(self):
        named = self.risk["named_by"].fillna("").str.split("; ").map(lambda names: len([n for n in names if n]))
        self.assertTrue((named[self.risk["hijack_target"] == "targeted more"] >= 2).all())
        self.assertTrue((named[self.risk["hijack_target"] == "some signs"] == 1).all())
        self.assertTrue((named[~self.risk["hijack_target"].isin(["targeted more", "some signs"])] == 0).all())

    def test_known_models(self):
        self.assertEqual(self.level("Toyota", "Hilux"), "targeted more")
        self.assertEqual(self.level("Toyota", "RAV4"), "targeted more")
        # Several Fidelity lists are one voice
        self.assertEqual(self.level("Hyundai", "i20"), "some signs")
        # Only on the list whose publisher took its figures down
        self.assertEqual(self.level("Kia", "Picanto"), "not enough info")

    def test_every_car_has_a_level_a_reason_and_a_body_rate(self):
        for column in ["hijack_target", "hijack_reason", "hijack_body_rate"]:
            self.assertTrue(self.market[column].notna().all(), column)

    def test_panel_vans_count_with_bakkies(self):
        # SAPS and NaTIS both put them together
        self.assertEqual(body_risk("Panel van"), BODY_RISK["bakkie"])
        self.assertLess(body_risk("SUV"), 1)

    def test_a_guessed_fleet_is_left_out(self):
        sales = pd.DataFrame({"make": "Test", "model": "Car", "market_model": "Car",
                              "period": ["2015"], "units": [12_000]})
        launch = pd.DataFrame(columns=["market_make", "market_model", "sa_launch_year"])
        fleet = car_risk.estimate_fleet(sales, launch, {("Test", "Car")})
        self.assertLess(fleet["found_share"].item(), car_risk.MIN_FOUND)

    def test_rates_go_up_with_the_tier(self):
        X = np.zeros((5, 1))
        parameters = np.r_[1.0, np.log([0.5, 0.5, 0.5]), 1.0]
        middle = np.array([car_risk.rates(X[[t]], np.array([t]), parameters)[0][0] for t in range(5)])
        self.assertTrue((np.diff(middle) > 0).all())

    def test_old_picks_keep_the_levels_they_saw(self):
        pairs = pd.read_csv(prep.DATA / "training_pairs.csv")
        cars = pd.concat([pd.read_csv(prep.DATA / name, low_memory=False)
                          for name in ["cars_clean.csv", "market_cars_clean.csv"]])
        shown = pd.Series((prep.first_hijack_target(cars) == "targeted more").astype(int), cars["car_id"])
        old = pairs[~pairs["screen"].isin(prep.SOURCED_LEVELS)]
        right = old["car_a"].map(shown) - old["car_b"].map(shown)
        self.assertEqual(old["targeted_diff"].tolist(), right.tolist())


if __name__ == "__main__":
    unittest.main()
