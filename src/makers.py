"""What we know about each make and model beyond its spec sheet: how many the make sells here, how
reliable it is, and how much of its price the model keeps.

All of it can be blank, because nobody publishes a figure for every car. data/README.md has the sources.
"""
import pandas as pd

from brand_data import CLEAR
from luxury import TIERS
from risk import DATA


def load_maker_sales():
    """Average number of cars and bakkies sold in South Africa a month, for each make.

    Some companies only report all their makes together: sold_by says which company it is.
    for_score fills the blanks with our guess, because a make that isn't in the industry's list is
    rarely a popular one. Never show a guess to a buyer."""
    table = pd.read_csv(DATA / "maker_sales.csv").set_index("make")
    a_month = table[[column for column in table if column.startswith("20")]].mean(axis=1)
    return pd.DataFrame({"sold_by": table["sold_by"], "a_month": a_month,
                         "for_score": a_month.fillna(table["guess"])})


MAKER_SALES = load_maker_sales()
# Both are made by brand_data.py. A reliability of 0 is average, and above 0 is better
STUDIES = pd.read_csv(DATA / "brand_reliability.csv").set_index("make")
RELIABILITY = STUDIES["score"]
# Percent of its price that a model keeps after 3 years. The figures are not for electric cars
RESALE = pd.read_csv(DATA / "resale_values.csv").set_index(["make", "model"])["percent_kept_3_years"]

# A make counts as new here if it came (back) in this year or later, and as rare if it sells fewer than
# this many cars and bakkies a month
NEW_SINCE = 2023
RARE_BELOW = 400


def find_unproven():
    """The mainstream makes that no reliability study covers and that are also new or rare here.

    A blank reliability counts as average, which is too kind to these. Isuzu, Mahindra and Haval have
    no study either, but enough people here drive one to know what they are like."""
    launches = pd.read_csv(DATA / "model_launch.csv")
    makes = launches[launches["market_model"].isna()].set_index("market_make")["sa_launch_year"]
    sales = MAKER_SALES["for_score"]
    new = makes.reindex(sales.index) >= NEW_SINCE
    mainstream = TIERS.reindex(sales.index) == 1
    no_study = ~sales.index.isin(RELIABILITY.index)
    return sales.index[no_study & mainstream & (new | (sales < RARE_BELOW))]


UNPROVEN = find_unproven()


def percent_kept(cars):
    """The resale value of every car in the table, blank if not known."""
    kept = RESALE.reindex(pd.MultiIndex.from_frame(cars[["make", "model"]])).to_numpy()
    return pd.Series(kept, index=cars.index).where(cars["fuel_type"] != "Electric")


def sales_text(make):
    """For example "6,420", "2,640 (all of GWM)" for Haval, or "not known"."""
    sales = MAKER_SALES["a_month"].get(make)
    if pd.isna(sales):
        return "not known"
    company = MAKER_SALES["sold_by"][make]
    text = f"{round(sales, -1) if sales >= 100 else round(sales):,.0f}"
    return text if company == make else f"{text} (all of {company})"


def reliability_text(make):
    """For example "above average (3 studies)", or "not known"."""
    if make not in RELIABILITY:
        return "not known"
    score, studies = RELIABILITY[make], STUDIES["studies"][make]
    band = "above average" if score > CLEAR else "below average" if score < -CLEAR else "average"
    return f"{band} ({studies} {'study' if studies == 1 else 'studies'})"


def resale_text(make, model, fuel_type):
    """For example "72%", or "not known"."""
    kept = percent_kept(pd.DataFrame([{"make": make, "model": model, "fuel_type": fuel_type}]))[0]
    return "not known" if pd.isna(kept) else f"{kept:.0f}%"
