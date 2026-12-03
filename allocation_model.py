"""
Allocation model (v7): dividing the same post-cut HIV, TB, malaria and immunization aid by ability to replace aid, cost
per life saved and disease need, year by year 2026-2030.

The method is the team workbook "ALLOCATION MODEL/Allocation_model_v7_modelled_aid.xlsx" (its ReadMe, Methodology and
Assumptions sheets explain every step). This file reads the workbook's per-country results (its values, not its
formulas), re-solves each year's cut from the workbook's own inputs as a check, and runs the four scenarios through this
dashboard's engine. The Reallocation page (views/5_Allocation.py) reads what it writes.

    python allocation_model.py          # writes model_data/allocation/*.csv (under a minute)

The plan, per country i and year t (US$ millions a year):
    pool          HIV, TB, malaria and immunization aid only (IHME 2023, as this dashboard holds it, 65 countries);
                  each year's total is the dashboard's announced-donor-cuts projection for that year
    capacity_it   (new tax revenue for health + budget shift toward health, Kharas & Sarkar room factor)
                  x the share of the country's whole health budget spent on the four diseases; 2026 uses 2027's
    effective_it  capacity_it x 1 / (1 + 8 x need_i) x 1 / (1 + 8 x efficiency_i)
    cut_it        min(70% of 2023 aid_i, lambda_t x effective_it), lambda_t solved so the cuts add up to the projected cut
Within a country, the cut is taken first from the disease where a lost dollar costs the fewest lives (the workbook's
Targeting sheet), each disease's aid lines cut evenly up to 100% before the next.
Four scenarios run through the engine (IHME aid, each year's cut on every aid cell, 400 draws, seed 7):
    red    current split (announced cuts), no new money
    yellow current split + new money      the government adds min(capacity_t, cut_t) in each year (none in 2026)
    green  reallocated + new money
    blue   reallocated, no new money
"""
from __future__ import annotations

import contextlib
import io
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd

HERE = Path(__file__).resolve().parent
WORKBOOK = HERE / "ALLOCATION MODEL" / "Allocation_model_v7_modelled_aid.xlsx"
OUT = HERE / "model_data" / "allocation"
AID_SOURCE = "ihme"                                  # the workbook's aid is this dashboard's IHME aid cells
YEARS = list(range(2026, 2031))
N_DRAWS, SEED = 400, 7
BUCKETS = ["HIV", "TB", "Malaria", "Immunization"]
# the eight services the results report (HIV prevention and orphan care have no coverage measure)
SERVICES = ["hiv_art", "hiv_pmtct", "tb_ds", "tb_dr", "mal_itn", "mal_irs", "mal_cm", "imm"]
PLAN = "plan"
PLAN_LABEL = "Ability to pay + cost per life + need"
SCENARIOS = {"red": "Current split, no new money", "yellow": "Current split + new money",
             "green": "Reallocated + new money", "blue": "Reallocated, no new money"}
# the workbook's lives results (Yearly_Results, 1 Dec 2026, on the engine of that day): the tests check the engine
# here stays close to them
WORKBOOK_DEATHS = {"red": 1260382, "blue": 611649, "yellow": 546248, "green": 170999}


# --------------------------------------------------------------------------- #
# Reading the workbook (values)
# --------------------------------------------------------------------------- #
def _table(ws, header_first: str = "ISO", width: int | None = None) -> pd.DataFrame:
    """The first block of rows under the row whose column A is `header_first`, until column A stops being an ISO code."""
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    h = next(i for i, r in enumerate(rows) if r[0] == header_first)
    out = []
    for r in rows[h + 1:]:
        if not (isinstance(r[0], str) and len(r[0]) == 3):
            break
        out.append(r[:width] if width else r)
    cols = rows[h][:width] if width else rows[h]
    return pd.DataFrame(out, columns=[str(c) for c in cols])


def _col(df: pd.DataFrame, prefix: str) -> pd.Series:
    return df[next(c for c in df.columns if c.startswith(prefix))]


