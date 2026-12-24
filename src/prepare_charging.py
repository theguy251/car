"""Work out how many South Africans have public chargers nearby, for each province.

Run from anywhere:  python3 src/prepare_charging.py    (a few seconds)
Only needed when there is a newer list of chargers. Reads data/raw/charging/, which is not in git
(data/README.md says where to download each file):
  ocm/                the chargers, from Open Charge Map
  people.tif          how many people live in every square of about 1 km, from WorldPop
  provinces.geojson, districts.geojson    outlines, from geoBoundaries
Writes data/ev_charging.csv, one row per province, split into its big cities (metro = 1) and the rest.

The figure that counts is access: the share of people with at least 3 public charging places within
25 km of home. One place isn't enough to rely on, because its charger can be broken or taken.
"""
import json

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw
from sklearn.neighbors import BallTree

from risk import DATA

RAW = DATA / "raw" / "charging"
NEARBY_KM = 25
ENOUGH_PLACES = 3
SAME_PLACE_KM = 0.15        # stations this close together are one charging place
EARTH_KM = 6371             # radius, to turn km into the angles that BallTree works with

# Spelled as in the outlines -> as in p1.py
PROVINCES = {
    "Gauteng": "Gauteng", "Western Cape": "Western Cape", "KwaZulu-Natal": "KZN",
    "Eastern Cape": "Eastern Cape", "Free State": "Free State", "Limpopo": "Limpopo",
    "Mpumalanga": "Mpumalanga", "North West": "North West", "Nothern Cape": "Northern Cape",
}
METROS = ["City of Johannesburg", "City of Tshwane", "Ekurhuleni", "City of Cape Town", "eThekwini",
          "Nelson Mandela Bay", "Buffalo City", "Mangaung"]
HAVE_A_METRO = ["Gauteng", "Western Cape", "KZN", "Eastern Cape", "Free State"]


def tree(places):
    return BallTree(np.radians(places[["lat", "lon"]]), metric="haversine")


def count_nearby(squares, places, km):
    """How many places lie within km of each square."""
    return tree(places).query_radius(np.radians(squares[["lat", "lon"]]), km / EARTH_KM, count_only=True)


def nearest(points, places):
    """Row number of the nearest place to each point."""
    return tree(places).query(np.radians(points[["lat", "lon"]]), k=1)[1][:, 0]


def load_charging_places():
    """Every place with a working public charger. fast = a DC charger, or one over 40 kW."""
    names = json.loads((RAW / "ocm" / "referencedata.json").read_text(encoding="utf-8"))
    usage = {kind["ID"]: kind["Title"] for kind in names["UsageTypes"]}
    status = {kind["ID"]: kind["Title"] for kind in names["StatusTypes"]}
    stations = []
    for file in sorted((RAW / "ocm" / "ZA").glob("*.json")):
        station = json.loads(file.read_text(encoding="utf-8"))
        private = usage.get(station.get("UsageTypeID"), "").startswith("Private")
        if private or status.get(station.get("StatusTypeID")) != "Operational":
            continue
        plugs = station.get("Connections") or []
        stations.append({"lat": station["AddressInfo"]["Latitude"],
                         "lon": station["AddressInfo"]["Longitude"],
                         "fast": any(p.get("CurrentTypeID") == 30 or p.get("LevelID") == 3 for p in plugs)})
    stations = pd.DataFrame(stations)

    # The same place is often listed twice, for example once per charger
    neighbours = tree(stations).query_radius(np.radians(stations[["lat", "lon"]]), SAME_PLACE_KM / EARTH_KM)
    stations["place"] = -1
    for i, close in enumerate(neighbours):
        if stations.loc[i, "place"] == -1:
            new = close[stations.loc[close, "place"].to_numpy() == -1]
            stations.loc[new, "place"] = i
    return stations.groupby("place").agg({"lat": "first", "lon": "first", "fast": "max"}).reset_index(drop=True)


def load_people():
    """The squares where people live: middle point, number of people, province and metro."""
    Image.MAX_IMAGE_PIXELS = None
    image = Image.open(RAW / "people.tif")
    people = np.array(image)
    size = image.tag_v2[33550][0]               # width of a square, in degrees
    west, north = image.tag_v2[33922][3:5]      # top left corner of the map

    def inside(file, wanted):
        """For every square, the number (1, 2, ...) of the wanted outline it lies in, or 0."""
        canvas = Image.new("L", image.size, 0)
        draw = ImageDraw.Draw(canvas)
        for area in json.loads((RAW / file).read_text(encoding="utf-8"))["features"]:
            name, shape = area["properties"]["shapeName"], area["geometry"]
            if name not in wanted:
                continue
            for part in shape["coordinates"] if shape["type"] == "MultiPolygon" else [shape["coordinates"]]:
                outline = [((lon - west) / size - 0.5, (north - lat) / size - 0.5) for lon, lat, *_ in part[0]]
                draw.polygon(outline, fill=wanted.index(name) + 1)
        return np.array(canvas)

    row, column = np.nonzero(people > 0)
    squares = pd.DataFrame({"lat": north - (row + 0.5) * size, "lon": west + (column + 0.5) * size,
                            "people": people[row, column],
                            "province": inside("provinces.geojson", list(PROVINCES))[row, column],
                            "metro": (inside("districts.geojson", METROS)[row, column] > 0).astype(int)})
    # The outlines are simplified, so some squares at the coast fall outside. They get the nearest label
    lost = squares["province"] == 0
    labelled = squares[~lost]
    closest = labelled.iloc[nearest(squares[lost], labelled)]
    squares.loc[lost, ["province", "metro"]] = closest[["province", "metro"]].to_numpy()

    squares["province"] = squares["province"].map(dict(enumerate(PROVINCES.values(), start=1)))
    squares.loc[~squares["province"].isin(HAVE_A_METRO), "metro"] = 0
    return squares


def main():
    places, squares = load_charging_places(), load_people()
    here = squares.iloc[nearest(places, squares)]
    places["province"], places["metro"] = here["province"].to_numpy(), here["metro"].to_numpy()
    squares["one_within_10km"] = squares["people"] * (count_nearby(squares, places, 10) > 0)
    squares["access"] = squares["people"] * (count_nearby(squares, places, NEARBY_KM) >= ENOUGH_PLACES)

    area = ["province", "metro"]
    table = squares.groupby(area)[["people", "one_within_10km", "access"]].sum()
    table["one_within_10km"] = (table["one_within_10km"] / table["people"]).round(2)
    table["access"] = (table["access"] / table["people"]).round(2)
    table["people"] = table["people"].round(-3).astype(int)
    table["charging_places"] = places.groupby(area).size()
    table["fast_places"] = places.groupby(area)["fast"].sum()
    table = table.sort_values("access", ascending=False).reset_index()
    table = table[["province", "metro", "people", "charging_places", "fast_places", "one_within_10km", "access"]]
    table.to_csv(DATA / "ev_charging.csv", index=False)
    print(f"{len(places)} public charging places, {places['fast'].sum()} of them fast\n")
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
