import csv
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple


@dataclass(frozen=True)
class Car:
    car_id: str
    make: str
    model: str
    year: int
    price: float
    body_type: str
    fuel_economy_mpg: float


@dataclass(frozen=True)
class Recommendation:
    car: Car
    predicted_rating: float


def _read_csv(path: Path, required_columns: Iterable[str]) -> List[dict]:
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        missing = set(required_columns) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: missing required columns: {', '.join(sorted(missing))}")
        return list(reader)


def load_csv_data(cars_path: str, ratings_path: str) -> Tuple[List[Car], List[Tuple[str, str, float]]]:
    """Load cars and user ratings from CSV files, validating their required fields."""
    car_rows = _read_csv(
        Path(cars_path),
        ("car_id", "make", "model", "year", "price", "body_type", "fuel_economy_mpg"),
    )
    cars = []
    seen_car_ids = set()
    for row_number, row in enumerate(car_rows, start=2):
        try:
            car = Car(
                car_id=row["car_id"].strip(),
                make=row["make"].strip(),
                model=row["model"].strip(),
                year=int(row["year"]),
                price=float(row["price"]),
                body_type=row["body_type"].strip(),
                fuel_economy_mpg=float(row["fuel_economy_mpg"]),
            )
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError(f"{cars_path}:{row_number}: invalid car data") from error
        if not car.car_id or not car.make or not car.model or not car.body_type:
            raise ValueError(f"{cars_path}:{row_number}: car fields cannot be empty")
        if car.car_id in seen_car_ids:
            raise ValueError(f"{cars_path}:{row_number}: duplicate car_id {car.car_id!r}")
        if (
            car.year <= 0
            or not math.isfinite(car.price)
            or not math.isfinite(car.fuel_economy_mpg)
            or car.price < 0
            or car.fuel_economy_mpg < 0
        ):
            raise ValueError(f"{cars_path}:{row_number}: invalid numeric car values")
        seen_car_ids.add(car.car_id)
        cars.append(car)
    if not cars:
        raise ValueError(f"{cars_path}: at least one car is required")

    rating_rows = _read_csv(Path(ratings_path), ("user_id", "car_id", "rating"))
    ratings = []
    seen_ratings = set()
    for row_number, row in enumerate(rating_rows, start=2):
        try:
            user_id = row["user_id"].strip()
            car_id = row["car_id"].strip()
            rating = float(row["rating"])
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError(f"{ratings_path}:{row_number}: invalid rating data") from error
        if not user_id or not car_id:
            raise ValueError(f"{ratings_path}:{row_number}: user_id and car_id cannot be empty")
        if not math.isfinite(rating) or not 1 <= rating <= 5:
            raise ValueError(f"{ratings_path}:{row_number}: rating must be between 1 and 5")
        if car_id not in seen_car_ids:
            raise ValueError(f"{ratings_path}:{row_number}: unknown car_id {car_id!r}")
        key = (user_id, car_id)
        if key in seen_ratings:
            raise ValueError(f"{ratings_path}:{row_number}: duplicate rating for {user_id!r}, {car_id!r}")
        seen_ratings.add(key)
        ratings.append((user_id, car_id, rating))
    if not ratings:
        raise ValueError(f"{ratings_path}: at least one rating is required")
    return cars, ratings


class CarRecommender:
    """Item-based collaborative filtering over explicit 1-to-5 user ratings."""

    def __init__(self, cars: Iterable[Car], ratings: Iterable[Tuple[str, str, float]]):
        self.cars: Dict[str, Car] = {car.car_id: car for car in cars}
        self.user_ratings = defaultdict(dict)
        self.item_ratings = defaultdict(dict)

        if not self.cars:
            raise ValueError("at least one car is required")
        for user_id, car_id, rating in ratings:
            if car_id not in self.cars:
                raise ValueError(f"rating references unknown car_id {car_id!r}")
            if not math.isfinite(rating) or not 1 <= rating <= 5:
                raise ValueError("ratings must be between 1 and 5")
            if car_id in self.user_ratings[user_id]:
                raise ValueError(f"duplicate rating for {user_id!r}, {car_id!r}")
            self.user_ratings[user_id][car_id] = rating
            self.item_ratings[car_id][user_id] = rating
        if not self.item_ratings:
            raise ValueError("at least one rating is required")

        self.user_means = {
            user_id: sum(values.values()) / len(values)
            for user_id, values in self.user_ratings.items()
        }
        self.item_means = {
            car_id: sum(values.values()) / len(values)
            for car_id, values in self.item_ratings.items()
        }
        self.global_mean = sum(self.item_means.values()) / len(self.item_means)
        self.similarities = self._fit_similarities()

    def _fit_similarities(self) -> Dict[Tuple[str, str], float]:
        similarities = {}
        car_ids = list(self.cars)
        for index, first_id in enumerate(car_ids):
            first_ratings = self.item_ratings[first_id]
            for second_id in car_ids[index + 1 :]:
                second_ratings = self.item_ratings[second_id]
                common_users = first_ratings.keys() & second_ratings.keys()
                if len(common_users) < 2:
                    continue
                first_values = [
                    first_ratings[user] - self.user_means[user] for user in common_users
                ]
                second_values = [
                    second_ratings[user] - self.user_means[user] for user in common_users
                ]
                numerator = sum(a * b for a, b in zip(first_values, second_values))
                denominator = math.sqrt(
                    sum(value * value for value in first_values)
                    * sum(value * value for value in second_values)
                )
                if denominator:
                    similarity = numerator / denominator
                    similarities[(first_id, second_id)] = similarity
                    similarities[(second_id, first_id)] = similarity
        return similarities

    def recommend(self, user_id: str, limit: int = 5) -> List[Recommendation]:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        rated = self.user_ratings.get(user_id, {})
        candidates = []
        for car_id, car in self.cars.items():
            if car_id in rated:
                continue
            weighted_deviations = []
            for rated_car_id, rating in rated.items():
                similarity = self.similarities.get((car_id, rated_car_id), 0.0)
                if similarity > 0:
                    weighted_deviations.append(
                        (similarity, rating - self.user_means[user_id])
                    )
            if weighted_deviations:
                score = self.user_means[user_id] + sum(
                    similarity * deviation
                    for similarity, deviation in weighted_deviations
                ) / sum(similarity for similarity, _ in weighted_deviations)
            else:
                score = self.item_means.get(car_id, self.global_mean)
            candidates.append(
                Recommendation(car=car, predicted_rating=max(1.0, min(5.0, score)))
            )
        candidates.sort(
            key=lambda recommendation: (
                -recommendation.predicted_rating,
                -len(self.item_ratings.get(recommendation.car.car_id, {})),
                recommendation.car.car_id,
            )
        )
        return candidates[:limit]
