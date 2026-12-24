"""The two luxury measures: a hand-kept brand tier, and how dear a car is for its body type."""
import random
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import luxury
import make_picks
from risk import DATA


class BrandTier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cars = pd.concat([pd.read_csv(DATA / name, low_memory=False)
                              for name in ["cars_clean.csv", "market_cars_clean.csv"]])

    def test_every_make_has_a_tier(self):
        """A new make must be given a tier by hand, not silently counted as mainstream."""
        self.assertEqual(sorted(set(self.cars["make"]) - set(luxury.TIERS.index)), [])
        self.assertTrue(luxury.brand_tier(self.cars).notna().all())

    def test_tiers_are_1_to_3(self):
        self.assertEqual(sorted(set(luxury.TIERS)), [1, 2, 3])

    def test_no_tier_for_a_make_nobody_sells(self):
        self.assertEqual(sorted(set(luxury.TIERS.index) - set(self.cars["make"])), [])

    def test_the_dear_makes_are_the_ones_marked(self):
        """Every tier-3 make must really be dearer than every tier-1 one, as a sanity check."""
        market = self.cars.dropna(subset=["price"])
        middle = market.groupby("make")["price"].median()
        tier = pd.Series(luxury.TIERS)
        self.assertGreater(middle[tier.eq(3).reindex(middle.index, fill_value=False)].min(),
                           middle[tier.eq(1).reindex(middle.index, fill_value=False)].max())


class PriceAboveClass(unittest.TestCase):
    def setUp(self):
        self.cars = pd.DataFrame({
            "make": ["Suzuki"] * 4 + ["Audi"],
            "model": ["A", "A", "A", "B", "C"],
            "body_type": ["Hatchback"] * 5,
            "price": [100_000, 200_000, 300_000, 500_000, 400_000]})

    def test_one_price_per_model_not_per_variant(self):
        """Model A has three variants; they must not drag the class middle up between them.
        The middle is then of A (100k), B (500k) and C (400k) = 400k."""
        self.assertEqual(luxury.class_prices(self.cars)["Hatchback"], 400_000)

    def test_zero_is_the_middle_of_the_class(self):
        above = luxury.price_above_class(self.cars)
        self.assertAlmostEqual(above.iloc[4], 0.0)                  # the 400k car is the middle
        self.assertAlmostEqual(above.iloc[0], np.log(0.25))         # a quarter of it
        self.assertGreater(above.iloc[3], 0)                        # the 500k car is above

    def test_a_car_of_an_unknown_class_is_blank(self):
        cars = self.cars.assign(body_type="Spaceship")
        self.assertTrue(luxury.price_above_class(cars, middle=pd.Series(dtype=float)).isna().all())


class Text(unittest.TestCase):
    def test_reads_as_words(self):
        car = {"make": "Volvo", "price_above_class": np.log(1.7)}
        self.assertEqual(luxury.luxury_text(car), "premium, 1.7x its class")
        self.assertEqual(luxury.luxury_text({"make": "Suzuki"}), "mainstream")
        self.assertEqual(luxury.luxury_text({"make": "Nonesuch"}), "not known")
class LuxuryPicks(unittest.TestCase):
    """The --luxury mode of make_picks.py."""

    @classmethod
    def setUpClass(cls):
        cls.cars = make_picks.load_choices()
        cls.buyers = pd.read_csv(DATA / "buyers.csv")
        cls.asked = cls.buyers[make_picks.can_go_premium(cls.cars, cls.buyers)]
        random.seed(0)

    def test_the_buyers_asked_can_all_afford_a_premium_car(self):
        self.assertGreaterEqual(len(self.asked), 5)
        for _, buyer in self.asked.iterrows():
            affordable = make_picks.possible_cars(self.cars, buyer)
            self.assertGreater(len(make_picks.premium_cars(affordable)), 0)

    def test_pairs_are_alike_apart_from_the_badge(self):
        """One premium car and one mainstream one, of the same kind and about the same price.
        Drawing the premium car first and then hunting a match left 44% of pairs with a
        different kind or price, so the premium car is drawn only from those that have a match."""
        premium_is_a = set()
        for _, buyer in self.asked.iterrows():
            choices = make_picks.possible_cars(self.cars, buyer)
            for _ in range(20):
                pair = make_picks.choose_luxury_pair(choices)
                premium_is_a.add(pair[0]["tier"] == make_picks.PREMIUM_TIER)
                premium, other = sorted(pair, key=lambda car: car["tier"] != make_picks.PREMIUM_TIER)
                self.assertEqual(premium["tier"], make_picks.PREMIUM_TIER)
                self.assertEqual(other["tier"], 1)
                self.assertEqual(premium["body_type"], other["body_type"])
                self.assertLessEqual(abs(premium["price"] - other["price"]),
                                     make_picks.SAME_PRICE * premium["price"])
        self.assertEqual(premium_is_a, {True, False})   # the premium car isn't always car A

    def test_a_premium_car_that_nothing_matches_still_gets_a_mainstream_one(self):
        dear = self.cars[self.cars["tier"].eq(2) & (self.cars["price"] > 1_500_000)]
        cheap = self.cars[self.cars["tier"].eq(1) & (self.cars["price"] < 300_000)]
        pair = make_picks.choose_luxury_pair(pd.concat([dear, cheap]))
        self.assertEqual({car["tier"] for car in pair}, {1, 2})

    def test_luxury_makes_nobody_can_judge_stay_out(self):
        """Tier 3 has no airbag counts, so MUST_KNOW drops every one of those cars. Until that
        data exists the mode must not pretend to ask about them."""
        self.assertEqual(len(self.cars[self.cars["tier"].eq(3)]), 0)
        for _, buyer in self.asked.iterrows():
            choices = make_picks.possible_cars(self.cars, buyer)
            for _ in range(10):
                for car in make_picks.choose_luxury_pair(choices):
                    self.assertLess(car["tier"], 3)

    def test_every_luxury_level_comes_up_as_often(self):
        """Six of the nine buyers asked are luxury 1, so without this the level barely varies."""
        how_often = pd.Series(make_picks.even_over_luxury(self.asked))
        by_level = how_often.groupby(self.asked["luxury"].to_numpy()).sum()
        self.assertEqual(sorted(set(by_level.round(6))), [1.0])
        self.assertGreater(len(by_level), 1)
