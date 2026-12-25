"""Run with:  python3 -m unittest discover game/tests"""
import contextlib
import csv
import io
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import pandas as pd

GAME = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(GAME / "tools"), str(GAME.parent / "src")]
import export_picks as export  # noqa: E402
import prepare_data as prep  # noqa: E402

TABLE = """CREATE TABLE picks (time TEXT, player_id TEXT, session_id TEXT, mode TEXT, day INTEGER,
    pair_id TEXT, buyer_id TEXT, car_a TEXT, car_b TEXT, choice TEXT, first_shown TEXT, ms INTEGER,
    content_version TEXT, screen TEXT, round INTEGER)"""
START = datetime(2026, 12, 24, 22, 30, tzinfo=timezone.utc)
CARS = pd.read_csv(prep.DATA / "market_cars_clean.csv", low_memory=False)["car_id"].tolist()


def answer(number, player="ann", **changes):
    """One honest answer. The side changes from pair to pair."""
    row = {"time": (START + timedelta(minutes=number)).isoformat().replace("+00:00", ".000Z"),
           "player_id": player, "session_id": "s", "mode": "endless", "day": None,
           "pair_id": f"p_{number}", "buyer_id": "b03", "car_a": CARS[number],
           "car_b": CARS[number + 500], "choice": "AB"[number % 2], "first_shown": "A", "ms": 9000,
           "content_version": "v", "screen": "game", "round": 3}
    return {**row, **changes}


def enough(player="ann"):
    """Seven honest answers to other pairs, so that the player counts."""
    return [answer(n, player) for n in range(100, 107)]


