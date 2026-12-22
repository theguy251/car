import numpy as np
import pandas as pd
import sqlite3
#Questions for users -simple

def score_car(car, answers, weights):
    [

    ]

df = pd.read_excel("SA-top-50-car-spec-table-v2-fuel-types.xlsx")

QUESTIONS = [
    {"id": "budget", "text": "What's your max budget (R)?", "type": "number"},
    {"id": "area", "text": "Where do you mostly drive?", "type": "choice",
     "options": ["City", "Highway", "Gravel/farm"]},
    {"id": "seats", "text": "How many seats do you need?", "type": "number"},
    {"id": "luxury", "text": "Luxury level (1-3)?", "type": "number"},
    {"id": "use", "text": "Main use?", "type": "choice",
     "options": ["Commuting", "Family", "Work/towing", "Adventure", "E-hailing"]},
    {"id": "km_month", "text": "Roughly how many km per month?", "type": "number"},
    {"id": "fuel", "text": "Fuel preference?", "type": "choice",
     "options": ["Petrol", "Diesel", "Hybrid", "No preference"]},
    {"id": "auto", "text": "Need an automatic?", "type": "choice", "options": ["Yes", "No"]},
    {"id": "min_safety", "text": "Minimum safety stars (0-5)?", "type": "number"},
    {"id": "province", "text": "Province?", "type": "choice",
     "options": ["Gauteng", "Western Cape", "KZN", "Eastern Cape", "Other"]},
]

answers = {}
for q in QUESTIONS:
    if q["type"] == "choice":
        for i, opt in enumerate(q["options"], 1):
            print(f"{i}. {opt}")
        answers[q["id"]] = q["options"][int(input(q["text"] + " ")) - 1]
    else:
        answers[q["id"]] = float(input(q["text"] + " "))

print(answers)
#Calulate a score for each answer
df_filter = df.loc[df['Range starts from (R)'] <= answers["budget"]]