def read_workbook(path: Path = WORKBOOK) -> dict:
    wb = openpyxl.load_workbook(path, data_only=True)
    A = wb["Assumptions"]
    lev = {"need_k": float(A["B26"].value), "eff_k": float(A["B37"].value), "max_cut": float(A["B41"].value),
           "share_scaling": A["B46"].value, "share_floor": float(A["B47"].value), "targeting": A["B43"].value}
    y = _table(wb["Yearly_Results"], width=17)
    y.columns = (["iso3", "country", "aid_2023"] + [f"proj_{t}" for t in YEARS] + [f"plan_{t}" for t in YEARS]
                 + [f"cap_{t}" for t in YEARS[1:]])
    y = y.set_index("iso3")
    y = y.astype({c: float for c in y.columns if c != "country"})
    alloc = _table(wb["Allocation"]).set_index("ISO")
    need = _table(wb["Need"]).set_index("ISO")
    eff = _table(wb["Efficiency"]).set_index("ISO")
    capws = _table(wb["Capacity"]).set_index("ISO")
    tg = _table(wb["Targeting"]).set_index("ISO")
    cpl = _table(wb["Data_CostPerLife"]).set_index("ISO")
    df = y.copy()
    df["income"] = alloc["Income group"]
    df["ks_cluster"] = alloc["K&S cluster"].fillna("none")
    df["need"] = need["NEED USED"].astype(float)
    df["need_source"] = need["Source of need used"]
    df["need_disc"] = 1 / (1 + lev["need_k"] * df["need"])
    df["efficiency"] = eff["EFFICIENCY USED"].astype(float)
    df["eff_disc"] = 1 / (1 + lev["eff_k"] * df["efficiency"])
    # the values the Efficiency sheet used (blank where the dashboard does not model the country)
    df["lives_per_musd"] = pd.to_numeric(_col(eff, "Lives saved per US$1M"), errors="coerce")
    df["cost_per_life"] = pd.to_numeric(_col(eff, "Cost per life saved"), errors="coerce")
    df["in_dashboard"] = cpl["In dashboard?"].eq("Yes")
    df["disease_share"] = _col(capws, "Share of health spending").astype(float)
    order = tg[["Cut 1st", "Cut 2nd", "Cut 3rd", "Cut 4th"]]
    df["cut_order"] = order.apply(lambda r: ">".join(str(v) for v in r if isinstance(v, str)), axis=1).reindex(df.index)
    return {"lev": lev, "countries": df}


# --------------------------------------------------------------------------- #
# The yearly cut (Cut_Solver), re-solved here as a check on the workbook's values
# --------------------------------------------------------------------------- #
def solve_cuts(aid: np.ndarray, eff: np.ndarray, total_cut: float, max_cut: float) -> tuple:
    """cut_i = min(max_cut x aid_i, lambda x eff_i), summing to total_cut (bisection on lambda; the total rises with it)."""
    cap = max_cut * aid
    if total_cut >= cap.sum() - 1e-9:
        return cap, np.inf
    lo, hi = 0.0, 1.0
    while np.minimum(cap, hi * eff).sum() < total_cut:
        hi *= 2
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if np.minimum(cap, mid * eff).sum() < total_cut else (lo, mid)
    lam = (lo + hi) / 2
    return np.minimum(cap, lam * eff), lam


def resolve_plan(C: pd.DataFrame, lev: dict) -> tuple:
    """Each year's plan aid from the workbook's capacity, need and efficiency, and each year's lambda."""
    plan, lams = {}, {}
    for t in YEARS:
        capt = C[f"cap_{max(t, 2027)}"]
        eff = (capt * C["need_disc"] * C["eff_disc"]).to_numpy(float)
        a = C["aid_2023"].to_numpy(float)
        cut, lam = solve_cuts(a, eff, a.sum() - C[f"proj_{t}"].sum(), lev["max_cut"])
        plan[t], lams[t] = a - cut, lam
    return pd.DataFrame({f"plan_{t}": v for t, v in plan.items()}, index=C.index), lams


# --------------------------------------------------------------------------- #
# The engine runs
# --------------------------------------------------------------------------- #
def _scenario_class():
    import health_model as hm

    @dataclass
    class ByDisease(hm.Scenario):
        """Each disease's cut (share of its 2023 aid) in each year 2026-2030, the same on all of its aid cells."""
        rates: dict = field(default_factory=dict)

        def cuts_by_year(self, cells, iso3, trend_map, announce_map=None):
            if not len(cells):
                return np.zeros((0, len(YEARS)))
            return np.vstack([self.rates.get(b, np.zeros(len(YEARS))) for b in cells["bucket"]])
    return ByDisease


