# Car recommender

A dependency-free, item-based collaborative-filtering baseline that learns from
users' 1-to-5 car ratings. It predicts which unrated cars each user may like,
using the ratings of users with similar preferences. For a new user, it falls
back to the most popular cars.

## Run

From the repository root, use Python 3.9 or newer:

```sh
python -m car_recommender --user alex
```

By default, the command reads `data/cars.csv` and `data/ratings.csv`. Pass
`--cars` and `--ratings` to use other CSV files, and `--limit` to change the
number of results:

```sh
python -m car_recommender --cars path/to/cars.csv \
  --ratings path/to/ratings.csv --user alex --limit 3
```

The car catalog must contain `car_id,make,model,year,price,body_type,fuel_economy_mpg`.
The ratings file must contain `user_id,car_id,rating`, with each rating between
1 and 5. Car IDs must be unique, and every rating must refer to a car in the
catalog. Each user may rate a car only once. Add users' ratings to the ratings
CSV to personalize future recommendations; unrated cars are not recommended.

## Test

```sh
python -m unittest discover -s tests -v
```
