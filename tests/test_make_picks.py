"""Run with:  python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from make_picks import city_families, commuters  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