def disease_rates(base_m: pd.Series, order: list, cut_m: np.ndarray) -> dict:
    """Targeting: each year's cut (US$ m) taken from the diseases in `order`, each up to all of its aid, in turn.
    base_m: 2023 aid by disease, US$ m. Returns disease -> 5 yearly cut shares."""
    out = {b: np.zeros(len(YEARS)) for b in BUCKETS}
    for t, c in enumerate(cut_m):
        rem = max(float(c), 0.0)
        for b in order:
            B = float(base_m.get(b, 0.0))
            if B <= 0 or rem <= 0:
                continue
            take = min(rem, B)
            out[b][t] = take / B
            rem -= take
        if rem > 1e-6:
            raise ValueError(f"cut of {c:.3f} is more than the aid in {order}")
    return out


def yearly(C: pd.DataFrame, iso: str, kind: str) -> np.ndarray:
    return C.loc[iso, [f"{kind}_{t}" for t in YEARS]].to_numpy(float)


def capacity_in_force(C: pd.DataFrame, iso: str) -> np.ndarray:
    """New domestic money that can be in place each year (US$ m): none in 2026, the workbook's capacity after."""
    return np.array([0.0] + [float(C.at[iso, f"cap_{t}"]) for t in YEARS[1:]])


def run_scenario(iso: str, scen: str, C: pd.DataFrame, inputs, ptab):
    import health_model as hm
    a23 = float(C.at[iso, "aid_2023"])
    if scen in ("red", "yellow"):
        sc = hm.Scenario(name="Announced donor cuts", announcement=True)
        cut = a23 - yearly(C, iso, "proj")
    else:
        L = inputs["lines"]
        base = L[L.iso3 == iso].groupby("bucket")["usd"].sum() / 1e6
        cut = a23 - yearly(C, iso, "plan")
        sc = _scenario_class()(name="Reallocated", rates=disease_rates(base, C.at[iso, "cut_order"].split(">"), cut))
    add = (np.minimum(capacity_in_force(C, iso), np.clip(cut, 0, None)) * 1e6
           if scen in ("yellow", "green") else None)
    fis = hm.Fiscal(mode="gradual") if add is not None else hm.Fiscal()
    with contextlib.redirect_stdout(io.StringIO()):        # the engine prints a note for every capped service line
        return hm.run_country(iso, sc, fis, inputs, ptab, n_draws=N_DRAWS, seed=SEED, keep_draws=True,
                              gov_add_usd=add)


def run_all(C: pd.DataFrame, inputs, ptab) -> dict:
    by_dis, by_line, draws = [], [], []
    for scen in SCENARIOS:
        rule = "base" if scen in ("red", "yellow") else PLAN
        for iso in C.index:
            r = run_scenario(iso, scen, C, inputs, ptab)
            b = r["buckets"].set_index("bucket").reindex(BUCKETS)
            for k in BUCKETS:
                by_dis.append({"rule": rule, "scenario": scen, "iso3": iso, "bucket": k,
                               "base_usd": b.at[k, "base_usd"], "gross_usd": b.at[k, "gross_loss_usd"],
                               "net_usd": b.at[k, "net_loss_usd"], "deaths_5y": b.at[k, "deaths_5y"]})
            Ls = r["lines"].set_index("line").reindex(SERVICES)
            for ln in SERVICES:
                by_line.append({"rule": rule, "scenario": scen, "iso3": iso, "line": ln,
                                "label": Ls.at[ln, "label"], "unit_label": Ls.at[ln, "unit_label"],
                                "need": Ls.at[ln, "need"], "cov0": Ls.at[ln, "cov0"],
                                "cov_drop_pp": Ls.at[ln, "cov_drop_pp"], "units_lost": Ls.at[ln, "units_lost"]})
            d = np.asarray(r["draw_totals"]["deaths_5y"], dtype=float)
            draws.append(pd.DataFrame({"rule": rule, "scenario": scen, "iso3": iso, "draw": np.arange(len(d)),
                                       "deaths_5y": d}))
    D = pd.concat(draws).groupby(["rule", "scenario", "draw"], as_index=False)["deaths_5y"].sum()
    return {"by_disease": pd.DataFrame(by_dis), "by_line": pd.DataFrame(by_line), "draws": D}


