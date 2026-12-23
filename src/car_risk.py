"""Car crime risk per model: who names it, and is it taken more than its numbers explain?

Run from anywhere:  python3 src/car_risk.py    (a few seconds)

Raw "most stolen" lists mostly show what sells most. So for each model this script asks: given how
many are on the road, is it on the lists more than you would expect? It has three parts.

1. FLEET. Nobody publishes how many of each model are on the road, so we estimate it from the
   sales since 2015 that we could find. A rough figure, but the differences are huge (300 or
   300,000), so rough is enough.
2. MODEL. Cartrack put the 20 models with the most thefts and hijackings of January to June 2026
   in four tiers, without counts. The model is an ordered probit:
       score = b * log(fleet) + luck of this model        (luck: normal, average 0, spread 1)
   and the higher the score, the higher the tier. Not being in the top 20 is information too: a
   model with 100,000 on the road that isn't there is taken less often than most.
   If crimes grew exactly with fleet size, then log(crimes) = log(fleet) + log(rate), so the spread
   of the log rates is 1 / b. That turns the "luck" into a rate: 2.0 means taken about twice as
   often as a typical model with the same number on the road.
   Extra features stay only if they lower the error on models that were left out of the fitting,
   and the 95% range of that gain (resampling models) is above 0. Set before the first run.
3. LABEL (hijack_target), from all the independent lists:
     targeted more     named by at least two independent companies
     some signs        named by one
     fewer signs       named by nobody, though enough are on the road that a typical model with
                       this fleet would probably (over 50%) be in Cartrack's top 20
     not enough info   the rest: we can't tell. hijack_reason says why

The check that matters: insurers decide which models must have a tracker from their own claims.
They are not used in step 2, so they can test it. RESULT, 23 December 2026: crime_rate does NOT
pass. It puts models that need a tracker first in 57% of pairs, and fleet size alone in 73%. So
crime_rate is an experiment: it stays in car_risk.csv, but no buyer sees it and no label uses it.

Reads  data/hijack_evidence.csv, hijack_lists.csv, model_sales.csv, model_launch.csv
Writes data/car_risk.csv         one row per model on sale
       data/car_risk_report.json
"""
import json

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm
from sklearn.metrics import roc_auc_score

from prepare_market import names
from risk import BODY_RISK, DATA

FIRST_YEAR = 2015
END = 2026.25               # the middle of Cartrack's six months
CARTRACK = "CARTRACK_2026H1"
INSURERS = ["Old Mutual", "Santam", "Hollard", "Bryte", "Ami", "Discovery"]

# One name in Cartrack's list can cover several models in our table, or an older name of the same car.
# These share one fleet, one tier and one rate.
FAMILIES = {
    ("Volkswagen", "Polo Vivo"): "Polo", ("Volkswagen", "Polo Sedan"): "Polo",
    ("Volkswagen", "Polo hatch"): "Polo", ("Volkswagen", "Polo + Polo Sedan"): "Polo",
    ("Volkswagen", "Polo hatch & sedan"): "Polo",
    ("Toyota", "Corolla Quest"): "Corolla", ("Toyota", "Corolla/Auris/Quest"): "Corolla",
    ("Toyota", "Corolla, Quest & Auris"): "Corolla",
    ("Toyota", "Hiace"): "Quantum", ("Toyota", "HiAce"): "Quantum",
    ("Isuzu", "KB"): "D-Max", ("Isuzu", "D-Max Gen 6"): "D-Max",
    ("Hyundai", "i10"): "Grand i10",
    ("Haval", "Jolion Pro"): "Jolion", ("Haval", "Jolion Max"): "Jolion",
    ("Toyota", "Prado"): "Land Cruiser Prado",
}
# A new version sold under its own name. What is said about the older one is the best we have
NEW_VERSIONS = {("Isuzu", "D-Max Gen 6"): "D-Max"}
# No longer sold new, but still on the road and in the lists. True = bakkie.
OLD_MODELS = {
    ("Nissan", "NP200"): True, ("Nissan", "NP300 Hardbody"): True, ("GWM", "Steed"): True,
    ("Toyota", "Etios"): False, ("Ford", "EcoSport"): False, ("Ford", "Fiesta"): False,
    ("Ford", "Figo"): False, ("Renault", "Sandero"): False, ("Toyota", "Agya"): False,
    ("Kia", "Rio"): False, ("Suzuki", "Vitara Brezza"): False, ("Hyundai", "Atos"): False,
    ("Nissan", "Almera"): False, ("Nissan", "Qashqai"): False,
}
# These say something about a model, but not that it is being stolen now: expert opinion, a source
# we could only read in a summary, and Toyota's list of cars that got a security upgrade.
WEAK_LISTS = ["RAFADI_2022", "POLICE_REPLY_2026", "TOYOTA_KEYLESS_2022"]
# Several lists from one company are one voice
OWNERS = {"Fidelity": "Fidelity", "Cartrack": "Cartrack", "unclear": "Tracker or Fidelity",
          "Hollard": "Hollard", "Ami ": "Ami", "Old Mutual": "Old Mutual", "Discovery": "Discovery",
          "Blue Hawk": "Blue Hawk", "Ghost": "Ghost", "Bryte": "Bryte", "Santam": "Santam"}
