"""EXPERIMENTAL: deaths from cuts to maternal, newborn, child and nutrition aid (Layer 1) and to health-systems aid
(Layer 2), alongside the core model (HIV, TB, malaria, vaccines = Layer 0), which this module never changes.

Units: every rate is deaths over 2026-2030 per US$ of aid lost each year (2026-2030 average), as in the core model.

Layer 1, four service lines (each: US$ lost -> people losing the service -> deaths), plus other reproductive health:
  A1 maternal health aid       -> births losing skilled care      -> intrapartum newborn deaths and maternal deaths
  A2 family planning aid        -> couple-years of protection lost -> maternal deaths in pregnancies not averted
  B1 nutrition aid (a share)    -> children with SAM not treated   -> deaths (risk scaled by the country's U5MR)
  B2 other child health aid     -> pneumonia / diarrhoea episodes not treated in the community -> deaths
  other reproductive health     -> the aid-weighted average of A1 and A2
  * Unit costs that are site costs are marked up by 1 / (1 - asd_share), as in the core model.
  * Donor-funded-pool rule (as health_model._units_lost): units lost never exceed the aid-funded part of current
    coverage (people in need x coverage x aid share), x the share of the money lost.
  * Deaths per person losing a service follow the Lives Saved Tool form: cause deaths / (people in need x
    (1 - coverage x efficacy)) x efficacy, with WHO/UNICEF MCEE cause-specific deaths and the under-5 mortality trend.
  * Caps: a full loss of an area's aid can cause at most lay_cap_share of the deaths from the causes it targets
    (mothers; intrapartum newborns; severe-wasting deaths; pneumonia; diarrhoea; child causes together).
Layer 2, health systems:
  * General health-systems (SWAp) aid is split across the country's other aid in proportion to spending (the core
    model's four diseases and the Layer 1 groups; other areas, which are not modelled, get 0) and saves
    lay_hss_effectiveness x the lives per US$ of the area it lands on. Core-disease lives per US$ are the core model's
    own (model_data/sources/<source>/allocation/cost_per_life.csv, central).
  * The health-systems parts of reproductive & maternal and newborn & child aid get their own group's rate x
    effectiveness. Health-systems money landing on a Layer 1 group only fills the room left under that group's cap.

Government response: only "Replace a set share" is applied (the same share of these areas' aid is replaced).
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

import health_model as hm
import scenarios as scn

L1_LINES = ["maternal", "family_planning", "rmh_other", "nutrition", "child_other"]
L2_LINES = ["health_systems", "rmh_hss", "nch_hss"]
LINES = L1_LINES + L2_LINES
LAYER = {**{l: 1 for l in L1_LINES}, **{l: 2 for l in L2_LINES}}
LABEL = {"maternal": ("Skilled Birth Care", "maternal health aid"),
         "family_planning": ("Family Planning", "contraception"),
         "rmh_other": ("Other Reproductive Health", "average of the two above"),
         "nutrition": ("Malnutrition Treatment", "severe acute malnutrition, share of nutrition aid"),
         "child_other": ("Child Pneumonia & Diarrhoea", "community case management"),
         "health_systems": ("General Health Systems", "SWAps, staff, supply chains"),
         "rmh_hss": ("Maternal Health Systems", "systems parts of reproductive & maternal aid"),
         "nch_hss": ("Child Health Systems", "systems parts of newborn & child aid")}
CORE = ["HIV", "TB", "Malaria", "Immunization"]
N_DRAWS, SEED = 400, 7
U5_POP_PER_BIRTH = 4.8          # under-5 population ~ 5 birth cohorts less deaths (assumption)
WOMEN_15_49_SHARE = 0.35        # women 15-49 as a share of the 15-64 population (assumption)


# --------------------------------------------------------------------------- data
@lru_cache(maxsize=4)
def load(source: str) -> dict:
    sdir = hm.source_dir(source)
    cells = pd.read_csv(sdir / "area_cells.csv")
    T = pd.read_csv(hm.MODEL_DIR / "layers" / "country.csv", index_col="iso3")
    base = cells.pivot_table(index="iso3", columns="line", values="usd", aggfunc="sum").reindex(columns=LINES)
    I = hm.load_inputs(source=source)
    isos = sorted(set(base.index) | set(I["lines"].iso3))
    base = base.reindex(isos).fillna(0.0)
    l0 = I["lines"][~I["lines"].line.str.endswith("_hss")]
    l0_base = l0.pivot_table(index="iso3", columns="bucket", values="usd", aggfunc="sum").reindex(
        index=isos, columns=CORE).fillna(0.0)
    cpl = pd.read_csv(sdir / "allocation" / "cost_per_life.csv", index_col="iso3")
    l0_rate = pd.DataFrame({b: cpl[f"l_{b}"].reindex(isos) / 1e6 for b in CORE}).fillna(0.0)
    return {"cells": cells, "T": T.reindex(isos), "base": base, "l0_base": l0_base, "l0_rate": l0_rate, "isos": isos}


# --------------------------------------------------------------------------- rates for one parameter set
def _pool_rate(base_usd: pd.Series, uc, pool_units: pd.Series) -> pd.Series:
    """Units lost per US$ lost (health_model._units_lost): 1 / unit cost, unless aid buys more than the aid-funded
    pool, then the pool x the share of money lost."""
    per = 1.0 / uc
    binds = base_usd / uc > pool_units
    return pd.Series(np.where(binds, pool_units / base_usd.where(base_usd > 0), per), index=base_usd.index).fillna(per)


def _cause(T: pd.DataFrame, k: str, pos: float) -> pd.Series:
    """MCEE deaths for cause k, moved within its interval by pos (-1 low, 0 estimate, +1 high)."""
    c = T[f"d_{k}"]
    edge = T[f"d_{k}_hi"] if pos >= 0 else T[f"d_{k}_lo"]
    return (c + abs(pos) * (edge - c)).fillna(c).fillna(0.0)


def rates(p: dict, d: dict, trend: bool = True) -> tuple[pd.DataFrame, dict]:
    """(country x line deaths 2026-30 per US$ of yearly loss, caps and binding flags) for one parameter set p."""
    T, base = d["T"], d["base"]
    idx = base.index
    g = T["trend_u5mr"].fillna(T["trend_u5mr"].median()) if trend else pd.Series(0.0, index=idx)
    tf = sum((1 + g) ** (y - 1) for y in range(1, 6)) / 5            # core model: D0 x (1 + trend)^(year - 1)
    pos = p["lay_cause_deaths_unc"]
    D = {k: _cause(T, k, pos) * tf for k in ("intrapartum", "alri", "diarrhoea")}
    mat, u5, births = T["maternal_deaths"].fillna(0) * tf, T["u5_deaths"].fillna(0) * tf, T["births"]
    u5pop = births * U5_POP_PER_BIRTH
    med = lambda s: s.fillna(s.median())  # noqa: E731
    f_aid = (med(T["dah_share_the"]) * p["lay_aid_tilt"]).clip(0.02, 0.9)
    markup = 1 / (1 - p["asd_share"])
    info = {}
    # A1 maternal health -> births losing skilled care
    sba = med(T["sba"]).clip(0.05, 0.99)
    r = _pool_rate(base["maternal"], p["lay_cost_birth"] * markup, births * sba * f_aid)
    e_nn, e_m = p["lay_eff_intrapartum_nn"], p["lay_eff_maternal"]
    a1_nn = 5 * r * D["intrapartum"] / (births * (1 - sba * e_nn)) * e_nn
    a1_m = 5 * r * mat / (births * (1 - sba * e_m)) * e_m
    # A2 family planning -> couple-years of protection
    cpr = med(T["cpr"]).clip(0.02, 0.9)
    r = _pool_rate(base["family_planning"], p["lay_cost_cyp"], T["pop_1564"] * WOMEN_15_49_SHARE * cpr * f_aid)
    a2 = 5 * r * p["lay_preg_per_cyp"] * (mat / births) * p["lay_mat_risk_preg"]
    # B1 nutrition -> treatment of severe acute malnutrition (a share of nutrition money)
    s_sam = p["lay_share_nutrition_sam"]
    sam = u5pop * med(T["wasting"]) * p["lay_severe_share"] * p["lay_sam_incidence"]
    r = _pool_rate(base["nutrition"] * s_sam, p["lay_cost_sam"], sam * p["lay_sam_coverage"] * f_aid)
    b1 = 5 * s_sam * r * p["lay_deaths_per_sam"] * (T["u5mr"] / p["lay_u5mr_ref"]).clip(0.2, 2.0)
    # B2 other child health -> community case management of pneumonia and diarrhoea
    sh = p["lay_share_pneumonia"]
    b2 = {}
    for k, share, inc, cov, eff, dd in (
            ("pneu", sh, p["lay_pneumonia_episodes"], med(T["ari_care"]), p["lay_eff_pneumonia"], D["alri"]),
            ("diar", 1 - sh, p["lay_diarrhoea_episodes"], med(T["ort"]), p["lay_eff_ors"], D["diarrhoea"])):
        ep, cov = u5pop * inc, cov.clip(0.05, 0.95)
        r = _pool_rate(base["child_other"] * share, p["lay_cost_iccm"], ep * cov * f_aid)
        b2[k] = 5 * share * r * dd / (ep * (1 - cov * eff)) * eff
    # full-loss deaths (5 years) by sub-line, then caps
    F = pd.DataFrame({"a1_nn": base["maternal"] * a1_nn, "a1_m": base["maternal"] * a1_m,
                      "a2": base["family_planning"] * a2, "b1": base["nutrition"] * b1,
                      "b2_pneu": base["child_other"] * b2["pneu"], "b2_diar": base["child_other"] * b2["diar"]},
                     index=idx).fillna(0.0)
    a12 = (base["maternal"] + base["family_planning"])
    F["rmh_other"] = (base["rmh_other"] * (F["a1_nn"] + F["a1_m"] + F["a2"]) / a12.where(a12 > 0)).fillna(0.0)
    cap = p["lay_cap_share"]
    sam_d = p["lay_sam_attrib"] * u5
    caps = {"mothers": cap * 5 * mat, "intrapartum": cap * 5 * D["intrapartum"], "sam": cap * 5 * sam_d,
            "pneumonia": cap * 5 * D["alri"], "diarrhoea": cap * 5 * D["diarrhoea"],
            "child_all": cap * 5 * (D["alri"] + D["diarrhoea"] + sam_d)}

    def clip_to(cols, limit, name):
        tot = F[cols].sum(axis=1)
        s = (limit / tot.where(tot > 0)).clip(upper=1).fillna(1)
        F[cols] = F[cols].mul(s, axis=0)
        info[f"cap_{name}"] = s < 1

    clip_to(["a1_nn"], caps["intrapartum"], "intrapartum")
    clip_to(["a1_m", "a2", "rmh_other"], caps["mothers"], "mothers")
    clip_to(["b1"], caps["sam"], "sam")
    clip_to(["b2_pneu"], caps["pneumonia"], "pneumonia")
    clip_to(["b2_diar"], caps["diarrhoea"], "diarrhoea")
    clip_to(["b1", "b2_pneu", "b2_diar"], caps["child_all"], "child_all")

    per = lambda num, den: (num / den.where(den > 0)).fillna(0.0)  # noqa: E731
    R = pd.DataFrame(0.0, index=idx, columns=LINES)
    R["maternal"] = per(F["a1_nn"] + F["a1_m"], base["maternal"])
    R["family_planning"] = per(F["a2"], base["family_planning"])
    R["rmh_other"] = per(F["rmh_other"], base["rmh_other"])
    R["nutrition"] = per(F["b1"], base["nutrition"])
    R["child_other"] = per(F["b2_pneu"] + F["b2_diar"], base["child_other"])

    # Layer 2: general health-systems aid split by the country's non-systems aid mix; Layer 1 groups keep their caps
    eff = p["lay_hss_effectiveness"]
    mat_g, child_g = ["maternal", "family_planning", "rmh_other"], ["nutrition", "child_other"]
    w = pd.concat([d["l0_base"], base[L1_LINES]], axis=1)
    wsum = w.sum(axis=1)
    share = w.div(wsum.where(wsum > 0), axis=0).fillna(0.0)
    gen_core = (share[CORE] * d["l0_rate"]).sum(axis=1)                       # lives per US$ on the core diseases
    grp_rate = {"m": per(F[["a1_nn", "a1_m", "a2", "rmh_other"]].sum(axis=1), base[mat_g].sum(axis=1)),
                "c": per(F[["b1", "b2_pneu", "b2_diar"]].sum(axis=1), base[child_g].sum(axis=1))}
    gen_usd = {"m": base["health_systems"] * share[mat_g].sum(axis=1),
               "c": base["health_systems"] * share[child_g].sum(axis=1)}
    own_usd = {"m": base["rmh_hss"], "c": base["nch_hss"]}
    l1_m, l1_nn = F[["a1_m", "a2", "rmh_other"]].sum(axis=1), F["a1_nn"]
    l1_c = F[["b1", "b2_pneu", "b2_diar"]].sum(axis=1)
    want = {g: eff * grp_rate[g] * (gen_usd[g] + own_usd[g]) for g in "mc"}
    msh = per(l1_m, l1_m + l1_nn)
    got_m = (np.minimum(want["m"] * msh, (caps["mothers"] - l1_m).clip(lower=0))
             + np.minimum(want["m"] * (1 - msh), (caps["intrapartum"] - l1_nn).clip(lower=0)))
    got_c = np.minimum(want["c"], (caps["child_all"] - l1_c).clip(lower=0))
    info["l2_capped_mothers_newborns"], info["l2_capped_children"] = want["m"] > got_m + 1e-9, want["c"] > got_c + 1e-9
    gen_part = {g: got * per(gen_usd[g], gen_usd[g] + own_usd[g]) for g, got in (("m", got_m), ("c", got_c))}
    R["health_systems"] = per(base["health_systems"] * eff * gen_core + gen_part["m"] + gen_part["c"],
                              base["health_systems"])
    R["rmh_hss"] = per(got_m - gen_part["m"], base["rmh_hss"])
    R["nch_hss"] = per(got_c - gen_part["c"], base["nch_hss"])
    return R.fillna(0.0), {"caps": caps, "full_loss": F, **info}


@lru_cache(maxsize=8)
def rate_draws(source: str, ptab_json: str, trend: bool = True, n_draws: int = N_DRAWS) -> tuple:
    """(central rates, draws x countries x lines array, lines, countries), with the core model's parameter draws."""
    import io
    ptab = pd.read_json(io.StringIO(ptab_json), orient="split")
    d = load(source)
    P0 = {k: float(v[0]) for k, v in hm.draw_params(ptab, 0).items()}
    Rc, _ = rates(P0, d, trend)
    Pd = hm.draw_params(ptab, n_draws, SEED)
    arr = np.stack([rates({k: float(v[i]) for k, v in Pd.items()}, d, trend)[0].to_numpy() for i in range(n_draws)])
    return Rc, arr


