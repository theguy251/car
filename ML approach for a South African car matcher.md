# ML approach for a South African car matcher

Dec 20, 2026 · @Caleb Arendse

## Summary

Build this as a hybrid recommender, not one big model. A buyer’s answers become a profile vector, every car becomes a feature vector, and the site ranks cars by how well the two match after hard filters (budget, seats, licence type) have removed the impossible ones.

You have no user data on day one, so the first version is content-based: hand-set weights plus KNN-style similarity, which you already know. Unsupervised learning (clustering, embeddings) comes in to discover buyer personas and car segments. Once real people use the site, their clicks and saves let you train a learning-to-rank model that replaces the hand-set weights.

Two supervised side models feed the ranker as features: a theft risk score per model and area, and a used-car price model for the second-hand market. Each is small enough to build and test alone, which suits a two-person, from-scratch project.

## Framing the problem

The task is ranking: given one buyer, order a few hundred car models from best to worst fit. Treating it as classification (“which single car?”) throws away the useful runner-up information and makes evaluation harder.

| Approach | How it works | Needs user data? | Role here |
| --- | --- | --- | --- |
| Content-based | Match buyer features to car features by similarity or a scoring function | No | Version 1 core |
| Knowledge-based | Expert rules and constraints, such as “farm use needs a bakkie or 4x4” | No | Hard filters and starting weights |
| Collaborative filtering | “Buyers like you liked these cars”, learned from interaction history | Yes, a lot | Later, once traffic exists |
| Learning-to-rank | A model learns the weights from clicks, saves and enquiries | Yes, some | Version 3, replaces hand weights |

The cold-start problem is the main constraint: no buyer history and no labels. Content and knowledge-based methods sidestep it, and you should log every search, click and save from the first day so the later models have something to learn from.

You mentioned wanting a more unsupervised approach. Unsupervised methods are useful here for discovery (which buyer types exist, which cars are interchangeable), but the final ranking still needs either rules or labels. Plan for unsupervised learning to produce features and segments, not the final answer.

## Data model

Everything rests on two tables you build yourselves: one row per car model (or model and trim) and one row per buyer profile. Get these right before touching any algorithm.

**Car features** (one row per model and trim)

- Price: new list price in rand, plus expected used price by age (from the price model below)
- Running costs: fuel use (l/100 km), service plan length, insurance group, expected 5-year depreciation
- Practicality: seats, boot litres, towing capacity, payload (bakkies), ground clearance, 4x4 or 2WD
- Comfort and luxury: a 1 to 5 score built from spec lists (leather, climate control, infotainment)
- Safety: airbag count, ESC, ISOFIX, NCAP stars where tested
- Risk: theft and hijack risk score (section below), parts availability, dealer network size
- Derived tags: city car, family, adventure, workhorse, first car, prestige

**Buyer profile features** (from a short questionnaire)

- Budget: cash price or monthly instalment, converted to a price ceiling
- Location: town or suburb, mapped to a police precinct, an urban, peri-urban or rural flag, and road type (tar, gravel, farm)
- Use: commute distance, towing, farm or site work, long road trips, off-road
- Who drives it: student, new driver, parent with n children, retiree, business fleet
- Priorities: a 1 to 5 slider each for economy, safety, comfort, status, reliability and security

**Scaling matters.** KNN and clustering are distance-based, so standardise numeric columns (z-scores), one-hot encode categories, and decide deliberately how much each group of features counts. Rand prices left unscaled will swamp every other feature.

## Staged learning path

Each stage ships a working site and teaches one new technique. Do them in order; every stage reuses the tables from the stage before.

1. **Rules and a weighted score (no ML).** Hard filters remove cars over budget, with too few seats, or 2WD for a farm user. Then score the rest:

   ```latex
   \text{score}(u, c) = \sum_k w_k(u) \cdot f_k(c) \; - \; \lambda \cdot \text{risk}(c, \text{area}(u))
   ```

   The weights come from the buyer’s sliders and persona. This is your baseline, and every later model must beat it.
