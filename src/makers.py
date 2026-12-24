"""What we know about each make: how many it sells here, and how reliable its owners say it is.

Both can be blank, because nobody publishes a figure for every make. data/README.md has the sources.
"""
import pandas as pd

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
# Out of 100, for cars up to 5 years old, from a survey of owners in the UK. There is none for
# South Africa, and many Chinese and Indian makes are not in it
RELIABILITY = pd.read_csv(DATA / "brand_reliability.csv").set_index("make")["score"]


def sales_text(make):
    """For example "6,420", "2,640 (all of GWM)" for Haval, or "not known"."""
    sales = MAKER_SALES["a_month"].get(make)
    if pd.isna(sales):
        return "not known"
    company = MAKER_SALES["sold_by"][make]
    text = f"{round(sales, -1) if sales >= 100 else round(sales):,.0f}"
    return text if company == make else f"{text} (all of {company})"


def reliability_text(make):
    return f"{RELIABILITY[make]} out of 100" if make in RELIABILITY else "not known"
