"""The picture of each car for the web page: the pixel picture from the game in game/ if there is one,
else a plain shape of its body type.
"""
import base64
import json
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "game" / "public" / "cars"
SHAPES = ROOT / "src" / "shapes"
# Which models have a pixel picture, and the name of its file
CARS = json.loads((ROOT / "game" / "content" / "cars.json").read_text(encoding="utf-8"))
CREDITS = json.loads((ROOT / "game" / "public" / "credits.json").read_text(encoding="utf-8"))["cars"]

# The body types with a shape of their own, as shapes/<body type>.png. Any other type gets shapes/car.png.
# They are game pictures in two tones, with roofs, load beds and windows redrawn by hand. The photographs:
#   suv, bakkie, mpv: Haval H7, "Moscow, Haval H7 white Jul 2026 02-2.jpg" by Retired electrician
#   sedan, fastback, coupe, convertible, estate: BYD Seal,
#     "2025 BYD Seal in Shark Grey, front left, 06-08-2025.jpg" by Cutlass
#   crossover: Nissan X-Trail, "2025 Nissan X-Trail X e-4ORCE.jpg" by TTTNIS
#   hatchback: BMW 1-Series, "2024 BMW 120 M Sport - 1499cc 1.5 (170PS) Petrol - Skyscraper Grey - 11-2024,
#     Front Quarter.jpg" by Harvey Bold
#   car: GWM Ora 5, "Ora 5 008.jpg" by JustAnotherCarDesigner
# All five are CC0 on Wikimedia Commons, so the shapes need no credit. A shape made from a photograph
# with another licence does: add it to credits(), and say that it was changed.
BODY_NAMES = {"SUV": "an SUV", "Crossover": "a crossover", "Bakkie": "a bakkie", "Hatchback": "a hatchback",
              "Sedan": "a sedan", "MPV": "an MPV", "Coupe": "a coupe", "Fastback": "a fastback",
              "Convertible": "a convertible", "Estate": "an estate car"}
# Models sold with two bodies, and the one that is in the picture. The other one gets the shape
PICTURED_BODY = {"Hyundai Grand i10": "Hatchback", "MINI Cooper": "Hatchback", "Toyota Corolla": "Hatchback"}


@cache
def read_png(path):
    """The file as a data URI, with its width and height in pixels."""
    data = path.read_bytes()
    # Every PNG file has its size at the same place
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii"), width, height


def sprite_file(name):
    """The pixel picture of a model such as "Toyota Hilux", or None if there isn't one."""
    if name not in CARS:
        return None
    path = SPRITES / f"{CARS[name]['slug']}.png"
    return path if path.is_file() else None


def with_article(name):
    """ "a Toyota Hilux", "an Isuzu D-Max", "an MG ZS": it goes by the sound."""
    return ("an " if name[0].lower() in "aeiou" or name.startswith("MG ") else "a ") + name


def picture(make, model, body_type):
    """What the page needs to show a car. is_shape is True if we have no picture of the car itself."""
    name = f"{make} {model}"
    path = sprite_file(name) if PICTURED_BODY.get(name, body_type) == body_type else None
    is_shape = path is None
    if is_shape:
        path = SHAPES / (f"{body_type.lower()}.png" if body_type in BODY_NAMES else "car.png")
        alt = f"Shape of {BODY_NAMES.get(body_type, 'a car')}. We have no picture of this car yet"
    else:
        alt = f"Pixel picture of {with_article(name)}"
    src, width, height = read_png(path)
    return {"src": src, "width": width, "height": height, "is_shape": is_shape, "alt": alt}


def web_link(address):
    """The address if it is a web address, else None, so that nothing else can end up in a link."""
    return address if address.startswith(("https://", "http://")) else None


def credits():
    """Who took the photograph behind each picture, by name of the car. A blank link is None."""
    shown = [credit for credit in CREDITS if sprite_file(credit["name"])]
    return [{"name": credit["name"], "artist": credit["artist"], "license": credit["license"],
             "licenseUrl": web_link(credit["licenseUrl"]), "page": web_link(credit["page"])}
            for credit in sorted(shown, key=lambda credit: credit["name"].casefold())]
