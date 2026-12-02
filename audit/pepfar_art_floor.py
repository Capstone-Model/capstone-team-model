"""
Unit-cost review, HIV (11 Nov 2026): PEPFAR's own Care & Treatment spending per person on ART, by country, used as a
second floor under the ART cost per patient-year (country_inputs.csv art_cost_full). Read-only with respect to the model.

    python audit/pepfar_art_floor.py

Why a floor: art_cost_full is the full cost of a patient-year of treatment, from all funders. PEPFAR's Care & Treatment
spending per patient at the sites it supports is only PEPFAR's part, so the full cost cannot be lower. The PEPFAR figure
is never used to lower a cost or to set its level. Where PEPFAR gives mainly technical assistance and buys no ARVs (for
example India, Vietnam, Laos, the Philippines), its figure is far below the full cost, and as a floor it then has no
effect.

Inputs (raw downloads, not committed; datasets/ is gitignored):
  datasets/PEPFAR/PEPFAR_OU_Budgets_and_Program_Expenditures.txt  from data.pepfar.gov/media/fin_mngt/
      PEPFAR_OU_Budgets_and_Expenditures.zip (PEPFAR Spotlight, "Budgets and Expenditures"): expenditure by country,
      program area and year (US fiscal years, nominal US$). Program "C&T" = Care & Treatment, every interaction type
      (service delivery and non-service delivery), including ARVs where PEPFAR buys them.
  datasets/PEPFAR/Operating_Unit_by_Fine_Age_and_Sex.txt  from data.pepfar.gov/media/mer_downloadables/
      Operating_Unit_by_Fine_Age_and_Sex.zip (MER results): TX_CURR (people currently on ART at PEPFAR-supported sites),
      Quarter 4 results summed over the age and sex rows; Quarter 3 where Quarter 4 is missing (Nigeria FY2023).

Rule: floor = sum over FY2022-2024 of (C&T expenditure x CPI-U 2023 / CPI-U of the year) / sum of TX_CURR over the same
years, using only years with TX_CURR > 1,000 and at least 2 such years. Pooling the three years damps year-to-year
swings (Angola: US$109 in FY2023, US$275-441 in the other two years).
Caveats: PEPFAR money only; TX_CURR counts every patient at a supported site, including technical-assistance-only sites
(which lowers the figure); C&T also pays for some non-ART care (TB/HIV, advanced disease, cervical cancer screening),
which raises it.
Writes audit/logic_review/pepfar_art_floor.csv; batch34_inputs.py --art-pepfar applies it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import health_model as hm  # noqa: E402

SRC = ROOT / "datasets" / "PEPFAR"
FIN = SRC / "PEPFAR_OU_Budgets_and_Program_Expenditures.txt"
MER = SRC / "Operating_Unit_by_Fine_Age_and_Sex.txt"
OUT = ROOT / "audit" / "logic_review" / "pepfar_art_floor.csv"
YEARS = (2022, 2023, 2024)
CPI = {**hm.CPI_U, 2024: 313.689}          # BLS CPI-U annual averages (2024 as in audit/batch4b_art_check.py)
MIN_TX = 1000                              # a year counts only if PEPFAR reports more than this many people on ART
MIN_YEARS = 2


def main():
    f = pd.read_csv(FIN, sep="\t", thousands=",", low_memory=False)
    m = pd.read_csv(MER, sep="\t", thousands=",", low_memory=False)
    ci = pd.read_csv(ROOT / "model_data" / "country_inputs.csv").set_index("iso3")
    ct = f[f.ISO3.notna() & (f.Program == "C&T")]
    drugs = ct[ct["Sub Program"] == "HIV Drugs"]
    tx = m[m.Indicator == "TX_CURR"]
    rows = []
    for iso in ci.index:
        yrs, exp, n, dr = [], 0.0, 0.0, 0.0
        detail = []
        for y in YEARS:
            e = pd.to_numeric(ct.loc[ct.ISO3 == iso, f"{y} EXPENDITURE"], errors="coerce").sum()
            d = pd.to_numeric(drugs.loc[drugs.ISO3 == iso, f"{y} EXPENDITURE"], errors="coerce").sum()
            t_iso = tx[tx.ISO3 == iso]
            q4 = pd.to_numeric(t_iso[f"{y} Quarter 4 Results"], errors="coerce").sum(min_count=1)
            q = q4 if pd.notna(q4) else pd.to_numeric(t_iso[f"{y} Quarter 3 Results"], errors="coerce").sum(min_count=1)
            if pd.isna(q) or q <= MIN_TX or e <= 0:
                continue
            k = CPI[2023] / CPI[y]
            yrs.append(y)
            exp += e * k
            dr += d * k
            n += q
            detail.append(f"FY{y} {e * k / q:.0f}" + ("" if pd.notna(q4) else " (Q3 TX_CURR)"))
        r = {"iso3": iso, "years": "/".join(map(str, yrs)), "n_years": len(yrs)}
        if len(yrs) >= MIN_YEARS:
            r.update({"ct_exp_2023usd": exp, "tx_curr_sum": n, "pepfar_ct_per_patient": exp / n,
                      "drug_share": dr / exp if exp else np.nan, "by_year": "; ".join(detail)})
        rows.append(r)
    t = pd.DataFrame(rows).set_index("iso3")
    cur = ci.art_cost_full.reindex(t.index)
    t["art_cost_full_before"] = cur
    t["binds"] = t.pepfar_ct_per_patient > cur
    t.to_csv(OUT)
    pd.set_option("display.width", 200)
    have = t.dropna(subset=["pepfar_ct_per_patient"])
    print(f"PEPFAR C&T per patient for {len(have)} of {len(t)} model countries; floor raises {int(have.binds.sum())}:")
    print(have[have.binds][["art_cost_full_before", "pepfar_ct_per_patient", "drug_share", "by_year"]].round(2).to_string())


if __name__ == "__main__":
    main()
