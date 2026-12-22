# South African car market: data sources for a car recommender

Dec 20, 2026 · @Caleb Arendse

## Summary

You can build a solid first version entirely from free data. Use SAPS station-level crime records, Stats SA census and land-cover data for location, tracking-company press releases for model theft risk, and public listing and manufacturer pages for specs and prices. The best data (model-level sales, cars on the road by district, insurance and buyer demographics) is paid, mainly from Lightstone and TransUnion, so treat it as a later upgrade.

Start with these five:

1. [SAPS Annual Crime Records 2005 to 2026](https://www.datafirst.uct.ac.za/Dataportal/index.php/catalog/1012): free, CC-BY, police-station level with coordinates. Your area crime score.
2. Cars.co.za and AutoTrader listing and spec pages: the car feature table and used prices. No API, so collect slowly and check their terms.
3. Tracking and security company lists of targeted models (Fidelity ADT, Tracker, Netstar): the only free model-level theft signal.
4. [Stats SA Census 2022](https://www.statssa.gov.za/?p=18967), [national land cover](https://egis.environment.gov.za/sa_national_land_cover_datasets) and OpenStreetMap: a municipality profile (farming, gravel roads, density) that powers the “bakkie in Makhanda” logic.
5. A short survey of your own: the only way to get persona-to-car labels without paying.

The gap no free source fills is who buys what. Plan the model as a content-based recommender with clustering, and add learned ranking once real users give you feedback (see Modelling approach suggestions).

## New car sales, prices and specs

Free sales data in South Africa is brand-level only; model-level sales and full spec/price catalogues sit behind Lightstone and TransUnion subscriptions. For a personal project, build your own spec catalogue from public listing pages and use media-published top-30 model lists as a popularity signal.

| Source | What it gives you | Access | Usefulness |
| --- | --- | --- | --- |
| [naamsa flash reports](https://nada.co.za/wp-content/uploads/2025/12/Flash_Report_Standard_November_2025_20251201_125740.pdf) | Monthly units by brand and segment (passenger, LCV, MCV, HCV). BMW reports quarterly; Porsche, Bentley, Lamborghini figures are estimates since Dec 2022 | Free PDFs, monthly (mirrored by NADA). Contact datasupport@naamsa.co.za for data | Medium: market share and segment trends, no models |
| Monthly best-seller articles ([TimesLIVE Nov 2026](https://www.timeslive.co.za/motoring/2026-12-02-these-were-sas-best-selling-new-cars-in-november/), [Cars.co.za](https://www.cars.co.za/motoring-news/Toyota-goes-big-SAs-new-vehicle-sales-in-September-2026/359693/)) | Top 30 models by units each month, credited to Lightstone and naamsa | Free to read; copy figures by hand into a CSV | Medium: a popularity prior per model |
| [Lightstone Auto](https://corporate.lightstone.co.za/automotive-market-intelligence) | AutoMSA (new prices and specs), AutoStats (sales), AutoParc (cars on the road by model and licensing district), AutoRVF (residual values), AutoDSA (buyer demographics) | Paid, enquiry only. No public API or free tier listed | Very high, but cost is the barrier. Worth asking about student or research access |
| TransUnion Auto (formerly Mead & McGrouther) | Industry-standard new and used retail/trade values by model code | Paid dealer/insurer product; consumer valuations on its site | High for pricing, hard to get in bulk |
| Manufacturer websites (Toyota, Suzuki, VW, Chery etc.) | Official prices, trims, specs, service plans | Public pages; scraping subject to each site’s terms | High, but you maintain it yourself |
| [MarkLines](https://www.marklines.com/en/statistics/flash_sales/automotive-sales-in-southafrica-by-month-2025) | Monthly SA sales by OEM in tables | Partly free, full detail paid | Low to medium: easier tables than PDFs |

Context: the market hit 611,747 new units for Jan to Nov 2026 (up 11.6%), led by the Hilux, Ranger and D-Max bakkies, with Chinese brands like Chery climbing fast ([TimesLIVE](https://www.timeslive.co.za/motoring/2026-12-02-these-were-sas-best-selling-new-cars-in-november/)).

## Used car market and classifieds

The used market is the richest open-ish data you can get: 383,410 used cars worth R160.1bn sold in 2025 at an average R417,584 ([AutoTrader via TimesLIVE](https://www.timeslive.co.za/motoring/2026-02-25-sa-used-car-sales-top-r160bn-in-2025-rising-7-year-on-year/)). None of the big sites offer a public API, so plan on small, polite, personal-use collection or a data partnership.

| Source | What it gives you | Access | Usefulness |
| --- | --- | --- | --- |
| AutoTrader SA (autotrader.co.za) | Largest listing site: price, year, mileage, trim, location, dealer. Annual Car Industry Report plus monthly price and demand stats | No public API. Third-party scrapers exist ([Apify example](https://apify.com/fayoussef/autotrader-co-za-scraper)) but check the site’s terms first. Reports free to read in the press | Very high: price-vs-mileage curves, regional supply, depreciation |
| Cars.co.za | New and used listings, spec pages for most models, and the [Industry Report 2026](https://www.cars.co.za/motoring-news/cars-co-za-industry-report-2026/358484/) (buyer survey: 70.8% rank price first, 52.5% fuel economy; 37.6% first-time buyers) | No public API; listings scrapeable in principle ([Apify example](https://apify.com/rainminer/cars-co-za-scraper)), terms apply. Report via download page | Very high: spec catalogue plus persona survey |
| WeBuyCars (webuycars.co.za) | Large dealer inventory with fixed prices and branch locations | Public site, no API | High for used pricing and branch locations |
| Gumtree and Facebook Marketplace | Private sales, cheaper end of market | Hard to collect; Facebook forbids scraping | Low to medium |
| [TransUnion Auto valuations](https://www.transunion.co.za/product/auto-vehicle-valuations) | Industry-standard retail and trade values (the old Auto Dealers’ Guide) | Paid, contact form; single-car checks for consumers | High as a “fair price” label, but paid |
| [Lightstone Used Vehicle Intelligence](https://corporate.lightstone.co.za/used-vehicle-intelligence) | Used transaction volumes and values | Paid | High, paid |

A good used-car feature set: make, model, variant, year, mileage, price, province/city, seller type, days listed. That supports a depreciation model (price as a function of age, mileage and model) and a “good deal” score against it.

## Vehicle theft and hijacking by model and area

Where crime happens is well covered by free, open SAPS data at police-station level; which models get targeted is only available as press releases from tracking and security companies. Combine the two: an area risk score from SAPS plus a model risk score from the tracking-company lists.

| Source | What it gives you | Access | Usefulness |
| --- | --- | --- | --- |
| [SAPS Annual Crime Records 2005 to 2026 (DataFirst, UCT)](https://www.datafirst.uct.ac.za/Dataportal/index.php/catalog/1012) | Yearly counts per police station with GIS coordinates, including carjacking and theft of motor vehicles | Free download, CC-BY licence (cite DOI 10.25828/5MAW-4H90) | Very high: your main area risk feature |
| SAPS quarterly crime stats (released via [gov.za](https://www.gov.za/news/speeches/minister-firoz-cachalia-release-first-quarter-crime-statistics-28-aug-2026)) | Quarterly carjacking by province and top 30 stations. Example: 3,977 carjackings in Jul to Sep 2026, Gauteng 2,183 ([TopAuto](https://topauto.co.za/news/169823/how-many-cars-are-hijacked-in-joburg-pretoria-and-cape-town-every-day/)) | Free PDFs/slides, need parsing | High: fresher than the annual file |
| Tracker Vehicle Crime Index (press releases) | Hijack vs theft split, province, day and time. Gauteng and KZN are 80% of incidents; private cars split 55% theft, 45% hijack ([TimesLIVE](https://www.timeslive.co.za/motoring/2026-10-29-tracker-data-shows-sharp-decline-in-risk-of-vehicle-crime-over-30-years/), [BusinessTech](https://businesstech.co.za/news/lifestyle/858069/hijackers-have-changed-their-operating-hours-in-south-africa/)) | Free to read, no raw data | Medium: good for rules and UI warnings |
| Fidelity ADT, Netstar, Cartrack, Blue Hawk lists | Most-targeted models. Early 2026: VW Polo, Hyundai Grand i10, Nissan Almera, Toyota Quantum, Hyundai Venue, Suzuki Ertiga, Nissan NP200; Corolla Cross in Gauteng ([BusinessTech](https://businesstech.co.za/news/motoring/850167/8-cars-hijackers-are-targeting-in-south-africa-with-one-new-addition/)) | Free articles; copy into a hand-built table | High: the only model-level signal you’ll get free |
| Stats SA Victims of Crime Survey | Household vehicle theft and hijacking rates by province | Free reports, microdata via DataFirst | Medium |

Two cautions. Targeted-model lists track popularity, so normalise by how many of each model are on the road (sales as a proxy) before calling one riskier. Also, SAPS counts only reported crime and links to the police station, not the victim’s home suburb.

## Location factors: geography, agriculture, roads, fuel

Location is best built as a profile per local municipality (Makana for Grahamstown/Makhanda, for example) joined from free government and open-map data. That profile then nudges the recommendation: lots of farmland and gravel roads favours a bakkie or 4x4; a dense metro favours a small, economical car.

| Source | Feature it gives you | Access | Usefulness |
| --- | --- | --- | --- |
| [Stats SA Census 2022](https://www.statssa.gov.za/?p=18967) and [municipal fact sheets](https://census.statssa.gov.za/assets/documents/2022/Census_2022_Municipal_factsheet-Web.pdf) | Population, age, household size, urban vs rural per municipality; ward-level estimates | Free downloads plus SuperWEB tables; microdata via [DataFirst](https://www.datafirst.uct.ac.za/dataportal/index.php/catalog/1131) | High: the backbone of the location profile |
| [Census of Commercial Agriculture 2017](https://statssa.gov.za/?p=13144) | Farming units, income and employment by province and district | Free PDFs per province | Medium: “how agricultural is this area” |
| [SA National Land Cover (DFFE)](https://egis.environment.gov.za/sa_national_land_cover_datasets) | Satellite land-cover classes (cultivated, plantation, urban, etc.) at fine resolution | Free GIS download; also on [Google Earth Engine](https://gee-community-catalog.org/projects/sa_nlc/index.md) | High: share of cultivated land per municipality |
| OpenStreetMap (Geofabrik South Africa extract) | Road network with surface tags (paved vs gravel), dealership and fuel-station points | Free, ODbL licence (attribution, share-alike on the database) | High: % gravel road per area, distance to services |
| [NaTIS vehicle stats](https://www.natis.gov.za/index.php/statistics/new-vehicle-registrations/new-vehicle-registrations-2020) and [live vehicle population 2022 to 2023](https://ckan.transport-data.org/dataset/vehicle-stock-2022-2023-south-africa) | Registrations and vehicles on the road by class and province | Free Excel/CSV/PDF | Medium: what people in each province actually drive |
| Official fuel price announcements ([gov.za, Mar 2026](https://www.gov.za/news/media-statements/minister-gwede-mantashe-announces-adjustment-fuel-prices-effective-4-march)) | Monthly petrol and diesel prices, inland vs coastal | Free; history compiled by [The Outlier](https://theoutlier.co.za/datadesk/app/dataset/f9b7b634-9437-4e8a-b24a-6f7954cb74d8/slug) | Medium: running-cost estimates |
| Lightstone AutoParc | Cars on the road by model per licensing district | Paid | Very high if you can get it |

Useful derived features: cultivated-land share, gravel-road share, population density, distance to nearest major city, inland vs coastal fuel zone, area crime score (from the SAPS section).

## Insurance and running costs

There is no open insurance-premium dataset in South Africa, and quote sites need personal details, so don’t try to scrape quotes. Instead, estimate an insurance band from the factors insurers publish, anchored on published examples. A 21-year-old in Sandton pays from R1,844 a month on a Polo Vivo, while a 45-year-old in KZN pays from R983 on a Fortuner, mostly because of age and the Polo’s theft risk ([Cars.co.za, 2026](https://www.cars.co.za/motoring-news/how-much-is-car-insurance-in-south-africa/366468/)).

| Source | What it gives you | Access | Usefulness |
| --- | --- | --- | --- |
| [Cars.co.za insurance guide](https://www.cars.co.za/motoring-news/how-much-is-car-insurance-in-south-africa/366468/), [Hippo cost of bestsellers](https://hippo.co.za/blog/insurance/what-it-costs-to-insure-sas-bestselling-cars), [Naked 2026 guide](https://www.naked.insure/car-insurance/guide/how-much-does-car-insurance-cost-in-south-africa-in-2026) | Example premiums by model, age and city; rating factors (age, claims, area, parking, theft rate, parts cost, tracker, mileage) | Free articles; build a small lookup table by hand | Medium: enough for a low/medium/high insurance band |
| AA Kinsey Report ([2020 example](https://aa.co.za/2020-aa-kinsey-report-shows-vehicle-parts-are-getting-more-expensive)) | Cost of a basket of common parts per popular model | Free summaries in the press; check for a current edition | Medium: parts cost feeds insurance and repair cost |
| [AA vehicle rates certificate](https://aa.co.za/vehicle-rates-calculator) | Cost-per-km breakdown (fixed, fuel, maintenance) for a specific vehicle | Free with an AA login, one car at a time | Medium: validate your own cost model |
| SARS travel-allowance cost table | Fixed cost, fuel and maintenance per km by vehicle value band, updated each tax year | Free on sars.gov.za | High: a simple, official total-cost-of-ownership formula |
| Fuel prices (see location section) plus manufacturer fuel-consumption figures | Fuel cost per month for a given commute | Free | High |
| Service plans and warranty terms (manufacturer sites) | Years/km covered | Public pages | Medium: big factor for used buyers |

Suggested approach: a rules-based total-cost-of-ownership estimate (finance + fuel + insurance band + maintenance) shown next to each recommendation, instead of a learned model.

## Buyer personas and demographics

No dataset links “who the buyer is” to “what they bought” for free, so personas will come from published survey reports plus your own questionnaire. Published numbers give you good priors: price is the top factor for 70.8% of buyers and fuel economy for 52.5% ([Cars.co.za Industry Report 2026](https://www.cars.co.za/motoring-news/cars-co-za-industry-report-2026/358484/)); 18 to 35 year-olds made 40% of new-car finance applications at Absa, with R200k to R300k the most popular bracket and over 90% choosing terms longer than 72 months ([EWN, Jun 2026](https://ewn.co.za/2026/06/22/improved-access-to-finance-drives-young-south-africans-towards-new-cars)).

| Source | What it gives you | Access | Usefulness |
| --- | --- | --- | --- |
| [Cars.co.za Industry Report 2026](https://www.cars.co.za/motoring-news/cars-co-za-industry-report-2026/358484/) | Buyer priorities, age, first-time buyers (37.6%), budget brackets, Chinese-brand shift | Download page on Cars.co.za | High |
| AutoTrader Annual Car Industry Report ([coverage](https://www.timeslive.co.za/motoring/2026-02-25-sa-used-car-sales-top-r160bn-in-2025-rising-7-year-on-year/)) | Search and buying behaviour by brand, price band, province | Free report, released each February | High |
| Bank vehicle-finance commentary (Absa, WesBank) and [TransUnion credit reports](https://www.transunion.co.za/iir/reports/q1-2026) | Age, income bands, loan terms, approval trends | Free press and quarterly PDFs | Medium: affordability rules |
| Stats SA Census 2022 | Household size, children, income by area | Free | Medium: e.g. the share of large families in an area |
| Lightstone AutoDSA | Demographics of actual new-car buyers by model | Paid | Very high, paid |
| Your own survey (Google Forms) | Persona, use case, budget, area, current car, satisfaction | Free; you own it, POPIA consent needed | Very high: the only labelled persona-to-car data you’ll get |
| Reviews and forums (Cars.co.za and AutoTrader reviews, r/southafrica, Hellopeter) | Owner complaints, reliability, what each persona values | Read-only; respect site terms | Medium: text features per model |

Starter persona list to test in your survey: student or first-time buyer, young professional commuter, family with 3+ children, farmer or rural worker, tradesperson or small business, adventure and outdoor, ride-hailing driver, retiree, and luxury or status buyer.

## Finding local dealerships

The location-based lookup you described (“LBC”, likely meaning location-based services) works best as two layers: a free dealership map from OpenStreetMap plus manufacturer dealer locators, then live stock from listing sites. Google Places is the most complete but costs money beyond the free tier.

| Option | What it gives you | Access and cost | Usefulness |
| --- | --- | --- | --- |
| OpenStreetMap via Overpass API ([shop=car](https://wiki.openstreetmap.org/wiki/Tag:shop%3Dcar), with brand and [car sales](https://wiki.openstreetmap.org/Key:car:sales) tags) | Dealer points with name, brand, new/used where tagged | Free, ODbL. Coverage patchy in small towns | High for a free first version |
| [Google Places API (New)](https://developers.google.com/maps/billing-and-pricing/pricing) Nearby/Text Search, type car\_dealer | Most complete list, ratings, opening hours | 5,000 free calls a month on Pro, then $32 per 1,000. Terms restrict storing results long-term | Very high; fine for a personal project if you cache within the rules |
| Manufacturer dealer locators (Toyota, VW, Suzuki, Chery, Ford etc.) | Official franchise dealers per brand with addresses | Public pages, usually backed by a JSON endpoint; check terms | High for “where can I buy this new model” |
| AutoTrader and Cars.co.za dealer pages | Dealers plus their actual stock, price and location | No public API | Very high for “who near me has this car”, via a partnership later |
| WeBuyCars branches | Large used inventory per branch | Public site | Medium to high for used |
| NADA / RMI member dealers | Franchise dealer membership | Contact the association | Low to medium |

For the MVP: geocode the user’s town, query OSM plus the brand’s locator for the recommended model, and link out to an AutoTrader or Cars.co.za search filtered by model and region instead of copying their stock.

## Modelling approach suggestions

You won’t have labelled “this person should buy this car” data at the start, so don’t train one big model. Build a hybrid recommender: a content-based ranker you control, unsupervised clustering for structure and explanations, and supervised models only where real labels exist (used prices, and later user feedback). Your KNN and logistic regression background maps straight onto this.

1. **Car feature table (the foundation).** One row per model/variant: price, body type, seats, boot litres, ground clearance, 4x4, towing, payload, fuel use, safety rating, service plan, plus your derived theft-risk score, insurance band and cost per km. Standardise numeric columns.
2. **Unsupervised: cluster the cars.** k-means or a Gaussian mixture on the standardised features (try PCA or UMAP first to look at the structure). Name the clusters (“city runabout”, “family 7-seater”, “workhorse bakkie”, “soft-road adventure”). These give you explainable segments.
3. **Unsupervised: cluster the places.** Same idea on municipality profiles (cultivated-land share, gravel-road share, density, crime score). You’ll get area types like “metro”, “farming town”, “rural gravel”.
4. **Turn the user into an ideal-car vector.** A short questionnaire (persona, who it’s for, budget, area, use cases, priorities) maps through rules to target features and weights. Example: “mom of 5” sets seats ≥ 7 and boosts safety and boot space; “Makhanda farm work” boosts payload, clearance and diesel.
5. **Rank with weighted KNN.** Apply hard filters (budget, minimum seats), then rank cars by weighted distance to the ideal vector. A multi-criteria method like TOPSIS is a good alternative when users rank their own priorities. Show the top 5 with reasons (“low theft risk in your area”, “cheap to insure for your age”).
6. **Supervised: used-car price model.** Gradient boosting (LightGBM or XGBoost) or a well-built multiple linear regression on log price, using make, model, year, mileage, province and seller type. Use it for a “fair price” estimate and a “good deal” score on listings. This is the one place you’ll have plenty of labels from day one.
7. **Supervised: area theft risk.** Poisson or negative binomial regression on SAPS station counts with a population offset, giving a risk rate per area rather than raw counts.
8. **Learn from users later.** Log clicks, saves and “would you buy this?” ratings. Once you have a few hundred users, train a learning-to-rank model (logistic regression on clicks, or a LightGBM ranker), and eventually collaborative filtering (implicit matrix factorisation).
9. **Evaluate with hand-made personas.** Write 30 to 50 test personas with the cars a knowledgeable person would recommend, and check your top 5 hits them (precision@5). Re-run every time you change the weights.

Optional: use an LLM only to parse free-text input (“I’m a student in Joburg who drives to Durban often”) into your questionnaire fields. Keep the ranking itself in your own model so you understand and can explain it.

## Legal and terms-of-use notes

For a personal project the risk is low if you stick to open data and collect listings slowly for your own analysis. It goes up once the site is public or makes money. This is general guidance, not legal advice.

- **Open data licences:** the SAPS file on DataFirst is CC-BY (cite it); OpenStreetMap is ODbL (credit “© OpenStreetMap contributors”, and share-alike applies if you publish a derived database).
- **Listing sites:** AutoTrader, Cars.co.za and WeBuyCars publish no public API. Read each site’s terms and robots.txt before collecting anything, keep request rates low, don’t republish their listings or photos, and link back to the original ad. Ask them about a data or affiliate partnership before going public.
- **Google Places:** its terms limit how long you may cache results and require Google attribution when you show them.
- **POPIA:** if you collect user details (area, age, family, budget), you need a privacy notice, consent, minimal data and secure storage. Don’t store sellers’ names or phone numbers from listings.
- **Paid data:** Lightstone and TransUnion licences usually forbid redistribution. Ask about student or research pricing if you want them.