MIN_FOUND = 0.5             # leave out a fleet that is more than half guesswork
EVIDENCE_FROM = "2022"      # older lists are about older cars


def family(make, model):
    return FAMILIES.get((make, model), model)


# ---------- 1. The fleet ----------

def yearly_sales(sales):
    """Units per family and year. A published annual total wins. Otherwise the months we have,
    with the missing months filled in at their average (or the list's cut-off, if lower)."""
    sales = sales.assign(year=sales["period"].str[:4].astype(int),
                         monthly=sales["period"].str.len() == 7)
    months = sales[sales["monthly"]]
    # A model that is not on a month's list of 25 or more sold less than the 25th on it
    cut_off = months.groupby("period")["units"].apply(
        lambda units: units.nlargest(25).min() if len(units) >= 25 else np.nan)
    rows = {}
    for (make, model, year), group in sales.groupby(["make", "sales_name", "year"]):
        annual = group[~group["monthly"]]
        if len(annual):
            rows[make, model, year] = annual["units"].max()
            continue
        known = group.set_index("period")["units"]
        last_month = 11 if year == 2026 else 12
        absent = [f"{year}-{m:02d}" for m in range(1, last_month + 1)]
        absent = [month for month in absent if month not in known.index]
        guesses = cut_off.reindex(absent).fillna(np.inf).clip(upper=known.mean())
        rows[make, model, year] = (known.sum() + guesses.sum()) * 12 / last_month
    table = pd.Series(rows).rename_axis(["make", "sales_name", "year"])
    return table.unstack("year")


def estimate_fleet(sales, launch, on_sale):
    """Cars sold from 2015 to mid-Cartrack per family, and the share that rests on real figures.

    Years without any figure are guessed: between two known years on a straight line, and after
    the last one at that year's level, if the car is still sold. Years before the first figure
    count as 0, unless we know the car was already on sale then.
    """
    sales = sales.assign(sales_name=np.where(sales["market_model"].notna(),
                                             sales["market_model"], sales["model"]))
    # Two sources can report one car under two names in the same month: keep the bigger figure
    sales = sales.groupby(["make", "sales_name", "period"], as_index=False)["units"].max()
    found = yearly_sales(sales).reindex(columns=range(FIRST_YEAR, 2027))
    launched = launch.dropna(subset=["market_model"]).set_index(
        ["market_make", "market_model"])["sa_launch_year"].to_dict()
    guessed = found.copy()
    for name in found.index:
        row = found.loc[name].interpolate(limit_area="inside")
        if name in on_sale:
            row = row.ffill()
        if launched.get(name, 9999) < (row.first_valid_index() or 0):
            row = row.bfill()
            row[row.index < launched[name]] = 0
        guessed.loc[name] = row.fillna(0)
    found = found.fillna(0)
    for table in (found, guessed):
        table[2026] *= END - 2026
    fleet = pd.DataFrame({"fleet": guessed.sum(axis=1), "found": found.sum(axis=1)}).reset_index()
    fleet["family"] = [family(*pair) for pair in zip(fleet["make"], fleet["sales_name"])]
    fleet = fleet.groupby(["make", "family"])[["fleet", "found"]].sum()
    fleet["found_share"] = fleet["found"] / fleet["fleet"]
    return fleet[fleet["fleet"] > 0]


# ---------- 2. The model ----------

def split(parameters):
    """The four cut-offs (always in rising order) and the weights."""
    return np.cumsum(np.r_[parameters[0], np.exp(parameters[1:4])]), parameters[4:]


