"""How easy it is to charge an electric car in public where a buyer lives.

Uses data/ev_charging.csv, made by prepare_charging.py.
"""
import pandas as pd

from risk import DATA

ACCESS = pd.read_csv(DATA / "ev_charging.csv").set_index(["province", "metro"])["access"].to_dict()


def charging_access(province, metro):
    """Share of people there (0 to 1) with at least 3 public charging places within 25 km.
    metro is 1 for the eight big cities."""
    return ACCESS[province, int(metro)]


def charging_band(access):
    if access < 0.4:
        return "few"
    return "some" if access < 0.8 else "many"


# What to tell someone who is looking at an electric car, for each band
WARNINGS = {"few": "few public chargers where you live",
            "some": "not many public chargers where you live",
            "many": "some parts of your city have few public chargers"}