2. **KNN content matching.** Build an “ideal car” vector from the buyer’s answers and rank real cars by cosine or weighted Euclidean distance to it. Then add “similar cars” on each car page with KNN between cars. You already know this method, so focus on feature scaling and weighting.
3. **Clustering for personas and segments (unsupervised).** Run k-means or a Gaussian mixture on buyer questionnaire answers to find natural buyer types (for example rural workhorse, city first car, large family, adventure weekend). Use the elbow method and silhouette score to pick k, then name the clusters by hand. Cluster cars too, to find which models are interchangeable. Personas become a feature and give each cluster its own default weights.
4. **Embeddings (unsupervised).** Use PCA first to see which car features vary together, then try an autoencoder or matrix factorisation once you have interaction logs. Embeddings place buyers and cars in the same space, so “distance” captures taste that hand-made features miss. Text from reviews and spec sheets can be embedded with a pretrained sentence model for tags like “good on gravel”.
5. **Learning-to-rank (supervised, needs your logs).** Treat each shown car as a row with buyer and car features, and click, save or dealer enquiry as the label. Start with logistic regression (you know it), then gradient-boosted trees such as LightGBM’s LambdaRank. This replaces the hand-set weights from stage 1.
6. **Collaborative filtering (optional, needs scale).** Once a few thousand people have used the site, implicit-feedback matrix factorisation (ALS) adds “people like you saved these”. Blend it with the content score rather than replacing it, since new car models will always be cold-start.

A “big model” in the deep-learning sense is not needed for this problem. The value comes from good features (theft, location, running costs) that South African buyers rarely see together, not from model size.

## Theft and hijack risk score

Model risk as two parts multiplied together: how targeted the car model is, and how much vehicle crime happens where the buyer lives and drives.

```latex
\text{risk}(c, a) = \text{model risk}(c) \times \text{area risk}(a)
```

