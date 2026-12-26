"""Everything the car picker page shows for one buyer: the cars, their monthly cost and the area.

In other code: find_cars(p1.load_cars(), answers, deposit). answers is the dict that p1.main() builds.
The cars are the ones p1.py shows in the terminal. All values are plain Python types, and None means not known.
"""
import pandas as pd

import p1
from charging import charging_access, charging_band
from makers import reliability_text, resale_text, sales_text
from monthly_cost import fuel_area, load_rates, monthly_cost
from predict import one_version_per_model
from risk import BODY_RISK, DATA

COSTS = ["instalment", "fuel", "insurance_low", "insurance_high", "total_low", "total_high",
         "insurance_is_a_guess"]


def plain(value):
    """None for a blank, and Python's own number instead of numpy's."""
    if pd.isna(value):
        return None
    return value.item() if hasattr(value, "item") else value


def known(text):
    return None if text == "not known" else text


def as_list(text):
    """predict.py joins its reasons with ", ", and writes "-" if there are none."""
    return [] if text == "-" else text.split(", ")


def describe(car, cost):
    """One match. car is a row of the scored table and cost its row from monthly_cost()."""
    return {
        "car_id": car.car_id, "make": car.make, "model": car.model, "name": f"{car.make} {car.model}",
        "variant": car.variant, "body_type": car.body_type, "fuel_type": car.fuel_type,
        "gearbox": car.gearbox, "seats": int(car.seats), "price": int(car.price),
        "grade": car.grade, "percent": int(car.beats_typical_pct),
        "why": as_list(car.why), "watch_out": as_list(car.watch_out), "not_known": as_list(car.not_known),
        "sales": known(sales_text(car.make)), "reliability": known(reliability_text(car.make)),
        "resale": known(resale_text(car.make, car.model, car.fuel_type)),
        "hijack_level": car.hijack_target, "hijack_meaning": p1.HIJACK_LEVELS[car.hijack_target],
        "hijack_reason": car.hijack_reason,
        "cost": {part: plain(cost[part]) for part in COSTS},
    }


def assumptions(cars, answers, deposit, rates, area):
    """What the monthly costs are based on, so the page can say so."""
    used = {"prime_rate": "prime_rate", "months": "loan_months", "petrol": f"petrol_95_{area}",
            "diesel": f"diesel_50ppm_{area}", "electricity": "electricity_home"}
    # Only the dates of these rates. Others in the file were checked on other days
    checked = pd.read_csv(DATA / "cost_rates.csv").set_index("item")["date_checked"]
    return {**{name: plain(rates[item]) for name, item in used.items()},
            "months": int(rates["loan_months"]), "km_month": plain(answers["km_month"]),
            "deposit": plain(deposit), "coast": area == "coast",
            "rates_checked": checked[list(used.values())].max(), "prices_checked": cars["date_checked"].max()}


def find_cars(cars, answers, deposit=0):
    """The five best matches, best first, and what to know about the place. Doesn't change cars.

    The deposit only lowers the instalment. It has no say in which cars are shown.
    """
    place = answers["province"], answers["metro"]
    scored = p1.score_car(cars, answers)
    models = scored if scored.empty else one_version_per_model(scored)
    shown = models.head(5)
    unknown = p1.unknown_seats(cars, answers, scored)

    # The whole table, because monthly_cost() fits its insurance line on the prices in it
    rates, area = load_rates(), fuel_area(*place)
    costs = monthly_cost(cars, rates, answers["km_month"], area, deposit).set_index("car_id")
    access = charging_access(*place)
    return {
        "matches": [describe(car, costs.loc[car.car_id]) for car in shown.itertuples()],
        "models_that_fit": len(models),
        "crime": {crime: p1.risk_band(risk) for crime, risk in p1.area_risk(*place).items()},
        "chargers": {"band": charging_band(access), "share": plain(access)},
        "seats_unknown": {"count": len(unknown), "cheapest": [
            {"name": f"{car.make} {car.model}", "fuel_type": car.fuel_type, "price": int(car.price)}
            for car in unknown.head(5).itertuples()]},
        "bakkie_times": (plain(BODY_RISK["bakkie"] / BODY_RISK["car or SUV"])
                         if shown["body_type"].eq("Bakkie").any() else None),
        "assumes": assumptions(cars, answers, deposit, rates, area),
    }


# The answer to each question that rules out no car. The budget has none: there we say how much more it takes
RULES_NOTHING_OUT = {"seats": 1, "fuel": "No preference", "auto": "No", "four_by_four": "No",
                     "bakkie": "No preference"}


def what_would_help(cars, answers):
    """For a buyer whom no car fits: the answers that would each give them cars if they changed only that one.

    A list of {"key", "models", "price"}: how many models would fit, and what the cheapest costs.
    Empty if it takes more than one change.
    """
    helps = []
    for key, anything in {"budget": float("inf"), **RULES_NOTHING_OUT}.items():
        looser = {**answers, key: anything}
        fits = cars[p1.not_ruled_out(cars, looser) & (cars["seats"] >= looser["seats"])]
        if not fits.empty:
            helps.append({"key": key, "models": len(p1.one_per_model(fits)), "price": int(fits["price"].min())})
    return helps
