# explore_malaria_names.py
#
# One-off exploration script: inspects the real antimalarial drug names
# DHS recorded in the u422a_## "name of antimalarial" slots, so we can
# match them against our curated commodity list. Not part of the
# production pipeline - purely diagnostic.

import pandas as pd

FACILITY_RECODE_PATH = "data/raw/dhs_spa_2010/facility_recode/KEFC6AFLSR.DTA"

# Just the first 4 name slots for now - enough to see what real drug
# names look like before deciding on a full matching strategy.
columns_to_check = ["u403b_01", "u403b_07"]

df = pd.read_stata(FACILITY_RECODE_PATH, convert_categoricals=True, columns=columns_to_check)

for col in columns_to_check:
    print(f"{col} unique values:")
    for val in df[col].unique()[:15]:
        print(f"  {val}")
    print()