"""How luxurious a car is, in the two ways the picks will be asked about.

  brand_tier        1 mainstream, 2 premium, 3 luxury. Hand-kept in data/brand_tier.csv.
  price_above_class how dear the car is for its body type, on a log scale. 0 is the middle
                    model of its kind, +0.69 is twice that, -0.69 is half.

The two say different things on purpose: a BYD Atto 3 and a Volvo XC40 are both 1.7 times the middle
crossover, but only the Volvo is a premium make. Which of the two the pickers follow is for the picks
to say.
"""
import numpy as np
import pandas as pd

from risk import DATA

TIERS = pd.read_csv(DATA / "brand_tier.csv").set_index("make")["tier"]
TIER_NAMES = {1: "mainstream", 2: "premium", 3: "luxury"}


def class_prices(cars):
    """The middle starting price of each body type.

    One price per model, not per variant, because models with many variants would otherwise drag
    their whole class up: per variant the middle SUV is 35% dearer and the middle bakkie 46%.
    """
    starting = cars.groupby(["body_type", "make", "model"])["price"].min()
    return starting.groupby("body_type").median()


def brand_tier(cars):
    """1, 2 or 3 for every car. Blank for a make with no row, which the tests don't allow."""
    return cars["make"].map(TIERS)


def price_above_class(cars, middle=None):
    """log(price / the middle starting price of its body type). Blank if either is not known."""
    if middle is None:
        middle = class_prices(cars)
    return np.log(cars["price"] / cars["body_type"].map(middle))


def luxury_text(car):
    """For the pick screen, for example "premium, 2.1x its class"."""
    tier = TIER_NAMES.get(TIERS.get(car["make"]), "not known")
    above = car.get("price_above_class")
    if above is None or pd.isna(above):
        return tier
    return f"{tier}, {np.exp(above):.1f}x its class"
