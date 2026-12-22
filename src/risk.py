"""Theft risk of an area and of a kind of car. In both, 1.0 is the South African average.

The area files are made by the risk model notebook.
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

# Carjackings July to September 2026 (SAPS, via TopAuto) and vehicles registered in 2025.
# Nobody publishes this per model, so every bakkie gets the same number.
CARJACKED = {"bakkie": 1165, "car or SUV": 1752 + 343}
REGISTERED = {"bakkie": 2_769_166, "car or SUV": 8_140_000}
AVERAGE = sum(CARJACKED.values()) / sum(REGISTERED.values())
BODY_RISK = {body: CARJACKED[body] / REGISTERED[body] / AVERAGE for body in CARJACKED}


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
    """How often this kind of car is hijacked. Blank for minibuses, which are counted apart."""
    if body_type == "Minibus":
        return np.nan
    return BODY_RISK["bakkie" if "Bakkie" in body_type else "car or SUV"]
