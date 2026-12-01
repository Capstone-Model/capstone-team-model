"""Share of 2023 HIV, TB, malaria and vaccine aid that the dashboard countries receive (the All Countries tooltip,
model_section.SCOPE_NOTE).

Aid = IHME DAH (Y2026M09D18), constant 2023 US$, elim_ch == 0, hiv + tb + mal + nch_cnv (vaccines). Country-coded aid
excludes WLD (Global), QZA (Unallocated / unspecified) and INKIND (administrative expenses). "Global" aid = WLD + QZA,
reported as a share of country-coded aid.

usage: python audit/scope_share_2023.py [path to the IHME DAH CSV]
Result (1 December 2026): 88.8% of country-coded aid; global / unallocated aid adds 23.5% on top.
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from country_lists import dropdown_countries  # noqa: E402

DAH = Path(sys.argv[1]) if len(sys.argv) > 1 else \
    Path(__file__).resolve().parents[2] / "capstone_nick/datasets/IHME_DAH_DATABASE_1990_2026_Y2026M09D18.CSV"
COLS = ["hiv_dah_23", "tb_dah_23", "mal_dah_23", "nch_cnv_dah_23"]
NON_COUNTRY = {"WLD", "QZA", "INKIND"}

d = pd.read_csv(DAH, usecols=["year", "recipient_isocode", "elim_ch"] + COLS, low_memory=False)
d = d[(d["elim_ch"] == 0) & (d["year"] == 2023)]
d["v"] = d[COLS].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1)
country = d[d["recipient_isocode"].notna() & ~d["recipient_isocode"].isin(NON_COUNTRY)]
dash = country[country["recipient_isocode"].isin(set(dropdown_countries()))]["v"].sum()
glob = d[d["recipient_isocode"].isin({"WLD", "QZA"})]["v"].sum()
print(f"dashboard countries: {len(dropdown_countries())}")
print(f"share of country-coded aid: {dash / country['v'].sum():.1%}")
print(f"global / unallocated aid, as a share of country-coded aid: {glob / country['v'].sum():.1%}")