**Model risk.** Raw “most hijacked” lists mostly reflect what sells most. The 2025 top-10 list (Hilux, Polo Vivo, Fortuner, Ranger, H100, NP200, Picanto, Corolla Cross, D-Max, BMW 3 Series) closely tracks the best-seller charts, and the same [BusinessTech report](https://businesstech.co.za/news/motoring/843561/10-cars-being-targeted-by-hijackers-in-south-africa-with-3-new-additions/) warns that counts must be read against how many are on the road. So normalise: incidents per model divided by units on the road (cumulative NAAMSA sales is a workable proxy). A Poisson or negative binomial regression with log(fleet size) as an offset does exactly this and fits your MLR background. Useful predictors are parts demand, resale value, body type, colour, and whether a factory tracker or immobiliser is standard.

**Area risk.** The [SAPS annual crime records on DataFirst (UCT)](https://www.datafirst.uct.ac.za/Dataportal/index.php/catalog/1012/data-dictionary/F7) cover 2008 to 2023 at police-station level with coordinates, including separate vehicle theft and carjacking counts. Convert counts to a rate per resident or per registered vehicle, then map a buyer’s suburb to its nearest precinct. Keep hijacking and theft separate, because the [Tracker Vehicle Crime Index for January to June 2025](https://www.businessday.co.za/motoring/2025-11-10-rise-in-business-vehicle-hijackings-in-sa-says-tracker-crime-index/) shows the mix differs by region: Gauteng had 57% of incidents, and business-vehicle hijackings ran at 5 times thefts in the Western Cape.

**Using it.** Show risk as a band (low, medium, high) with a one-line reason, and feed it to the ranker with a weight the buyer controls through the security slider. Pair a high score with practical advice, such as tracker cost and insurance impact, rather than only hiding the car.

Open question: Tracker and insurers do not publish model-level counts openly. Ask them for research access, or start with published top-10 lists and treat model risk as a coarse prior.

## Used-car price model

Build this as a separate supervised regression, because it has real labels (asking prices) from day one. It answers “what should this car cost?” and flags listings priced well above or below fair value.

- **Data:** listings from the big classifieds sites (make, model, trim, year, mileage, province, dealer or private, asking price). Check each site’s terms before scraping, or ask about a data feed; dealer listing APIs are often available to registered partners.
- **Target:** log(price), so errors are proportional and depreciation curves become close to linear.
- **Features:** age, mileage, mileage per year, trim, transmission, fuel, province, seller type, service history flag.
- **Models in order:** MLR on log price (your baseline and the most explainable), then KNN regression on similar listings, then gradient-boosted trees (LightGBM or XGBoost), which usually win on tabular data like this.
- **Evaluate** with mean absolute percentage error on a time-based split (train on older listings, test on newer ones), so the model is tested on prices it could not have seen.
- **Remember** asking price is not sale price. Treat predictions as “typical asking price” unless you later get transaction data.

The used model plugs into the main ranker two ways: it gives a realistic budget-matched price for second-hand options, and its depreciation curve feeds the 5-year cost of ownership for new cars. The dealer locator you mentioned sits on top as a lookup step (which nearby listings match the top-ranked models), not as part of the model.

## Insurance cost

Insurance belongs in the model as a monthly cost that depends on both the car and the buyer, because purchase price is a poor guide to it. A [Cars.co.za article from November 2026](https://www.cars.co.za/motoring-news/how-much-is-car-insurance-in-south-africa/366468/) quotes Pineapple’s illustrative comprehensive premiums of R1 844 a month for a Polo Vivo (21-year-old driver, Sandton) against R983 for a Fortuner (45-year-old, KwaZulu-Natal). Driver age, history and the Vivo’s theft risk drive the gap.

| Cover type | What it adds | Indicative premium (R/month) |
| --- | --- | --- |
| Third-party only | Damage you cause to others | 70 to 500 |
| Third-party, fire and theft | Theft and fire damage to your car | 200 to 700 |
| Comprehensive | Accidents, hijacking and hail | 800 to 1 400 or more |

Figures from the same article, which draws on Hippo comparison data.

**How to model it.** Ask the buyer which cover type they want (financed cars usually require comprehensive). Then estimate the premium with a regression on log premium:

- Car features: value, theft and hijack risk score (reuse yours), parts cost, accident frequency for the segment
- Buyer features: age, years licensed, claims history, area, overnight parking (garage, street), tracker fitted, monthly kilometres

This is the same MLR on a log target you already know, then gradient-boosted trees if you have enough rows.

**Getting the labels.** Insurers do not publish rating tables, so you need quotes. Options, from easiest to best: run quotes by hand on comparison sites for 20 to 30 personas on your top 50 cars to build a small labelled set; ask a broker or comparison platform for anonymised data or a quote API; or start with insurance-group style bands (low, medium, high) set from theft risk and parts cost, and refine later. Show the result as a range, not a quote.

The premium feeds total monthly cost (instalment + insurance + fuel + service), which is what most South African buyers really budget against.

## Car-by-car comparison and fit grade

The ranker gives every car a raw score; the grade turns that into something a buyer trusts, and the comparison explains why one close match beats another.

**Fit grade.** Break the score into sub-scores the buyer recognises, each 0 to 100: affordability (total monthly cost against budget), practicality for their use, safety, security (theft and hijack risk in their area), running and insurance costs, and comfort. The overall fit is the weighted sum using the buyer’s own slider weights, then mapped to a letter:

| Fit score | Grade | Meaning shown to the buyer |
| --- | --- | --- |
| 85 to 100 | A | Made for you |
| 70 to 84 | B | Strong match, small trade-offs |
| 55 to 69 | C | Works, but check the weak spots |
| below 55 | D | Poor fit for your needs |

The cut-offs are a starting guess. Once you log saves and enquiries, calibrate them (isotonic regression or Platt scaling) so an A really means a high chance the buyer shortlists it.

**Comparison of close matches.** When the top cars are similar, show them side by side with only the rows that differ, plus a one-line verdict. Mark a near-tie when two overall scores are within about 5 points, and name the deciding factor instead of pretending one clearly wins. Illustrative layout (made-up numbers):

| Factor | Car A | Car B | Car C |
| --- | --- | --- | --- |
| Fit grade | A (88) | B (81) | B (74) |
| Total monthly cost | R9 800 | R10 600 | R9 200 |
| Insurance (comprehensive) | R1 100 | R1 450 | R1 250 |
| Theft risk in your area | Medium | High | Low |
| Boot space | 450 l | 520 l | 380 l |
| Why | Best balance | More space, higher risk | Cheapest, smaller |

**Explaining the grade.** With a weighted score you can show each sub-score’s contribution directly. With a tree model later, use SHAP values to get the same per-feature breakdown, so the “why” line stays honest.

## Evaluating without user data

With no buyers yet, evaluate the recommender with hand-made test cases, then switch to real metrics once traffic arrives.

- **Golden personas:** write 20 to 30 realistic buyers (a Makhanda farmer, a Joburg student on R150k, a Durban mom of five) and, with a friend who knows cars, list the 5 cars each should see. Measure how many of those appear in your top 10 (precision@10) after every change.
- **Sanity rules:** no car over budget in the top 10, no 2WD hatchback for farm use, no two-seater for a family of five. Automate these as tests.
- **Once live:** track click-through and save rate on the top 5, and NDCG@10 offline on logged sessions. Run A/B tests when you replace hand weights with the learned ranker.

## Pitfalls

- **Popularity bias:** best-sellers dominate both theft lists and click logs. Normalise by fleet size and add some diversity to results.
- **Feedback loops:** people can only click what you show. Mix in a few exploratory picks so the logs do not just confirm stage-1 weights.
- **Stale data:** prices and crime stats change yearly. Store the as-of date on every source and re-train on a schedule.
- **Fairness:** area risk uses where someone lives. Present it as advice about the car, not a judgement about the buyer.

## Getting started

Start with a small end-to-end version: 50 cars, a short questionnaire and the stage 1 score, so you have something working within a few weekends and every later model has a baseline to beat.

**First things to build, in order**

- [ ] Set up a shared repo with Python, pandas, scikit-learn and Jupyter notebooks for exploration
- [ ] Build the car table for the 50 best-selling models: price, fuel use, seats, boot, ground clearance, 4x4, safety, service plan
- [ ] Write the buyer questionnaire (10 to 12 questions) and save answers as a profile vector
- [ ] Write 20 to 30 golden personas with expected top-5 cars, as your test set
- [ ] Code the stage 1 filters and weighted score, plus the A to D fit grade
- [ ] Add a simple results page: top 5 with grades and a side-by-side comparison of the top 3
- [ ] Log every questionnaire, view, save and click from day one (SQLite or Postgres is enough)
- [ ] Download the SAPS station data, compute theft and carjacking rates, and map suburbs to precincts
- [ ] Collect a few hundred used listings and fit the MLR log-price baseline
- [ ] Gather insurance quotes by hand for your personas on the top 50 cars to seed the premium model

**Ideas worth trying once the basics work**

- Total monthly cost calculator that combines instalment, insurance, fuel for the buyer’s commute, and servicing
- “Why not this car?” button that explains what pushed a popular car down the list
- Persona presets (student, family of five, farm, weekend adventure) that pre-fill the sliders
- Area safety badge on each car, with tracker and parking tips when risk is high
- Price check on used listings: fair, high or low against your price model
- Nearby dealer and listing lookup for the top-ranked models, new or second-hand
- Total cost over 5 years including depreciation, so cheaper-to-buy is not mistaken for cheaper-to-own

## Sources

- [SAPS Annual Crime Records 2008 to 2023, DataFirst (UCT)](https://www.datafirst.uct.ac.za/Dataportal/index.php/catalog/1012/data-dictionary/F7)
- [Tracker Vehicle Crime Index, January to June 2025, via BusinessDay](https://www.businessday.co.za/motoring/2025-11-10-rise-in-business-vehicle-hijackings-in-sa-says-tracker-crime-index/)
- [10 cars being targeted by hijackers in South Africa, BusinessTech, November 2025](https://businesstech.co.za/news/motoring/843561/10-cars-being-targeted-by-hijackers-in-south-africa-with-3-new-additions/)
- [How much is car insurance in SA in 2026?, Cars.co.za, November 2026](https://www.cars.co.za/motoring-news/how-much-is-car-insurance-in-south-africa/366468/)
