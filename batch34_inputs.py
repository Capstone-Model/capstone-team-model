"""
Batch 3+4 country inputs (logic review L-43, IMP-03, IMP-11, IMP-04): patch model_data/country_inputs.csv in place
from the evidence tables in audit/logic_review/ (which are built from the raw datasets by audit/batch34_*.py).

    python batch34_inputs.py --shares     # item 2 (L-43): how unspecified money splits by purpose (Global Fund module shares)
    python batch34_inputs.py --art        # item 4 (IMP-03): site-level ART cost per patient-year by country (GHCC, Rosen 2021)
    python batch34_inputs.py --tb         # item 5 (IMP-11): TB course costs (DS, DR) and the MDR/RR share and enrolment
    python batch34_inputs.py --donor      # item 6 (IMP-04): external (donor) share of disease spending, for the cap rule
    python batch34_inputs.py --art-full   # Batch 4b item 2 (L-50): ART cost per patient-year = min(GHCC-based, observed spending), floored and gated
    python batch34_inputs.py --art-full56 # Batch 5+6 item A1: the same with the observed-spending validity test, the Rosen-based floor and the gate on the final value
    python batch34_inputs.py --art-pepfar # Unit-cost review (Nov 2026): --art-full, then raised to PEPFAR Care & Treatment spending per person on ART where higher (the current rule)
    python batch34_inputs.py --donor56    # Batch 5+6 items A2-A3: external share of PUBLIC spending for HIV and immunization; intervention-specific donor shares for the malaria lines
    python batch34_inputs.py --vaccines   # Batch 5+6 item V2: deaths averted per fully immunized child (VIMC) and their timing
    python batch34_inputs.py --tb-programme  # TB redesign (Nov 2026): external share of national TB programme funding (audit/tb_programme.py)

Columns written (all with a `_source` column saying whether the value is the country's own or a fallback):
  unspec_<disease>_{treatment,prevention,testing,rssh,pm}   shares of unspecified money by purpose (sum to 1)
  art_site_cost, art_site_cost_lo, art_site_cost_hi          2023 US$ per patient-year, site level (before the markup)
  tb_ds_cost, tb_ds_cost_lo, tb_ds_cost_hi                   2023 US$ per drug-susceptible course (provider, before markup)
  tb_dr_cost, tb_dr_cost_lo, tb_dr_cost_hi                   2023 US$ per drug-resistant course
  tb_rr_share, tb_rr_cov                                     RR-TB incidence / all-forms incidence; RR enrolment / RR incidence (WHO 2024)
  donor_share_{hiv,tb,malaria,imm}                           external share of spending on the disease (0-1)
  donor_share_malaria_prev                                   external share of public malaria spending (bednets, spraying; Batch 4b item 3)
  donor_share_hiv, donor_share_imm (Batch 5+6 item A2)       external share of PUBLIC spending on HIV / immunization (replaces the all-source share)
  donor_share_mal_itn, _mal_irs, _mal_cm (Batch 5+6 item A3) intervention-specific donor share = donor money for the line / (people covered x unit cost), capped at 1
  imm_dpc, imm_dpc_lo, imm_dpc_hi, imm_dpc_lag0..lag9, imm_dpc_beyond_window, imm_q5_ratio, imm_antigens (Batch 5+6 item V2)
                                                             deaths averted per fully immunized child (VIMC, 2015-19, x Q5 ratio) and by years since vaccination
  tb_prog_ext_share, _source, _year (TB redesign, Nov 2026)  external share of national TB programme funding, WHO, pooled
                                                             over the latest two years with domestic funding reported
  tb_prog_funding_usd (TB redesign)                          the programme's funding a year from all sources, same years
  tb_deaths_who, _lo, _hi, _year (TB redesign)               WHO estimated TB deaths a year (all forms), latest year, 95% interval
  tb_deaths_total (TB redesign fix)                          = all-forms TB deaths (it double-counted HIV-positive TB deaths)
  flag_itn_default, flag_irs_household, flag_irs_implied, flag_map_who_gap (Batch 7 item 14)
                                                             malaria-input caveats L-07, L-21, L-22, L-23 (audit/batch7_flags.py)
Called on its own after the evidence tables change; prepare_model.py (full rebuild) does not rebuild these columns.
"""
from __future__ import annotations

import sys
from pathlib import Path

import warnings

import numpy as np
import pandas as pd

warnings.simplefilter("ignore", pd.errors.PerformanceWarning)   # many new columns on a wide table

ROOT = Path(__file__).resolve().parent
EV = ROOT / "audit" / "logic_review"
CI_PATH = ROOT / "model_data" / "country_inputs.csv"
DISEASES = {"HIV": "hiv", "TB": "tb", "Malaria": "malaria"}
CATS = ["treatment", "prevention", "testing", "rssh", "pm"]


