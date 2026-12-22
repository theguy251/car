# Data files

Everything here except the hand-kept files is rebuilt by `python3 src/prepare_data.py`. A blank always means "not known", never zero.

| File | What it is | Edited by hand? |
|---|---|---|
| provinces.csv | Population and reported carjackings per province | Yes |
| spec_fills.csv | Figures missing from the Excel table, each with its source | Yes |
| buyers.csv | 12 made-up buyers to judge cars for | Yes |
| picks.csv | Real picks saved by `src/make_picks.py` | Only by the script |
| README.md | This file | Yes |
| cars_clean.csv | One row per car in real units | No |
| marks.csv | The same cars scaled 0 to 1, where 1 is best | No |
| practice_pairs.csv | Made-up picks with known weights (price 6, fuel 4) | No |
| training_pairs.csv | Real picks, ready for the model | No |

## Extra columns in training_pairs.csv

Every `_diff` column is car A minus car B. Buyer details are the same for both cars, so they only count when multiplied by a difference:

| Column | Calculation |
|---|---|
| hijack_list_diff | 1 if only A is on a hijack list, -1 if only B is, otherwise 0 |
| crime_x_hijack_list_diff | Province carjacking rate (Gauteng = 1) × hijack_list_diff |
| family_x_airbags_diff | airbags_diff if the car is for a family, otherwise 0 |
| gravel_x_clearance_diff | clearance_diff if the buyer drives on gravel or farm roads, otherwise 0 |

An interaction is blank only when it applies to the buyer and the car's figure is not known.

The pick screen shows the hijack list and the province's carjacking rate, so real picks measure how people choose **when they can see the risk**. Don't mix in picks made without that information.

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

## Sources for provinces.csv

- Carjackings, April to September 2026: SAPS figures as listed by [SafeSuburb](https://safesuburb.co.za/hijacking/). The nine provinces add up to the national 7,788. April to June was also checked against [The Mercury](https://themercury.co.za/news/crime-and-courts/2026-08-28-crime-stats-these-are-the-provinces-with-highest-murder-rape-and-carjacking-in-sa/).
- Population: [Stats SA mid-year estimates 2026](https://www.statssa.gov.za/publications/P0302/P03022026.pdf), Appendix 1.
- This is carjacking only. Vehicle theft by province is still missing.
