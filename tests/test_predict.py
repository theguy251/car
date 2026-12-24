"""The reasons a buyer reads must be true, whatever the weights turn out to be."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import predict
from features import ENOUGH_PLAN_KM, MAKE_COLS
from luxury import brand_tier
from makers import MAKER_SALES, RELIABILITY, RESALE, percent_kept

# What a car's figure must be, compared with the other cars this buyer can choose from
ABOVE = {"long service plan": "plan", "more airbags than most": "airbags", "bigger boot than most": "boot_litres",
         "high ground clearance": "clearance_mm", "popular make in South Africa": "sales",
         "more reliable make than most": "reliability"}
BELOW = {"short or no service plan": "plan", "fewer airbags than most": "airbags",
         "smaller boot than most": "boot_litres", "low ground clearance": "clearance_mm",
         "make sells less than most here": "sales", "less reliable make than most": "reliability"}


class Reasons(unittest.TestCase):
    def test_reasons_match_the_figures(self):
        """If a weight changes sign after a retrain, a car could get praised for a small boot."""
        cars = predict.load_cars()
        cars["plan"] = cars["service_plan_km"].clip(upper=ENOUGH_PLAN_KM)
        cars["sales"], cars["reliability"] = cars["make"].map(MAKER_SALES["for_score"]), cars["make"].map(RELIABILITY)
        liking = predict.load_weights()[MAKE_COLS].rename(lambda name: name.removeprefix("likes_"))
        seen = set()
        for buyer in pd.read_csv(predict.DATA / "buyers.csv").to_dict("records"):
            scored = predict.score_cars(predict.hard_filter(cars, buyer), buyer)
            # Whole reasons, because "a make our pickers like" is also the start of its opposite
            reasons = (scored["why"] + ", " + scored["watch_out"]).str.split(", ")
            for texts, sign in [(ABOVE, 1), (BELOW, -1)]:
                for text, column in texts.items():
                    told = reasons.map(lambda all_of_it: text in all_of_it)
                    difference = sign * (scored.loc[told, column] - scored[column].median())
                    self.assertTrue((difference > 0).all(), (buyer["buyer_id"], text))
                    seen.update([text] if told.any() else [])
            for text, sign in [("keeps its value better than most", 1), ("loses value faster than most", -1)]:
                told = reasons.map(lambda all_of_it: text in all_of_it)
                self.assertTrue((sign * (percent_kept(scored[told]) - RESALE.mean()) > 0).all(), text)
                seen.update([text] if told.any() else [])
            for text, sign in [("a make our pickers like", 1), ("a make our pickers like less", -1)]:
                told = reasons.map(lambda all_of_it: text in all_of_it)
                self.assertTrue((sign * scored.loc[told, "make"].map(liking) > 0).all(), text)
                seen.update([text] if told.any() else [])
        self.assertGreaterEqual(len(seen), 14)      # so the test can't pass on texts that never come up

    def test_one_model_filling_the_list_does_not_make_the_others_look_bad(self):
        cars = predict.load_cars()
        cross = cars[cars["make"].eq("Toyota") & cars["model"].eq("Corolla Cross")]
        citroen = cars[cars["make"].eq("Citroen")]
        other = cars[cars["make"].eq("Toyota") & cars["model"].eq("Urban Cruiser")]
        buyer = {"budget": 700000, "province": "Gauteng", "metro": 1, "area": "City", "use": "Family", "km_month": 1000}
        for many in [cross, citroen]:
            scored = predict.score_cars(pd.concat([many, other.head(1)]), buyer)
            alone = scored[scored["model"].eq("Urban Cruiser")].iloc[0]
            self.assertNotIn("value", alone["why"] + alone["watch_out"])        # its resale value is not known
            self.assertNotIn("our pickers", alone["why"] + alone["watch_out"])  # Toyota's liking is about 0

    def test_price_reasons_match_the_price(self):
        cars = predict.load_cars()
        for buyer in pd.read_csv(predict.DATA / "buyers.csv").to_dict("records"):
            scored = predict.score_cars(predict.hard_filter(cars, buyer), buyer)
            typical = scored["price"].median()
            text = scored["why"] + " " + scored["watch_out"]
            self.assertTrue((scored.loc[text.str.contains("cheaper than"), "price"] <= typical).all())
            self.assertTrue((scored.loc[text.str.contains("pricier than"), "price"] >= typical).all())
            nearly_all = scored.loc[text.str.contains("nearly all of your budget"), "price"]
            self.assertTrue((nearly_all >= 0.9 * buyer["budget"]).all())

    def test_electric_cars_get_credit_for_cheap_energy(self):
        cars = predict.load_cars()
        buyer = pd.read_csv(predict.DATA / "buyers.csv").set_index("buyer_id").loc["b02"].to_dict()
        electric = cars[cars["car_id"].eq("jaecoo-j5-ev")]
        thirsty = electric.assign(car_id="thirsty", kwh_100km=60.0)
        scored = predict.score_cars(pd.concat([electric, thirsty]), buyer).set_index("car_id")
        self.assertGreater(scored.loc["jaecoo-j5-ev", "score"], scored.loc["thirsty", "score"])
        self.assertNotIn("running cost", scored.loc["jaecoo-j5-ev", "not_known"])

    def test_a_higher_price_earns_few_points(self):
        a_quarter_of_the_budget_dearer = -0.25 * predict.load_weights()["budget_margin"]
        self.assertLessEqual(a_quarter_of_the_budget_dearer, 0.1 + 1e-9)

    def test_shows_the_cheapest_of_equally_good_versions(self):
        cars = pd.DataFrame({"make": "Test", "model": ["A", "A", "A", "B"],
                             "price": [300, 200, 100, 250], "score": [1.0, 0.98, 0.5, 0.9]})
        shown = predict.one_version_per_model(cars)
        # The car of 100 scores clearly lower, so it is not the one to show
        self.assertEqual(shown["price"].tolist(), [200, 250])


class Chargers(unittest.TestCase):
    """The same buyer in different places: only the public chargers near them should matter."""
    def setUp(self):
        self.cars = predict.load_cars()

    def scored(self, province, metro, use):
        buyer = {"budget": 450000, "seats": 5, "province": province, "metro": metro, "area": "City",
                 "use": use, "km_month": 1500}
        return predict.score_cars(predict.hard_filter(self.cars, buyer), buyer)

    def test_electric_cars_rank_much_lower_without_chargers(self):
        for use in ["Commuting", "Family"]:
            places = [("Gauteng", 1), ("Eastern Cape", 1), ("Eastern Cape", 0)]     # many, some, few
            score = []
            for place in places:
                scored = self.scored(*place, use)
                electric = scored["fuel_type"].eq("Electric")
                score.append(scored.loc[electric, "score"].mean())
            # The score, not the percentage: from 5% it can't drop another 5 points. 0.7 lower halves the odds
            self.assertGreater(score[0], score[1] + 0.7)
            self.assertGreater(score[1], score[2] + 0.7)
            best = predict.one_version_per_model(scored).head(10)       # rural Eastern Cape
            self.assertFalse(best["fuel_type"].eq("Electric").any())

    def test_the_warning_is_true_for_the_place(self):
        for place, few in [(("Gauteng", 1), False), (("Limpopo", 0), True)]:
            scored = self.scored(*place, "Commuting")
            warned = scored["watch_out"].str.contains("few public chargers where you live")
            self.assertEqual(warned.any(), few)
            self.assertTrue(scored.loc[warned, "fuel_type"].eq("Electric").all())
            self.assertFalse(scored["watch_out"].str.contains("CHARGERS").any())


class Luxury(unittest.TestCase):
    def test_premium_makes_rise_only_for_buyers_who_want_them(self):
        cars = predict.load_cars()
        buyer = {"budget": 900000, "seats": 5, "province": "Gauteng", "metro": 1, "area": "City",
                 "use": "Commuting", "km_month": 1000}
        share = {}
        for luxury in [1, 2, 3]:
            scored = predict.score_cars(predict.hard_filter(cars, buyer), {**buyer, "luxury": luxury})
            share[luxury] = (brand_tier(predict.one_version_per_model(scored).head(10)) >= 2).mean()
        self.assertLess(share[1], 0.2)
        # Was "more than half" on EJ's picks. BD mostly chose the mainstream car for the same kind of buyer,
        # so until more people's picks settle how much more, only ask for more than at level 1
        self.assertGreater(share[2], share[1])
        self.assertEqual(share[2], share[3])
        # A buyer without the answer counts as level 1
        plain = predict.score_cars(predict.hard_filter(cars, buyer), {**buyer, "luxury": 1})
        unasked = predict.score_cars(predict.hard_filter(cars, buyer), buyer)
        self.assertEqual(plain["score"].tolist(), unasked["score"].tolist())


class SavedModel(unittest.TestCase):
    def test_it_is_trained_on_all_the_picks(self):
        model = json.loads(predict.MODEL_PATH.read_text())
        self.assertEqual(model["trained_on_picks"], len(pd.read_csv(predict.DATA / "picks.csv")))

    def test_an_old_model_is_noticed(self):
        model = json.loads(predict.MODEL_PATH.read_text())
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / "model.json"
            with mock.patch.object(predict, "MODEL_PATH", old):
                old.write_text(json.dumps({**model, "trained_on_picks": 1}))
                with self.assertWarns(UserWarning):
                    predict.load_weights()
                old.write_text(json.dumps({"budget_margin": -0.4, "warranty": 0.1}))
                with self.assertRaises(ValueError):
                    predict.load_weights()


if __name__ == "__main__":
    unittest.main()
