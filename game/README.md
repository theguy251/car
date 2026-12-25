# Padkos

A browser game that collects picks for the car recommender. You choose which of two cars suits a buyer,
then guess whether more or fewer players chose one of them. Right guesses drive you up the N1 to Musina.
[SPEC.md](SPEC.md) has the rules, the API and what gets saved. [ART.md](ART.md) has the look.

## Play it on this computer

Needs Node 24, and nothing to install:

    node game/server/index.mjs        then open http://localhost:4173

Picks are saved in `game/server/data/padkos.sqlite`, which git ignores. Back that file up: it is the only copy.

## Use the picks for training

    python3 game/tools/export_picks.py                    the picks made on this computer
    python3 game/tools/export_picks.py --db <a backup>    the picks of the online game, see below

This writes `game/server/data/game_picks.csv` in the same format as `data/picks.csv`, without careless
players. **Don't paste it into `data/picks.csv` yet.** `src/train.py` counts every pick equally, so a few
thousand public picks would drown EJ's and CJ's. First give `train.py` weights: at most 12 picks' worth per
pair, and at most 25% of the experts' weight for the whole game. Judge the model on expert picks only, and
keep a retrained model only if that score doesn't drop.

After every retrain, make new pairs from the new model: `python3 game/tools/build_content.py`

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
- **Patient bots** can still sway the crowd and the picks. The weights above limit the harm to the model.
- **Try it on real phones**, also Safari: so far it has only been tested in Chromium.
