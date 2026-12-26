# car

## The car picker

It asks 11 questions and shows the five new cars that suit a buyer best, with the reasons and the monthly cost.

- **Install once:** `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r requirements.txt`
- **As a web page:** `.venv/bin/python -m streamlit run src/page.py`, then open http://127.0.0.1:8501. Only your own computer can open it, and it saves no answers. Stop it and start it again after a change in `data/`.
- **In the terminal:** `.venv/bin/python src/p1.py`. It shows the same cars, because both use the same scoring.
- **Tests:** `.venv/bin/python -m unittest discover -s tests`

`data/README.md` explains the data and the model, and `game/README.md` the game that collects picks.
