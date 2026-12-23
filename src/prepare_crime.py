"""Build the training table for the area theft risk model.

First time (takes the full 212 MB crime file and keeps only vehicle crime):
    python3 src/prepare_crime.py path/to/crime-stats.csv
After that:
    python3 src/prepare_crime.py

Source: https://github.com/afrith/crime-stats (SAPS counts, Census 2022 population). It stops at
September 2025. Later months come from the SAPS quarterly workbooks and are kept in saps_months.csv.
Reads  data/police_stations.csv      one row per police district
       data/saps_months.csv          the same columns as vehicle_crime_monthly.csv, newer months
Writes data/vehicle_crime_monthly.csv  carjackings and thefts per station per month
       data/area_theft_training.csv    one row per station per 12 months, for the model
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
MONTHLY = DATA / "vehicle_crime_monthly.csv"

CRIMES = {"Carjacking": "carjackings",
          "Theft of motor vehicle and motorcycle": "vehicle_thefts"}

# 12-month periods for the two notebooks, named by the month they end in. risk_pipeline.py makes its
# own periods from the monthly file, and also uses the newer months. 2020 and 2021 are left out because lockdowns changed crime patterns.
PERIODS = {"2023-09": "train", "2024-09": "train", "2025-09": "test"}


def extract_vehicle_crime(crime_file):
    """Keep two of the 44 crime categories. Read in pieces to save memory."""
    pieces = []
    for piece in pd.read_csv(crime_file, chunksize=300_000):
        pieces.append(piece[piece["crime_name"].isin(CRIMES)])
    crime = pd.concat(pieces)
    crime["crime"] = crime["crime_name"].map(CRIMES)
    monthly = crime.pivot(index=["station_code", "year", "month"], columns="crime",
                          values="crime_count").reset_index()
    monthly.columns.name = None
    return monthly


def add_saps_months(monthly):
    """Add the months in saps_months.csv that the big crime file doesn't have yet."""
    both = pd.concat([monthly, pd.read_csv(DATA / "saps_months.csv")])
    return (both.drop_duplicates(["station_code", "year", "month"])      # keeps the first
            .sort_values(["station_code", "year", "month"], ignore_index=True))


def last_year_counts(monthly, months, end):
    """Each station's counts in the 12 months before the period. Blank if incomplete."""
    last = pd.Period(end, freq="M") - 12
    chosen = monthly[(months > last - 12) & (months <= last)].groupby("station_code")
    counts = chosen[list(CRIMES.values())].sum()[chosen.size() == 12]
    return counts.add_suffix("_last_year").astype("Int64")


def make_training_table(monthly, stations):
    """One row per station per period: the counts, the exposure and the features."""
    months = pd.PeriodIndex.from_fields(year=monthly["year"], month=monthly["month"], freq="M")
    tables = []
    for end, split in PERIODS.items():
        last = pd.Period(end, freq="M")
        chosen = monthly[(months > last - 12) & (months <= last)]
        # A station with missing months would look safer than it is, so leave it out
        months_found = chosen.groupby("station_code").size().reindex(stations["code"], fill_value=0)
        incomplete = months_found.index[months_found != 12]
        for code in incomplete:
            name = stations.set_index("code").at[code, "name"]
            print(f"left out: {name}, year to {end} ({months_found[code]} of 12 months)")
        chosen = chosen[~chosen["station_code"].isin(incomplete)]
        table = chosen.groupby("station_code")[list(CRIMES.values())].sum().reset_index()
        table = table.merge(last_year_counts(monthly, months, end), how="left",
                            left_on="station_code", right_index=True)
        table.insert(1, "period_end", end)
        table.insert(2, "split", split)
        tables.append(table)
    table = pd.concat(tables, ignore_index=True)

    stations = stations.rename(columns={"code": "station_code", "name": "station_name",
                                        "prov_code": "province"})
    table = table.merge(stations.drop(columns="dc_code"), on="station_code",
                        validate="many_to_one")
    # The eight metros have letter codes (JHB, CPT); other municipalities have numbers
    table["metro"] = (~table["muni_code"].str.contains(r"\d")).astype(int)
    table["log_density"] = np.log(table["population"] / table["area_km2"])
    table["log_exposure"] = np.log(table["population"])     # people, for one year
    return table[["station_code", "station_name", "province", "muni_code", "period_end", "split",
                  "carjackings", "vehicle_thefts", "carjackings_last_year",
                  "vehicle_thefts_last_year", "population", "area_km2",
                  "metro", "log_density", "log_exposure"]]


def main():
    stations = pd.read_csv(DATA / "police_stations.csv")
    if len(sys.argv) > 1:
        monthly = extract_vehicle_crime(sys.argv[1])
    else:
        monthly = pd.read_csv(MONTHLY)
    monthly = add_saps_months(monthly)
    monthly.to_csv(MONTHLY, index=False)
    print(f"{len(monthly):,} station-months -> {MONTHLY.name}")
    missing = set(stations["code"]) ^ set(monthly["station_code"])
    if missing:
        raise ValueError(f"{len(missing)} stations are in only one of the two files")

    table = make_training_table(monthly, stations)
    table.round(4).to_csv(DATA / "area_theft_training.csv", index=False)
    print(f"{len(table):,} rows -> area_theft_training.csv")
    totals = table.groupby("period_end")[["carjackings", "vehicle_thefts", "population"]].sum()
    for crime in CRIMES.values():
        totals[crime + "_per_100k"] = (totals[crime] / totals["population"] * 100_000).round(1)
    print(totals.to_string())


if __name__ == "__main__":
    main()