class ForTraining(unittest.TestCase):
    """data/game_totals.csv goes to a public place, so it must not say who picked or when."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name, value in [("TOTALS", self.folder / "totals.csv"), ("COPIES", self.folder)]:
            patch = mock.patch.object(export, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def copy(self, name, answers):
        with contextlib.closing(sqlite3.connect(self.folder / name)) as connection, connection:
            connection.execute(TABLE)
            connection.executemany(f"INSERT INTO picks VALUES ({', '.join('?' * 15)})",
                                   [list(a.values()) for a in answers])

    def train(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(export.main(["--train"]), 0)
        with open(export.TOTALS, newline="") as f:
            return list(csv.DictReader(f)), printed.getvalue()

    def test_totals_per_pair_whichever_side_a_car_was_on(self):
        turned = answer(0, player="ben", car_a=CARS[500], car_b=CARS[0], choice="B")      # the same car as ann
        self.copy("padkos-20261225-100000.sqlite",
                  [answer(0), turned, answer(0, player="cat", choice="B"), *enough(), *enough("ben"), *enough("cat")])
        rows, _ = self.train()
        self.assertEqual(list(rows[0]), ["buyer_id", "car_a", "car_b", "a_picks", "b_picks"])
        row = next(row for row in rows if {row["car_a"], row["car_b"]} == {CARS[0], CARS[500]})
        chosen = {row["car_a"]: row["a_picks"], row["car_b"]: row["b_picks"]}
        self.assertEqual(chosen, {CARS[0]: "2", CARS[500]: "1"})
        self.assertLess(row["car_a"], row["car_b"])

    def test_takes_the_newest_copy_and_warns_if_it_has_fewer_picks(self):
        self.copy("padkos-20261225-100000.sqlite", enough() + enough("ben"))
        _, printed = self.train()
        self.assertNotIn("Careful", printed)
        self.copy("padkos-20261226-100000.sqlite", enough())
        rows, printed = self.train()
        self.assertEqual(sum(int(row["a_picks"]) + int(row["b_picks"]) for row in rows), 7)
        self.assertIn("Careful", printed)

    def test_the_real_file_only_has_totals(self):
        with open(prep.GAME_TOTALS, newline="") as f:
            self.assertEqual(next(csv.reader(f)), export.TOTAL_COLUMNS)

    def test_without_a_copy_it_says_what_to_do(self):
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed), self.assertRaises(SystemExit):
            export.main(["--train"])
        self.assertIn("backup_picks.py", printed.getvalue())


class Export(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db, self.out = Path(folder.name) / "game.sqlite", Path(folder.name) / "out" / "picks.csv"

    def run_export(self, answers, **options):
        """The rows of the CSV (None if there is no file), and what was printed."""
        with contextlib.closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(TABLE)
            connection.executemany(
                f"INSERT INTO picks VALUES ({', '.join('?' * 15)})", [list(a.values()) for a in answers])
        code, printed = self.main(**options)
        self.assertEqual(code, 0)
        if not self.out.exists():
            return None, printed
        with open(self.out, newline="") as f:
            return list(csv.DictReader(f)), printed

    def main(self, out=None, details=None):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            code = export.main(["--db", str(self.db), "--out", str(out or self.out)]
                               + (["--details", str(details)] if details else []))
        return code, printed.getvalue()

    def test_columns_are_those_of_the_real_picks(self):
        rows, _ = self.run_export(enough())
        self.assertEqual(list(rows[0]), list(pd.read_csv(prep.DATA / "picks.csv", nrows=1).columns))

    def test_a_pick_keeps_its_cars_and_winner_and_hides_the_player(self):
        rows, _ = self.run_export([answer(1), *enough()])
        self.assertRegex(rows[0].pop("picker"), r"^G-[0-9a-f]{8}$")
        self.assertEqual(rows[0], {"time": "2026-12-25T00:31:00", "buyer_id": "b03", "car_a": CARS[1],
                                   "car_b": CARS[501], "winner": "B", "screen": "game"})

    def test_skips_fast_picks_and_old_cars_are_left_out(self):
        rows, printed = self.run_export([
            answer(0), answer(1, choice="skip"), answer(2, ms=1499), answer(3, ms=1500),
            answer(4, ms=None), answer(5, car_a="no-such-car"), answer(6, buyer_id="b99"), *enough()])
        self.assertEqual([row["car_a"] for row in rows[:-7]], [CARS[0], CARS[3]])
        for line in ["skipped: 1", "too fast: 2", "car or buyer gone: 2"]:
            self.assertIn(line, printed)

    def test_only_the_first_answer_to_a_pair_counts(self):
        turned = answer(0, car_a=CARS[500], car_b=CARS[0], time=answer(9)["time"])
        after_skip = answer(1, time=answer(8)["time"])
        rows, printed = self.run_export([answer(0), turned, answer(1, choice="skip"), after_skip,
                                         answer(0, player="ben"), *enough(), *enough("ben")])
        self.assertEqual(len(rows), 2 + 14)
        self.assertIn("answered before: 2", printed)

    def test_players_who_are_not_trying_are_left_out(self):
        rows, printed = self.run_export([answer(n, ms=400 if n < 5 else 9000) for n in range(8)]
                                        + enough("ben"))
        self.assertEqual({row["picker"] for row in rows}, {export.picker("ben")})
        self.assertIn("not trying: 8", printed)

    def test_players_with_fewer_than_seven_picks_are_left_out(self):
        six_and_a_skip = [*enough("ben")[:6], answer(0, player="ben", choice="skip")]
        rows, printed = self.run_export(enough() + six_and_a_skip)
        self.assertEqual({row["picker"] for row in rows}, {export.picker("ann")})
        self.assertIn("too few picks: 7", printed)

    def test_one_side_is_judged_from_14_picks(self):
        def first_shown(player, count):
            return [answer(n, player=player, first_shown="AB"[n % 2]) for n in range(count)]
        rows, _ = self.run_export(first_shown("ann", 13) + first_shown("ben", 14))
        self.assertEqual({row["picker"] for row in rows}, {export.picker("ann")})

    def test_details_are_the_same_picks_with_more_columns(self):
        details = self.db.parent / "details.csv"
        rows, _ = self.run_export([answer(0, ms=100), *enough()], details=details)
        with open(details, newline="") as f:
            more = list(csv.DictReader(f))
        self.assertEqual([{name: row[name] for name in export.COLUMNS} for row in more], rows)
        self.assertEqual([more[0][name] for name in export.DETAILS], ["3", "endless", "A", "9000", "v"])

    def test_an_older_database_without_round(self):
        self.run_export(enough())
        with contextlib.closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("ALTER TABLE picks DROP COLUMN round")
        details = self.db.parent / "details.csv"
        self.assertEqual(self.main(details=details)[0], 0)
        self.assertTrue(pd.read_csv(details)["round"].isna().all())

    def test_players_who_always_take_one_side_are_left_out(self):
        same_side = [answer(n, player="first", first_shown="AB"[n % 2]) for n in range(20)]
        other_side = [answer(n, player="second", first_shown="BA"[n % 2]) for n in range(20)]
        # Always car A, but the screen showed it on either side: that is an honest answer
        always_a = [answer(n, player="ann", choice="A", first_shown="AB"[n % 2]) for n in range(20)]
        rows, printed = self.run_export(same_side + other_side + always_a)
        self.assertEqual({row["picker"] for row in rows}, {export.picker("ann")})
        self.assertIn("always one side: 40", printed)

    def test_one_player_has_a_limit(self):
        rows, printed = self.run_export([answer(n) for n in range(export.MOST_PER_PLAYER + 10)])
        self.assertEqual(len(rows), export.MOST_PER_PLAYER)
        self.assertEqual(rows[-1]["car_a"], CARS[export.MOST_PER_PLAYER - 1])
        self.assertIn("over the limit: 10", printed)

    def test_no_database_no_table_or_no_picks(self):
        code, printed = self.main()
        self.assertEqual(code, 0)
        self.assertIn("No picks", printed)
        self.assertFalse(self.db.exists())
        sqlite3.connect(self.db).close()
        self.assertIn("No picks", self.main()[1])
        rows, printed = self.run_export([])
        self.assertIsNone(rows)
        self.assertIn("No picks", printed)

    def test_never_writes_in_data(self):
        before = (prep.DATA / "picks.csv").read_bytes()
        link = self.db.parent / "link.csv"
        link.symlink_to(prep.DATA / "picks.csv")
        for out in [prep.DATA / "picks.csv", prep.DATA / "new.csv",
                    prep.ROOT / "game" / ".." / "data" / "picks.csv", link]:
            self.assertEqual(self.main(out)[0], 2)
            self.assertEqual(self.main(details=out)[0], 2)
        self.assertEqual((prep.DATA / "picks.csv").read_bytes(), before)
        self.assertFalse((prep.DATA / "new.csv").exists())

    def test_prepare_data_accepts_the_picks(self):
        self.run_export([answer(n) for n in range(10)])
        cars = pd.read_csv(prep.DATA / "market_cars_clean.csv", low_memory=False)
        marks = prep.make_marks(cars, pd.read_csv(prep.DATA / "cars_clean.csv"))
        pairs = prep.make_training_pairs(pd.read_csv(self.out), cars, marks,
                                         pd.read_csv(prep.DATA / "buyers.csv"), prep.load_provinces())
        self.assertEqual(pairs["a_won"].tolist(), [1, 0] * 5)
        self.assertEqual(pairs["car_a"].tolist(), CARS[:10])
        self.assertEqual(pairs["screen"].unique().tolist(), ["game"])


if __name__ == "__main__":
    unittest.main()
