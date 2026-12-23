"""Area crime risk: check, choose, test and score, for both crimes in one run (under a minute).

    python3 src/risk_pipeline.py

This replaces running risk_model_finished.ipynb twice. For each crime it:
1. reproduces the notebook's numbers, so we know the starting point is right
2. tries refinements one at a time, each on top of the ones already kept
3. scores the test year once, after everything has been chosen
4. refits on all the years and scores every police district for the next 12 months

THE KEEP-RULE, set before the first run. The more complex model replaces the simpler one only if
    a) its Poisson deviance is lower on the validation years, and
    b) the 95% range of that gain, from resampling whole districts, is entirely above 0.
Otherwise the simpler model stays. If nothing passes, the notebook's model is what ships.
Where a refinement has several possible settings, the one with the lowest validation deviance
is the one put to the rule. That flatters it a little, which is why the test year exists.

Which years do what (read from the data, so newer months move everything along):
- test year: the newest 12 months. Only looked at in step 3.
- validation years: the two 12-month periods before it. Each is predicted by a model trained
  on periods that had already ended when that validation year began.
- everything before July 2020 is dropped, because the hard lockdown changed crime patterns.
- training periods can overlap (years ending each quarter). That repeats information, so the
  usual standard errors would be far too small. All ranges here resample districts instead.

What each model is judged on is RELATIVE risk (1.0 = the average per resident). So every
prediction is scaled to the real national total of its year, for every model alike.

One thing was added after the first look at the validation years (never the test year): the
handling of newly opened stations, see known_counts. Before that, Cosmo City and Makhaza alone
decided which refinements were kept.

Neighbouring districts are not tried: we have no map or coordinates of the districts. Districts
in the same municipality are the closest stand-in, and those are tried.

Reads  data/vehicle_crime_monthly.csv, police_stations.csv, area_theft_training.csv
Writes data/area_risk_carjackings.csv, area_risk_vehicle_thefts.csv, risk_model_report.json
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from lightgbm import LGBMRegressor
from scipy.optimize import minimize_scalar
from scipy.stats import nbinom
from sklearn.metrics import mean_poisson_deviance

from risk import risk_band

DATA = Path(__file__).resolve().parent.parent / "data"
CRIMES = ["carjackings", "vehicle_thefts"]
FIRST_MONTH = pd.Period("2020-07", freq="M")    # the hard lockdown was April to June 2020
SMALL = 5_000                                   # residents: a "small" district
AREA_COLUMNS = ["station_code", "station_name", "province", "metro", "population",
                "relative_risk", "relative_risk_low", "relative_risk_high"]

# The notebook's model, written as settings. Every candidate changes some of these.
NOTEBOOK = {
    "half_life": None,      # None: the last 12 months count equally, older ones not at all
    "K": 3000,              # the population at which we trust a district's own rate by half
    "similar": "metro",     # small districts are pulled towards: metro, province, municipality
    "months_between": 12,   # a training period every 12 months, or every 3 (overlapping)
    "extra": [],            # more features: other_crime, log_density
    "family": "poisson",    # or negative_binomial
    "trees": 0,             # how many small trees correct the result
}

# Each refinement, and the settings it may choose from. Tried in this order, simplest first.
K_VALUES = [300, 1000, 3000, 6000, 12000]
HALF_LIVES = [3, 6, 12, 18, 24, 36]     # a month this many months older counts half as much
REFINEMENTS = {
    "more training periods": [{"months_between": 3}],
    "several years of history": [{"half_life": months, "K": K}
                                 for months in HALF_LIVES for K in K_VALUES],
    "similar = province": [{"similar": "province", "K": K} for K in K_VALUES],
    "similar = municipality": [{"similar": "municipality", "K": K} for K in K_VALUES],
    "other crime's rate": ["other_crime"],
    "population density": ["log_density"],
    "negative binomial": [{"family": "negative_binomial"}],
    "tree correction": [{"trees": n, "months_between": m} for n in [25, 50, 100] for m in [12, 3]],
}


# ---------- 1. Data ----------

def load_data():
    """The districts, and for each crime a table with a row per district, a column per month."""
    stations = pd.read_csv(DATA / "police_stations.csv").rename(
        columns={"name": "station_name", "prov_code": "province"}).set_index("code")
    # The eight metros have letter codes (JHB, CPT); other municipalities have numbers
    stations["metro"] = (~stations["muni_code"].str.contains(r"\d")).astype(int)
    stations["log_density"] = np.log(stations["population"] / stations["area_km2"])
    monthly = pd.read_csv(DATA / "vehicle_crime_monthly.csv")
    monthly["month"] = pd.PeriodIndex.from_fields(year=monthly["year"], month=monthly["month"],
                                                  freq="M")
    months = pd.period_range(monthly["month"].min(), monthly["month"].max(), freq="M")
    if len(months) != monthly["month"].nunique():
        raise ValueError("vehicle_crime_monthly.csv skips a month")
    # Blank where a district did not report, which is not the same as no crime
    counts = {crime: monthly.pivot(index="station_code", columns="month", values=crime)
              .reindex(stations.index) for crime in CRIMES}
    return stations, counts


def newest_month(counts):
    """The last month that nearly every district reported."""
    reported = counts[CRIMES[0]].notna().mean()
    return reported.index[reported > 0.95].max()


# ---------- 2. What we know before a period starts ----------

def smooth_rate(rate, population, similar_rate, K):
    """Pull a small district towards places like it. At K residents, trust both equally."""
    z = population / (population + K)
    return z * rate + (1 - z) * similar_rate


def known_counts(counts, start):
    """The counts before `start`, blank for the months before a new station opened.

    Cosmo City shows 0 crimes until September 2022 and then 16 in one month. Those zeros mean
    "no police station yet", not "safe". The file doesn't say when stations opened, so we infer
    it: a run of zeros from the first month, where 10 or more crimes would have been expected
    from what came later. (By chance, that happens less than once in 20,000 districts.)
    """
    past = {crime: table[[month for month in table.columns if month < start]]
            for crime, table in counts.items()}
    both = sum(table.fillna(0) for table in past.values())
    not_yet = both.cumsum(axis=1) == 0                      # True until the first crime
    months_after = (~not_yet).sum(axis=1)
    crimes = both.sum(axis=1)
    expected_before = not_yet.sum(axis=1) * crimes / months_after.clip(lower=1)
    new = (crimes >= 10) & (expected_before >= 10)
    return {crime: table.mask(not_yet.mul(new, axis=0)) for crime, table in past.items()}


def new_stations(counts, stations, newest):
    """Each inferred new station, and the first month we count for it."""
    known = known_counts(counts, newest + 1)[CRIMES[0]]
    # Other districts have at most blanks that were in the file already
    hidden = known.isna() & counts[CRIMES[0]][known.columns].notna()
    return {stations.at[code, "station_name"]: str(known.columns[row][-1] + 1)
            for code, row in hidden[hidden.any(axis=1)].iterrows()}


def past_risk(past, stations, start, settings):
    """Each district's smoothed relative risk. `past` is one crime, from known_counts."""
    months = [month for month in past.columns if month >= FIRST_MONTH]
    age = np.array([(start - m).n for m in months])       # 1 = the month just before the start
    if settings["half_life"] is None:
        weight = (age <= 12).astype(float)
    else:
        weight = 0.5 ** ((age - 1) / settings["half_life"])
    past, population = past[months], stations["population"]
    reported = past.notna().astype(float)

    # Compare each month with that month's national rate, so a rise or fall everywhere cancels
    national_rate = past.sum() / reported.mul(population, axis=0).sum()
    totals = pd.DataFrame({
        "crimes": (past * weight).sum(axis=1),
        "average": (reported * weight * national_rate).sum(axis=1) * population,
        "people": (reported * weight).sum(axis=1) / 12 * population,    # residents x years seen
    })
    own = (totals["crimes"] / totals["average"]).fillna(0)     # no months seen: 0 with no weight
    return smooth_rate(own, totals["people"], similar_risk(totals, stations, settings),
                       settings["K"])