# --------------------------------------------------------------------------- losses for a scenario
def yearly_loss(iso3: str, source: str, ctl: dict) -> pd.DataFrame:
    """Lines x years 2026-2030 of US$ lost (rises count as no loss, per line and year), for the dashboard's settings:
    Announced donor cuts uses each cell's workbook cut; Custom uses the scenario's donor and channel cuts (and its
    funding path); 'Replace a set share' replaces that share."""
    d = load(source)
    c = d["cells"][d["cells"].iso3 == iso3]
    yrs = [f"cut_{y}" for y in scn.YEARS]
    if c.empty:
        return pd.DataFrame(0.0, index=LINES, columns=scn.YEARS)
    if ctl["preset"] == scn.ANNOUNCED:
        cut = c[yrs].to_numpy(dtype=float)
    else:
        I = hm.load_inputs(source=source)
        sc = scn.build_scenario(ctl["preset"], ctl["opts"], I["ci"])
        cut = sc.cuts_by_year(c.rename(columns={"line": "bucket"}), iso3, I["trend_map"], None)
        if ctl.get("cut_path"):
            cut = cut * np.asarray(ctl["cut_path"], dtype=float)[None, :]
    lost = pd.DataFrame(c["usd"].to_numpy()[:, None] * cut, columns=scn.YEARS).groupby(c["line"].to_numpy()).sum()
    lost = lost.reindex(LINES).fillna(0.0).clip(lower=0.0)
    mode, theta = ctl["fiscal_t"][0], ctl["fiscal_t"][1]
    return lost * (1 - theta) if mode == "custom" else lost


