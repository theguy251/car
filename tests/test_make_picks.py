"""Run with:  python3 -m unittest discover tests"""
import contextlib
import io
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import make_picks  # noqa: E402
from charging import charging_access, charging_band  # noqa: E402
from make_picks import city_families, commuters, possible_cars  # noqa: E402
from monthly_cost import PLUGS_IN, load_rates  # noqa: E402
from risk import DATA  # noqa: E402


class PickScreenGroups(unittest.TestCase):
    def test_commuters_are_city_and_highway_drivers_without_family_or_work(self):
        buyers = pd.DataFrame(
            [("City", "Commuting", True), ("City", "E-hailing", True), ("Highway", "Adventure", True),
             ("City", "Family", False), ("Highway", "Family", False), ("City", "Work/towing", False),
             ("Gravel/farm", "Commuting", False)], columns=["area", "use", "expected"])
        self.assertEqual(commuters(buyers).tolist(), buyers["expected"].tolist())

    def test_both_groups_have_buyers_and_share_none(self):
        buyers = pd.read_csv(DATA / "buyers.csv")
        self.assertTrue(commuters(buyers).any() and city_families(buyers).any())
        self.assertFalse((commuters(buyers) & city_families(buyers)).any())


class BakkiesAndElectric(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cars, cls.buyers = make_picks.load_choices(), pd.read_csv(DATA / "buyers.csv")
        random.seed(0)

    def test_bakkie_buyers_have_plenty_to_compare(self):
        buyers = self.buyers[make_picks.bakkie_buyers(self.buyers)]
        self.assertGreaterEqual(len(buyers), 5)
        for _, buyer in buyers.iterrows():
            bakkies = possible_cars(self.cars[self.cars["bakkie"]], buyer)
            self.assertGreaterEqual(bakkies["name"].nunique(), 10)
            for _ in range(20):
                a, b = make_picks.choose_pair(bakkies)
                self.assertTrue(a["bakkie"] and b["bakkie"] and a["name"] != b["name"])

    def test_single_cabs_come_up(self):
        """If every bakkie buyer needs 5 seats, the picks can never say anything about single cabs."""
        bakkies = self.cars[self.cars["bakkie"]]
        buyers = self.buyers[make_picks.bakkie_buyers(self.buyers)]
        fewest = [possible_cars(bakkies, buyer)["seats"].min() for _, buyer in buyers.iterrows()]
        self.assertLess(min(fewest), 5)

    def test_electric_pairs_are_alike_apart_from_the_plug(self):
        buyers = self.buyers[make_picks.can_go_electric(self.cars, self.buyers)]
        electric_is_a = set()
        for _, buyer in buyers.iterrows():
            choices = possible_cars(self.cars, buyer)
            for _ in range(20):
                pair = make_picks.choose_electric_pair(choices)
                electric_is_a.add(pair[0]["fuel_type"] == "Electric")
                electric, other = sorted(pair, key=lambda car: car["fuel_type"] != "Electric")
                self.assertEqual(electric["fuel_type"], "Electric")
                self.assertGreater(electric["electric_range_km"], 0)
                self.assertNotIn(other["fuel_type"], PLUGS_IN)
                self.assertEqual(electric["body_type"], other["body_type"])
                self.assertLessEqual(abs(electric["price"] - other["price"]), 0.1 * electric["price"])
        self.assertEqual(electric_is_a, {True, False})

    def test_an_electric_car_that_nothing_matches_is_not_drawn_if_another_has_a_match(self):
        electric = self.cars[self.cars["fuel_type"].eq("Electric") & self.cars["electric_range_km"].notna()]
        alone = electric[electric["name"].eq("BYD Seal")].head(1)
        other = electric[electric["body_type"].eq("Crossover") & (electric["price"] < 600_000)].head(1)
        petrol = self.cars[self.cars["fuel_type"].eq("Petrol") & self.cars["body_type"].eq("Crossover")]
        for _ in range(20):
            pair = make_picks.choose_electric_pair(pd.concat([alone, other, petrol]))
            self.assertEqual({car["body_type"] for car in pair}, {"Crossover"})

    def test_an_electric_car_that_nothing_matches_still_gets_a_petrol_car(self):
        dear = self.cars[self.cars["fuel_type"].eq("Electric") & (self.cars["price"] > 1_000_000)]
        cheap = self.cars[self.cars["fuel_type"].eq("Petrol") & (self.cars["price"] < 300_000)]
        pair = make_picks.choose_electric_pair(pd.concat([dear, cheap]))
        self.assertEqual({car["fuel_type"] for car in pair}, {"Electric", "Petrol"})

    def test_a_picker_never_gets_the_same_two_models_twice(self):
        couple = self.buyers[self.buyers["buyer_id"] == "b07"].iloc[0]       # few electric cars in reach
        choices = possible_cars(self.cars, couple)
        a, b = make_picks.choose_electric_pair(choices)
        picks = pd.DataFrame({"picker": ["CJ"], "buyer_id": ["b07"], "car_a": [a["car_id"]], "car_b": [b["car_id"]]})
        seen = make_picks.judged_before(picks, "CJ", self.cars)
        self.assertEqual(seen, {("b07", frozenset([a["name"], b["name"]]))})
        self.assertEqual(make_picks.judged_before(picks, "EJ", self.cars), set())
        shown = [make_picks.new_pair(lambda: make_picks.choose_electric_pair(choices), "b07", seen) for _ in range(8)]
        models = [frozenset([one["name"], two["name"]]) for one, two in shown]
        self.assertEqual(len(set(models)), 8)
        self.assertNotIn(frozenset([a["name"], b["name"]]), models)

    def test_it_does_not_get_stuck_when_every_pair_was_judged(self):
        two = self.cars.drop_duplicates("name").head(2)
        seen = set()
        for _ in range(3):
            a, b = make_picks.new_pair(lambda: make_picks.choose_pair(two), "b01", seen)
            self.assertNotEqual(a["name"], b["name"])

    def test_places_with_few_some_and_many_chargers_come_up_as_often(self):
        buyers = self.buyers[make_picks.can_go_electric(self.cars, self.buyers)].reset_index(drop=True)
        bands = [charging_band(charging_access(*place)) for place in zip(buyers["province"], buyers["metro"])]
        share = pd.Series(make_picks.even_over_chargers(buyers)).groupby(bands).sum()
        self.assertEqual(set(share.index), {"few", "some", "many"})
        self.assertAlmostEqual(share.min(), share.max())

    def test_rows_fit_the_pair(self):
        cars = make_picks.add_fuel_cost(self.cars, self.buyers.iloc[4], load_rates())
        first = {kind: cars[mask] for kind, mask in {
            "bakkie": cars["bakkie"] & cars["fuel_type"].eq("Diesel"),
            "electric": cars["fuel_type"].eq("Electric") & cars["body_type"].eq("SUV"),
            "petrol": cars["fuel_type"].eq("Petrol") & cars["body_type"].eq("SUV")}.items()}
        special = {"Boot (litres)", "Torque (Nm)", "Electric range"}
        for one, two, expected in [("bakkie", "bakkie", {"Torque (Nm)"}),
                                   ("electric", "petrol", {"Boot (litres)", "Electric range"}),
                                   ("petrol", "bakkie", {"Boot (litres)"})]:
            labels = {label for label, _ in make_picks.rows_for(first[one].iloc[0], first[two].iloc[-1])}
            self.assertEqual(labels & special, expected)
        self.assertRegex(first["electric"].iloc[0]["range_shown"], r"^\d+ km$")
        self.assertEqual(first["petrol"].iloc[0]["range_shown"], "-")

    def run_mode(self, mode, answers):
        """The whole pick screen, with its picks in a folder of its own."""
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(DATA / "buyers.csv", folder)
            with (mock.patch.object(make_picks, "DATA", Path(folder)),
                  mock.patch("sys.argv", ["make_picks.py", mode]),
                  mock.patch("builtins.input", side_effect=["cj", *answers]),
                  contextlib.redirect_stdout(io.StringIO()) as shown):
                make_picks.main()
            return pd.read_csv(Path(folder) / "picks.csv"), shown.getvalue()

    def test_both_modes_from_start_to_finish(self):
        cars = self.cars.set_index("car_id")
        for mode in ["--bakkies", "--electric"]:
            picks, shown = self.run_mode(mode, ["a", "s", "b", "a", "q"])
            self.assertEqual(picks["winner"].tolist(), ["A", "B", "A"])
            self.assertEqual(set(picks["screen"]), {make_picks.NEW_SCREEN})
            sides = [cars.loc[picks[side]] for side in ["car_a", "car_b"]]
            if mode == "--bakkies":
                self.assertTrue(all(side["bakkie"].all() for side in sides))
                self.assertIn("Torque (Nm)", shown)
            else:
                electric = [side["fuel_type"].eq("Electric").to_numpy() for side in sides]
                self.assertTrue((electric[0] != electric[1]).all())
                self.assertIn("Electric range", shown)


if __name__ == "__main__":
    unittest.main()
