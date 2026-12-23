"""Each pick must keep its own cars, buyer and winner in training_pairs.csv."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import prepare_data as prep


class TrainingPairs(unittest.TestCase):
    def test_saved_file_matches_the_picks(self):
        picks = pd.read_csv(prep.DATA / "picks.csv")
        pairs = pd.read_csv(prep.DATA / "training_pairs.csv")
        for column in ["picker", "buyer_id", "car_a", "car_b"]:
            self.assertEqual(pairs[column].tolist(), picks[column].tolist())
        self.assertEqual(pairs["a_won"].tolist(), (picks["winner"] == "A").astype(int).tolist())

    def test_bakkie_column_is_on_the_right_row(self):
        pairs = pd.read_csv(prep.DATA / "training_pairs.csv")
        cars = pd.concat([pd.read_csv(prep.DATA / name, low_memory=False)
                          for name in ["cars_clean.csv", "market_cars_clean.csv"]])
        bakkie = cars.set_index("car_id")["body_type"].str.contains("Bakkie").astype(int)
        right = pairs["car_a"].map(bakkie) - pairs["car_b"].map(bakkie)
        self.assertEqual(pairs["bakkie_diff"].tolist(), right.tolist())


if __name__ == "__main__":
    unittest.main()