def apply_shares(ci: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_csv(EV / "batch34_gf_shares.csv")
    for d, tag in DISEASES.items():
        x = t[t.disease == d].set_index("iso3").reindex(ci.index)
        for c in CATS:
            ci[f"unspec_{tag}_{c}"] = x[c]
        ci[f"unspec_{tag}_source"] = x["source"]
    return ci


def apply_art(ci: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_csv(EV / "batch34_art_costs.csv").set_index("iso3").reindex(ci.index)
    ci["art_site_cost"], ci["art_site_cost_lo"], ci["art_site_cost_hi"] = t.site_cost, t.site_lo, t.site_hi
    ci["art_site_cost_source"] = t.source
    ci["art_site_cost_year"] = 2023
    return ci


def apply_tb(ci: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_csv(EV / "batch34_tb_costs.csv").set_index("iso3").reindex(ci.index)
    for k in ("DS", "DR"):
        lk = k.lower()
        ci[f"tb_{lk}_cost"], ci[f"tb_{lk}_cost_lo"], ci[f"tb_{lk}_cost_hi"] = t[f"{k}_cost"], t[f"{k}_lo"], t[f"{k}_hi"]
        ci[f"tb_{lk}_cost_source"] = t[f"{k}_source"]
    ci["tb_cost_year"] = 2023
    ci["tb_rr_share"], ci["tb_rr_cov"] = t.rr_share_inc, t.rr_cov
    ci["tb_rr_source"] = np.where(t.rr_share_inc.notna(), "WHO 2024: RR-TB incidence / all-forms incidence; RR patients started on treatment / RR incidence (capped at 1)", "")
    return ci


def apply_art_full(ci: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_csv(EV / "batch4b_art_check.csv").set_index("iso3").reindex(ci.index)
    ci["art_cost_full"], ci["art_cost_full_lo"], ci["art_cost_full_hi"] = t.final_cost, t.final_lo, t.final_hi
    ci["art_cost_full_source"] = t.final_source
    ci["art_cost_full_year"] = 2023
    return ci


def apply_art_pepfar(ci: pd.DataFrame) -> pd.DataFrame:
    """Unit-cost review (11 Nov 2026): the Batch 4b ART cost (batch4b_art_check.csv, as --art-full), then raised to
    PEPFAR's own Care & Treatment spending per person on ART where that is higher (pepfar_art_floor.csv, built by
    audit/pepfar_art_floor.py). Starts from the Batch 4b table each time, so running it twice changes nothing."""
    ci = apply_art_full(ci)
    p = pd.read_csv(EV / "pepfar_art_floor.csv").set_index("iso3").reindex(ci.index)
    fl = p.pepfar_ct_per_patient
    up = fl.notna() & (fl > ci.art_cost_full)
    ci.loc[up, "art_cost_full"] = fl[up]
    ci.loc[up, "art_cost_full_lo"] = fl[up]
    ci.loc[up, "art_cost_full_hi"] = np.maximum(ci.loc[up, "art_cost_full_hi"], fl[up])
    ci.loc[up, "art_cost_full_source"] = (ci.loc[up, "art_cost_full_source"] + "; raised to PEPFAR Care & Treatment "
                                          "spending per person on ART " + fl[up].round(0).astype(int).astype(str)
                                          + " (FY2022-24, data.pepfar.gov; audit/pepfar_art_floor.py)")
    return ci


def apply_art_full56(ci: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_csv(EV / "batch56_art_cost.csv").set_index("iso3").reindex(ci.index)
    ci["art_cost_full"], ci["art_cost_full_lo"], ci["art_cost_full_hi"] = t.new_cost, t.new_lo, t.new_hi
    ci["art_cost_full_source"] = t.new_source
    ci["art_cost_full_year"] = 2023
    return ci


def apply_donor56_hiv_imm(ci: pd.DataFrame) -> pd.DataFrame:
    """Batch 5+6 item A2 (L-51): the HIV and immunization pools use the external share of PUBLIC spending."""
    t = pd.read_csv(EV / "batch56_donor_share.csv").set_index("iso3").reindex(ci.index)
    for b, tag in (("HIV", "hiv"), ("Imm", "imm")):
        ci[f"donor_share_{tag}"] = t[f"{b}_pub_share"]
        ci[f"donor_share_{tag}_source"] = t[f"{b}_pub_source"]
        ci[f"donor_share_{tag}_year"] = t[f"{b}_year"]
    return ci


def apply_donor56_malaria(ci: pd.DataFrame) -> pd.DataFrame:
    """Batch 5+6 item A3: intervention-specific donor shares for bednets, spraying and case management."""
    t = pd.read_csv(EV / "batch56_donor_share.csv").set_index("iso3").reindex(ci.index)
    for l in ("mal_itn", "mal_irs", "mal_cm"):
        ci[f"donor_share_{l}"] = t[f"{l}_share"]
        ci[f"donor_share_{l}_source"] = t[f"{l}_share_source"]
    return ci


def apply_vaccines(ci: pd.DataFrame) -> pd.DataFrame:
    """Batch 5+6 item V2: deaths averted per fully immunized child (VIMC) and their timing by years since vaccination."""
    t = pd.read_csv(EV / "batch56_vaccine_country.csv").set_index("iso3").reindex(ci.index)
    cols = ["imm_dpc", "imm_dpc_lo", "imm_dpc_hi", "imm_q5_ratio", "imm_dpc_beyond_window"] + [f"imm_dpc_lag{k}" for k in range(10)]
    for c in cols:
        ci[c] = t[c]
    ci["imm_antigens"], ci["imm_antigens_excluded_zero_coverage"] = t.imm_antigens, t.imm_antigens_excluded_zero_coverage
    ci["imm_dpc_source"], ci["imm_in_vimc"] = t.imm_dpc_source, t.imm_in_vimc
    return ci


def apply_flags(ci: pd.DataFrame) -> pd.DataFrame:
    """Batch 7 item 14: per-country flags for the malaria-input caveats L-07, L-21, L-22, L-23 (audit/batch7_flags.py)."""
    t = pd.read_csv(EV / "batch7_flags.csv").set_index("iso3").reindex(ci.index)
    for c in ("flag_itn_default", "flag_irs_household", "flag_irs_implied", "flag_map_who_gap"):
        ci[c] = t[c].fillna(False).astype(bool)
    return ci


def apply_tb_programme(ci: pd.DataFrame) -> pd.DataFrame:
    """TB redesign (Nov 2026): the external share of national TB programme funding (audit/tb_programme.py), the share of
    the programme a full cut of donor TB money removes."""
    t = pd.read_csv(EV / "tb_programme_share.csv").set_index("iso3").reindex(ci.index)
    for c in ("tb_prog_ext_share", "tb_prog_ext_source", "tb_prog_ext_year", "tb_prog_funding_usd",
              "tb_deaths_who", "tb_deaths_who_lo", "tb_deaths_who_hi", "tb_deaths_who_year"):
        ci[c] = t[c]
    # tb_deaths_total was all-forms deaths + HIV-positive TB deaths, but WHO's all-forms figure already includes the
    # HIV-positive deaths (South Africa 54,000 = 25,000 HIV-negative + 29,000 HIV-positive, counted as 83,000): it is the
    # all-forms figure (prepare_model.py now builds it the same way)
    af = ci["all_forms_of_tb_number_of_deaths_estimated"]
    ci["tb_deaths_total"] = af.where(af.notna(), ci["tb_hivplus_number_of_deaths_estimated"])
    return ci


def apply_donor(ci: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_csv(EV / "batch34_donor_share.csv").set_index("iso3").reindex(ci.index)
    for b, tag in (("HIV", "hiv"), ("TB", "tb"), ("Malaria", "malaria"), ("Malaria_prev", "malaria_prev"), ("Immunization", "imm")):
        ci[f"donor_share_{tag}"] = t[f"{b}_share"]
        ci[f"donor_share_{tag}_source"] = t[f"{b}_source"]
        ci[f"donor_share_{tag}_year"] = t[f"{b}_year"]
    return ci


def main():
    ci = pd.read_csv(CI_PATH).set_index("iso3")
    done = []
    if "--shares" in sys.argv:
        ci, done = apply_shares(ci), done + ["shares"]
    if "--art" in sys.argv:
        ci, done = apply_art(ci), done + ["art"]
    if "--tb" in sys.argv:
        ci, done = apply_tb(ci), done + ["tb"]
    if "--donor" in sys.argv:
        ci, done = apply_donor(ci), done + ["donor"]
    if "--art-full" in sys.argv:
        ci, done = apply_art_full(ci), done + ["art-full"]
    if "--art-full56" in sys.argv:
        ci, done = apply_art_full56(ci), done + ["art-full56"]
    if "--art-pepfar" in sys.argv:
        ci, done = apply_art_pepfar(ci), done + ["art-pepfar"]
    if "--donor56-hiv-imm" in sys.argv:
        ci, done = apply_donor56_hiv_imm(ci), done + ["donor56-hiv-imm"]
    if "--donor56-malaria" in sys.argv:
        ci, done = apply_donor56_malaria(ci), done + ["donor56-malaria"]
    if "--vaccines" in sys.argv:
        ci, done = apply_vaccines(ci), done + ["vaccines"]
    if "--tb-programme" in sys.argv:
        ci, done = apply_tb_programme(ci), done + ["tb-programme"]
    if "--flags" in sys.argv:
        ci, done = apply_flags(ci), done + ["flags"]
    if not done:
        raise SystemExit(__doc__)
    ci.copy().reset_index().to_csv(CI_PATH, index=False)
    print(f"country_inputs.csv updated: {done}; {len(ci)} countries, {ci.shape[1]} columns")


if __name__ == "__main__":
    main()