def similar_risk(totals, stations, settings):
    """The relative risk of places like each district."""
    def group_total(groups):
        return totals.groupby(groups).transform("sum")

    if settings["similar"] == "metro":
        group = group_total(stations["metro"])
        return group["crimes"] / group["average"]
    group = group_total([stations["province"], stations["metro"]])
    risk = group["crimes"] / group["average"]
    if settings["similar"] == "province":
        return risk
    # A municipality can be small too, so it is itself pulled towards its province
    group = group_total(stations["muni_code"])
    return smooth_rate(group["crimes"] / group["average"], group["people"], risk,
                       10 * settings["K"])


def make_features(crime, counts, stations, start, settings):
    """The model's inputs for the 12 months from `start`. Uses nothing from `start` onwards."""
    other = CRIMES[1 - CRIMES.index(crime)]
    past = known_counts(counts, start)
    return pd.DataFrame({
        "this_crime": np.log(past_risk(past[crime], stations, start, settings)),
        "other_crime": np.log(past_risk(past[other], stations, start, settings)),
        "metro": stations["metro"],
        "log_density": stations["log_density"],
        "log_population": np.log(stations["population"]),
    })


def make_rows(crime, counts, stations, end, settings):
    """The features, plus what then happened in the 12 months up to `end`."""
    start = end - 11
    rows = make_features(crime, counts, stations, start, settings)
    seen = known_counts(counts, end + 1)[crime]             # for the answers, not the features
    this_year = seen[pd.period_range(start, end, freq="M")]
    last_year = seen[pd.period_range(start - 12, start - 1, freq="M")]
    rows["crimes"] = this_year.sum(axis=1)
    rows["last_year"] = last_year.sum(axis=1)
    rows["population"] = stations["population"]
    # A district with missing months would look safer than it is, so leave it out. That includes
    # stations that opened during these two years: nobody could have predicted their count.
    rows = rows[this_year.notna().all(axis=1) & last_year.notna().all(axis=1)]
    return rows.assign(expected=rows["population"] * rows["crimes"].sum()
                       / rows["population"].sum())


