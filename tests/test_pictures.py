"""The picture of each car on the web page."""
import base64
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import p1
import pictures

START = "data:image/png;base64,"
# The dark line around the game's pictures: as the files have it, and as the game's styles have it
OUTLINES = {(0x18, 0x14, 0x25), (0x1b, 0x17, 0x30)}


def opened(pic):
    """The image as a browser gets it."""
    return Image.open(io.BytesIO(base64.b64decode(pic["src"].removeprefix(START), validate=True)))


def colours(image):
    """The colours in the image, leaving out what is see-through."""
    return {colour[:3] for _, colour in image.convert("RGBA").getcolors() if colour[3]}


class EveryCar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A model can have two bodies, such as the Corolla hatchback and sedan
        cls.models = p1.load_cars()[["make", "model", "body_type"]].drop_duplicates()
        cls.pictures = {(make, model, body): pictures.picture(make, model, body)
                        for make, model, body in cls.models.itertuples(index=False)}

    def test_opens_with_the_stated_size(self):
        for car, pic in self.pictures.items():
            with self.subTest(car=car):
                self.assertTrue(pic["src"].startswith(START))
                image = opened(pic)
                image.load()
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.size, (pic["width"], pic["height"]))
                self.assertLessEqual(pic["width"], 86)

    def test_how_many_are_real(self):
        """Goes up when the game gets more pictures: then change the numbers here."""
        models = {f"{make} {model}" for make, model, _ in self.pictures}
        real = {f"{make} {model}" for (make, model, _), pic in self.pictures.items() if not pic["is_shape"]}
        self.assertEqual((len(real), len(models - real)), (156, 168))

    def test_one_picture_never_stands_for_two_bodies(self):
        bodies = {}
        for (make, model, body), pic in self.pictures.items():
            if not pic["is_shape"]:
                bodies.setdefault(f"{make} {model}", []).append(body)
        self.assertEqual({name: found for name, found in bodies.items() if len(found) > 1}, {})
        self.assertTrue(self.pictures["Toyota", "Corolla", "Sedan"]["is_shape"])
        self.assertFalse(self.pictures["Toyota", "Corolla", "Hatchback"]["is_shape"])

    def test_every_real_picture_has_a_credit(self):
        real = {f"{make} {model}" for (make, model, _), pic in self.pictures.items() if not pic["is_shape"]}
        self.assertEqual({credit["name"] for credit in pictures.credits()}, real)

    def test_every_body_type_has_its_own_shape(self):
        bodies = set(self.models["body_type"])
        self.assertEqual(bodies, set(pictures.BODY_NAMES))
        shapes = {pictures.picture("No", "Such car", body)["src"] for body in [*bodies, "Hovercraft"]}
        self.assertEqual(len(shapes), len(bodies) + 1)


class Shapes(unittest.TestCase):
    def test_unknown_body_type(self):
        for body in ["Hovercraft", "", None, float("nan")]:
            pic = pictures.picture("No", "Such car", body)
            self.assertTrue(pic["is_shape"])
            self.assertEqual(pic["alt"], "Shape of a car. We have no picture of this car yet")

    def test_listed_without_a_file(self):
        with mock.patch.dict(pictures.CARS, {"Toyota Hilux": {"slug": "not-there"}}):
            pic = pictures.picture("Toyota", "Hilux", "Bakkie")
            self.assertTrue(pic["is_shape"])
            self.assertNotIn("Toyota Hilux", {credit["name"] for credit in pictures.credits()})

    def test_two_quiet_tones_without_the_outline(self):
        files = sorted(pictures.SHAPES.glob("*.png"))
        names = {body.lower() for body in pictures.BODY_NAMES} | {"car"}
        self.assertEqual({file.stem for file in files}, names)
        for file in files:
            with self.subTest(shape=file.stem), Image.open(file) as image:
                self.assertLessEqual(image.width, 86)
                self.assertEqual(len(colours(image)), 2)
                self.assertFalse(colours(image) & OUTLINES)

    def test_the_real_ones_do_have_the_outline(self):
        """Or the test above looks for the wrong colour."""
        self.assertTrue(colours(opened(pictures.picture("Toyota", "Hilux", "Bakkie"))) & OUTLINES)


class Words(unittest.TestCase):
    def test_alt_text(self):
        for make, model, body, alt in [
                ("Toyota", "Hilux", "Bakkie", "Pixel picture of a Toyota Hilux"),
                ("Isuzu", "D-Max", "Bakkie", "Pixel picture of an Isuzu D-Max"),
                ("MG", "ZS", "Crossover", "Pixel picture of an MG ZS"),
                ("MINI", "Cooper", "Hatchback", "Pixel picture of a MINI Cooper"),
                ("No", "Such car", "Bakkie", "Shape of a bakkie. We have no picture of this car yet"),
                ("No", "Such car", "SUV", "Shape of an SUV. We have no picture of this car yet")]:
            self.assertEqual(pictures.picture(make, model, body)["alt"], alt)

    def test_credits(self):
        credits = pictures.credits()
        names = [credit["name"] for credit in credits]
        self.assertEqual(names, sorted(names, key=str.casefold))
        for credit in credits:
            with self.subTest(car=credit["name"]):
                self.assertEqual(set(credit), {"name", "artist", "license", "licenseUrl", "page"})
                self.assertTrue(credit["artist"] and credit["license"])
                self.assertRegex(credit["page"], r"^https?://")
                # Public domain has no licence to link to
                if credit["license"] != "Public domain":
                    self.assertRegex(credit["licenseUrl"], r"^https?://")

    def test_only_web_links(self):
        self.assertIsNone(pictures.web_link("javascript:alert(1)"))
        self.assertIsNone(pictures.web_link(""))


if __name__ == "__main__":
    unittest.main()
