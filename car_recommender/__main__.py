import argparse

from .recommender import CarRecommender, load_csv_data


def main() -> None:
    parser = argparse.ArgumentParser(description="Recommend cars from a catalog and user ratings.")
    parser.add_argument("--cars", default="data/cars.csv", help="path to the car catalog CSV")
    parser.add_argument("--ratings", default="data/ratings.csv", help="path to the ratings CSV")
    parser.add_argument("--user", required=True, help="user ID to recommend cars for")
    parser.add_argument("--limit", type=int, default=5, help="maximum recommendations to show")
    args = parser.parse_args()

    try:
        cars, ratings = load_csv_data(args.cars, args.ratings)
        recommendations = CarRecommender(cars, ratings).recommend(args.user, args.limit)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    if not recommendations:
        print("No unrated cars are available to recommend.")
        return
    print(f"Car recommendations for {args.user}:")
    for recommendation in recommendations:
        car = recommendation.car
        print(
            f"{car.make} {car.model} ({car.year}) — "
            f"predicted rating {recommendation.predicted_rating:.2f}/5, "
            f"${car.price:,.0f}, {car.body_type}, {car.fuel_economy_mpg:g} mpg"
        )


if __name__ == "__main__":
    main()