def training_rows(crime, counts, stations, last_end, settings):
    """All training periods that ended by `last_end` and have a full year of history."""
    first_end = max(FIRST_MONTH, counts[crime].columns.min()) + 23
    ends = pd.period_range(first_end, last_end, freq="M")
    ends = [end for end in ends if (last_end - end).n % settings["months_between"] == 0]
    return pd.concat([make_rows(crime, counts, stations, end, settings) for end in ends])


# ---------- 3. The model ----------

TREE_FEATURES = ["this_crime", "other_crime", "metro", "log_density", "log_population"]


def best_spread(actual, predicted):
    """How much districts differ from their prediction beyond pure chance (0 = not at all).

    This is alpha of the negative binomial: variance = predicted + alpha * predicted^2.
    """
    def misfit(log_alpha):
        n = np.exp(-log_alpha)
        return -nbinom.logpmf(actual, n, n / (n + predicted)).sum()
    return float(np.exp(minimize_scalar(misfit, bounds=(-9, 3), method="bounded").x))


def fit_model(rows, settings):
    """Returns a function that turns features into relative risk (average resident = 1)."""
    columns = ["this_crime"] + settings["extra"]
    X = sm.add_constant(rows[columns])
    offset = np.log(rows["expected"])
    glm = sm.GLM(rows["crimes"], X, family=sm.families.Poisson(), offset=offset).fit()
    if settings["family"] == "negative_binomial":
        alpha = best_spread(rows["crimes"], glm.fittedvalues)
        family = sm.families.NegativeBinomial(alpha=alpha)
        glm = sm.GLM(rows["crimes"], X, family=family, offset=offset).fit()
    trees = None
    if settings["trees"]:
        # As in risk_trees.ipynb: start from the simple model and learn small corrections
        trees = LGBMRegressor(objective="poisson", n_estimators=settings["trees"],
                              learning_rate=0.05, num_leaves=4, min_child_samples=20,
                              random_state=0, n_jobs=4, deterministic=True, force_row_wise=True,
                              verbose=-1)
        trees.fit(rows[TREE_FEATURES], rows["crimes"], init_score=np.log(glm.fittedvalues))

    def relative_risk(features):
        risk = np.exp(glm.params["const"] + features[columns] @ glm.params[columns])
        if trees is not None:
            risk = risk * trees.predict(features[TREE_FEATURES])
        return risk

    relative_risk.weights = glm.params.round(4).to_dict()
    return relative_risk


def scale(risk, population):
    """Make the average resident's risk exactly 1."""
    return risk / np.average(risk, weights=population)