def interval(tier, cuts):
    """Between which two cut-offs the score lies. tier 0 = not in the top 20, 4 = the most."""
    edges = np.r_[-np.inf, cuts, np.inf]
    return edges[tier], edges[tier + 1]


def chance_of(tier, X, parameters):
    cuts, weights = split(parameters)
    low, high = interval(tier, cuts)
    middle = X @ weights
    return np.clip(norm.cdf(high - middle) - norm.cdf(low - middle), 1e-12, 1)


def fit(X, tier, start=None):
    """The parameters that make the tiers we saw most likely."""
    if start is None:
        start = np.r_[1.5, np.log([0.5, 0.5, 0.5]), 1.0, np.zeros(X.shape[1] - 1)]
    # The tiny penalty only matters if a feature separates the tiers perfectly
    return minimize(lambda p: -np.log(chance_of(tier, X, p)).sum() + 0.01 * (p[4:] ** 2).sum(),
                    start, method="BFGS").x


def left_out_error(X, tier):
    """Log-loss of each model's tier, from a fit that left that model out."""
    errors = np.zeros(len(tier))
    everyone = fit(X, tier)         # a good place to start from, so each fit takes few steps
    for i in range(len(tier)):
        others = np.arange(len(tier)) != i
        errors[i] = -np.log(chance_of(tier[[i]], X[[i]], fit(X[others], tier[others], everyone))[0])
    return errors


def gain(old, new):
    each = old - new
    rng = np.random.default_rng(0)
    means = each[rng.integers(len(each), size=(5000, len(each)))].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return {name: round(float(value), 4)
            for name, value in [("gain", each.mean()), ("low", low), ("high", high)]}


def rates(X, tier, parameters):
    """The rate of each model compared with a typical one, and the range that holds 80%."""
    cuts, weights = split(parameters)
    low, high = interval(tier, cuts)
    middle = X @ weights
    below, above = norm.cdf(low - middle), norm.cdf(high - middle)
    spread = 1 / weights[0]
    # The "luck" is normal, but we know which tier it led to: so a slice of the normal curve
    at = lambda share: np.exp(spread * norm.ppf(np.clip(below + share * (above - below), 1e-9, 1 - 1e-9)))
    return at(0.5), at(0.1), at(0.9)


# ---------- 3. The evidence ----------

def usable_evidence(evidence, lists):
    """Independent mentions of one model, each with the company the data is from."""
    lists = lists.set_index("list_id")
    kind = lists["independent"].str.lower()
    evidence = evidence[evidence["list_id"].isin(kind.index[kind.str.match("yes|partly")])].copy()
    owner = lists["original_data_owner"]
    evidence["owner"] = evidence["list_id"].map(
        {name: next((short for start, short in OWNERS.items() if str(owner[name]).startswith(start)),
                    owner[name]) for name in owner.index})
    evidence["weak"] = evidence["list_id"].isin(WEAK_LISTS)
    # Hollard's rule is for every Lexus from 2018
    every_lexus = (evidence["make"] == "Lexus") & evidence["model"].str.startswith("all models")
    evidence.loc[every_lexus, "market_model"] = "*"
    recent = evidence["published"].astype(str).str[:4] >= EVIDENCE_FROM
    return evidence[recent & evidence["market_model"].notna()]


def named_by(evidence, make, model):
    model = NEW_VERSIONS.get((make, model), model)
    same = (evidence["market_make"].fillna(evidence["make"]) == make) & evidence["market_model"].isin([model, "*"])
    found = evidence[same & ~evidence["weak"] & (evidence["direction"] != "rarely targeted")]
    return sorted(found["owner"].unique())


# Named only on lists we don't trust (see hijack_lists.csv). Not counted as targeted, but not
# called "fewer signs" either.
def doubtful_mentions(evidence, lists):
    bad = lists[~lists["independent"].str.lower().str.match("yes|partly")]["list_id"]
    weak = evidence["list_id"].isin(list(bad) + WEAK_LISTS) & (evidence["direction"] != "rarely targeted")
    return set(zip(evidence.loc[weak, "market_make"], evidence.loc[weak, "market_model"]))


def flagged_makes(evidence):
    """Makes that Fidelity or the police say are targeted, without saying which model."""
    return set(evidence.loc[evidence["model"].eq("(make)"), "make"])


