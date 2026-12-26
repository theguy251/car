"""What a buyer and a car turn into, and the figures about chargers and makers behind it."""
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import charging
import features
import makers
import p1
import predict
from risk import DATA

BUYER = {"budget": 400000, "province": "Gauteng", "metro": 1, "area": "City", "use": "Commuting",
         "km_month": 1000}
CAR = {"make": "Toyota", "model": "Corolla Cross", "price": 300000, "fuel_l_100km": 5.0, "fuel_type": "Petrol",
       "service_plan_km": 90000, "clearance_mm": 200, "airbags": 6, "boot_litres": 400, "body_type": "SUV"}


def build(car=None, **buyer):
    """The features of one car for one buyer, as a Series."""
    cars, buyers = pd.DataFrame([{**CAR, **(car or {})}]), pd.DataFrame([{**BUYER, **buyer}])
    return features.build_car_features(cars, buyers).iloc[0]


class Features(unittest.TestCase):
    def test_chargers_only_matter_for_electric_cars(self):
        electric = {"fuel_type": "Electric"}
        without = [build(electric, province=province, metro=metro)["electric_x_no_chargers"]
                   for province, metro in [("Western Cape", 1), ("Gauteng", 1), ("Eastern Cape", 1),
                                           ("Limpopo", 0)]]
        self.assertEqual(without, sorted(without))
        self.assertEqual(without[-1], 1)
        for kind in ["Petrol", "Diesel", "Hybrid", "Plug-in hybrid"]:
            self.assertEqual(build({"fuel_type": kind}, province="Limpopo", metro=0)["electric_x_no_chargers"], 0)

    def test_each_feature_is_only_for_its_buyers(self):
        for use, area, on, off in [
                ("Commuting", "City", ["commuter_x_fuel_cost", "commuter_x_maker_sales"], ["family_x_suv"]),
                ("Family", "City", ["family_x_suv", "family_x_airbags", "city_family_x_service_plan",
                                    "family_x_maker_sales"], ["commuter_x_fuel_cost", "gravel_x_clearance"]),
                ("Family", "Highway", ["family_x_suv"], ["city_family_x_service_plan"]),
                ("Commuting", "Gravel/farm", ["gravel_x_clearance"], ["commuter_x_fuel_cost"])]:
            row = build(use=use, area=area)
            self.assertTrue((row[on] > 0).all() and (row[off] == 0).all(), (use, area))

    def test_limits(self):
        self.assertEqual(build()["service_plan"], 60000)
        self.assertEqual(build()["high_clearance"], 0)
        self.assertEqual(build({"clearance_mm": 230})["high_clearance"], 20)
        # Above these the pickers have seen next to nothing, so a van or a very high car gets no more
        self.assertEqual(build({"boot_litres": 1890})["boot"], build({"boot_litres": 600})["boot"])
        self.assertGreater(build({"boot_litres": 600})["boot"], build({"boot_litres": 590})["boot"])
        for column in ["high_clearance", "gravel_x_clearance"]:
            high, higher, highest = [build({"clearance_mm": mm}, area="Gravel/farm")[column] for mm in [240, 250, 312]]
            self.assertTrue(high < higher == highest, column)
        self.assertEqual(build()["near_budget_limit"], 0)
        self.assertAlmostEqual(build({"price": 400000})["near_budget_limit"], 0.1)

    def test_a_bakkie_is_not_an_suv(self):
        row = build({"body_type": "Bakkie / SUV"}, use="Family")
        self.assertEqual((row["is_bakkie"], row["family_x_suv"]), (1, 0))

    def test_luxury_match(self):
        for make, luxury, expected in [("BMW", 1, -1), ("BMW", 2, 1), ("BMW", 3, 1), ("Porsche", 3, 1),
                                       ("Toyota", 1, 0), ("Toyota", 3, 0)]:
            self.assertEqual(build({"make": make}, luxury=luxury)["luxury_match"], expected, (make, luxury))

    def test_a_car_belongs_to_one_make(self):
        row = build({"make": "Kia"})[features.MAKE_COLS]
        self.assertEqual(row[row != 0].to_dict(), {"likes_Kia": 1})

    def test_not_known_stays_blank(self):
        row = build({"make": "Geely", "airbags": np.nan})
        self.assertTrue(row[["airbags", "reliability"]].isna().all())
        self.assertTrue(np.isnan(build({"boot_litres": np.nan, "clearance_mm": np.nan})["boot"]))
        self.assertTrue(np.isnan(build({"clearance_mm": np.nan}, area="Gravel/farm")["gravel_x_clearance"]))

    def test_resale_value(self):
        self.assertGreater(build()["resale"], 5)
        self.assertLess(build({"make": "Peugeot", "model": "2008"})["resale"], -5)
        # No figure for this model, or only for its petrol version
        self.assertEqual(build({"model": "Vitz"})["resale"], 0)
        self.assertEqual(build({"fuel_type": "Electric"})["resale"], 0)


