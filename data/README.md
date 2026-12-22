# Data files

Everything here except the hand-kept files is rebuilt by `python3 src/prepare_data.py`. A blank always means "not known", never zero.

| File | What it is | Edited by hand? |
|---|---|---|
| provinces.csv | Population and reported carjackings per province | Yes |
| spec_fills.csv | Figures missing from the Excel table, each with its source | Yes |
| buyers.csv | 15 made-up buyers to judge cars for | Yes |
| picks.csv | Real picks saved by `src/make_picks.py` | Only by the script |
| picks_trial.csv | The first 34 picks, made before `spec_fills.csv` filled the missing figures. Also in picks.csv, with the picker `CJ-trial` | No |
| README.md | This file | Yes |
| cars_clean.csv | One row per car in real units | No |
| marks.csv | The same cars scaled 0 to 1, where 1 is best | No |
| practice_pairs.csv | Made-up picks with known weights (price 6, fuel 4) | No |
| training_pairs.csv | Real picks, ready for the model | No |
| police_stations.csv | 1,167 police districts with Census 2022 population and area | No, downloaded |
| vehicle_crime_monthly.csv | Carjackings and vehicle thefts per station per month, January 2020 to September 2025 | No, made by `src/prepare_crime.py` |
| area_theft_training.csv | One row per station per 12 months, ready for the area risk model | No, made by `src/prepare_crime.py` |
| area_risk_carjackings.csv, area_risk_vehicle_thefts.csv | Relative risk per police district, where 1.0 is the average per resident. Appear once step 8 of `src/risk_model_finished.ipynb` has run | No |
| raw/ | The full 212 MB crime file. Ignored by git, only needed to rebuild vehicle_crime_monthly.csv | No, downloaded |
| similar_cars.csv | The cars with no blanks, for clustering and nearest neighbours. The `filled` column names figures that are only a typical value for that kind of car: never show those to a customer | No |

## Extra columns in training_pairs.csv

Every `_diff` column is car A minus car B. Buyer details are the same for both cars, so they only count when multiplied by a difference:

| Column | Calculation |
|---|---|
| hijack_list_diff | 1 if only A is on a hijack list, -1 if only B is, otherwise 0 |
| crime_x_hijack_list_diff | Province carjacking rate (Gauteng = 1) × hijack_list_diff |
| family_x_airbags_diff | airbags_diff if the car is for a family, otherwise 0 |
| gravel_x_clearance_diff | clearance_diff if the buyer drives on gravel or farm roads, otherwise 0 |
| bakkie_diff | 1 if only A is a bakkie, -1 if only B is, otherwise 0 |
| hijack_risk_diff | Hijacking risk where the buyer lives × (A's body type risk - B's). Above 0 means A is riskier |
| targeted_diff | 1 if only A has the `hijack_target` level `targeted more`, -1 if only B has, otherwise 0. Like hijack_list_diff, but also counts the HiAce |
| area_x_targeted_diff | Hijacking risk where the buyer lives × targeted_diff |

An interaction is blank only when it applies to the buyer and the car's figure is not known.

The **screen** column says what the picker could see about crime. The first 129 picks showed a hijack list (`hijack list`). The next ones showed the area's risk and how often that body type is hijacked (`risk`). The newest show that plus each model's `hijack_target` level (`levels`). Learn a weight only from picks whose screen showed that information: `hijack_list_diff` from `hijack list`, `hijack_risk_diff` from `risk` and `levels`, and `targeted_diff` and `area_x_targeted_diff` from `levels`.

## area_theft_training.csv

- **period_end** is the last month of a 12-month period. `split` is `train` for the years to September 2023 and 2024, and `test` for the year to September 2025.
- **carjackings_last_year** and **vehicle_thefts_last_year** are the same station's counts in the 12 months before. Blank for Dwarsberg, which has no complete earlier year.
- **log_exposure** is log(population): the people living there, not the cars. Places with many visitors and few residents, such as airports, get huge rates per person.
- **metro** is 1 for the eight metropolitan municipalities. **log_density** is log(people per km²).
- **Dwarsberg** (North West) is missing from the two training years, because it only reported 6 of the 12 months.
- Carjackings and vehicle thefts are separate columns and need separate models. Vehicle thefts include motorcycles.
- Source: [afrith/crime-stats](https://github.com/afrith/crime-stats), taken from SAPS quarterly spreadsheets and Stats SA. National totals for October 2024 to June 2025 were checked against published SAPS figures.

## Figures in spec_fills.csv

Looked up on 22 December 2026. They only fill cells the Excel table leaves blank ("Not verified", or "No ... found" for crash tests). `source_type` says how much to trust each one:

| source_type | Meaning |
|---|---|
| maker | Manufacturer brochure or website (for crash ratings, the testing body) |
| article | Motoring article that was opened and read |
| listing | TopAuto price-list page for the variant |
| search summary | Seen only in a search summary, not on the page itself. Check these first |

## Decisions made while cleaning

- **Price** is for the variant whose specs are shown, not the starting price.
- **Fuel** is blank for electric cars and plug-in hybrids, because their figures can't be compared with L/100 km. `fuel_status` says why it is blank.
- **Airbags** given as a list are added up: front 2, side 2, curtain 2, knee 1.
- **Crash stars** are blank if the test was on an older version (Ertiga, Triber) or on a twin model (Vitz, Rumion). The Polo Vivo has 2 stars, because its 4-star result needs side airbags that this variant doesn't have.
- **Crash programmes differ.** Latin NCAP, Global NCAP Africa and Global NCAP India stars, and stars from different years, are not strictly the same scale. See `crash_programme` and `crash_year`.
- **Boot** is with every seat in use, so it is blank for the Rumion and Triber.
- **stability_control** and **gearbox** are blank when the table doesn't say. Blank does not mean "no".
- **on_hijack_list** follows published lists of targeted models, which mostly reflect what sells most. False does not mean safe.
- **hijack_target** is a clue about the model, not a measured risk. `targeted more`: on a published list, including the HiAce Ses'fikile, which is the older Quantum. `fewer signs`: sells 1,250 or more a month but is on neither list. `not enough info`: everything else. The 1,250 is our own cut-off. Sales are for one month, so they don't show how many older cars are on the road.

## Sources for provinces.csv

- Carjackings, April to September 2026: SAPS figures as listed by [SafeSuburb](https://safesuburb.co.za/hijacking/). The nine provinces add up to the national 7,788. April to June was also checked against [The Mercury](https://themercury.co.za/news/crime-and-courts/2026-08-28-crime-stats-these-are-the-provinces-with-highest-murder-rape-and-carjacking-in-sa/).
- Population: [Stats SA mid-year estimates 2026](https://www.statssa.gov.za/publications/P0302/P03022026.pdf), Appendix 1.
- This is carjacking only. Vehicle theft by province is still missing.
