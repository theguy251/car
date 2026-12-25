# Padkos

A browser game that collects picks for the car recommender. You choose which of two cars suits a buyer,
then guess whether more or fewer players chose one of them. Right guesses drive you up the N1 to Musina.
[SPEC.md](SPEC.md) has the rules, the API and what gets saved. [ART.md](ART.md) has the look.

## Play it on this computer

Needs Node 24, and nothing to install:

    node game/server/index.mjs        then open http://localhost:4173

Picks are saved in `game/server/data/padkos.sqlite`, which git ignores. Back that file up: it is the only copy.

## Use the picks for training

From the `car` folder, about once a week while people play:

    python3 game/tools/backup_picks.py                    copy the picks of the online game to this computer
    python3 game/tools/export_picks.py --train            add them up in data/game_totals.csv
    python3 src/train.py                                  learn from them, if they don't make the model worse
    python3 game/tools/build_content.py --keep <the copy>     new pairs from the new model

Then run the tests, and deploy (see below) to put the new pairs online. `--keep` leaves today's daily as it is.

- **The game counts for less than the experts.** `src/train.py` counts one pair as at most 12 picks, and the whole
  game as at most 25% of the experts' picks. The score is about the experts' picks only. If the game makes it
  clearly worse, `train.py` says so and leaves the game out.
- **Don't paste game picks into `data/picks.csv`.** There they would count in full.
- **`data/game_totals.csv` has no players in it,** only how many people chose each car of a pair, because the
  repository is public. Without `--train`, `export_picks.py` writes one row per pick, with a code for the player, to
  `game/server/data/game_picks.csv`. Keep that one off GitHub: git ignores it.
- **New buyers** go in `data/buyers.csv`. Give each at least six models to choose from, and don't let the description
  give the answer away ("with a bakkie full of hives").

## Put it online

`fly.toml` and `Dockerfile` are ready for [Fly.io](https://fly.io), with the server in London: Fly closes Johannesburg in
2027. Once: install `fly`
(`curl -L https://fly.io/install.sh | sh`) and log in (`fly auth login`). Then, from the `game` folder:

    fly apps create padkos                                                  only the first time
    fly secrets set --stage OWNER_NAME="..." OWNER_EMAIL="..."              only the first time; shown on /privacy.html
    fly deploy --ha=false                                                   the first time, and after every change

- If the name padkos is taken, change `app` and `PUBLIC_URL` in `fly.toml`.
- **One machine only** (`--ha=false`, and never `fly scale count 2`): the picks are on the disk of that machine.
- After the first deploy, check on a phone that the game opens and saves a pick, and run a backup.
- Other hosts: Node 24 as one process, with a disk that is kept. The settings are at the top of `server/index.mjs`. Look up
  how the host passes on the visitor's address, for `TRUST_PROXY`.

Copy the picks to this computer, at least every week while people play:

    python3 game/tools/backup_picks.py

Fly also keeps a copy of the disk for each of the last 30 days, but says not to count on those alone.

## Cars and photographs

A car only takes part if it has a photograph we may use. To add one: find a photo with a free licence, make the
sprite with `game/tools/pixelate.py`, add its credit to a `game/content/cars-*.json`, then run
`python3 game/tools/merge_pictures.py` and `python3 game/tools/build_content.py`.

Under `_missing` in those files is which cars are left out, and why. The ones people will miss are the Volkswagen Polo Vivo,
Toyota Vitz and Toyota Rumion: no free photo shows today's face. Take one yourself, from the front corner and a few
steps back, and put it on Wikimedia Commons first, so that it has a page and a licence like the others.

## Tests

    cd game && node --test tests/*.mjs
    python3 -m pytest game/tests

## Before it goes public

- **Permission for the car data.** Prices and specs come from TopAuto, which credits duoporta, a company that
  sells car data. See "Before publishing" in `data/README.md`. A credit in the game is not permission.
- **Patient bots** can still sway the crowd and the picks. The limits above keep the harm to the model small.
- **Try it on real phones**, also Safari: so far it has only been tested in Chromium.