class Pairs(unittest.TestCase):
    def test_game_picks_say_nothing_about_what_the_game_hides(self):
        rows = pd.DataFrame([{**BUYER, "luxury": 1, "a_won": 1, "screen": screen,
                              **{f"{key}_a": value for key, value in CAR.items()},
                              **{f"{key}_b": value for key, value in {**CAR, "make": "Peugeot", "model": "2008",
                                                                      "airbags": 4}.items()}}
                             for screen in ["luxury", "game"]])
        X, _ = features.build_training_pairs(rows)
        self.assertTrue((X.loc[0, ["reliability", "resale"]] != 0).all())
        self.assertTrue((X.loc[1, ["reliability", "resale"]] == 0).all())
        self.assertEqual(X.loc[1, "airbags"], 2)


class ChargingAndMakers(unittest.TestCase):
    def test_every_place_the_app_asks_about(self):
        for province in p1.PROVINCES:
            for metro in [0, 1] if province in p1.METROS else [0]:
                self.assertTrue(0 <= charging.charging_access(province, metro) <= 1)

    def test_every_make_has_a_row(self):
        cars = pd.concat([pd.read_csv(DATA / name, low_memory=False)
                          for name in ["cars_clean.csv", "market_cars_clean.csv"]])
        self.assertEqual(set(cars["make"]) - set(makers.MAKER_SALES.index), set())
        self.assertTrue(makers.RELIABILITY.between(-3, 3).all() and makers.RESALE.between(40, 95).all())
        # A make without a figure gets a low guess for its score, but buyers only see "not known"
        guessed = makers.MAKER_SALES[makers.MAKER_SALES["a_month"].isna()]
        self.assertTrue(guessed["for_score"].between(1, 500).all())
        self.assertEqual({makers.sales_text(make) for make in guessed.index}, {"not known"})
        self.assertTrue(makers.MAKER_SALES.index.is_unique and makers.RELIABILITY.index.is_unique)

    def test_unproven_makes(self):
        unproven = set(makers.UNPROVEN)
        # New here, or rare
        self.assertLessEqual({"Jetour", "Omoda", "Jaecoo", "Changan", "Foton", "JMC", "LDV"}, unproven)
        # No study, but they sell well here; a study; a premium make
        for known in [{"Isuzu", "Mahindra", "Haval"}, set(makers.RELIABILITY.index), {"Ferrari", "Ineos"}]:
            self.assertEqual(known & unproven, set())
        self.assertEqual([build({"make": make})["unproven_make"] for make in ["Jetour", "Isuzu"]], [1, 0])

    def test_an_unproven_make_loses_points_and_the_buyer_reads_why(self):
        cars = predict.load_cars()
        reason, seen = "new or rare make without a reliability study", 0
        for buyer in pd.read_csv(DATA / "buyers.csv").to_dict("records"):
            scored = predict.score_cars(predict.hard_filter(cars, buyer), buyer)
            self.assertFalse(scored["why"].str.contains("make is well known here").any())
            told = scored["watch_out"].str.contains(reason)
            self.assertTrue(scored.loc[told, "make"].isin(makers.UNPROVEN).all())
            seen += told.sum()
        self.assertGreater(seen, 0)
        # The same car under both names: only the make can make the difference
        jetour = cars[cars["make"].eq("Jetour")].head(1)
        twins = pd.concat([jetour, jetour.assign(make="Haval")])
        with mock.patch.object(predict, "load_weights", return_value=pd.Series(
                {name: float(name == "unproven_make") * -0.2 for name in features.FEATURE_COLS})):
            scored = predict.score_cars(twins, {**BUYER, "seats": 5}).set_index("make")["score"]
        self.assertAlmostEqual(scored["Haval"] - scored["Jetour"], 0.2)

    def test_models_never_sell_more_than_their_maker(self):
        table = pd.read_csv(DATA / "maker_sales.csv").set_index("make")
        models = pd.read_csv(DATA / "model_sales.csv", dtype={"period": str})
        models = models.groupby(["make", "model", "period"], as_index=False)["units"].max()
        models["sold_by"] = models["make"].map(table["sold_by"])
        for month in [column for column in table if column.startswith("20")]:
            total = table.groupby("sold_by")[month].first()
            found = models[models["period"] == month].groupby("sold_by")["units"].sum()
            too_many = found[found > total.reindex(found.index) * 1.02]
            self.assertEqual(too_many.to_dict(), {}, month)


if __name__ == "__main__":
    unittest.main()