def predict_year(crime, counts, stations, end, settings):
    """Train on what had ended before the year up to `end`, then predict that year."""
    model = fit_model(training_rows(crime, counts, stations, end - 12, settings), settings)
    rows = make_rows(crime, counts, stations, end, settings)
    rows["risk"] = scale(model(rows), rows["population"])
    rows["predicted"] = rows["risk"] * rows["expected"]
    return rows


def same_as_last_year(rows):
    """The rule to beat. Half a crime is added so it never predicts exactly zero."""
    risk = scale((rows["last_year"] + 0.5) / rows["population"], rows["population"])
    return rows.assign(risk=risk, predicted=risk * rows["expected"])


def validate(crime, counts, stations, ends, settings):
    """Predict each validation year with a model that had not seen it. One table for all years."""
    return pd.concat([predict_year(crime, counts, stations, end, settings) for end in ends],
                     keys=ends, names=["period_end", "code"]).reset_index("period_end")


# ---------- 4. Scores ----------

def deviance(rows):
    return mean_poisson_deviance(rows["crimes"], rows["predicted"])


def gain(old, new):
    """How much lower the deviance of `new` is, with a 95% range from resampling districts."""
    each = 2 * (old["predicted"] - new["predicted"]
                + new["crimes"] * np.log(new["predicted"] / old["predicted"]))
    # A district keeps its validation years together, because they are not independent
    districts = each.groupby(level=0).agg(["sum", "size"]).to_numpy()
    rng = np.random.default_rng(0)
    picks = rng.integers(len(districts), size=(2000, len(districts)))
    totals = districts[picks].sum(axis=1)
    low, high = np.percentile(totals[:, 0] / totals[:, 1], [2.5, 97.5])
    return {name: round(float(value), 4)
            for name, value in [("gain", each.mean()), ("low", low), ("high", high)]}


def rank_correlation(rows):
    """1 = the districts are in exactly the right order of risk."""
    return rows["risk"].corr(rows["crimes"] / rows["population"], method="spearman")


def risk_deciles(rows):
    """Ten equal groups from safest to riskiest: does the predicted risk come true?"""
    groups = rows.groupby(pd.qcut(rows["risk"].rank(method="first"), 10, labels=range(1, 11)),
                          observed=True)
    table = groups[["predicted", "crimes", "expected"]].sum()
    return [{"decile": int(decile), "predicted_risk": round(row["predicted"] / row["expected"], 3),
             "actual_risk": round(row["crimes"] / row["expected"], 3)}
            for decile, row in table.iterrows()]


def score(rows):
    """One row of the results table."""
    small = rows["population"] < SMALL
    return {"deviance": round(deviance(rows), 3),
            "small_districts": round(deviance(rows[small]), 3),
            "other_districts": round(deviance(rows[~small]), 3),
            "rank_correlation": round(rank_correlation(rows), 3)}


# ---------- 5. The notebook's numbers ----------

def notebook_baseline(crime):
    """Repeat risk_model_finished.ipynb: its three test scores and its area risk table."""
    table = pd.read_csv(DATA / "area_theft_training.csv").dropna(subset=[crime + "_last_year"])
    parts = []
    for _, year in table.groupby("period_end"):
        people, last = year["population"], year[crime + "_last_year"]
        similar = year.groupby("metro")
        similar = similar[last.name].transform("sum") / similar["population"].transform("sum")
        smoothed = smooth_rate(last / people, people, similar, NOTEBOOK["K"])
        rule = last + 0.5
        parts.append(year.assign(
            expected=people * year[crime].sum() / people.sum(),
            this_crime=np.log(smoothed * people.sum() / last.sum()),
            rule=rule * year[crime].sum() / rule.sum()))
    rows = pd.concat(parts)
    train, test = rows[rows["split"] == "train"], rows[rows["split"] == "test"].copy()
    glm = sm.GLM(train[crime], sm.add_constant(train[["this_crime"]]),
                 family=sm.families.Poisson(), offset=np.log(train["expected"])).fit()
    model = lambda x: np.exp(glm.params["const"] + glm.params["this_crime"] * x)

    scores = {"same_risk_everywhere": test["expected"], "same_as_last_year": test["rule"],
              "notebook_model": test["expected"] * model(test["this_crime"])}
    scores = {name: round(mean_poisson_deviance(test[crime], guess), 2)
              for name, guess in scores.items()}
    scores["weights"] = glm.params.round(4).tolist()

    # Step 8 of the notebook: the test year becomes "last year"
    people = test["population"]
    similar = test.groupby("metro")
    similar = similar[crime].transform("sum") / similar["population"].transform("sum")
    smoothed = smooth_rate(test[crime] / people, people, similar, NOTEBOOK["K"])
    test["relative_risk"] = model(np.log(smoothed * people.sum() / test[crime].sum()))
    return scores, test.set_index("station_code")["relative_risk"].round(3)


