"""Put the car and place photographs' credits together.

Run:  python3 game/tools/merge_pictures.py
Reads content/cars-*.json (one file per batch of photographs) and content/places.json. Writes
  content/cars.json      which cars have a picture: tools/build_content.py uses only those
  public/credits.json    what credits.html shows
Most licences ask for the photographer's name, a link, and that changes are mentioned, so a picture without
those stops the script.
"""
import json
import re
from pathlib import Path

GAME = Path(__file__).resolve().parent.parent
LICENSES = re.compile(r"^(CC BY(-SA)? \d\.\d.*|CC0.*|Public domain)$")
SHOWN = ["name", "title", "page", "artist", "license", "licenseUrl"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(photo, picture):
    assert picture.exists(), f"{picture} is missing"
    assert LICENSES.match(photo["license"]), f"{photo['name']}: may we use {photo['license']!r}?"
    for key in ["title", "page", "artist"]:
        assert photo.get(key), f"{photo['name']} has no {key}"
    return {key: photo.get(key, "") for key in SHOWN}


def main():
    cars = {}
    for path in sorted((GAME / "content").glob("cars-*.json")):
        cars |= {name: photo for name, photo in read(path).items() if not name.startswith("_")}
    assert len({photo["slug"] for photo in cars.values()}) == len(cars), "two cars share a picture"
    cars = dict(sorted(cars.items()))
    places = read(GAME / "content" / "places.json")
    credits = {
        "cars": [check({"name": name, **photo}, GAME / "public" / "cars" / f"{photo['slug']}.png")
                 for name, photo in cars.items()],
        "places": [check({"name": photo.get("note") or photo["title"], **photo},
                         GAME / "public" / "places" / Path(photo["file"]).name) for photo in places]}
    (GAME / "content" / "cars.json").write_text(json.dumps(cars, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (GAME / "public" / "credits.json").write_text(json.dumps(credits, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(cars)} cars and {len(places)} places have a picture and a credit")


if __name__ == "__main__":
    main()
