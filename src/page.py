"""The car picker as a web page: the questions of p1.py in three short steps, then the best five cars.

Run from the project folder:  .venv/bin/python -m streamlit run src/page.py
Then open http://127.0.0.1:8501. Only this computer can open it, and no answer is saved.
Stop it and start it again after a change in data/, because it reads the files once.

The cars come from picker.py, so the page and the terminal can't disagree. The look is in page.css.
"""
from html import escape
from pathlib import Path

import streamlit as st

import p1
from charging import WARNINGS
from pictures import credits, picture
from picker import find_cars, what_would_help

HERE = Path(__file__).resolve().parent
ASKED = {q["id"]: q for q in p1.QUESTIONS}
STEPS = {1: "Your money", 2: "How you drive", 3: "The car"}
CHANGE = {1: "Change money", 2: "Change driving", 3: "Change car"}
RESULTS = 4

# The step that asks each question. A new question in p1.py has to be added here: a test checks it
STEP_OF = {"budget": 1, "deposit": 1, "luxury": 1,
           "use": 2, "area": 2, "km_month": 2, "province": 2, "metro": 2,
           "seats": 3, "fuel": 3, "auto": 3, "four_by_four": 3, "bakkie": 3}

# What the page calls an answer, where the terminal's word is short or technical
WORDS = {"Work/towing": "Work or towing", "Adventure": "Adventure and camping", "E-hailing": "E-hailing, like Uber or Bolt",
         "City": "In the city", "Highway": "On the highway", "Gravel/farm": "On gravel or farm roads",
         "KZN": "KwaZulu-Natal"}
MAKES = {1: "Mainstream", 2: "Premium", 3: "Luxury"}
MOST_SEATS = 9
EXAMPLES = [("Suzuki", "Swift", "Hatchback"), ("Toyota", "Hilux", "Bakkie"), ("Toyota", "Corolla Cross", "Crossover"),
            ("Kia", "Carens", "MPV")]


# ------------------------------------------------------------ words and figures
def rand(amount, nearest=1):
    """R349 900, with spaces that never break over two lines."""
    return "R" + f"{round(amount / nearest) * nearest:,.0f}".replace(",", "\u00a0")


def number(amount):
    return f"{amount:,.0f}".replace(",", "\u00a0")


def word(answer):
    return WORDS.get(answer, answer)


def seats_word(seats):
    return f"{seats}+" if seats == MOST_SEATS else str(seats)


def answers_text(step):
    """The answers of one step in a few words, for the results page."""
    given = {key: st.session_state.get(key) for key, of in STEP_OF.items() if of == step}
    if step == 1:
        deposit = f"{rand(given['deposit'])} deposit" if given["deposit"] else "no deposit"
        return f"Up to {rand(given['budget'])}, {deposit}, {MAKES[given['luxury']].lower()} make"
    if step == 2:
        home = word(given["province"])
        if given["province"] in p1.METROS:
            home += ", in a big city" if given["metro"] else ", outside the big cities"
        return f"{word(given['use'])}, mostly {word(given['area']).lower()}, {number(given['km_month'])} km a month, {home}"
    parts = [f"At least {given['seats']} seats", "any fuel" if given["fuel"] == "No preference" else given["fuel"].lower()]
    parts += ["automatic only"] * (given["auto"] == "Yes") + ["4x4 or all-wheel drive only"] * (given["four_by_four"] == "Yes")
    return ", ".join(parts + [given["bakkie"].lower()] * (given["bakkie"] != "No preference"))


LABELS = {"budget": "Highest price", "deposit": "Deposit", "luxury": "Kind of make", "use": "Main use",
          "area": "Mostly drives", "km_month": "Distance", "province": "Province", "metro": "In a big city",
          "seats": "Seats", "fuel": "Fuel", "auto": "Must be automatic", "four_by_four": "Must be 4x4 or all-wheel drive",
          "bakkie": "Bakkie"}
# predict.py's reasons about "our pickers", for someone who has never heard of them
PICKERS = {"a make our pickers like": "often chosen in our car comparisons",
           "a make our pickers like less": "less often chosen in our car comparisons"}

# What to change when no car fits
TO_LOOSEN = {"budget": "Raise your highest price to {price}", "seats": "Look at cars with fewer seats",
             "fuel": "Look at every fuel", "auto": "Look at manual cars too",
             "four_by_four": "Look at cars without 4x4 or all-wheel drive", "bakkie": "Look at other body types"}
