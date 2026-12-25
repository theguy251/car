"""The copy of the online picks: complete while the game writes, checked, and never over an earlier one."""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

GAME = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GAME / "tools"))
import backup_picks

# Stands in for the fly command: "the machine" is a folder on this computer.
FAKE_FLY = """#!/bin/sh
[ -n "$BROKEN" ] && exit 3
case "$2" in
  console) $(echo "$6" | sed "s#/game/#{game}/#; s#/data/#{data}/#g") ;;
  sftp) if [ -n "$HALF" ]; then head -c 6000 "{data}/backup.sqlite" > "$5"; else cp "{data}/backup.sqlite" "$5"; fi ;;
esac
"""


class Backup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.data = self.folder / "data"
        self.data.mkdir()
        self.fly = self.folder / "fly"
        self.fly.write_text(FAKE_FLY.format(game=GAME, data=self.data))
        self.fly.chmod(0o755)
        self.copies = self.folder / "copies"
        # the game has the database open, and its newest picks are only in the -wal file
        self.db = sqlite3.connect(self.data / "padkos.sqlite", isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("CREATE TABLE picks (id INTEGER PRIMARY KEY, player_id TEXT, filler TEXT)")
        self.add(40)

    def add(self, picks):
        self.db.executemany("INSERT INTO picks (player_id, filler) VALUES (?, ?)", [(f"p{i % 4}", "x" * 500) for i in range(picks)])

    def run_main(self, **env):
        out = io.StringIO()
        with (mock.patch.object(backup_picks, "find_fly", lambda: str(self.fly)), mock.patch.object(sys, "argv", ["backup_picks.py"]),
              mock.patch.object(backup_picks.backup, "__defaults__", (self.copies,)), mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out)):
            backup_picks.main()
        return out.getvalue()

    def test_a_copy_has_every_pick_and_the_earlier_copy_stays(self):
        self.assertTrue((self.data / "padkos.sqlite-wal").stat().st_size)
        self.assertIn("40 picks from 4 players", self.run_main())
        self.add(5)
        time.sleep(1.1)  # the name has whole seconds
        said = self.run_main()
        self.assertIn("45 picks", said)
        self.assertNotIn("Careful", said)
        self.assertEqual([backup_picks.check(f)[0] for f in sorted(self.copies.iterdir())], [40, 45])

    def test_fewer_picks_than_last_time_is_said(self):
        self.run_main()
        self.db.execute("DELETE FROM picks WHERE id > 10")
        time.sleep(1.1)
        self.assertIn("had more picks (40)", self.run_main())

    def test_trouble_stops_with_a_clear_message_and_leaves_no_copy_that_looks_good(self):
        with self.assertRaisesRegex(SystemExit, "No copy made"):
            self.run_main(BROKEN="1")
        with self.assertRaisesRegex(SystemExit, "damaged"):
            self.run_main(HALF="1")
        self.assertEqual([f.suffix for f in self.copies.iterdir()], [".damaged"])


if __name__ == "__main__":
    unittest.main()
