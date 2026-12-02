"""Independent recomputation of the dashboard's coverage outputs (audit, 2 Dec 2026).

Built from docs/SPEC.md sections 2-5 and the raw input files only: it does NOT import health_model, scenarios or any
other app module. Central run (every parameter at `central` in model_params.csv), OECD aid source (the dashboard
default). For each country x scenario it writes, per service line with a coverage measure: people losing the service a
year (2026-2030 mean), the coverage drop in points (mean and 2030) and net money lost a year.

    python audit/recompute.py          -> audit/recompute_results.csv
    python audit/recompute_vs_app.py   -> compares with the app (that script does import the app)
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
MD = ROOT / "model_data"
OUT = ROOT / "audit" / "recompute_results.csv"

COUNTRIES = ["MWI", "MOZ", "KEN", "NGA", "HTI", "ZAF", "PAN", "IRQ"]   # low to upper-middle income, high to low aid
YEARS = [2026, 2027, 2028, 2029, 2030]
COV_LINES = ["hiv_art", "hiv_pmtct", "tb_ds", "tb_dr", "mal_itn", "mal_irs", "mal_cm", "imm"]
# SPEC section 1 "Lines"
DIRECT = {"HIV": ["hiv_art", "hiv_pmtct", "hiv_prev", "hiv_ovc"], "TB": ["tb_ds", "tb_dr"],
          "Malaria": ["mal_itn", "mal_irs", "mal_cm"], "Immunization": ["imm"]}
UNSPEC = {"HIV": "hiv_unspec", "TB": "tb_unspec", "Malaria": "mal_unspec"}
HSS = {"HIV": "hiv_hss", "TB": "tb_hss", "Malaria": "mal_hss"}
CARE = "hiv_care_ct"
TREAT = {"HIV": ["hiv_art"], "TB": ["tb_ds", "tb_dr"], "Malaria": ["mal_cm"]}
PREV = {"HIV": ["hiv_prev", "hiv_pmtct"], "TB": [], "Malaria": ["mal_itn", "mal_irs"]}
TEST_TARGET = {"TB": "tb_ds", "Malaria": "mal_cm"}           # HIV: the linked testing-and-care line
TAG = {"HIV": "hiv", "TB": "tb", "Malaria": "malaria", "Immunization": "imm"}
BUCKET_OF = {l: b for b, ls in DIRECT.items() for l in ls}
DIRECT_CHANNELS = {"Bilateral agency", "NGOs", "Gates direct", "Other"}
# US BLS CPI-U annual averages (for the IRS study costs, 2010 and 2017 US$ -> 2023 US$)
CPI = {2010: 218.056, 2017: 245.120, 2018: 251.107, 2019: 255.657, 2020: 258.811, 2023: 304.702}


def central_params() -> dict:
    p = pd.read_csv(ROOT / "model_params.csv")
    return dict(zip(p.iloc[:, 0], p["central"].astype(float)))


def load_country_inputs() -> pd.DataFrame:
    """country_inputs.csv with blank external shares filled as health_model's docstring describes: the median of the
    countries with a WHO-sourced value in the same WHO region (all such countries if the region has fewer than 3)."""
    ci = pd.read_csv(MD / "country_inputs.csv").set_index("iso3")
    for tag in ("hiv", "tb", "malaria", "malaria_prev", "imm"):
        col, src = f"donor_share_{tag}", f"donor_share_{tag}_source"
        if col not in ci or src not in ci:
            continue
        own = ci[ci[col].notna() & ci[src].fillna("").astype(str).str.startswith("WHO")]
        for iso in ci.index[ci[col].isna()]:
            pool = own[own["who_region"] == ci.at[iso, "who_region"]]
            if len(pool) < 3:
                pool = own
            ci.at[iso, col] = pool[col].median()
    return ci


def v(row, col, default=np.nan):
    x = row.get(col, default)
    try:
        x = float(x)
    except (TypeError, ValueError):
        return default
    return default if np.isnan(x) else x


def scenario_cuts(cells: pd.DataFrame, scen: str) -> np.ndarray:
    """cells x 5 yearly cuts. SPEC section 2."""
    n = len(cells)
    if scen == "baseline":
        return np.zeros((n, 5))
    if scen in ("announced", "announced_gov25"):
        return np.clip(cells[[f"cut_{y}" for y in YEARS]].to_numpy(float), -1, 1)
    if scen == "severe":        # Custom: US 100% direct and via multilaterals; Global Fund and Gavi channels -50%
        out = np.zeros(n)
        chan = {"Global Fund": 0.5, "Gavi": 0.5}
        for i, (s, c) in enumerate(zip(cells["src_grp"], cells["chan_grp"])):
            x = 1.0 if s == "United States" else 0.0
            y = chan.get(c, 0.0)
            out[i] = 1 - (1 - x) * (1 - y)
        return np.repeat(np.clip(out, -1, 1)[:, None], 5, axis=1)
    raise ValueError(scen)


def recompute(iso: str, scen: str, ci, lines, P, gmix, ush, irs_ref, art_ref) -> list:
    row = ci.loc[iso]
    cells = lines[lines.iso3 == iso]
    cut = scenario_cuts(cells, scen)
    usd = cells["usd"].to_numpy(float)
    base = cells.groupby("line")["usd"].sum()
    gross = [pd.Series(usd * cut[:, t], index=cells.index).groupby(cells["line"]).sum().clip(lower=0) for t in range(5)]
    kappa, sigma = P["hss_kappa"], P["hss_service_share"]

    def shares(b):
        cols = [f"unspec_{TAG[b]}_{k}" for k in ("treatment", "prevention", "testing", "rssh", "pm")]
        s = np.array([v(row, c) for c in cols])
        if np.isnan(s).any() or s.sum() <= 0:
            s = np.array(ush[b])
        return s / s.sum()

    def submix(ls, mix, b):
        m = pd.Series({l: mix.get(l, 0.0) for l in ls})
        if m.sum() <= 0:
            m = pd.Series({l: gmix[b].get(l, 0.0) for l in ls})
        return m / m.sum() if m.sum() > 0 else m

    def effective(X):
        """SPEC section 3: money by service line, and the non-service amounts."""
        eff, ns = {}, {}
        for b in DIRECT:
            known = DIRECT[b] + ([CARE] if b == "HIV" else [])
            bm = base.reindex(known).fillna(0.0)
            mix = (bm / bm.sum()).to_dict() if bm.sum() > 0 else gmix[b]
            U = X.get(UNSPEC.get(b, ""), 0.0)
            S = X.get(HSS.get(b, ""), 0.0)
            st, sp, sx, sr, sm = shares(b) if b in UNSPEC else (1, 0, 0, 0, 0)
            S2 = S + U * sr
            add = {l: sigma * S2 * mix.get(l, 0.0) for l in known}
            for l, w in submix(TREAT.get(b, DIRECT[b]), mix, b).items():
                add[l] += U * st * w
            extra = U * sm
            if PREV.get(b):
                for l, w in submix(PREV[b], mix, b).items():
                    add[l] += U * sp * w
            else:
                extra += U * sp
            if b == "HIV":
                add[CARE] += U * sx
            elif b in TEST_TARGET:
                add[TEST_TARGET[b]] += kappa * U * sx
                extra += (1 - kappa) * U * sx
            for l in DIRECT[b]:
                eff[l] = X.get(l, 0.0) + add[l]
            if b == "HIV":
                pool = X.get(CARE, 0.0) + add[CARE]
                eff[CARE], ns[CARE] = kappa * pool, (1 - kappa) * pool
            ns[b] = (1 - sigma) * S2 + extra
        return eff, ns

    eff_base, _ = effective(base)
    theta = 0.25 if scen == "announced_gov25" else 0.0
    L = [float(g.sum()) for g in gross]
    budget = [min(theta * x, x) for x in L]                     # SPEC section 4 (custom, no cap, pro rata)
    net, tb_lost = [], []
    for t in range(5):
        e, ns = effective(gross[t])
        tot = sum(max(x, 0) for x in e.values()) + sum(max(x, 0) for x in ns.values())
        f = budget[t] / tot if tot > 0 else 0.0
        net.append({l: e[l] - f * max(e[l], 0) for l in e})
        tb_lost.append(max(sum(net[t][l] for l in TREAT["TB"]) + ns["TB"] - f * max(ns["TB"], 0), 0.0))

    # SPEC section 5
    markup = 1 / (1 - P["asd_share"])
    ig = row.get("income_group")
    art_cost = v(row, "art_cost_full") * P["uc_art_mult"]
    if np.isnan(art_cost):          # SPEC section 5: only if art_cost_full is missing, site cost x mult x markup
        site = v(row, "art_site_cost")
        if np.isnan(site):          # then the reference table: the country's study, else ARVs + income-scaled non-ARV
            site = art_ref.get(iso)
            if site is None:
                sc = (max(v(row, "gdp_pc", 1000.0), 200.0) / 1000.0) ** P["uc_scale_elast"]
                site = art_ref["arv"] + art_ref["non_arv"] * sc
        art_cost = site * P["uc_art_mult"] * markup
    cost = {"hiv_art": art_cost, "hiv_pmtct": P["uc_pmtct"],
            "tb_ds": v(row, "tb_ds_cost") * P["uc_tb_mult"] * markup,
            "tb_dr": v(row, "tb_dr_cost") * P["uc_tb_mult"] * markup,
            "mal_itn": P["uc_itn"], "mal_cm": P["uc_mal_cm"], "imm": P["uc_imm"],
            "mal_irs": irs_ref[iso] * P["uc_irs_mult"] if iso in irs_ref else P["uc_irs"]}
    inc = v(row, "all_forms_of_tb_incidence_estimated")
    art = v(row, "sh_hiv_artc_zs") / 100
    pm = v(row, "sh_hiv_pmtc_zs") / 100
    par = v(row, "malaria_pop_at_risk")
    irs = v(row, "mal_irs_cov")
    if par > 0:                                                  # spraying coverage: the larger of MAP and implied
        implied = float(np.clip(eff_base["mal_irs"] / cost["mal_irs"] / par, 0, 1))
        if np.isnan(irs) or implied > irs:
            irs = implied
    need_cov = {
        "hiv_art": (v(row, "plhiv"), art),
        "hiv_pmtct": (v(row, "hiv_pos_pregnancies"), pm if not np.isnan(pm) else art),
        "tb_ds": (inc, min(v(row, "sh_tbs_dtec_zs") / 100, 1.0)),
        "tb_dr": (inc * v(row, "tb_rr_share", 0.04), v(row, "tb_rr_cov", 0.45)),
        "mal_itn": (par, v(row, "mal_itn_cov", P["mal_itn_default_use"])),
        "mal_irs": (par, irs),
        "mal_cm": (v(row, "malaria_cases"), v(row, "mal_cm_cov", P["mal_cm_default_cov"])),
        "imm": (v(row, "births"), v(row, "sh_imm_idpt") / 100),
    }
    pm_need, pm_cov = need_cov["hiv_pmtct"]
    pm_covered = pm_need * pm_cov if not (np.isnan(pm_need) or np.isnan(pm_cov)) else 0.0
    tb_base = float(base.reindex(["tb_ds", "tb_dr", "tb_unspec", "tb_hss"]).fillna(0).sum())
    tb_need, tb_cov = need_cov["tb_ds"]
    tb_starts = tb_need * tb_cov
    tb_s = v(row, "tb_prog_ext_share")
    if np.isnan(tb_s):
        tb_s = v(row, "donor_share_tb", 1.0)
    tb_s = float(np.clip(tb_s, 0, 1))
    tb_P = v(row, "tb_prog_funding_usd")
    tb_P = tb_P if tb_P > 0 else np.nan
    tb_new = P["tb_legacy_cfr"] == 0 and tb_starts > 0 and tb_base > 0
    cont = P["continuity"]
    out = []
    for l in COV_LINES:
        need, cov = need_cov[l]
        covered = need * cov if not (np.isnan(need) or np.isnan(cov)) else np.nan
        if l == "hiv_art" and not np.isnan(covered):
            covered = max(covered - pm_covered, 0.0)
        tag = "malaria_prev" if l in ("mal_itn", "mal_irs") else TAG[BUCKET_OF[l]]
        dsh = v(row, f"donor_share_{tag}")
        if np.isnan(dsh) and tag == "malaria_prev":
            dsh = v(row, "donor_share_malaria")
        dsh = 1.0 if np.isnan(dsh) else float(np.clip(dsh, 0, 1))
        units = []
        for t in range(5):
            if tb_new and l in ("tb_ds", "tb_dr"):
                f = min(tb_s * tb_lost[t] / tb_base, tb_lost[t] / tb_P) if not np.isnan(tb_P) else tb_s * tb_lost[t] / tb_base
                u = (0.0 if np.isnan(covered) else covered) * float(np.clip(f, 0, 1)) * (1 - cont)
                units.append(u)
                continue
            n_ = net[t][l] + (net[t][CARE] if l == "hiv_art" else 0.0)
            b_ = eff_base[l] + (eff_base[CARE] if l == "hiv_art" else 0.0)
            c = cost[l]
            if np.isnan(covered):
                u = n_ / c
            elif eff_base[l] / c > covered * dsh:                # donor money buys more than the donor-funded pool
                u = covered * dsh * (n_ / b_ if b_ else 0.0)
            else:
                u = n_ / c
            u *= (1 - cont)
            if not (np.isnan(need) or np.isnan(cov)):
                u = min(u, covered if l == "hiv_art" else cov * need)
            units.append(max(u, 0.0))
        units = np.array(units)
        ok = need > 0 and not np.isnan(need)
        out.append({"iso3": iso, "scenario": scen, "line": l, "need": need, "cov0": cov,
                    "net_loss_usd": float(np.mean([net[t][l] for t in range(5)])),
                    "units_lost": float(units.mean()),
                    "cov_drop_pp": float(units.mean() / need * 100) if ok else np.nan,
                    "cov_drop_pp_2030": float(units[-1] / need * 100) if ok else np.nan})
    return out


def main():
    P = central_params()
    ci = load_country_inputs()
    lines = pd.read_csv(MD / "sources" / "oecd" / "dah_lines.csv")
    money = DIRECT["HIV"] + [CARE] + DIRECT["TB"] + DIRECT["Malaria"] + DIRECT["Immunization"]
    gm = lines[lines.line.isin(money)].groupby(["bucket", "line"])["usd"].sum()
    gmix = {b: (gm[b] / gm[b].sum()).to_dict() for b in DIRECT}
    ush = {}
    for b in UNSPEC:
        med = [ci[f"unspec_{TAG[b]}_{k}"].median() for k in ("treatment", "prevention", "testing", "rssh", "pm")]
        ush[b] = [m / sum(med) for m in med]
    ref = pd.read_csv(ROOT / "unit_cost_reference.csv")
    irs = ref[ref["kind"] == "irs_cost"]
    irs_ref = {k: float(val) * CPI[2023] / CPI[int(y)] for k, val, y in zip(irs["key"], irs["value"], irs["cost_year"])}
    infl = lambda val, y: float(val) * CPI[2023] / CPI[int(y)]          # noqa: E731
    art_ref = {k: infl(val, y) for k, val, y in zip(ref.loc[ref.kind == "art_site_cost", "key"],
                                                    ref.loc[ref.kind == "art_site_cost", "value"],
                                                    ref.loc[ref.kind == "art_site_cost", "cost_year"])}
    art_ref.update({k: infl(val, y) for k, val, y in zip(ref.loc[ref.kind == "art_site_default", "key"],
                                                         ref.loc[ref.kind == "art_site_default", "value"],
                                                         ref.loc[ref.kind == "art_site_default", "cost_year"])})
    rows = []
    for iso in COUNTRIES:
        for scen in ("baseline", "announced", "announced_gov25", "severe"):
            rows += recompute(iso, scen, ci, lines, P, gmix, ush, irs_ref, art_ref)
    pd.DataFrame(rows).to_csv(OUT, index=False)
    print(f"wrote {OUT} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