LOOSER = {"seats": 2, "fuel": "No preference", "auto": "No", "four_by_four": "No", "bakkie": "No preference"}


# ------------------------------------------------------------ the questions
def ask_amount(key, label, **more):
    # persist_state keeps the answer while another step is on the screen
    return st.number_input(label, min_value=0, value=None, key=key, persist_state="session", **more)


def ask_choice(key, label, options=None, first=None, show=word, **more):
    """One of the terminal's options. first is chosen from the start, for questions most people can skip."""
    if key not in st.session_state and first is not None:
        st.session_state[key] = first
    return st.pills(label, options or ASKED[key]["options"], format_func=show, key=key, required=True,
                    persist_state="session", **more)


def money():
    budget = ask_amount("budget", "What is the most you can pay for the car?", step=10000, placeholder="For example 350000",
                        help="The price of the car itself, also if you will pay it off.")
    if budget and budget < cheapest():
        st.html(f'<p class="missing" role="alert">The cheapest new car is {rand(cheapest())}. Fill in the price of the car, '
                "not what you can pay a month.</p>")
    else:
        st.caption(f"That is {rand(budget)}." if budget else f"In rand. The cheapest new car is {rand(cheapest())}.")
    deposit = ask_amount("deposit", "How much deposit can you pay? (optional)", step=5000, placeholder="0")
    st.caption(f"That is {rand(deposit)}. It lowers the monthly cost, not which cars you see." if deposit
               else "It lowers the monthly cost, not which cars you see.")
    ask_choice("luxury", "What kind of make do you want?", options=list(MAKES), first=1, show=MAKES.get,
               help="Mainstream is for example Toyota or Suzuki, premium is for example Volvo or BMW.")
    st.caption("This is a wish, not a rule. Other makes can still come up.")


def forget_the_city():
    """Yes for Johannesburg must not become Yes for Cape Town."""
    st.session_state.metro = None


def driving():
    ask_choice("use", "What will you mostly use it for?")
    ask_choice("area", "Where do you mostly drive?")
    ask_amount("km_month", "About how many kilometres do you drive a month?", step=100, placeholder="For example 1200")
    st.caption("To work and back 20 km each way is about 900 km a month.")
    province = ask_choice("province", "Which province do you live in?", on_change=forget_the_city)
    if province in p1.METROS:
        ask_choice("metro", f"Do you live in {p1.METROS[province]}?", options=[1, 0], show={1: "Yes", 0: "No"}.get)


def the_car():
    ask_choice("seats", "At least how many seats?", options=list(range(2, MOST_SEATS + 1)), first=5, show=seats_word)
    ask_choice("fuel", "Which fuel?", first="No preference")
    ask_choice("auto", "Must it be an automatic?", first="No")
    ask_choice("four_by_four", "Must it be a 4x4 or all-wheel drive?", first="No")
    if ask_choice("bakkie", "Do you want a bakkie?", first="No preference") == "Single cab" and st.session_state.seats > 3:
        st.caption("A single cab has 2 or 3 seats. You asked for more.")


def needed(step):
    """What has to be answered in this step before going on."""
    keys = [key for key, of in STEP_OF.items() if of == step and key != "deposit"]
    if "metro" in keys and st.session_state.get("province") not in p1.METROS:
        keys.remove("metro")
    return keys


def unanswered(step):
    # 0 is "No" for the big city, but no answer for a distance. No car costs less than cheapest()
    lowest = {"budget": cheapest(), "km_month": 1}
    given = {key: st.session_state.get(key) for key in needed(step)}
    return [key for key, answer in given.items() if answer is None or answer < lowest.get(key, answer)]


def go_to(step):
    st.session_state.step, st.session_state.missing, st.session_state.moved = step, [], True
    st.query_params["step"] = "cars" if step == RESULTS else str(step)      # for the browser's Back button


def follow_the_address():
    """After the browser's Back or Forward the address has another step than the one on the screen.
    The answers are not in it, so after a reload only the first step can open."""
    asked = st.query_params.get("step", "1")
    step = RESULTS if asked == "cars" else int(asked) if asked in ("1", "2", "3") else 1
    if step != st.session_state.step:
        done = all(not unanswered(earlier) for earlier in STEPS if earlier < step)
        go_to(step if done else 1)


