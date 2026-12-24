"""The reasons a buyer reads must be true, whatever the weights turn out to be."""
import json
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import predict


class Reasons(unittest.TestCase):
    def test_price_reasons_match_the_price(self):
        cars = predict.load_cars()
        for buyer in pd.read_csv(predict.DATA / "buyers.csv").to_dict("records"):
            scored = predict.score_cars(predict.hard_filter(cars, buyer), buyer)
            typical = scored["price"].median()
            text = scored["why"] + " " + scored["watch_out"]
            self.assertTrue((scored.loc[text.str.contains("cheaper than"), "price"] <= typical).all())
            self.assertTrue((scored.loc[text.str.contains("pricier than"), "price"] >= typical).all())

    def test_electric_cars_get_credit_for_cheap_energy(self):
        cars = predict.load_cars()
        buyer = pd.read_csv(predict.DATA / "buyers.csv").iloc[-1].to_dict()
        electric = cars[cars["car_id"].eq("jaecoo-j5-ev")]
        thirsty = electric.assign(car_id="thirsty", kwh_100km=60.0)
        scored = predict.score_cars(pd.concat([electric, thirsty]), buyer).set_index("car_id")
        self.assertGreater(scored.loc["jaecoo-j5-ev", "score"], scored.loc["thirsty", "score"])
        self.assertNotIn("running cost", scored.loc["jaecoo-j5-ev", "not_known"])

    def test_a_higher_price_earns_few_points(self):
        weights = json.loads(predict.MODEL_PATH.read_text())
        a_quarter_of_the_budget_dearer = -0.25 * weights["budget_margin"]
        self.assertLessEqual(a_quarter_of_the_budget_dearer, 0.1 + 1e-9)

    def test_shows_the_cheapest_of_equally_good_versions(self):
        cars = pd.DataFrame({"make": "Test", "model": ["A", "A", "A", "B"],
                             "price": [300, 200, 100, 250], "score": [1.0, 0.98, 0.5, 0.9]})
        shown = predict.one_version_per_model(cars)
        # The car of 100 scores clearly lower, so it is not the one to show
        self.assertEqual(shown["price"].tolist(), [200, 250])


if __name__ == "__main__":
    unittest.main()
