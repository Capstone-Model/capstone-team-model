"""
Batch 5+6 item V2, follow-up (Dec 2026): add a model country that batch56_vaccines.py missed because it was not in
model_data/dah_lines.csv when that script ran (Panama, modelled only with OECD data). The country is not in VIMC, so it
gets exactly the rule batch56_vaccines.py applies to the other non-VIMC countries (Botswana, Dominican Republic, Libya,
Mauritius): for each routine antigen with WUENIC coverage above zero, the median of the VIMC countries that pass the
Toor Table 3 gate in its WHO region (all passing countries where the region has fewer than 3), for the value, its
low / high and the under-5 share; then the per-country sums and the lag weights from the fitted timing.

The raw files batch56_vaccines.csv reads (VIMC, WUENIC, WPP) are not in the repository, so this works from its saved
outputs (audit/logic_review/batch56_vaccines.csv, batch56_vaccine_timing.csv). WUENIC 2025 coverage for the added
country is written below: WHO WIISE AD_COVERAGES (xmart-api-public.who.int/WIISE), COVERAGE_CATEGORY = WUENIC, 2025,
downloaded 1 December 2026.

    python audit/batch56_vaccines_add_country.py --check   # rebuild DOM and BWA and compare with the saved rows
    python audit/batch56_vaccines_add_country.py           # append PAN to both output files
    python batch34_inputs.py --vaccines                      # then copy into model_data/country_inputs.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "audit" / "logic_review"
LAGS = 10
ANTIGEN = {"HepB": "hepb3", "Hib": "hib3", "PCV": "pcvc", "Rota": "rotac", "Measles": "mcv1", "Rubella": "rcv1",
           "YF": "yfv", "MenA": "menga"}
# WUENIC 2025 (latest year), % coverage; antigens without a WUENIC row are left out, as in batch56_vaccines.py
ADD = {"PAN": {"region": "AMR", "coverage": {"hepb3": 80.0, "hib3": 80.0, "pcvc": 77.0, "rotac": 87.0, "mcv1": 87.0,
                                              "rcv1": 87.0, "yfv": 5.0}}}


def antigen_rows(t: pd.DataFrame, iso: str, region: str, coverage: dict) -> pd.DataFrame:
    """Non-VIMC rows for one country, as batch56_vaccines.py builds them (fallback per antigen)."""
    vimc = t[t.gate_pass.notna()]
    passing = vimc[vimc.gate_pass.astype(bool)]
    reg_med = passing.groupby(["who_region", "disease"])[["dpc_adj", "dpc_lo_adj", "dpc_hi_adj", "u5_share"]].median()
    all_med = passing.groupby("disease")[["dpc_adj", "dpc_lo_adj", "dpc_hi_adj", "u5_share"]].median()
    rows = []
    for dis, ant in ANTIGEN.items():
        if ant not in coverage:
            continue
        if (region, dis) in reg_med.index and len(passing[(passing.who_region == region) & (passing.disease == dis)]) >= 3:
            f, lab = reg_med.loc[(region, dis)], f"WHO region {region} median of passing countries"
        else:
            f, lab = all_med.loc[dis], "median of all passing countries"
        rows.append({"iso3": iso, "disease": dis, "antigen": ant, "coverage_latest": coverage[ant],
                     "final_dpc": f.dpc_adj, "final_lo": f.dpc_lo_adj, "final_hi": f.dpc_hi_adj, "u5_share": f.u5_share,
                     "final_source": f"not in VIMC: {lab}", "who_region": region, "gate_pass": np.nan,
                     "q5_ratio": np.nan, "included": coverage[ant] > 0, "model_country": True})
    return pd.DataFrame(rows)


def country_row(x: pd.DataFrame, iso: str, tm: pd.DataFrame) -> dict:
    """Per-country sums and lag weights (batch56_vaccines.py, 'per model country')."""
    v_u5 = tm.dropna(subset=["weight_within_u5"]).pivot(index="disease", columns="lag", values="weight_within_u5")
    v_later = tm.dropna(subset=["weight_of_lifetime"]).pivot(index="disease", columns="lag", values="weight_of_lifetime")
    inc = x[x.included.astype(bool)]
    rec = {"iso3": iso, "imm_dpc": inc.final_dpc.sum(), "imm_dpc_lo": inc.final_lo.sum(), "imm_dpc_hi": inc.final_hi.sum(),
           "imm_antigens": "/".join(sorted(inc.antigen)),
           "imm_antigens_excluded_zero_coverage": "/".join(sorted(x[~x.included.astype(bool)].antigen)),
           "imm_q5_ratio": np.nan,
           "imm_dpc_source": "; ".join(f"{r.disease}: {r.final_source}" for r in inc.itertuples()),
           "imm_in_vimc": False}
    lag = np.zeros(LAGS)
    for r in inc.itertuples():
        lag[:5] += r.final_dpc * r.u5_share * v_u5.loc[r.disease].to_numpy()
        lag[5:] += r.final_dpc * v_later.loc[r.disease].to_numpy()
    for k in range(LAGS):
        rec[f"imm_dpc_lag{k}"] = lag[k]
    rec["imm_dpc_beyond_window"] = rec["imm_dpc"] - lag.sum()
    return rec


def main():
    t = pd.read_csv(EV / "batch56_vaccines.csv")
    tm = pd.read_csv(EV / "batch56_vaccine_timing.csv")
    co = pd.read_csv(EV / "batch56_vaccine_country.csv")
    if "--check" in sys.argv:
        for iso in ("DOM", "BWA"):
            saved = t[t.iso3 == iso]
            cov = dict(zip(saved.antigen, saved.coverage_latest))
            x = antigen_rows(t[t.iso3 != iso], iso, saved.who_region.iloc[0], cov)
            rec = country_row(x, iso, tm)
            ref = co.set_index("iso3").loc[iso]
            keys = ["imm_dpc", "imm_dpc_lo", "imm_dpc_hi"] + [f"imm_dpc_lag{k}" for k in range(LAGS)]
            print(iso, "max abs diff vs saved:", max(abs(rec[k] - ref[k]) for k in keys))
        return
    for iso, spec in ADD.items():
        if iso in set(t.iso3) or iso in set(co.iso3):
            print(f"{iso} already present; nothing added")
            continue
        x = antigen_rows(t, iso, spec["region"], spec["coverage"])
        rec = pd.DataFrame([country_row(x, iso, tm)])
        # append only the new rows, so the existing rows keep their exact text (no re-formatting of the numbers)
        x.reindex(columns=t.columns).to_csv(EV / "batch56_vaccines.csv", mode="a", header=False, index=False)
        rec.reindex(columns=co.columns).to_csv(EV / "batch56_vaccine_country.csv", mode="a", header=False, index=False)
        print(f"{iso}: {len(x)} antigens added; imm_dpc {rec.imm_dpc.iloc[0]:.5f}")


if __name__ == "__main__":
    main()
