import csv
import tempfile
import unittest
from pathlib import Path

from car_recommender import Car, CarRecommender, load_csv_data


def make_car(car_id):
    return Car(car_id, "Make", car_id, 2024, 25000, "Sedan", 30)


class CarRecommenderTests(unittest.TestCase):
    def setUp(self):
        self.cars = [make_car(car_id) for car_id in ("liked", "similar", "disliked", "new")]
        self.ratings = [
            ("u1", "liked", 5),
            ("u1", "disliked", 1),
            ("u2", "liked", 5),
            ("u2", "similar", 4),
            ("u2", "disliked", 1),
            ("u3", "liked", 4),
            ("u3", "similar", 5),
            ("u3", "disliked", 2),
        ]
        self.model = CarRecommender(self.cars, self.ratings)

    def test_recommends_similar_unrated_cars_and_excludes_rated_cars(self):
        recommendations = self.model.recommend("u1")

        self.assertEqual([item.car.car_id for item in recommendations], ["similar", "new"])
        self.assertNotIn("liked", [item.car.car_id for item in recommendations])
        self.assertGreater(recommendations[0].predicted_rating, 4)

    def test_new_user_gets_popular_cars(self):
        recommendations = self.model.recommend("new-user", limit=2)

        self.assertEqual([item.car.car_id for item in recommendations], ["liked", "similar"])

    def test_rejects_invalid_limit(self):
        with self.assertRaisesRegex(ValueError, "at least 1"):
            self.model.recommend("u1", limit=0)

    def test_loads_csv_and_rejects_unknown_car_references(self):
        with tempfile.TemporaryDirectory() as directory:
            cars_path = Path(directory) / "cars.csv"
            ratings_path = Path(directory) / "ratings.csv"
            with cars_path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(("car_id", "make", "model", "year", "price", "body_type", "fuel_economy_mpg"))
                writer.writerow(("c1", "Make", "Model", "2024", "25000", "Sedan", "30"))
            with ratings_path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(("user_id", "car_id", "rating"))
                writer.writerow(("u1", "missing", "5"))

            with self.assertRaisesRegex(ValueError, "unknown car_id"):
                load_csv_data(str(cars_path), str(ratings_path))

    def test_rejects_duplicate_ratings(self):
        with self.assertRaisesRegex(ValueError, "duplicate rating"):
            CarRecommender(self.cars, self.ratings + [("u1", "liked", 3)])


if __name__ == "__main__":
    unittest.main()