def label(row):
    """The hijack_target level, and one sentence that says why."""
    if len(row["named_by"]) >= 2:
        return "targeted more", f"named by {len(row['named_by'])} companies: {', '.join(row['named_by'])}"
    if len(row["named_by"]) == 1:
        return "some signs", f"named by one company: {row['named_by'][0]}"
    if row["doubtful"]:
        return "not enough info", "only named in weak or unverified sources"
    if row["make_flagged"]:
        return "not enough info", f"{row['make']} is named as a targeted make, but not this model"
    if pd.isna(row["fleet"]):
        return "not enough info", "no list names it, and we don't know how many are on the road"
    if row["chance_top20"] > 0.5:
        return "fewer signs", "no list names it, though many are on the road"
    return "not enough info", "no list names it, but too few are on the road to be sure"


# ---------- Put together ----------

def load():
    raw = pd.read_csv(DATA / "market_variants_raw.csv")
    cars = pd.DataFrame({"body_type": raw["Body Shape"]})
    cars["make"], cars["model"], _ = names(raw)
    evidence = pd.read_csv(DATA / "hijack_evidence.csv")
    return (cars, evidence, pd.read_csv(DATA / "hijack_lists.csv"),
            pd.read_csv(DATA / "model_sales.csv", dtype={"period": str}),
            pd.read_csv(DATA / "model_launch.csv"))


def model_table(fleet, evidence, bakkies):
    """One row per family with a known fleet: what the model learns from."""
    table = fleet[fleet["found_share"] >= MIN_FOUND].reset_index()
    listed = evidence[evidence["list_id"] == CARTRACK]
    # Their tier 1 is the most. Turn it round, so 4 is the most and 0 is not in the top 20
    tiers = {}
    for make, model, rank in zip(listed["make"], listed["model"], listed["rank"]):
        key = make, family(make, model)
        tiers[key] = max(tiers.get(key, 0), 5 - int(rank))
    keys = list(zip(table["make"], table["family"]))
    table["tier"] = [tiers.get(key, 0) for key in keys]
    table["bakkie"] = [float(bakkies.get(key, False)) for key in keys]
    table["toyota"] = (table["make"] == "Toyota").astype(float)
    # Compared with a fleet of 30,000, so the numbers are small and the fitting is stable
    table["log_fleet"] = np.log(table["fleet"] / 30_000)
    # The Kia K2700 is on the list, but we found no sales for it. Without a fleet it can't take part
    print("on Cartrack's list, but no sales figures:", sorted(set(tiers) - set(keys)))
    return table


def choose_features(table):
    """Fleet only, unless an extra feature earns its place (see the rule at the top)."""
    tier = table["tier"].to_numpy()
    base = ["log_fleet"]
    errors = left_out_error(table[base].to_numpy(), tier)
    nothing = -np.log((np.bincount(tier, minlength=5)[tier] - 1) / (len(tier) - 1) + 1e-12)
    tried = [{"features": "none", "error": round(float(nothing.mean()), 4)},
             {"features": "log_fleet", "error": round(float(errors.mean()), 4), "against": "none",
              **gain(nothing, errors)}]
    for extra in ["bakkie", "toyota"]:
        new = left_out_error(table[base + [extra]].to_numpy(), tier)
        result = gain(errors, new)
        kept = bool(result["gain"] > 0 and result["low"] > 0)
        tried.append({"features": " + ".join(base + [extra]), "error": round(float(new.mean()), 4),
                      "against": " + ".join(base), **result, "kept": kept})
        if kept:
            base, errors = base + [extra], new
    return base, tried


def check_with_insurers(table, evidence):
    """Do models with a high rate need a tracker more often? 0.5 = guessing, 1 = perfect."""
    rules = evidence[(evidence["direction"] == "tracker required")
                     & evidence["owner"].isin(INSURERS)]
    named = {(make, family(make, model))
             for make, model in zip(rules["market_make"], rules["market_model"])}
    on_rule = [key in named for key in zip(table["make"], table["family"])]
    # Among big fleets only: there the size of the fleet says little, so the rate must do the work
    big = (table["fleet"] >= 20_000).to_numpy()
    on_rule = np.array(on_rule)
    return {"models": len(table), "need_a_tracker": int(on_rule.sum()),
            "auc_fleet": round(float(roc_auc_score(on_rule, table["fleet"])), 3),
            "auc_rate": round(float(roc_auc_score(on_rule, table["rate"])), 3),
            "big_fleets": int(big.sum()), "big_need_a_tracker": int(on_rule[big].sum()),
            "auc_fleet_big": round(float(roc_auc_score(on_rule[big], table["fleet"][big])), 3),
            "auc_rate_big": round(float(roc_auc_score(on_rule[big], table["rate"][big])), 3)}


