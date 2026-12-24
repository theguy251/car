"""Turn the picks from the game into a CSV like data/picks.csv, without the ones we can't trust.

Run:  python3 game/tools/export_picks.py
      python3 game/tools/export_picks.py --db other.sqlite --out other.csv
      python3 game/tools/export_picks.py --details details.csv     also the round, mode, time taken...
Reads the database and never changes it. Writes game/server/data/game_picks.csv, and refuses to
write in data/: whether these picks join the real ones is for a person to decide.

What is left out, in this order:
  answered before    only a player's first answer to a pair counts. After it, skipped or not, the
                     game showed what others chose, so a second answer isn't their own any more
  too few picks      players with fewer than 7 picks: too little to tell whether they are trying
  not trying         players with at least 8 answers, more than half of them too fast
  always one side    players with at least 14 picks, 90% or more for the car shown first, or for the
                     one shown second. The order is random, so honest picks hardly ever do that
  skipped            "Can't decide" has no winner
  too fast           under 1.5 seconds, nobody can read two cars. Also if the time isn't known
  car or buyer gone  a car_id or buyer_id that isn't in data/ any more: prepare_data.py would stop
  over the limit     a player's first 150 picks count, so one keen player can't outvote the rest

These rules only catch careless players. A patient bot, which waits long enough and mixes its answers,
CAN'T be caught here. So limit what the game can do to the model when training on this file:
  - each pair gets the weight of at most 12 picks, however many people judged it
  - the whole game gets at most 25% of the weight of the experts' picks (data/picks.csv)
  - choose C and measure the accuracy on the experts' picks only, never on the game's
src/train.py doesn't do this yet: it counts every pick equally.
"""
import argparse
import csv
import hashlib
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

GAME = Path(__file__).resolve().parent.parent
DATA = GAME.parent / "data"
DB = GAME / "server" / "data" / "padkos.sqlite"
OUTPUT = GAME / "server" / "data" / "game_picks.csv"

# The same as in src/make_picks.py
COLUMNS = ["time", "picker", "buyer_id", "car_a", "car_b", "winner", "screen"]
DETAILS = ["round", "mode", "first_shown", "ms", "content_version"]
SCREEN = "game"
SOUTH_AFRICA = timezone(timedelta(hours=2))

TOO_FAST_MS = 1500
TRYING_FROM, MOSTLY_FAST = 8, 0.5
SIDES_FROM, ONE_SIDE = 14, 0.9
FEWEST_PICKS = 7
MOST_PER_PLAYER = 150


def read_picks(db):
    """Every row of the table picks, oldest first. Empty if there is no table yet."""
    if not Path(db).is_file():
        return []
    connection = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        has_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'picks'").fetchone()
        if not has_table:
            return []
        return [dict(row) for row in connection.execute("SELECT * FROM picks ORDER BY time, rowid")]
    finally:
        connection.close()


def known_ids(data=DATA):
    """The car_ids and buyer_ids that prepare_data.py can look up."""
    def column(file, name):
        with open(data / file, newline="", encoding="utf-8") as f:
            return {row[name] for row in csv.DictReader(f)}
    cars = column("cars_clean.csv", "car_id") | column("market_cars_clean.csv", "car_id")
    return cars, column("buyers.csv", "buyer_id")


def too_fast(pick):
    return pick["ms"] is None or pick["ms"] < TOO_FAST_MS


def not_trying(answers):
    return len(answers) >= TRYING_FROM and sum(map(too_fast, answers)) > MOSTLY_FAST * len(answers)


def always_one_side(answers):
    picks = [a for a in answers if a["choice"] in ("A", "B") and a["first_shown"] in ("A", "B")]
    first = sum(pick["choice"] == pick["first_shown"] for pick in picks)
    return len(picks) >= SIDES_FROM and max(first, len(picks) - first) >= ONE_SIDE * len(picks)


def choose_picks(picks, cars, buyers):
    """The picks to keep, and how many were left out for each reason."""
    left_out = Counter()
    players, seen = defaultdict(list), set()
    for pick in picks:
        # The buyer and the two cars, not pair_id: a new version may show the same cars the other way round
        pair = (pick["player_id"], pick["buyer_id"], frozenset([pick["car_a"], pick["car_b"]]))
        if pair in seen:
            left_out["answered before"] += 1
        else:
            seen.add(pair)
            players[pick["player_id"]].append(pick)

    kept = []
    for answers in players.values():
        if sum(answer["choice"] in ("A", "B") for answer in answers) < FEWEST_PICKS:
            left_out["too few picks"] += len(answers)
            continue
        if not_trying(answers):
            left_out["not trying"] += len(answers)
            continue
        if always_one_side(answers):
            left_out["always one side"] += len(answers)
            continue
        good = []
        for pick in answers:
            if pick["choice"] not in ("A", "B"):
                left_out["skipped"] += 1
            elif too_fast(pick):
                left_out["too fast"] += 1
            elif not {pick["car_a"], pick["car_b"]} <= cars or pick["buyer_id"] not in buyers:
                left_out["car or buyer gone"] += 1
            else:
                good.append(pick)
        left_out["over the limit"] += len(good[MOST_PER_PLAYER:])
        kept += good[:MOST_PER_PLAYER]
    return sorted(kept, key=lambda pick: pick["time"]), +left_out


def local_time(text):
    """South African time without a zone, as in data/picks.csv."""
    time = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if time.tzinfo:
        time = time.astimezone(SOUTH_AFRICA).replace(tzinfo=None)
    return time.isoformat(timespec="seconds")


def picker(player_id):
    """A short code, so the file can't be linked back to a player's cookie."""
    return "G-" + hashlib.sha256(player_id.encode()).hexdigest()[:8]


def to_row(pick):
    return [local_time(pick["time"]), picker(pick["player_id"]), pick["buyer_id"], pick["car_a"],
            pick["car_b"], pick["choice"], SCREEN]


def write_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)


def is_project_data(path):
    """True for data/picks.csv and everything else in data/, also through a link."""
    return Path(path).resolve().is_relative_to(DATA.resolve())


def main(arguments=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=DB)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--details", type=Path, help="also write the same picks with " + ", ".join(DETAILS))
    options = parser.parse_args(arguments)
    if options.details and options.details.resolve() == options.out.resolve():
        parser.error("--details and --out can't be the same file")
    if any(is_project_data(path) for path in [options.out, options.details] if path):
        print("Refused: this script never writes in data/. Choose another file.", file=sys.stderr)
        return 2

    picks = read_picks(options.db)
    if not picks:
        print(f"No picks in {options.db} yet, so nothing was written.")
        return 0
    kept, left_out = choose_picks(picks, *known_ids())
    write_csv(options.out, COLUMNS, map(to_row, kept))
    if options.details:
        # An older database has no round, and then it stays blank
        write_csv(options.details, COLUMNS + DETAILS,
                  [to_row(pick) + [pick.get(name) for name in DETAILS] for pick in kept])

    players = len({pick["player_id"] for pick in kept})
    print(f"Saved {len(kept)} of {len(picks)} answers, from {players} players, to {options.out}")
    for reason, count in left_out.most_common():
        print(f"  left out, {reason}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