def need_tiers(n: pd.Series) -> pd.Series:
    """High / Medium / Low disease need: thirds of the countries by the need index (ties share a third)."""
    return pd.qcut(n, 3, labels=["Low", "Medium", "High"]).astype(str)


def add_summaries(C: pd.DataFrame, max_cut: float) -> pd.DataFrame:
    """Averages over 2026-2030 (US$ m a year) that the page shows."""
    C = C.copy()
    P = np.vstack([yearly(C, i, "proj") for i in C.index])
    M = np.vstack([yearly(C, i, "plan") for i in C.index])
    K = np.vstack([capacity_in_force(C, i) for i in C.index])
    a = C["aid_2023"].to_numpy(float)[:, None]
    pc, mc = np.clip(a - P, 0, None), np.clip(a - M, 0, None)
    C["proj_avg"], C["plan_avg"] = P.mean(1), M.mean(1)
    C["proj_cut_avg"], C["plan_cut_avg"] = pc.mean(1), mc.mean(1)
    C["capacity_avg"] = K.mean(1)                       # new money that could be in place, average a year
    C["new_money_yellow"] = np.minimum(K, pc).mean(1)
    C["new_money_green"] = np.minimum(K, mc).mean(1)
    C["gap_red"], C["gap_blue"] = C["proj_cut_avg"], C["plan_cut_avg"]
    C["gap_yellow"] = (pc - np.minimum(K, pc)).mean(1)
    C["gap_green"] = (mc - np.minimum(K, mc)).mean(1)
    C["years_at_cap"] = ((mc >= max_cut * a - 1e-6) & (a > 0)).sum(1)
    C["need_tier"] = need_tiers(C["need"])
    return C


# --------------------------------------------------------------------------- #
# Reading the results back (the Reallocation page and the tests use these)
# --------------------------------------------------------------------------- #
def load(out: Path = OUT) -> dict:
    return {"countries": pd.read_csv(out / "countries.csv", index_col="iso3", keep_default_na=False, na_values=[""]),
            "years": pd.read_csv(out / "years.csv", index_col="year"),
            "disease": pd.read_csv(out / "results_disease.csv"),
            "services": pd.read_csv(out / "results_services.csv"),
            "draws": pd.read_csv(out / "results_draws.csv")}


def _pick(df: pd.DataFrame, rule: str = PLAN) -> pd.DataFrame:
    """Rows for the four scenarios: Red and Yellow are the current split ('base'), Blue and Green the plan."""
    return df[((df["rule"] == "base") & df["scenario"].isin(["red", "yellow"]))
              | ((df["rule"] == rule) & df["scenario"].isin(["blue", "green"]))]


def deaths_by_disease(R: dict, rule: str = PLAN) -> pd.DataFrame:
    """Extra deaths 2026-2030, disease x scenario (central), with a Total row."""
    t = _pick(R["disease"], rule).pivot_table(index="bucket", columns="scenario", values="deaths_5y", aggfunc="sum")
    t = t.reindex(index=BUCKETS, columns=list(SCENARIOS))
    t.loc["Total"] = t.sum()
    return t


def deaths_range(R: dict, rule: str, first: str | None, second: str, q=(2.5, 97.5)) -> tuple:
    """95% range of deaths in `second` (first=None) or of lives saved first -> second, draw by draw."""
    d = _pick(R["draws"], rule).pivot_table(index="draw", columns="scenario", values="deaths_5y")
    x = d[second] if first is None else d[first] - d[second]
    return tuple(float(v) for v in np.percentile(x, q))


def coverage(R: dict, rule: str = PLAN) -> pd.DataFrame:
    """Coverage of each service by scenario: baseline coverage minus the modelled drop, weighted by each country's
    population in need of the service, over the countries that report it."""
    s = _pick(R["services"], rule).copy()
    s = s[(s["need"] > 0) & s["cov0"].notna()]
    s["cov"] = s["cov0"] - s["cov_drop_pp"].fillna(0) / 100
    s["w"] = s["need"] * s["cov"]
    g = s.groupby(["line", "scenario"])
    t = (g["w"].sum() / g["need"].sum()).unstack("scenario")
    return t.reindex(index=SERVICES, columns=list(SCENARIOS))


