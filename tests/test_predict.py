"""The reasons a buyer reads must be true, whatever the weights turn out to be."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import predict


class Reasons(unittest.TestCase):
    def test_price_reasons_match_the_price(self):
        cars = pd.read_csv(predict.DATA / "market_cars_clean.csv", low_memory=False)
        for buyer in pd.read_csv(predict.DATA / "buyers.csv").to_dict("records"):
            scored = predict.score_cars(predict.hard_filter(cars, buyer), buyer)
            typical = scored["price"].median()
            text = scored["why"] + " " + scored["watch_out"]
            self.assertTrue((scored.loc[text.str.contains("cheaper than"), "price"] <= typical).all())
            self.assertTrue((scored.loc[text.str.contains("pricier than"), "price"] >= typical).all())


if __name__ == "__main__":
    unittest.main()
