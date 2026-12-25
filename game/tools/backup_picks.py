"""Copy the picks of the online game to this computer.

Run:  python3 game/tools/backup_picks.py
Needs the `fly` command, logged in. The game goes on meanwhile. Every copy is kept, as
game/server/data/backups/padkos-<date>-<time>.sqlite (git ignores them). To turn one into picks:
      python3 game/tools/export_picks.py --db <that file>
"""
import argparse
import shutil
import sqlite3
import subprocess
import sys
import tomllib
from datetime import datetime
from pathlib import Path

GAME = Path(__file__).resolve().parent.parent
BACKUPS = GAME / "server" / "data" / "backups"


def find_fly():
    """The fly command. Its installer only adds it to the path of new terminals."""
    at_home = Path.home() / ".fly" / "bin" / "fly"
    return shutil.which("fly") or shutil.which("flyctl") or (str(at_home) if at_home.exists() else None)


def check(file):
    """How many picks and players are in a copy. Stops if the copy is damaged."""
    connection = sqlite3.connect(f"{Path(file).resolve().as_uri()}?mode=ro", uri=True)
    try:
        state = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if state != "ok":
            raise sqlite3.DatabaseError(state)
        return connection.execute("SELECT COUNT(*), COUNT(DISTINCT player_id) FROM picks").fetchone()
    finally:
        connection.close()


def backup(fly, app, folder=BACKUPS):
    """Returns the new copy, its picks and players, and how many picks the copy before it had (None if there is none)."""
    folder.mkdir(parents=True, exist_ok=True)
    earlier = sorted(folder.glob("padkos-*.sqlite"))
    new = folder / f"padkos-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    there = "/data/backup.sqlite"
    subprocess.run([fly, "ssh", "console", "--app", app, "--command",
                    f"node /game/server/backup.mjs /data/padkos.sqlite {there}"], check=True)
    subprocess.run([fly, "ssh", "sftp", "get", there, str(new), "--app", app], check=True)
    try:
        picks, players = check(new)
    except sqlite3.Error:
        new.rename(new.with_suffix(".damaged"))
        raise
    return new, picks, players, check(earlier[-1])[0] if earlier else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", help="the name on Fly.io, if it isn't the one in fly.toml")
    args = parser.parse_args()
    fly = find_fly()
    if not fly:
        sys.exit("The fly command isn't installed. See 'Put it online' in game/README.md.")
    app = args.app or tomllib.loads((GAME / "fly.toml").read_text(encoding="utf-8"))["app"]
    try:
        file, picks, players, before = backup(fly, app)
    except subprocess.CalledProcessError as error:
        sys.exit(f"No copy made: fly stopped with code {error.returncode}. Its message is above.")
    except sqlite3.Error as error:
        sys.exit(f"The copy is damaged ({error}). Earlier copies are untouched. Try again.")
    print(f"{picks} picks from {players} players, saved in {file}")
    if before is not None and picks < before:
        print(f"Careful: the copy before this one had more picks ({before}). Keep that one, and find out why.")


if __name__ == "__main__":
    main()