def units_lost(R: dict, rule: str = PLAN) -> pd.DataFrame:
    """Service units lost a year (average 2026-2030), service x scenario."""
    t = _pick(R["services"], rule).pivot_table(index="line", columns="scenario", values="units_lost", aggfunc="sum")
    return t.reindex(index=SERVICES, columns=list(SCENARIOS)).fillna(0.0)


def country_results(R: dict, rule: str = PLAN) -> pd.DataFrame:
    """Per country: deaths and aid lost after replacement in each scenario (central)."""
    d = _pick(R["disease"], rule)
    deaths = d.pivot_table(index="iso3", columns="scenario", values="deaths_5y", aggfunc="sum")
    net = d.pivot_table(index="iso3", columns="scenario", values="net_usd", aggfunc="sum")
    return deaths.add_prefix("deaths_").join(net.add_prefix("net_usd_"))


def main(argv=None):
    import health_model as hm
    W = read_workbook()
    lev, C = W["lev"], W["countries"]
    C = C[C["aid_2023"] > 0].copy()                    # the 17 countries with no modelled aid drop out (workbook v7)
    inputs, ptab = hm.load_inputs(source=AID_SOURCE), hm.load_params()
    L = inputs["lines"]
    # checks: the workbook's aid is this dashboard's IHME aid, and the plan re-solves from its inputs
    eng23 = L.groupby("iso3")["usd"].sum().reindex(C.index) / 1e6
    assert np.allclose(eng23, C["aid_2023"], atol=1e-6), "workbook 2023 aid differs from the dashboard's IHME aid"
    for t in YEARS:
        eng = (L["usd"] * (1 - L[f"cut_{t}"])).groupby(L["iso3"]).sum().reindex(C.index) / 1e6
        assert np.allclose(eng, C[f"proj_{t}"], atol=1e-6), f"workbook {t} projection differs from the dashboard's"
    plan, lams = resolve_plan(C, lev)
    worst = float((plan - C[plan.columns]).abs().max().max())
    assert worst < 1e-4, f"re-solved plan differs from the workbook by up to US${worst:.4f}M"
    C = add_summaries(C, lev["max_cut"])
    R = run_all(C, inputs, ptab)
    years = pd.DataFrame({
        "aid_2023": C["aid_2023"].sum(), "projected": [C[f"proj_{t}"].sum() for t in YEARS],
        "cut": [C["aid_2023"].sum() - C[f"proj_{t}"].sum() for t in YEARS],
        "capacity": [sum(capacity_in_force(C, i)[k] for i in C.index) for k in range(len(YEARS))],
        "lambda": [lams[t] for t in YEARS],
        "at_cap": [int((C["aid_2023"] - C[f"plan_{t}"] >= lev["max_cut"] * C["aid_2023"] - 1e-6).sum()) for t in YEARS],
    }, index=pd.Index(YEARS, name="year"))
    for k, v in lev.items():
        years[k] = v
    OUT.mkdir(parents=True, exist_ok=True)
    for old in ("rules.csv", "cost_per_life.csv"):           # the earlier (v1) model's outputs
        (OUT / old).unlink(missing_ok=True)
    C.rename_axis("iso3").to_csv(OUT / "countries.csv")
    years.to_csv(OUT / "years.csv")
    R["by_disease"].to_csv(OUT / "results_disease.csv", index=False)
    R["by_line"].to_csv(OUT / "results_services.csv", index=False)
    R["draws"].to_csv(OUT / "results_draws.csv", index=False)
    tot = deaths_by_disease(load()).loc["Total"]
    print(f"{len(C)} countries; at the {lev['max_cut']:.0%} cap by year: {years['at_cap'].tolist()}")
    for s in SCENARIOS:
        print(f"  {SCENARIOS[s]:32s} {tot[s]:>12,.0f}  (workbook {WORKBOOK_DEATHS[s]:,})")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    sys.exit(main())