def go_on():
    step = st.session_state.step
    # Someone who came back to change one answer goes straight to the cars again
    to_the_cars = step == len(STEPS) or st.session_state.get("seen_results")
    # The cars need every step: an answer in another one may have been cleared since
    unfinished = [each for each in ([step, *STEPS] if to_the_cars else [step]) if unanswered(each)]
    if not unfinished:
        go_to(RESULTS if to_the_cars else step + 1)
        return
    if unfinished[0] != step:
        go_to(unfinished[0])
    st.session_state.missing = unanswered(unfinished[0])


def loosen(key, answer):
    """From the page without cars: change that one answer and look again."""
    st.session_state[key] = answer
    go_to(RESULTS)


def show_step(step):
    dashes = "".join(f'<i class="{"done" if number_ <= step else ""}"></i>' for number_ in STEPS)
    st.html(f'<p class="where"><span class="road" aria-hidden="true">{dashes}</span>Step {step} of {len(STEPS)}</p>')
    st.header(STEPS[step], anchor=False)
    {1: money, 2: driving, 3: the_car}[step]()

    if st.session_state.get("missing"):
        still = [key for key in st.session_state.missing if key in unanswered(step)]
        if still:
            names = ", ".join(LABELS[key].lower() for key in still)
            st.html(f'<p class="missing" role="alert">Still to answer: {escape(names)}.</p>')
    text = "Show my cars" if step == len(STEPS) or st.session_state.get("seen_results") else f"Next: {STEPS[step + 1].lower()}"
    st.button(text, type="primary", on_click=go_on, width="stretch")
    if step > 1:
        st.button("Back", type="tertiary", on_click=go_to, args=(step - 1,))


# ------------------------------------------------------------ the cars
def answers_now():
    """The answers as p1.main() collects them, and the deposit."""
    answers = {q["id"]: st.session_state[q["id"]] for q in p1.QUESTIONS}
    answers["metro"] = st.session_state["metro"] if answers["province"] in p1.METROS else 0
    return answers, st.session_state.get("deposit") or 0


@st.cache_data(show_spinner=False)
def all_cars():
    return p1.load_cars()


def cheapest():
    return int(all_cars()["price"].min())


@st.cache_data(show_spinner="Comparing the cars")
def best_cars(answers, deposit):
    return find_cars(all_cars(), answers, deposit)


def picture_html(car, scale):
    pic = picture(car["make"], car["model"], car["body_type"])
    note = '<span class="nopic">We have no picture of this car yet</span>' if pic["is_shape"] else ""
    return (f'<div class="pic"><img src="{pic["src"]}" alt="{escape(pic["alt"])}" '
            f'style="--w:{pic["width"]};--scale:{scale};aspect-ratio:{pic["width"]}/{pic["height"]}">{note}</div>')


def month_text(cost):
    if cost["total_low"] is None:
        return "Monthly cost not known"
    low, high = rand(cost["total_low"], 100), rand(cost["total_high"], 100)
    return f"about {low} to {high} a month"


def reasons(title, items, nothing):
    items = [PICKERS.get(item, item) for item in items] or [nothing]
    lines = "".join(f"<li>{escape(item[0].upper() + item[1:])}</li>" for item in items)
    return f"<div><h4>{title}</h4><ul>{lines}</ul></div>"


def rows(pairs):
    return "<dl>" + "".join(f"<div><dt>{escape(name)}</dt><dd>{value}</dd></div>" for name, value in pairs) + "</dl>"


def cost_rows(car):
    cost, unknown = car["cost"], "Not known"
    insurance = f'{rand(cost["insurance_low"], 10)} to {rand(cost["insurance_high"], 10)}'
    if cost["insurance_is_a_guess"]:
        insurance += ". A rough guess: we have no example this expensive"
    energy = {"Electric": "Electricity", "Plug-in hybrid": "Fuel and electricity"}.get(car["fuel_type"], "Fuel")
    diesel = " Diesel is counted at the wholesale price, so expect a little more." if "Diesel" in car["fuel_type"] else ""
    return rows([("Instalment", rand(cost["instalment"], 10)),
                 (energy, unknown if cost["fuel"] is None else rand(cost["fuel"], 10)), ("Insurance", insurance)]) + (
        # The two ends of insurance_low_factor and insurance_high_factor in cost_rates.csv
        "<p class='note'>The low end of the insurance is the average for drivers over 70, the high end for drivers of "
        f"18 to 25.{diesel}</p>")


