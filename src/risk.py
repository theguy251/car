"""Theft risk of an area and of a kind of car. In both, 1.0 is the South African average.

The area files are made by risk_pipeline.py, and the figures per model by car_risk.py.
"""
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"

PROVINCES = {
    "Gauteng": "GP", "Western Cape": "WC", "KZN": "KZN", "Eastern Cape": "EC",
    "Free State": "FS", "Limpopo": "LP", "Mpumalanga": "MP", "North West": "NW",
    "Northern Cape": "NC",
}
RISK_FILES = {
    "Hijacking": "area_risk_carjackings.csv",
    "Car theft": "area_risk_vehicle_thefts.csv",
}

# What SAPS and the vehicle register (NaTIS) call each kind. Both count panel vans with bakkies.
# Nobody publishes this per model, so every bakkie gets the same number.
SAPS_NAMES = {
    "bakkie": ["Bakkie/ Panel Van"],
    "car or SUV": ["Sedan/ Hatchback/ Coupe", "SUV/ Station Wagon"],
    "minibus": ["Micro Bus/ Mini Bus"],
}
NATIS_NAMES = {
    "bakkie": "LDV's, panel vans, other light load veh's GVM <= 3500kg",
    "car or SUV": "Motor cars and station wagons",
    "minibus": "Minibuses",
}


def body_rates():
    """Carjackings per registered vehicle over the newest four quarters. 1.0 = these kinds together."""
    crimes = pd.read_csv(DATA / "carjackings_by_vehicle_type.csv")
    quarters = sorted(q for q in crimes["quarter"].unique() if len(q) == 6)[-4:]
    crimes = crimes[crimes["quarter"].isin(quarters)].groupby("category")["count"].sum()
    register = pd.read_csv(DATA / "registered_vehicles.csv")
    register = register[(register["date"] == register["date"].max()) & (register["province"] == "RSA")]
    register = register.set_index("vehicle_class")["registered"]
    table = pd.DataFrame({"crimes": {body: crimes[names].sum() for body, names in SAPS_NAMES.items()},
                          "vehicles": {body: register[name] for body, name in NATIS_NAMES.items()}})
    average = table["crimes"].sum() / table["vehicles"].sum()
    return (table["crimes"] / table["vehicles"] / average).to_dict()


BODY_RISK = body_rates()


def area_risk(province, metro):
    """Risk where a buyer lives, for each crime. metro is 1 for the eight big cities."""
    risks = {}
    for crime, file in RISK_FILES.items():
        places = pd.read_csv(DATA / file)
        places = places[(places["province"] == PROVINCES[province]) & (places["metro"] == metro)]
        # Weighted, so a district counts by how many people live there
        risks[crime] = np.average(places["relative_risk"], weights=places["population"])
    return risks


def risk_band(risk):
    if risk < 0.5:
        return "low"
    return "medium" if risk <= 1 else "high"


def body_risk(body_type):
    """How often this kind of car is hijacked."""
    if body_type == "Minibus":
        return BODY_RISK["minibus"]
    return BODY_RISK["bakkie" if "Bakkie" in body_type or body_type == "Panel van" else "car or SUV"]