def country_results(iso3: str, source: str, ctl: dict) -> dict | None:
    """By line: aid now, average yearly loss, deaths 2026-2030 (central, 2.5-97.5%); and the two layer totals."""
    d = load(source)
    if iso3 not in d["base"].index or d["base"].loc[iso3].sum() <= 0:
        return None
    Rc, arr = rate_draws(source, ctl["ptab_json"], bool(ctl.get("trend", True)))
    j = d["isos"].index(iso3)
    loss = yearly_loss(iso3, source, ctl).mean(axis=1)
    dc = loss * Rc.loc[iso3, LINES]
    dd = arr[:, j, :] * loss[LINES].to_numpy()[None, :]                        # draws x lines
    rows = pd.DataFrame({"base_usd": d["base"].loc[iso3, LINES], "loss_usd": loss, "deaths": dc,
                         "lo": np.percentile(dd, 2.5, axis=0), "hi": np.percentile(dd, 97.5, axis=0),
                         "layer": pd.Series(LAYER)})
    tot = {}
    for lay in (1, 2):
        m = np.array([LAYER[l] == lay for l in LINES])
        s = dd[:, m].sum(axis=1)
        tot[lay] = (float(dc[m].sum()), float(np.percentile(s, 2.5)), float(np.percentile(s, 97.5)))
    T = d["T"].loc[iso3]
    return {"rows": rows, "totals": tot, "mcee_imputed": bool(T.get("mcee_imputed", False)),
            "per_musd": Rc.loc[iso3, LINES] * 1e6}
