"""The reliability and resale figures must be sourced and combined fairly."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import brand_data


class BrandData(unittest.TestCase):
    def setUp(self):
        self.reliability = pd.read_csv(brand_data.DATA / "reliability_sources.csv")
        self.resale = pd.read_csv(brand_data.DATA / "resale_sources.csv")

    def test_every_figure_has_a_source(self):
        for table in [self.reliability, self.resale]:
            self.assertTrue(table["source"].str.startswith("http").all())

    def test_only_reliability_studies_count(self):
        used = self.reliability[self.reliability["study"].notna()]
        self.assertEqual(set(used["measures"]), {"reliability"})
        self.assertFalse(used.duplicated(["make", "study"]).any())

    def test_fewer_problems_is_better_and_few_studies_stay_near_average(self):
        rows = [("Good", "faults", 100, "no"), ("Bad", "faults", 300, "no"),
                ("Good", "score", 90, "yes"), ("Bad", "score", 50, "yes"), ("New", "score", 90, "yes")]
        sources = pd.DataFrame(rows, columns=["make", "study", "figure", "higher_is_better"])
        out = brand_data.reliability(sources).set_index("make")
        self.assertGreater(out.loc["Good", "score"], out.loc["New", "score"])
        self.assertGreater(out.loc["New", "score"], out.loc["Bad", "score"])
        self.assertEqual(out.loc["New", "band"], "only one study")

    def test_resale_uses_south_african_three_year_figures_once(self):
        used = self.resale[self.resale["used"].eq("yes")]
        self.assertEqual(set(used["market"]), {"South Africa"})
        self.assertEqual(set(used["age_years"]), {3})
        self.assertFalse(used.duplicated(["make", "model", "percent_kept", "publisher"]).any())

    def test_saved_files_are_up_to_date(self):
        for name, table in [("brand_reliability.csv", brand_data.reliability(self.reliability)),
                            ("resale_values.csv", brand_data.resale(self.resale))]:
            saved = pd.read_csv(brand_data.DATA / name)
            pd.testing.assert_frame_equal(saved, table, check_dtype=False)


if __name__ == "__main__":
    unittest.main()
