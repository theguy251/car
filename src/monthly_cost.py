"""Work out what each new car costs a month: instalment + fuel + insurance.

Servicing is left out for now. To add it again, set INCLUDE_MAINTENANCE to True.

Run from anywhere:  python3 src/monthly_cost.py
Reads data/market_cars_clean.csv, data/cost_rates.csv, data/sars_cost_scale.csv and
data/insurance_examples.csv. Changes none of them.
Writes data/market_monthly_cost.csv, one row per variant. Blank = not known.

When a rate changes (fuel: first Wednesday of the month), edit cost_rates.csv and run this again.
"""
import numpy as np
import pandas as pd

from prepare_data import DATA

NOT_PRIVATE = ["Panel van", "Minibus"]
PETROL = ["Petrol", "Hybrid"]
DIESEL = ["Diesel", "Diesel mild hybrid"]

# True adds a maintenance column, from the SARS rates, and counts it in the total
INCLUDE_MAINTENANCE = False


def load_rates():
    """The rates by name, for example rates["prime_rate"] is 10.75."""
    return pd.read_csv(DATA / "cost_rates.csv").set_index("item")["value"]


def instalment(price, yearly_rate, months, deposit=0):
    """Equal monthly payments that pay off the loan, with no balloon payment and no bank fees."""
    loan = price - deposit
    monthly_rate = yearly_rate / 100 / 12
    if monthly_rate == 0:
        return loan / months
    return loan * monthly_rate / (1 - (1 + monthly_rate) ** -months)


def fuel_cost(cars, rates, km_month, area="inland"):
    """Litres (or kWh) per 100 km x distance x price. area is "inland" or "coast".

    Blank for plug-in hybrids: their official litres assume a full battery, so would mislead.
    """
    kind = cars["fuel_type"]
    per_100km = np.select(
        [kind.isin(PETROL), kind.isin(DIESEL), kind.eq("Electric")],
        [cars["fuel_l_100km"] * rates[f"petrol_95_{area}"],
         cars["fuel_l_100km"] * rates[f"diesel_50ppm_{area}"],
         cars["kwh_100km"] * rates["electricity_home"]], default=np.nan)
    return pd.Series(per_100km * km_month / 100, index=cars.index)


def maintenance_cost(price, km_month):
    """SARS's rate per km for repairs, servicing, lubrication and tyres, by price of the car."""
    scale = pd.read_csv(DATA / "sars_cost_scale.csv")
    # A price exactly on a limit belongs to the lower row: "does not exceed R115 000"
    row = np.searchsorted(scale["value_up_to"].dropna(), price, side="left")
    return pd.Series(scale["maintenance_c_km"].to_numpy()[row] / 100 * km_month, index=price.index)


def insurance_line(cars):
    """Fit a straight line through Hippo's averages: premium = start + slope x price.

    Returns start, slope and the highest price among the examples.
    """
    examples = pd.read_csv(DATA / "insurance_examples.csv")
    private = cars[~cars["body_type"].isin(NOT_PRIVATE)]
    middle = private.groupby(["make", "model"])["price"].median().rename("price").reset_index()
    examples = examples.merge(middle, on=["make", "model"], validate="one_to_one")
    slope, start = np.polyfit(examples["price"], examples["average_r_month"], 1)
    return start, slope, examples["price"].max()


def monthly_cost(cars, rates, km_month=None, area="inland", deposit=0):
    """One row per car with each part of the monthly cost, in rand."""
    if km_month is None:
        km_month = rates["km_month"]
    start, slope, highest = insurance_line(cars)
    cost = cars[["car_id", "make", "model", "variant", "fuel_type", "price", "plan_type"]].copy()
    cost["instalment"] = instalment(cars["price"], rates["prime_rate"], rates["loan_months"], deposit)
    cost["fuel"] = fuel_cost(cars, rates, km_month, area)
    cost["insurance"] = start + slope * cars["price"]
    parts = ["instalment", "fuel", "insurance"]
    if INCLUDE_MAINTENANCE:
        cost["maintenance"] = maintenance_cost(cars["price"], km_month)
        parts.append("maintenance")
    cost["total"] = cost[parts].sum(axis=1, skipna=False)     # blank if any part is not known
    cost[parts + ["total"]] = cost[parts + ["total"]].round().astype("Int64")
    cost["insurance_is_a_guess"] = cars["price"] > highest    # beyond Hippo's dearest example
    return cost


def main():
    cars = pd.read_csv(DATA / "market_cars_clean.csv", low_memory=False)
    rates = load_rates()
    cost = monthly_cost(cars, rates)
    cost.to_csv(DATA / "market_monthly_cost.csv", index=False)
    print(f"Saved {len(cost)} cars, {cost['total'].notna().sum()} with a full monthly cost "
          f"({rates['prime_rate']}% over {rates['loan_months']:.0f} months, "
          f"{rates['km_month']:,.0f} km a month, inland prices)")


if __name__ == "__main__":
    main()