# ---------- 6. Choose, test, score ----------

def choose_model(crime, counts, stations, validation_ends):
    """Try each refinement on the validation years and apply the keep-rule."""
    def check(settings):
        return validate(crime, counts, stations, validation_ends, settings)

    chosen, best = NOTEBOOK, check(NOTEBOOK)
    rule = pd.concat([same_as_last_year(year) for _, year in best.groupby("period_end")])
    tried = [{"candidate": "same as last year", "settings": None, **score(rule)},
             {"candidate": "notebook model", "settings": NOTEBOOK, **score(best),
              "against": "same as last year", **gain(rule, best), "kept": "starting point"}]
    against = "notebook model"
    for name, options in REFINEMENTS.items():
        options = [{"extra": chosen["extra"] + [change]} if isinstance(change, str) else change
                   for change in options]
        results = [({**chosen, **change}, check({**chosen, **change})) for change in options]
        settings, rows = min(results, key=lambda result: deviance(result[1]))
        result = gain(best, rows)
        kept = result["gain"] > 0 and result["low"] > 0         # the keep-rule
        tried.append({"candidate": name, "settings": settings, **score(rows),
                      "against": against, **result, "kept": kept})
        if kept:
            chosen, best, against = settings, rows, name
    return chosen, best, tried, gain(rule, best)


def test_every_candidate(crime, counts, stations, end, tried):
    """The one look at the test year. Nothing is chosen after this."""
    results = {}
    for row in tried[1:]:
        results[row["candidate"]] = predict_year(crime, counts, stations, end, row["settings"])
    results["same as last year"] = same_as_last_year(results["notebook model"])
    for row in tried:
        row["test"] = score(results[row["candidate"]])
        if "against" in row:
            row["test"].update(gain(results[row["against"]], results[row["candidate"]]))
    return results


def risk_range(risk, expected, spread):
    """Where next year's real figure should land for 8 in 10 districts (from 10% to 90%).

    It covers both chance and how far districts strayed from their predictions before.
    `expected` is the number of crimes the district would have at the average risk.
    """
    n = 1 / spread
    chance = n / (n + risk * expected)
    low, high = nbinom.ppf(0.1, n, chance) / expected, nbinom.ppf(0.9, n, chance) / expected
    # In a tiny district even one crime is unlikely, so the range could miss the risk itself
    return np.minimum(low, risk), np.maximum(high, risk)


def score_areas(crime, counts, stations, newest, settings, spread):
    """Refit on every period, then score every district for the 12 months after `newest`."""
    model = fit_model(training_rows(crime, counts, stations, newest, settings), settings)
    areas = stations.reset_index(names="station_code")
    risk = model(make_features(crime, counts, stations, newest + 1, settings))
    areas["relative_risk"] = scale(risk, stations["population"]).to_numpy()
    this_year = counts[crime][pd.period_range(newest - 11, newest, freq="M")]
    expected = areas["population"] * this_year.sum().sum() / areas["population"].sum()
    areas["relative_risk_low"], areas["relative_risk_high"] = risk_range(
        areas["relative_risk"], expected, spread)
    areas = areas.sort_values(["relative_risk", "station_code"], ascending=[False, True])
    return areas[AREA_COLUMNS].round(3), model.weights


def movement(notebook, areas):
    """How far the new area scores are from the notebook's."""
    both = areas.set_index("station_code").assign(before=notebook).dropna(subset=["before"])
    both["change"] = both["relative_risk"] - both["before"]
    big = both[both["population"] > 20_000]
    biggest = big.loc[big["change"].abs().sort_values(ascending=False).index[:8]]
    bands = []
    for (province, metro), places in both.groupby(["province", "metro"]):
        before, after = (np.average(places[column], weights=places["population"])
                         for column in ["before", "relative_risk"])
        bands.append({"province": province, "metro": int(metro),
                      "before": round(before, 2), "after": round(after, 2),
                      "band_before": risk_band(before), "band_after": risk_band(after)})
    return {"rank_correlation": round(both["before"].corr(both["relative_risk"],
                                                          method="spearman"), 3),
            "biggest_changes_over_20000_residents":
                biggest[["station_name", "province", "before", "relative_risk"]]
                .to_dict("records"),
            "bands": bands}