def about_rows(car):
    make = escape(car["make"])
    blanks = [("Also not known", escape(", ".join(car["not_known"])).capitalize())] if car["not_known"] else []
    return rows([
        (f"Why grade {car['grade']}", f"We expect you to choose it over a typical car that fits your answers {car['percent']}% "
                                      "of the time"),
        ("Seats", car["seats"]), ("Gearbox", car["gearbox"].capitalize()), ("Fuel type", car["fuel_type"]),
        ("Reliability", f"{make}: {car['reliability']}" if car["reliability"] else f"We have no study of {make}"),
        ("Worth after 3 years", f'About {car["resale"]} of its price' if car["resale"]
         else "We have no resale figure for this car"),
        (f"{car['make']} sold a month", car["sales"] or "Not known"),
        ("Hijack target", f'{escape(car["hijack_level"].capitalize())}: {escape(car["hijack_reason"])}'), *blanks])


def warnings(car, chargers):
    """predict.py's reasons against the car, and two that it can leave out. It doesn't score hijacking, and
    it compares cars with each other, so chargers don't count if every car that fits is electric."""
    few = [WARNINGS["few"]] if car["fuel_type"] == "Electric" and chargers == "few" else []
    target = ["named as a hijack target by insurers or security companies"] if car["hijack_level"] == "targeted more" else []
    return list(dict.fromkeys(few + car["watch_out"])) + target


def car_html(car, place, chargers):
    first = place == 1
    return f"""<article class="car{' first' if first else ''}">
<div class="top">{picture_html(car, 3 if first else 2)}
<div class="disc" role="img" aria-label="Grade {escape(car["grade"])}"><b>{escape(car["grade"])}</b></div></div>
<h3><span class="place">{place}</span> {escape(car["name"])}</h3>
<p class="version">{escape(car["variant"])}</p>
<p class="price"><b>{rand(car["price"])}</b><span>{month_text(car["cost"])}</span></p>
<div class="reasons">{reasons("Why it suits you", car["why"], "Close to a typical car for you")}
{reasons("Watch out for", warnings(car, chargers), "Nothing stands out")}</div>
<details><summary>Monthly cost</summary>{cost_rows(car)}</details>
<details><summary>More about this car</summary>{about_rows(car)}</details>
</article>"""


def show_answers():
    """What the visitor answered, with a way back to each step."""
    for step, name in STEPS.items():
        line = st.container(horizontal=True, wrap=False, vertical_alignment="center")
        line.html(f'<p class="said"><b>{name}</b>{escape(answers_text(step))}</p>')
        line.button(CHANGE[step], key=f"change_{step}", type="tertiary", on_click=go_to, args=(step,))


def assumptions(found):
    says = found["assumes"]
    deposit = f'{rand(says["deposit"])} deposit' if says["deposit"] else "no deposit"
    return (f'The monthly costs are estimates: {says["months"]} months at {says["prime_rate"]:g}% with {deposit}, fuel '
            f'or electricity for {number(says["km_month"])} km, and insurance. Servicing, tyres and bank fees come on top.')


def show_nothing(answers):
    st.header("No new car fits all of that", anchor=False)
    helps = what_would_help(all_cars(), answers)
    st.write("Any one of these changes gives you cars to look at:" if helps
             else "No single change is enough. Loosen two or more of your answers below.")
    for help_ in helps:
        text = TO_LOOSEN[help_["key"]].format(price=rand(help_["price"]))
        models = "1 model fits" if help_["models"] == 1 else f"{help_['models']} models fit"
        line = st.container(horizontal=True, wrap=False, vertical_alignment="center")
        line.write(f"{text}. {models if help_['key'] != 'budget' else 'That is the cheapest car that fits'}.")
        answer = help_["price"] if help_["key"] == "budget" else LOOSER[help_["key"]]
        line.button("Show" if help_["models"] == 1 or help_["key"] == "budget" else f"Show {help_['models']}",
                    key=f"loosen_{help_['key']}", type="tertiary", on_click=loosen, args=(help_["key"], answer))


def show_place(found, answers):
    """What living there means for the car: crime and chargers."""
    st.subheader("Where you live", anchor=False)
    crime, chargers = found["crime"], found["chargers"]
    share = "Almost nobody has" if chargers["share"] < 0.01 else f'About {chargers["share"]:.0%} of people have'
    st.html(rows([(name, band.capitalize()) for name, band in crime.items()]
                 + [("Public chargers", f'{chargers["band"].capitalize()}. {share} 3 charging places within 25\u00a0km')]))
    if "high" in crime.values():
        st.write("Budget for a tracker and safe overnight parking, and get an insurance quote before you buy.")
    if found["bakkie_times"]:
        st.write(f'Bakkies are hijacked about {found["bakkie_times"]:.1f} times as often as cars and SUVs in South Africa.')
    st.caption("Crime is compared with the rest of South Africa, from police reports per resident up to September 2026. "
               "Low is less than half the average, high is above average. Low does not mean no risk.")


