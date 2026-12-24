# Data files

Everything here except the hand-kept files and the `market_` files is rebuilt by `python3 src/prepare_data.py`. The `market_` files have [their own section](#the-whole-new-car-market). A blank always means "not known", never zero.

| File | What it is | Edited by hand? |
|---|---|---|
| provinces.csv | Population and reported carjackings per province | Yes |
| spec_fills.csv | Figures missing from the Excel table, each with its source | Yes |
| buyers.csv | 18 made-up buyers to judge cars for | Yes |
| picks.csv | Real picks saved by `src/make_picks.py` | Only by the script |
| picks_trial.csv | The first 34 picks, made before `spec_fills.csv` filled the missing figures. Also in picks.csv, with the picker `CJ-trial` | No |
| README.md | This file | Yes |
| cars_clean.csv | One row per car in real units | No |
| marks.csv | The same cars scaled 0 to 1, where 1 is best | No |
| practice_pairs.csv | Made-up picks with known weights (price 6, fuel 4) | No |
| training_pairs.csv | Real picks, ready for the model | No |
| model.json | The trained pairs model, as plain numbers so it works with any scikit-learn version. Its weights are for differences between two cars, using the features in `src/features.py` | No, made by `src/train.py` |
| police_stations.csv | 1,167 police districts with Census 2022 population and area | No, downloaded |
| vehicle_crime_monthly.csv | Carjackings and vehicle thefts per station per month, January 2020 to September 2026 | No, made by `src/prepare_crime.py` |
| area_theft_training.csv | One row per station per 12 months, ready for the area risk model | No, made by `src/prepare_crime.py` |
| saps_months.csv | The months from October 2025, from the SAPS quarterly workbooks. `src/prepare_crime.py` adds them to vehicle_crime_monthly.csv | Yes, when SAPS publishes a quarter |
| area_risk_carjackings.csv, area_risk_vehicle_thefts.csv | Relative risk per police district, where 1.0 is the average per resident, with a range that should hold next year's figure 8 times out of 10 | No, made by `src/risk_pipeline.py` |
| risk_model_report.json | Every area model that was tried, with its scores | No, made by `src/risk_pipeline.py` |
| hijack_evidence.csv, hijack_lists.csv | Every published mention of a model being stolen or hijacked that we found, and how far each list can be trusted | Yes |
| model_sales.csv, model_launch.csv | Units sold per model and month or year since 2015, and launch years, each with its source | Yes |
| carjackings_by_vehicle_type.csv, registered_vehicles.csv | Carjackings per kind of vehicle per quarter (SAPS), and vehicles registered (NaTIS) | Yes |
| car_risk.csv, car_risk_report.json | The hijack label of each model with its reason, and how the car model scored | No, made by `src/car_risk.py` |
| raw/ | The full 212 MB crime file. Ignored by git, only needed to rebuild vehicle_crime_monthly.csv | No, downloaded |
| reliability_sources.csv, resale_sources.csv | Every published reliability and resale figure that was found, each with its source. Only rows with a `study`, or `used` = yes, count | Yes |
| brand_reliability.csv, resale_values.csv | One reliability score per brand, and the percent of its price a model keeps after 3 years | No, made by `src/brand_data.py` |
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
| targeted_diff | 1 if only A has the `hijack_target` level `targeted more`, -1 if only B has, otherwise 0. Like hijack_list_diff, but also counts the HiAce and the Polo Sedan |
| area_x_targeted_diff | Hijacking risk where the buyer lives × targeted_diff |
| theft_x_bakkie_diff | Car theft risk where the buyer lives × bakkie_diff. There are no figures for how often bakkies are stolen compared with cars, so this doesn't say that they are |
| theft_x_targeted_diff | Car theft risk where the buyer lives × targeted_diff. The lists are about hijacking, so for theft they are only a clue |

An interaction is blank only when it applies to the buyer and the car's figure is not known.

The **screen** column says what the picker could see about crime. The first 129 picks showed a hijack list (`hijack list`). The next ones showed the area's risk and how often that body type is hijacked (`risk`). The next ones show that plus the first version of each model's `hijack_target` level (`levels`). The next ones show the levels of car_risk.csv (`sourced levels`). New picks show that plus what fuel or electricity costs the buyer a month (`fuel cost`). Each pick keeps the levels its own screen showed. Learn a weight only from picks whose screen showed that information: `hijack_list_diff` from `hijack list`, `hijack_risk_diff` and `theft_x_bakkie_diff` from `risk` and `levels`, and `targeted_diff`, `area_x_targeted_diff` and `theft_x_targeted_diff` from `levels`, `sourced levels` and `fuel cost`.

The hijacking and car theft columns move almost together, because areas with a lot of one have a lot of the other (correlation 0.93 over the first 15 buyers). A model given both can't tell well which one matters.

## Price in the ranking model

Within the budget, a higher price may earn a car a few points, but not many: a car that costs a quarter of the budget more gains about 2 points at most on its chance of beating a typical car (`MAX_PRICE_BONUS` in `src/train.py`). Trained on the 535 picks without this limit, the bonus was four times as big and pushed buyers to the top of their budget. EJ and CJ disagree here: the cheaper car won 43% of EJ's city family picks and 84% of CJ's (only 31). The limit hardly changes the error on new buyers. Cheaper cars can still earn points, if later picks say so.

The app shows one version of each model. If versions score within 2 points of each other, it shows the cheapest (`one_version_per_model` in `src/predict.py`). The ranking model doesn't score airbags, so a dearer version can still be safer.

## Reliability and resale value

Collected on 24 December 2026. **Not in the ranking model yet.** `src/try_features.py` tests both on the picks. Each was better in 16 of 20 runs, exactly the minimum. For resale that means nothing yet: only 17 of the 876 picks have a figure for both cars. For reliability it is weak evidence: 510 picks have one, but an earlier version of the score got 14 of 20. No pick screen has shown either of them.

- **Reliability** is per brand and from abroad: OCU (Europe), What Car? (UK), Consumer Reports and J.D. Power (USA), and J.D. Power (Mexico). No recent study compares brands in South Africa. The score is in standard deviations from average, pulled towards 0 for brands with few studies. The studies only partly agree: a score from four of them has a correlation of 0.39 with the fifth.
- **Brands with no reliability figure** include Haval, Isuzu, Mahindra, Tata, Omoda, Jaecoo, Jetour and Changan. They stay blank. GWM's figure is not copied to Haval, nor Chery's to Omoda and Jaecoo.
- **Left out of the reliability score:** customer service scores, complaints, recalls and parts prices, which measure something else, and tables that only published the best or worst brands.
- **Resale** uses South African figures for 3-year-old cars from 2024 onwards, against the original price. Trade-in values, auctions, forecasts, electric cars, older generations and prices from the 2021 to 2023 car shortage are left out. The Cars.co.za and AutoTrader figures were only seen in search summaries, and some are rounded, such as "just over 20%". Check those first.
- **Few models have a resale figure** (29, of which 26 are still on sale), and sources can be 10 to 20 points apart: the Haval H6 has 70 and 87.5. Filling the gaps from the brand was tried and predicted a left-out figure worse than no difference between cars at all.
- **Permission:** the BakkiesSA figures are CC BY 4.0, so name them if you publish them. Ask the others before showing their figures on a public site.

## Fuel in the ranking model

Cars that plug in are scored on what their energy costs, turned into litres of petrol (`comparable_litres` in `src/monthly_cost.py`): an electric car of 15 kWh costs as much as one of about 2 litres. Other cars keep their own litres. This is done when ranking cars, and in training for picks whose screen showed the fuel cost (`fuel cost`). For older picks these figures stay blank, because the screen showed "not known" for them. Trained with them on all 677 older picks, the fuel weight fell to almost 0 and the error on new buyers did not go down.

Every pick counts the same. EJ and CJ do not get equal weight as people: whoever makes more picks has more say.

## Features tried on the picks

`src/try_features.py` tests a new feature on buyers the model hasn't seen, by a rule set before the first run: lower error in at least 16 of 20 runs, and a weight clearly not 0.

| Feature | Tested | Result |
|---|---|---|
| Popularity (November 2026 sales) | 23 December 2026, 276 picks | Left out: lower error in 0 of 20 runs. Sales are known for only 50 models |
| Popularity, again | 23 December 2026, 535 picks, with the price left out | Passes now: 20 of 20 runs, weight 0.29 (0.03 to 0.54). Not in the model yet: sales are known for only 50 models |
| Hijack target × area risk, again | 23 December 2026, 535 picks, with the price left out | Left out: 0 of 20 runs |
| Hijack target × area risk | 23 December 2026, 377 picks | Passes, but only just: 18 of 20 runs, weight -0.23 (-0.54 to -0.01). Learned from the first version of the levels. Tested again after the city family weight went in: 15 of 20 runs, so left out |
| Body type's hijack rate × area risk | 23 December 2026, 377 picks | Left out: 0 of 20 runs |
| Own service plan weight for city families, again | 23 December 2026, 155 city family picks | Passes now: 20 of 20 runs, weight -0.39 (-0.70 to -0.04). In the model since that day, so `try_features.py` no longer tests it |
| Own service plan weight for city families | 23 December 2026, 54 city family picks | Not kept yet: 4 of 20 runs. Run again after about 100 more picks from `make_picks.py --city-families` |

## area_theft_training.csv

- **period_end** is the last month of a 12-month period. `split` is `train` for the years to September 2023 and 2024, and `test` for the year to September 2025.
- **carjackings_last_year** and **vehicle_thefts_last_year** are the same station's counts in the 12 months before. Blank for Dwarsberg, which has no complete earlier year.
- **log_exposure** is log(population): the people living there, not the cars. Places with many visitors and few residents, such as airports, get huge rates per person.
- **metro** is 1 for the eight metropolitan municipalities. **log_density** is log(people per km²).
- **Dwarsberg** (North West) is missing from the two training years, because it only reported 6 of the 12 months.
- Carjackings and vehicle thefts are separate columns and need separate models. Vehicle thefts include motorcycles.
- Months after September 2025 come from the [SAPS quarterly workbooks](https://www.saps.gov.za/services/crimestats.php). They are 6 carjackings and 4 thefts below the national totals, because two new stations in the Free State are not in police_stations.csv.
- Source: [afrith/crime-stats](https://github.com/afrith/crime-stats), taken from SAPS quarterly spreadsheets and Stats SA. National totals for October 2024 to June 2025 were checked against published SAPS figures.

## Figures in spec_fills.csv

Looked up on 22 and 23 December 2026. They only fill cells the Excel table leaves blank ("Not verified"). `source_type` says how much to trust each one:

| source_type | Meaning |
|---|---|
| maker | Manufacturer brochure or website |
| article | Motoring article that was opened and read |
| listing | TopAuto price-list page for the variant |
| spec site | sportutilityvehicles.co.za, a South African site that lists specs per variant |
| search summary | Seen only in a search summary, not on the page itself. Check these first |

## Decisions made while cleaning

- **Price** is for the variant whose specs are shown, not the starting price.
- **Fuel** is blank for electric cars and plug-in hybrids, because their figures can't be compared with L/100 km. `fuel_status` says why it is blank.
- **Airbags** given as a list are added up: front 2, side 2, curtain 2, knee 1.
- **Boot** is with every seat in use, so the 153 litres of the Rumion and 84 of the Triber are with the third row up. The Excel table gives them folded, and that figure is ignored.
- **stability_control** and **gearbox** are blank when the table doesn't say. Blank does not mean "no".
- **on_hijack_list** follows published lists of targeted models, which mostly reflect what sells most. False does not mean safe.
- **hijack_target**, **hijack_reason** and **hijack_body_rate** come from the [crime risk section](#crime-risk).

## Crime risk

Two separate questions: how risky is the **area** (`src/risk_pipeline.py`), and how much do thieves want the **car** (`src/car_risk.py`)?

### Area

The model of `risk_model_finished.ipynb`, run for both crimes at once. The change that helped most: it looks at all months since July 2020, and a month counts half as much for every 12 months it is older. For thefts, small trees correct the result. A refinement only stays if it wins on the validation years by a clear margin.

Error on the year to September 2026 (Poisson deviance, lower is better). None of the choices used that year:

| | Same as last year | Notebook | Now |
|---|---|---|---|
| Carjackings | 2.72 | 2.56 | 2.41 |
| Vehicle thefts | 3.30 | 3.51 | 2.82 |

- The gain over "same as last year" is clear for both. The gain over the notebook is clear for thefts, but for carjackings it could still be luck (+0.15, range -0.06 to +0.37).
- Don't show the figure of a district with under 5,000 residents. OR Tambo has 291 residents and many cars.
- It is still risk per resident, not per car.

### Car

| hijack_target | Meaning |
|---|---|
| targeted more | At least two independent companies name the model (insurers that demand a tracker, trackers, security firms) |
| some signs | One company names it |
| fewer signs | Nobody names it, though a typical model with as many on the road would probably be in Cartrack's top 20. No model qualifies at the moment |
| not enough info | We can't tell. `hijack_reason` says why. It doesn't mean safe |

- **hijack_body_rate** is measured: carjackings per registered vehicle over the newest four quarters, for bakkies and panel vans, cars and SUVs, and minibuses. 1.0 is the three together. It is about the kind of car, so every SUV has the same figure.
- **Several lists from one company count once**, and copies of a list don't count. Lists from before 2022 don't count either.
- **MoneyToday's November 2025 top 10 is not used any more.** Its publisher took the figures down and calls it an editorial guide. The first version of the levels relied on it, most of all for the Picanto.
- **crime_rate** in car_risk.csv is an experiment: is the model on Cartrack's list more than its number on the road explains? It failed its check against the insurers' lists (right in 57% of pairs, and fleet size alone in 73%), so no label and no buyer sees it.
- **fleet_estimate** is rough: sales we found since 2015, with gaps filled in. Blank if more than half would be guesswork.
- **Polo** in most lists may or may not include the Polo Vivo and the Polo Sedan.
- **What would help most:** theft counts per model from Tracker, Cartrack or an insurer. Nobody publishes them, so they have to be asked for.

Order to rebuild: `prepare_crime.py`, `risk_pipeline.py`, `car_risk.py`, `prepare_data.py`, `prepare_market.py`, `prepare_data.py`.

## Sources for provinces.csv

- Carjackings, April to September 2026: SAPS figures as listed by [SafeSuburb](https://safesuburb.co.za/hijacking/). The nine provinces add up to the national 7,788. April to June was also checked against [The Mercury](https://themercury.co.za/news/crime-and-courts/2026-08-28-crime-stats-these-are-the-provinces-with-highest-murder-rape-and-carjacking-in-sa/).
- Population: [Stats SA mid-year estimates 2026](https://www.statssa.gov.za/publications/P0302/P03022026.pdf), Appendix 1.
- This is carjacking only. Vehicle theft by province is still missing.

## What a car costs a month

`src/monthly_cost.py` adds up three parts for every variant and saves them in market_monthly_cost.csv. Servicing is left out for now: set `INCLUDE_MAINTENANCE` to True in the script to add it again.

| Part | Calculation | Source |
|---|---|---|
| instalment | Loan for the full price over 72 months at the prime rate. No deposit, balloon payment or bank fees | SARB |
| fuel | Litres per 100 km × distance × fuel price. For electric cars, kWh × the home electricity price. Plug-in hybrids: 45% of the distance on electricity and the rest on petrol with an empty battery | Department of Mineral and Petroleum Resources prices, Eskom |
| maintenance (switched off) | SARS's maintenance rate per km for the car's price × distance. Covers repairs, servicing, lubrication and tyres | Government Gazette 54228, Notice 7182, 27 February 2026, under section 8(1)(b)(ii) and (iii) of the Income Tax Act |
| insurance | A straight line through Hippo's average premiums for six models, by price | Hippo |

| File | What it is | Edited by hand? |
|---|---|---|
| cost_rates.csv | Prime rate, loan period, distance, fuel and electricity prices, each with its unit, date and source | Yes |
| sars_cost_scale.csv | The [SARS cost scale](https://www.sars.gov.za/wp-content/uploads/IncomeTaxNotices/Legal-LSec-IT-GN-2026-03-Notice-7182-GG-54228-Vehicle-Rate-Table-Budget-2026-27-February-2026.pdf), for tax years starting on or after 1 March 2026. Only the maintenance column is used: its fixed cost and fuel would count things twice | Yes |
| fuel_fills.csv | Fuel or energy use missing from the market table, each with its source. Used for the monthly cost and for ranking cars, and in training for picks whose screen showed the fuel cost | Yes |
| insurance_examples.csv | Hippo's average and lowest premium per model | Yes |
| market_monthly_cost.csv | The monthly cost of each variant, in rand | No, made by `src/monthly_cost.py` |

- **When to update:** fuel on the first Wednesday of each month, prime after each SARB meeting, the SARS scale every March.
- **Diesel** is the wholesale price, because the pump price is not regulated. Real costs are a little higher.
- **Maintenance**, if switched on, is too high in the first years of a car with a service or maintenance plan (see `plan_type`).
- **Insurance** is an average and not a quote: age, area and claims change it a lot. The low end is what drivers over 70 pay and the high end what drivers of 18 to 25 pay, from Savvy Insurance's averages by age. Show buyers `total_low` to `total_high`, not one figure. Hippo's averages may include used cars. `insurance_is_a_guess` is True for cars that cost more than the dearest example (about R740,000).
- **Plug-in hybrids:** the official litres (often under 2) assume a full battery, so they are never used. The 45% (`phev_electric_share`) is what private owners in Europe do. Someone who charges every night pays less, and someone who never charges pays more. All electricity is at the home price, and public chargers cost more.
- **Blank totals:** plug-in hybrids with no known litres for an empty battery, and cars with no known fuel or energy use. The Mahindra XUV700 stays blank because sources say anything from 6.6 to 8.7 litres.
- **Coast or inland:** Cape Town, Durban, Gqeberha and East London get the coastal fuel price, everywhere else the inland one.
- **Tests:** `python3 -m unittest discover tests`

## The whole new-car market

The files above cover 70 cars from the top 50. These cover every new car listed for sale in South Africa on 22 December 2026: 1,440 variants from 59 makes.

| File | What it is | Rebuilt by |
|---|---|---|
| market_variants_raw.csv | Every variant on TopAuto's new-car price list, as the site shows it | `src/scrape_topauto.py` |
| market_spec_sheets.csv | 2,573 figures from makers, ANCAP, motoring articles and spec sites, each with its source | Edited by hand |
| market_cars_clean.csv | One row per variant in real units, with the same columns as cars_clean.csv and some extra | `src/prepare_market.py` |
| market_marks.csv | The same cars, on the same scale as marks.csv | `src/prepare_market.py` |

`src/explore_market.ipynb` does the steps of `explore.ipynb` on the whole market. `prepare_market.py` only reads cars_clean.csv, so the 70 cars and the saved picks are not affected.

`p1.py` and `make_picks.py` use market_cars_clean.csv, without panel vans and minibuses. The pick screen only shows cars whose seats, airbags, clearance, warranty, service plan and fuel use are known. The first 161 picks were made with the 70 cars and use the car_ids of cars_clean.csv, so keep that file.

Order to rebuild: `prepare_data.py`, `prepare_market.py`, then `prepare_data.py` again if there are new picks.

Both marks files use one scale: 0 is the worst of the 70 cars and 1 is the best. So old and new picks can be used together. Cars outside that range get marks below 0 or above 1, for example a price mark of -1.4 for the most expensive car.

### Extra columns

| Column | Meaning |
|---|---|
| body_detail | Body shape as TopAuto lists it, such as "Pick-up - Double Cab" |
| kwh_100km | Energy use of electric cars, and of plug-in hybrids where TopAuto lists it |
| battery_empty_l_100km | Petrol use of plug-in hybrids once the battery is empty. Blank where only the figure with a charged battery is listed |
| fuel_as_listed | The original fuel or energy text, including plug-in hybrids |
| engine, power_kw, torque_nm, doors, date_introduced | From TopAuto |
| plan_type | Service or maintenance plan, as TopAuto lists it |
| top50_car_id | The car_id in cars_clean.csv, where it is the same variant at the same price |
| from_top50_table | Which cells were filled from cars_clean.csv |
| from_other_sources | Which cells did not come from the South African maker or cars_clean.csv, and the kind of source |
| overseas_stars, overseas_programme, overseas_year, overseas_detail | Rating from a test programme abroad. Not used in the marks (see below) |
| source | The TopAuto page for the variant |

### Decisions

- **Which figure wins:** the South African maker's, always. Cells still blank are filled from cars_clean.csv, then from the kinds of source below, in that order. Seats, boot, warranty and service plan are shared between grades of a model with the same fuel type (not for bakkies, vans and minibuses). Airbags, clearance and electric range are only copied to the very same variant.
- **market_spec_sheets.csv** is read from top to bottom, and a later line beats an earlier one. `variant_pattern` is a regular expression searched for in the car's title; blank means every variant. A blank `value` clears the cell on purpose. This is for `maker` lines. For the other kinds, the first line that fits a blank cell counts, and they never change a figure that is already there.
- **source_type** in market_spec_sheets.csv says who the figure is from:

  | source_type | Figures | What it is used for |
  |---|---|---|
  | maker | 931 | The maker's South African site or brochure |
  | maker overseas | 345 | The maker's documents for other countries: seats, boot and clearance only. Airbags, warranty and plans can differ here, so those are never taken from abroad |
  | crash test | 48 | ANCAP's seat count, where it lists only one for the model |
  | article | 645 | The Citizen and TopAuto, reporting what is sold in South Africa |
  | spec site | 604 | Used last. sportutilityvehicles.co.za (South African specs per variant), and the car catalogue of the German motoring club ADAC for boot, clearance, seats and electric range only. Airbags are never taken from ADAC, because German cars can have more |

- **Boot of a sports car:** Porsche 911 figures are the front boot. For the Taycan and RS e-tron GT they are the rear boot only.
- **Plug-in hybrids:** TopAuto calls every hybrid "Petrol-electric Hybrid". The plug-ins were picked out by name (`PLUG_IN` in prepare_market.py) and checked by eye. A new model needs checking.
- **Service plan:** 0 km means no plan is included in the price. That is also used where TopAuto lists the plan with an option to leave it out and the maker says it costs extra (Ford). It is blank if TopAuto and the maker disagree in any other way.
- **Airbags marked "not confirmed"** in the note are a count the spec site itself could not confirm, mostly Audi, BMW and Range Rover. Check these first.
- **Mercedes-Benz clearance** is blank for the A-Class, C-Class, CLA, CLE, E-Class and GLA. ADAC gives 85 to 143 mm, which looks like a loaded car and can't be compared with the others.
- **body_type** is broader than in cars_clean.csv ("SUV", not "Compact SUV" or "Midsize SUV"), because TopAuto does not give sizes.
- **units_sold_model** is for the whole model, so don't add it up over the variants.
- Five cars that TopAuto lists twice, with nothing different but the web address, are kept once.

### What is missing

- **How much is known**, out of 1,440 variants: warranty 97%, service plan 94%, seats 97%, clearance 76%, airbags 73%, boot 73% (95% without bakkies and panel vans). 14 variants have none of airbags, boot, clearance or warranty.
- **Airbags** are still the weakest for Porsche, Mercedes-Benz, Bentley, Lexus, Volvo and some Ford Rangers and BMWs. No South African source with a clear total was found, or the sources disagree (BMW X7, Discovery, Sorento, Lexus NX).
- **Seats** are blank for 37 variants, mostly single cabs where the makers do not say if there are two seats or a bench for three (Ranger, 1.9 D-Max, Kia K2500 and K2700), and a few supercars.
- **Second search, 23 December 2026:** about 370 figures were added and 13 wrong ones corrected. The main corrections: the Hyundai i20 Executive has 6 airbags, not 2; BYD service plans now follow its own website; the LDV T60 Utility has no service plan. Left out on purpose: figures that sources disagree about, and power figures that had to be added up by hand.
- **Mazda service plans** have no km limit, so they are blank and the model treats them as typical. That may be unfair to Mazda.
- **Nothing or almost nothing found:** Ashok Leyland, DFSK, Dongfeng Vigo and 007, Changan Star, Foton Truckmate, Fiat Doblo and Maxus eDeliver.
- **Sites that do not allow this:** the South African sites of Audi, Mercedes-Benz, Ford, Peugeot, Citroën, Opel, Fiat, Alfa Romeo, LDV and GAC block scripts. The rules of tatacars.co.za, subaru.co.za one Toyota file server, Kia's document server, TimesLIVE, Business Day, Sowetan and Cape Argus bar AI crawlers, so nothing from them is in the table. **The Citizen** now bars them too. Nothing new was taken from it, but 289 older lines are from there: decide whether to replace them.
- **Sources that disagree:** The Citizen gives the Santa Fe and the MG ZS Pro 1.5T a 7-year warranty, but the makers' pages say 5, so 5 is used. One article gives the Mercedes-Benz G450d a 5-year warranty, but others say all Mercedes-Benz cars have 2 years, so 2 is used (except the GLS, quoted with 5).
- **Prices** are TopAuto's list prices. Against the makers' own lists, all 20 Mazda prices and 69 of 76 Volkswagen prices were the same. Kia's site had a different price for some cars, by up to R100,000 for the Tasman (its site was lower).
- **Before publishing:** TopAuto credits its data to duoporta, a company that sells car data. Get permission or a licence before putting this table on a public or commercial site. cars.co.za, AutoTrader and CAR Magazine were not used, because they block scripts or their terms don't allow it.