def run_crime(crime, counts, stations):
    """All the steps for one crime. Returns the area table and its part of the report."""
    baseline, notebook = notebook_baseline(crime)
    newest = newest_month(counts)
    validation_ends = [newest - 24, newest - 12]

    chosen, best, tried, validation_gain = choose_model(crime, counts, stations, validation_ends)
    spread = best_spread(best["crimes"], best["predicted"])

    results = test_every_candidate(crime, counts, stations, newest, tried)
    final = results[[row["candidate"] for row in tried if row.get("kept")][-1]]
    low, high = risk_range(final["risk"], final["expected"], spread)
    actual = final["crimes"] / final["expected"]
    inside = (actual >= low - 1e-9) & (actual <= high + 1e-9)

    areas, weights = score_areas(crime, counts, stations, newest, chosen, spread)
    return areas, {
        "notebook_check": baseline,
        "validation_years_end": [str(end) for end in validation_ends],
        "test_year_ends": str(newest),
        "stations_that_look_newly_opened": new_stations(counts, stations, newest),
        "candidates": tried,
        "chosen": chosen,
        "chosen_on_validation": {**score(best), "against_same_as_last_year": validation_gain},
        "chosen_on_test": {
            **score(final),
            "against_same_as_last_year": gain(results["same as last year"], final),
            "against_notebook": gain(results["notebook model"], final),
            "risk_deciles": risk_deciles(final),
            "inside_80_percent_range": round(inside.mean(), 3),
            "inside_80_percent_range_small": round(inside[final["population"] < SMALL].mean(), 3)},
        "final_weights": weights,
        "compared_with_notebook": movement(notebook, areas),
    }


def compare_with_files(crime):
    """Do the area scores on disk come from the notebook? Only true before the first run."""
    file = DATA / f"area_risk_{crime}.csv"
    if not file.exists():
        return "no area file yet"
    on_disk = pd.read_csv(file, index_col="station_code")["relative_risk"]
    difference = (on_disk - notebook_baseline(crime)[1]).abs().max()
    return f"largest difference between the area file and the notebook: {difference:.3f}"


def print_report(crime, report):
    print(f"\n=== {crime} ===")
    print("notebook's numbers:", report["notebook_check"])
    rows = [{"candidate": row["candidate"], "validation": row["deviance"],
             "gain": row.get("gain"), "low": row.get("low"), "high": row.get("high"),
             "kept": row.get("kept", ""), "test": row["test"]["deviance"],
             "test_small": row["test"]["small_districts"], "test_gain": row["test"].get("gain"),
             "test_low": row["test"].get("low"), "test_high": row["test"].get("high"),
             "test_rank": row["test"]["rank_correlation"]}
            for row in report["candidates"]]
    print(pd.DataFrame(rows).to_string(index=False, na_rep=""))
    print("chosen:", report["chosen"])
    print("validation gain over same as last year:",
          report["chosen_on_validation"]["against_same_as_last_year"])
    result = report["chosen_on_test"]
    print("test gain over same as last year:", result["against_same_as_last_year"])
    print("test gain over the notebook:     ", result["against_notebook"])
    print(pd.DataFrame(result["risk_deciles"]).to_string(index=False))
    print(f"inside the 80% range: {result['inside_80_percent_range']:.0%}, "
          f"small districts {result['inside_80_percent_range_small']:.0%}")
    moved = report["compared_with_notebook"]
    print("rank correlation with the notebook's area scores:", moved["rank_correlation"])
    print(pd.DataFrame(moved["biggest_changes_over_20000_residents"]).to_string(index=False))
    print(pd.DataFrame(moved["bands"]).to_string(index=False))


def main():
    stations, counts = load_data()
    report = {}
    for crime in CRIMES:
        print(f"{crime}: {compare_with_files(crime)}")
        areas, report[crime] = run_crime(crime, counts, stations)
        areas.to_csv(DATA / f"area_risk_{crime}.csv", index=False)
        print_report(crime, report[crime])
    (DATA / "risk_model_report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
