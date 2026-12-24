"""Turn the published reliability and resale figures into one figure per brand and per model.

Run from anywhere:  python3 src/brand_data.py
Reads data/reliability_sources.csv and data/resale_sources.csv. Changes neither.
Writes to data/:
  brand_reliability.csv  one row per brand: score (0 = average), band and number of studies
  resale_values.csv      one row per model: percent of the new price kept after 3 years
A brand or model with no usable figure isn't in the file. Blank = not known, never "bad".
"""
import pandas as pd

from risk import DATA

# Pulls brands with few studies towards average. Of 0.3 to 4, 2 and 4 predicted a left-out study best
SHRINK = 2
# Scores closer to 0 than this are "average"
CLEAR = 0.25


def study_table(sources):
    """Brands down, studies across, in standard deviations from that study's average. Above 0 is
    better. Only rows with a study name count: README.md says why the others don't."""
    used = sources[sources["study"].notna()]
    sign = used["higher_is_better"].map({"yes": 1, "no": -1})
    table = used.assign(value=used["figure"].astype(float) * sign).pivot(
        index="make", columns="study", values="value")
    return (table - table.mean()) / table.std()


def brand_scores(table):
    """Each brand's average over the studies, allowing for studies that cover better brands."""
    brand = pd.Series(0.0, index=table.index)
    for _ in range(100):
        study = table.sub(brand, axis=0).mean()
        brand = (table - study).sum(axis=1) / (table.notna().sum(axis=1) + SHRINK)
    return brand


def reliability(sources):
    table = study_table(sources)
    out = pd.DataFrame({"score": brand_scores(table).round(2), "studies": table.notna().sum(axis=1)})
    out["band"] = pd.cut(out["score"], [-9, -CLEAR, CLEAR, 9],
                         labels=["below average", "average", "above average"]).astype(str)
    out.loc[out["studies"] < 2, "band"] = "only one study"
    return out.sort_values("score", ascending=False).reset_index()[["make", "score", "band", "studies"]]


def resale(sources):
    """The mean of the usable South African 3-year figures. Models without one are left out."""
    used = sources[sources["used"].eq("yes")]
    out = used.groupby(["make", "model"])["percent_kept"].agg(["mean", "count"]).round(1).reset_index()
    return out.rename(columns={"mean": "percent_kept_3_years", "count": "figures"})


def main():
    brands = reliability(pd.read_csv(DATA / "reliability_sources.csv"))
    models = resale(pd.read_csv(DATA / "resale_sources.csv"))
    brands.to_csv(DATA / "brand_reliability.csv", index=False, lineterminator="\n")
    models.to_csv(DATA / "resale_values.csv", index=False, lineterminator="\n")
    print(brands.to_string(index=False))
    print(f"\n{len(models)} models with a resale figure")


if __name__ == "__main__":
    main()