def main():
    cars, evidence, lists, sales, launch = load()
    models = cars.groupby(["make", "model"])["body_type"].first().reset_index()
    on_sale = set(zip(models["make"], models["model"]))
    bakkies = {(make, family(make, model)): "Pick-up" in str(body)
               for make, model, body in models.itertuples(index=False)} | OLD_MODELS
    fleet = estimate_fleet(sales, launch, on_sale)
    known = [key in bakkies for key in fleet.index]
    table = model_table(fleet[known], evidence, bakkies)

    features, tried = choose_features(table)
    X, tier = table[features].to_numpy(), table["tier"].to_numpy()
    parameters = fit(X, tier)
    table["rate"], table["rate_low"], table["rate_high"] = rates(X, tier, parameters)
    table["chance_top20"] = 1 - chance_of(np.zeros(len(table), dtype=int), X, parameters)

    good = usable_evidence(evidence, lists)
    doubtful, makes = doubtful_mentions(evidence, lists), flagged_makes(evidence)
    models["family"] = [family(*pair) for pair in zip(models["make"], models["model"])]
    models = models.merge(table[["make", "family", "fleet", "tier", "chance_top20", "rate",
                                 "rate_low", "rate_high"]], how="left", on=["make", "family"])
    pairs = list(zip(models["make"], models["model"]))
    models["named_by"] = [named_by(good, *pair) for pair in pairs]
    models["doubtful"] = [pair in doubtful for pair in pairs]
    models["make_flagged"] = models["make"].isin(makes)
    models[["hijack_target", "hijack_reason"]] = [label(row) for _, row in models.iterrows()]

    listed = evidence[evidence["list_id"] == CARTRACK]
    # Of the cars taken, how many were stolen while parked. The rest were hijacked
    theft = listed["note"].str.extract(r"within this model (\d+)% theft")[0].astype(float)
    theft = {(row.make, family(row.make, row.model)): share for row, share in
             sorted(zip(listed.itertuples(), theft), key=lambda pair: pd.notna(pair[0].market_model))}
    models["parked_theft_pct"] = [theft.get(pair) for pair in zip(models["make"], models["family"])]

    out = models.assign(named_by=models["named_by"].str.join("; "),
                        fleet_estimate=models["fleet"].round(-2),
                        cartrack_tier=(5 - models["tier"]).where(models["tier"] > 0),
                        crime_rate=models["rate"].round(2), crime_rate_low=models["rate_low"].round(2),
                        crime_rate_high=models["rate_high"].round(2),
                        chance_top20=models["chance_top20"].round(2))
    out = out[["make", "model", "hijack_target", "hijack_reason", "named_by", "cartrack_tier",
               "parked_theft_pct", "fleet_estimate", "chance_top20", "crime_rate",
               "crime_rate_low", "crime_rate_high"]]
    out.to_csv(DATA / "car_risk.csv", index=False)

    report = {"families_in_the_model": len(table), "in_cartracks_top_20": int((tier > 0).sum()),
              "candidates": tried, "chosen": features,
              "parameters": dict(zip(["cut_4", "cut_3", "cut_2", "cut_1"] + features,
                                     [round(float(v), 3) for v in np.r_[split(parameters)[0],
                                                                        split(parameters)[1]]])),
              "check_with_insurers": check_with_insurers(table, good),
              "body_type_rates": {body: round(rate, 3) for body, rate in BODY_RISK.items()},
              "labels": out["hijack_target"].value_counts().to_dict(),
              "reasons": out["hijack_reason"].str.replace(r"named by \d.*|named by one.*", "named",
                                                          regex=True).value_counts().to_dict()}
    (DATA / "car_risk_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    show = table.sort_values("fleet", ascending=False).head(45)
    print(show[["make", "family", "fleet", "tier", "chance_top20", "rate", "rate_low", "rate_high"]]
          .round(2).to_string(index=False))


if __name__ == "__main__":
    main()