def show_method(found):
    with st.expander("How we choose"):
        st.write(f"{found['models_that_fit']} models fit your answers. A computer model then puts them in order. It learned "
                 "from people who compared two cars at a time for made-up buyers.")
        st.write("The grade says how well a car does against a typical car that fits your answers: A+ is chosen at least 90% "
                 "of the time, A 75%, B+ 65%, B 50%, and C less than that.")
        st.write("Reliability comes from studies abroad, because no recent one compares makes here, and the cars can differ.")
        st.write(f"Car prices were checked on {found['assumes']['prices_checked']}, and the interest rate and fuel prices on "
                 f"{found['assumes']['rates_checked']}. Ask the dealer for today's price.")


def show_unknown_seats(more):
    if not more["count"]:
        return
    models = "1 more model" if more["count"] == 1 else f"{more['count']} more models"
    with st.expander(f"{models} might fit, but we don't know how many seats"):
        if more["count"] > len(more["cheapest"]):
            st.write("The cheapest:")
        for car in more["cheapest"]:
            st.markdown(f"- {car['name']} ({car['fuel_type'].lower()}), from {rand(car['price'])}")


def show_results():
    answers, deposit = answers_now()
    found = best_cars(answers, deposit)
    if not found["matches"]:
        show_nothing(answers)
        show_answers()
        show_unknown_seats(found["seats_unknown"])
        return
    matches = found["matches"]
    count = {1: "The one car that fits", 2: "Your two best matches", 3: "Your three best matches",
             4: "Your four best matches", 5: "Your five best matches"}[len(matches)]
    st.header(count, anchor=False)
    if any(car["grade"] == "C" for car in matches):
        st.write("Few cars suit these answers well. A car with a C suits you less than a typical car that fits.")
    st.html(f'<p class="lead">{assumptions(found)}</p>')
    show_answers()
    st.html('<div class="cars">' + "".join(car_html(car, i, found["chargers"]["band"]) for i, car in enumerate(matches, 1)) + "</div>")
    show_place(found, answers)
    show_unknown_seats(found["seats_unknown"])
    show_method(found)


@st.cache_data(show_spinner=False)
def credits_html():
    lines = "".join(
        f'<li>{escape(c["name"])}: <a href="{escape(c["page"])}" target="_blank" rel="noopener">{escape(c["artist"])}</a>, '
        f'<a href="{escape(c["licenseUrl"] or c["page"])}" target="_blank" rel="noopener">{escape(c["license"])}</a></li>'
        for c in credits())
    return ("<details class='credits'><summary>Photo credits</summary><p>The pixel pictures were made from these "
            f"photographs, which were cropped, cut out and redrawn in few colours.</p><ul>{lines}</ul></details>")


# The keyboard and a screen reader go to the new heading too, instead of a button that is gone
NEW_STEP = """<script>
(() => {
  document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
  const heading = document.querySelector('[data-testid="stMain"] h2');
  if (heading) { heading.tabIndex = -1; heading.focus({preventScroll: true}); }
})();
</script>"""


def main():
    st.set_page_config(page_title="Car picker", page_icon=str(HERE / "shapes" / "hatchback.png"), layout="centered")
    st.html(HERE / "page.css")
    st.session_state.setdefault("step", 1)
    follow_the_address()
    step = st.session_state.step
    if step == RESULTS:
        st.session_state.seen_results = True
        show_results()
    else:
        if step == 1 and not st.session_state.get("seen_results"):
            row = "".join(picture_html({"make": a, "model": b, "body_type": c}, 2) for a, b, c in EXAMPLES)
            st.html(f'<div class="row" aria-hidden="true">{row}</div>')
            st.title("Which new car suits you?", anchor=False)
            st.html('<p class="lead">Answer three short steps. You get the five new cars on sale in South Africa that suit you '
                    "best, with the reasons, what to watch out for and what each one costs a month.</p>")
        show_step(step)
    st.html(credits_html())
    if st.session_state.pop("moved", False):     # a new step starts at the top, not where the last one ended
        st.html(NEW_STEP, unsafe_allow_javascript=True)


main()
