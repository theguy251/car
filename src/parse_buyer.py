"""Turn a sentence about a buyer into questionnaire answers, using a local LLM.

Run:  python3 src/parse_buyer.py "I'm a student in Joburg with R200k, mostly city driving"
Needs Ollama running on this computer. Nothing is sent to the internet.

The LLM only fills in the form. It never picks or ranks cars.
"""
import json
import sys
import urllib.error
import urllib.request

URL = "http://localhost:11434/api/chat"
MODEL = "gemma4:latest"

CHOICES = {
    "area": ["City", "Highway", "Gravel/farm"],
    "use": ["Commuting", "Family", "Work/towing", "Adventure", "E-hailing"],
    "who_for": ["Self", "Student", "Child", "Family", "Business"],
    "fuel": ["Petrol", "Diesel", "Hybrid", "Electric", "No preference"],
    "auto": ["Yes", "No"],
    "four_by_four": ["Yes", "No"],
    "bakkie": ["No preference", "Any bakkie", "Double cab", "Extended cab", "Single cab", "Not a bakkie"],
    "province": ["Gauteng", "Western Cape", "KZN", "Eastern Cape", "Free State",
                 "Limpopo", "Mpumalanga", "Northern Cape", "North West"],
}
# lowest and highest answer we accept
NUMBERS = {"budget": (50_000, 10_000_000), "seats": (1, 16),
           "km_month": (0, 20_000)}

INSTRUCTIONS = """Fill in a car buyer form from the text. Use null for anything the text
does not say: never guess. budget is the full purchase price in rand (R200k = 200000);
use null if only a monthly amount is given. seats is the number of people who must fit.
Work out the province from a town or city if one is named (Joburg = Gauteng)."""


def schema():
    fields = {name: {"type": ["number", "null"]} for name in NUMBERS}
    fields.update({name: {"enum": options + [None]} for name, options in CHOICES.items()})
    return {"type": "object", "properties": fields, "required": list(fields)}


def ask_llm(text):
    body = {"model": MODEL, "stream": False, "format": schema(), "options": {"temperature": 0},
            "messages": [{"role": "system", "content": INSTRUCTIONS},
                         {"role": "user", "content": text}]}
    request = urllib.request.Request(URL, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        return json.loads(json.load(reply)["message"]["content"])


def check(answers):
    """Never trust the LLM: keep only allowed values, and turn the rest into None."""
    clean = {}
    for name, (low, high) in NUMBERS.items():
        value = answers.get(name)
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        clean[name] = value if is_number and low <= value <= high else None
    for name, options in CHOICES.items():
        clean[name] = answers.get(name) if answers.get(name) in options else None
    return clean


def parse_buyer(text):
    """Return (answers, names of the questions we still have to ask)."""
    answers = check(ask_llm(text))
    return answers, [name for name, value in answers.items() if value is None]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Usage: python3 src/parse_buyer.py "describe the buyer here"')
    try:
        found, missing = parse_buyer(" ".join(sys.argv[1:]))
    except urllib.error.URLError as error:
        sys.exit(f"Could not reach Ollama ({error}). Start it with: ollama serve")
    print(json.dumps(found, indent=2))
    print("Still to ask:", ", ".join(missing) or "nothing")
