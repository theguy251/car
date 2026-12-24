# Padkos

A browser game that collects picks for the car recommender. You choose which of two cars suits a buyer,
then guess whether more or fewer players chose one of them. Right guesses drive you up the N1 to Musina.
[SPEC.md](SPEC.md) has the rules, the API and what gets saved. [ART.md](ART.md) has the look.

## Play it on this computer

Needs Node 24, and nothing to install:

    node game/server/index.mjs        then open http://localhost:4173

Picks are saved in `game/server/data/padkos.sqlite`, which git ignores. Back that file up: it is the only copy.

## Use the picks for training

    python3 game/tools/export_picks.py

This writes `game/server/data/game_picks.csv` in the same format as `data/picks.csv`, without careless
players. **Don't paste it into `data/picks.csv` yet.** `src/train.py` counts every pick equally, so a few
thousand public picks would drown EJ's and CJ's. First give `train.py` weights: at most 12 picks' worth per
pair, and at most 25% of the experts' weight for the whole game. Judge the model on expert picks only, and
keep a retrained model only if that score doesn't drop.

After every retrain, make new pairs from the new model: `python3 game/tools/build_content.py`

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
- **Hosting** that runs Node 24 as one process with a disk that is kept and backed up. Set `PUBLIC_URL`, `HTTPS=1`, and
  `TRUST_PROXY=1` if there is exactly one proxy in front of it.
- **A privacy notice.** The game stores a random player id in a cookie, and the picks. No names or IP addresses.
- **Patient bots** can still sway the crowd and the picks. The weights above limit the harm to the model.
- **Try it on real phones**, also Safari: so far it has only been tested in Chromium.
