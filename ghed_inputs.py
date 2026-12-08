"""
WHO Global Health Expenditure Database (GHED) and IMF WEO inputs: the dashboard's health-spending, GDP and
fiscal-response data, replacing the IHME health-spending, expected-spending and GDP files (December 2026).

    python ghed_inputs.py            # extract (if the raw GHED file is in datasets/), then write everything below

Raw inputs (datasets/, never committed):
  datasets/WHO_GHED/GHED_data_2026-12-01.xlsx   WHO GHED, December 2026 update (data to 2024; 2025 preliminary for
                                                22 countries, not used), https://apps.who.int/nha/database. Its money
                                                is in constant 2024 US$; extract() converts it to constant 2023 US$
                                                (the model's dollar year, shared with the aid and IMF data)
  datasets/IMF_WEO_NGDP_RPCH_2026-12-01.json    IMF World Economic Outlook real GDP growth (NGDP_RPCH, % a year),
                                                IMF DataMapper API, downloaded 1 December 2026
Committed extracts (read by everything else, so the raw files are only needed to refresh them):
  ext_data/ghed/ghed_extract.csv   GHED, every country 2000-2024, the columns in GHED_COLS
                                   (money in constant 2023 US$)
  ext_data/imf/weo_ngdp_rpch.csv   IMF real GDP growth, every country 1980-2031

Writes:
  model_data/country_inputs.csv  ghes_2023 (GGHE-D in GHED_YEAR, constant 2023 US$; the column
                                 names keep '2023' for the dollar year), ghes_pc_2023, ghes_pct_gdp_2023,
                                 ghes_growth_median / _p75 / _p90 (real yearly growth of GGHE-D, 2001-2024),
                                 gdp_pc (GDP per person 2024, constant 2023 US$), each with a _source column; drops
                                 the unused IHME-only columns (the_2023, ppp_2023, oop_2023, dah_2023,
                                 dah_share_the_2023, ghes/dah_2026_expected, ghes_2030_expected)
  ghed_spending/<ISO3>.csv       Money Spent on Health chart: government (GGHE-D), prepaid private (PVT-D minus
                                 out-of-pocket), out-of-pocket, external (EXT) and current health expenditure (CHE),
                                 2000-2024, totals (thousand constant 2023 US$) and per person; _index.csv
  macro_data/<ISO3>.csv          gdp_usd_bn_2023: GDP in constant 2023 US$ = the WEO's 2023 GDP (current 2023 US$)
                                 moved to other years with the WEO's own real GDP growth
  model_data/panel_ghed.csv      the fiscal-response panel on GHED data (per person, constant 2023 US$)
  model_data/regressions.json    fiscal_replacement re-estimated on that panel (same specification as before)

Health's share of government spending (GGHE-D as % of GGE) is read straight from the extract by health_model.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW = HERE / "datasets" / "WHO_GHED" / "GHED_data_2026-12-01.xlsx"
RAW_WEO = HERE / "datasets" / "IMF_WEO_NGDP_RPCH_2026-12-01.json"
EXTRACT = HERE / "ext_data" / "ghed" / "ghed_extract.csv"
WEO_GROWTH = HERE / "ext_data" / "imf" / "weo_ngdp_rpch.csv"
INPUTS_FILE = HERE / "model_data" / "country_inputs.csv"
SPEND_DIR = HERE / "ghed_spending"
MACRO_DIR = HERE / "macro_data"
PANEL_FILE = HERE / "model_data" / "panel.csv"            # the IHME-era panel: only its country list is used here
PANEL_GHED = HERE / "model_data" / "panel_ghed.csv"
REG_FILE = HERE / "model_data" / "regressions.json"

GHED_LABEL = "WHO Global Health Expenditure Database (GHED), December 2026 update"
WEO_LABEL = "IMF World Economic Outlook real GDP growth (NGDP_RPCH), IMF DataMapper, downloaded 1 December 2026"
BASE_YEAR = 2023      # dollar year: every amount is in constant 2023 US$, like the aid and IMF WEO data
GHED_YEAR = 2024      # latest GHED year used (each country's latest value up to it)
YEARS = range(2000, GHED_YEAR + 1)
GHED_COLS = ["pop", "che_usd2023", "gghed_usd2023", "pvtd_usd2023", "ext_usd2023", "oops_che",
             "che_usd2023_pc", "gghed_usd2023_pc", "pvtd_usd2023_pc", "ext_usd2023_pc", "gdp_usd2023",
             "gdp_usd2023_pc", "gghed_gdp", "gghed_gge"]
IHME_ONLY = ["the_2023", "ppp_2023", "oop_2023", "dah_2023", "dah_share_the_2023", "ghes_2026_expected",
             "dah_2026_expected", "ghes_2030_expected"]


# --------------------------------------------------------------------------- #
# extracts
# --------------------------------------------------------------------------- #
def extract() -> None:
    """Raw GHED workbook and IMF JSON -> the two committed extracts (skipped for a file that is not present)."""
    if RAW.exists():
        d = _read_raw()
        d = d[d.year.isin(YEARS)].sort_values(["iso3", "year"])
        EXTRACT.parent.mkdir(parents=True, exist_ok=True)
        d.to_csv(EXTRACT, index=False)
        print(f"  {EXTRACT.relative_to(HERE)}: {d.iso3.nunique()} countries, {d.year.min()}-{d.year.max()}")
    if RAW_WEO.exists():
        v = json.loads(RAW_WEO.read_text())["values"]["NGDP_RPCH"]
        w = pd.DataFrame([(k, int(y), float(x)) for k, s in v.items() for y, x in s.items() if x is not None],
                         columns=["iso3", "year", "ngdp_rpch"]).sort_values(["iso3", "year"])
        WEO_GROWTH.parent.mkdir(parents=True, exist_ok=True)
        w.to_csv(WEO_GROWTH, index=False)
        print(f"  {WEO_GROWTH.relative_to(HERE)}: {w.iso3.nunique()} countries, {w.year.min()}-{w.year.max()}")


def _read_raw() -> pd.DataFrame:
    """The raw GHED workbook as the GHED_COLS columns, money in constant 2023 US$.
    The December 2026 release gives constant 2024 US$ (<x>_usd_const: each country's own prices, 2024 exchange
    rate). Constant 2023 US$ = that x f, with f = current US$ / constant 2024 US$ in 2023, one factor per
    country (2023 prices at the 2023 exchange rate); f is the same for every GHED money series of a country."""
    money = ["che", "gghed", "pvtd", "ext", "gdp"]
    cols = (["code", "year", "pop", "oops_che", "gghed_gdp", "gghed_gge"] + [f"{m}_usd" for m in money]
            + [f"{m}_usd_const" for m in money] + [f"{m}_usd_const_pc" for m in money if m != "gdp"]
            + ["gdp_usd_const_pc"])
    d = pd.read_excel(RAW, "Data", usecols=cols).rename(columns={"code": "iso3"})
    y = d[d.year == BASE_YEAR].set_index("iso3")
    f = (y["gdp_usd"] / y["gdp_usd_const"]).combine_first(y["che_usd"] / y["che_usd_const"])
    f = d.iso3.map(f)
    for m in money:
        d[f"{m}_usd{BASE_YEAR}"] = d[f"{m}_usd_const"] * f
        d[f"{m}_usd{BASE_YEAR}_pc"] = d[f"{m}_usd_const_pc"] * f
    return d[["iso3", "year"] + GHED_COLS]


def load() -> pd.DataFrame:
    """The GHED extract: iso3 x year (2000-2024), money in constant 2023 US$."""
    return pd.read_csv(EXTRACT)


def share_history() -> pd.DataFrame:
    """iso3, year, share: GGHE-D as % of general government expenditure (GHED gghed_gge), every observed year.
    Feeds health_model.health_share and the 'fastest historical rise' benchmark."""
    d = load()[["iso3", "year", "gghed_gge"]].rename(columns={"gghed_gge": "share"})
    return d.dropna().reset_index(drop=True)


# --------------------------------------------------------------------------- #
# country inputs
# --------------------------------------------------------------------------- #
def _latest(e: pd.DataFrame, col: str) -> tuple[pd.Series, pd.Series]:
    """Latest non-missing value up to GHED_YEAR per country, and its year."""
    f = e[e[col].notna() & (e.year <= GHED_YEAR)].sort_values("year").groupby("iso3").last()
    return f[col], f["year"]


def apply(ci: pd.DataFrame) -> pd.DataFrame:
    """Government health spending, its real growth and GDP per person from GHED (country_inputs.csv columns).
    Called last in who_inputs.apply, so a full rebuild (prepare_model.py) gives the same inputs."""
    ci = ci.copy()
    e = load()
    e = e[e.iso3.isin(ci.index)]
    ghes, y = _latest(e, "gghed_usd2023")
    ci["ghes_2023"] = (ghes * 1e6).reindex(ci.index)                      # million -> US$
    ci["ghes_2023_year"] = y.reindex(ci.index)
    ci["ghes_2023_source"] = np.where(ci["ghes_2023"].notna(), f"{GHED_LABEL}: GGHE-D, constant 2023 US$", "")
    pc, _ = _latest(e, "gghed_usd2023_pc")
    ci["ghes_pc_2023"] = pc.reindex(ci.index)
    pg, _ = _latest(e, "gghed_gdp")
    ci["ghes_pct_gdp_2023"] = pg.reindex(ci.index)
    _, sy = _latest(e, "gghed_gge")                                       # health share year (health_model reads
    ci["health_share_year"] = sy.reindex(ci.index)                        # the share itself from the extract)
    # real growth: constant-2023-US$ GGHE-D (each country's own prices, 2023 exchange rate), consecutive years only
    g = e[["iso3", "year", "gghed_usd2023"]].dropna().sort_values(["iso3", "year"])
    g["g"] = g.groupby("iso3")["gghed_usd2023"].pct_change()
    g = g[(g.groupby("iso3")["year"].diff() == 1) & (g.year >= 2001)]
    gr = g.groupby("iso3")["g"]
    ci["ghes_growth_median"] = gr.median().reindex(ci.index)
    ci["ghes_growth_p75"] = gr.quantile(0.75).reindex(ci.index)
    ci["ghes_growth_p90"] = gr.quantile(0.9).reindex(ci.index)
    ci["ghes_growth_source"] = np.where(ci["ghes_growth_median"].notna(),
                                        f"{GHED_LABEL}: real growth of GGHE-D, 2001-{GHED_YEAR}", "")
    gdp, gy = _latest(e, "gdp_usd2023_pc")
    ci["gdp_pc"] = gdp.reindex(ci.index)
    ci["gdp_pc_year"] = gy.reindex(ci.index)
    ci["gdp_pc_source"] = np.where(ci["gdp_pc"].notna(), f"{GHED_LABEL}: GDP per person, constant 2023 US$", "")
    return ci.drop(columns=[c for c in IHME_ONLY if c in ci.columns])


# --------------------------------------------------------------------------- #
# Money Spent on Health chart
# --------------------------------------------------------------------------- #
def write_spending() -> None:
    """ghed_spending/<ISO3>.csv: the Dashboard's Money Spent on Health chart (thousand constant 2023 US$ and US$ per
    person). Out-of-pocket = OOPS % of CHE x CHE; prepaid private = domestic private - out-of-pocket (never < 0)."""
    e = load()
    SPEND_DIR.mkdir(exist_ok=True)
    for f in SPEND_DIR.glob("*.csv"):
        f.unlink()
    pop = e["pop"] * 1e3                                                  # thousands -> people
    oop = e["oops_che"] / 100 * e["che_usd2023"]
    out = pd.DataFrame({
        "iso3": e.iso3, "year": e.year,
        "gov_total": e["gghed_usd2023"] * 1e3, "ppp_total": (e["pvtd_usd2023"] - oop).clip(lower=0) * 1e3,
        "oop_total": oop * 1e3, "ext_total": e["ext_usd2023"] * 1e3, "che_total": e["che_usd2023"] * 1e3})
    for k in ["gov", "ppp", "oop", "ext", "che"]:
        out[f"{k}_per_cap"] = out[f"{k}_total"] * 1e3 / pop
    out = out.dropna(subset=["che_total"])
    n = 0
    for iso, d in out.groupby("iso3"):
        d.to_csv(SPEND_DIR / f"{iso}.csv", index=False)
        n += 1
    pd.DataFrame({"iso3": sorted(out.iso3.unique())}).to_csv(SPEND_DIR / "_index.csv", index=False)
    print(f"  ghed_spending/: {n} countries")


# --------------------------------------------------------------------------- #
# constant-2023-US$ GDP for the IMF budget data
# --------------------------------------------------------------------------- #
def write_constant_gdp() -> None:
    """macro_data/<ISO3>.csv gdp_usd_bn_2023 = WEO GDP 2023 (current = constant 2023 US$) x the WEO's real GDP index
    (year / 2023), built from NGDP_RPCH. Without a WEO growth series: GHED's constant-2023-US$ GDP path (2000-2024)."""
    wg = pd.read_csv(WEO_GROWTH)
    gh = load()[["iso3", "year", "gdp_usd2023"]].dropna()
    n = 0
    for f in sorted(MACRO_DIR.glob("*.csv")):
        if f.name.startswith("_"):
            continue
        m = pd.read_csv(f)
        iso = m["iso3"].iloc[0]
        a = m.loc[m.year == BASE_YEAR, "gdp_usd_bn"]
        anchor = float(a.iloc[0]) if len(a) and pd.notna(a.iloc[0]) else np.nan
        s = wg[wg.iso3 == iso].set_index("year")["ngdp_rpch"]
        idx = pd.Series(np.nan, index=m.year.to_numpy(), dtype=float)
        if len(s) and BASE_YEAR in s.index:
            lvl = (1 + s / 100).sort_index()
            years = lvl.index.to_numpy()
            cum = np.cumprod(lvl.to_numpy())                              # level at the END of each year, any base
            base = cum[years == BASE_YEAR][0]
            idx = pd.Series(cum / base, index=years).reindex(m.year.to_numpy())
        else:
            h = gh[gh.iso3 == iso].set_index("year")["gdp_usd2023"]
            if BASE_YEAR in h.index:
                idx = (h / h[BASE_YEAR]).reindex(m.year.to_numpy())
                if np.isnan(anchor):
                    anchor = h[BASE_YEAR] / 1e3
        m["gdp_usd_bn_2023"] = (idx * anchor).to_numpy()
        m.to_csv(f, index=False)
        n += 1
    print(f"  macro_data/: gdp_usd_bn_2023 rebuilt in {n} files")


# --------------------------------------------------------------------------- #
# fiscal-response regression on GHED
# --------------------------------------------------------------------------- #
def fiscal_regression() -> dict:
    """d(GGHE-D per person) on falls and rises in external health spending per person (EXT), current year and one
    lag, controlling for the change in GDP per person: all GHED, constant 2023 US$, country and year fixed effects,
    country-clustered errors, 2001-2024 (first differences from 2002). Same specification and country list as the
    earlier IHME-based estimate. theta = -(b_fall + b_fall_l1) (health_model.theta_historical)."""
    from prepare_model import twoway_fe
    isos = sorted(pd.read_csv(PANEL_FILE, usecols=["iso3"]).iso3.unique())
    e = load()
    p = pd.DataFrame([(i, y) for i in isos for y in YEARS], columns=["iso3", "year"])
    p = p.merge(e[["iso3", "year", "gghed_usd2023_pc", "ext_usd2023_pc", "gdp_usd2023_pc"]], on=["iso3", "year"],
                how="left").sort_values(["iso3", "year"]).reset_index(drop=True)
    g = p.groupby("iso3")
    p["d_ghes_pc"] = g["gghed_usd2023_pc"].diff()
    p["d_dah_pc"] = g["ext_usd2023_pc"].diff()
    p["d_dah_pc_fall"] = p["d_dah_pc"].clip(upper=0)
    p["d_dah_pc_rise"] = p["d_dah_pc"].clip(lower=0)
    p["d_dah_pc_fall_l1"] = p.groupby("iso3")["d_dah_pc_fall"].shift(1)
    p["d_gdp_pc"] = g["gdp_usd2023_pc"].diff()
    p.to_csv(PANEL_GHED, index=False)
    r = twoway_fe(p[p.year >= 2001], "d_ghes_pc", ["d_dah_pc_fall", "d_dah_pc_fall_l1", "d_dah_pc_rise", "d_gdp_pc"])
    r["data"] = (f"{GHED_LABEL}: GGHE-D, EXT and GDP per person, constant 2023 US$ (model_data/panel_ghed.csv)")
    return r


def write_regression() -> None:
    reg = json.loads(REG_FILE.read_text())
    reg["fiscal_replacement"] = fiscal_regression()
    notes = reg.get("_notes") or {}
    notes["fiscal_replacement"] = ("d(GGHE-D per person) on falls/rises in external health spending (EXT) per person, "
                                   "WHO GHED, constant 2023 US$; theta = -(b_fall + b_fall_l1)")
    reg["_notes"] = notes
    REG_FILE.write_text(json.dumps(reg, indent=2, default=float))
    r = reg["fiscal_replacement"]
    sys.path.insert(0, str(HERE))
    import health_model as hm
    t = hm.theta_historical(reg)
    print(f"  regressions.json fiscal_replacement: {r['n_countries']} countries, {r['years'][0]}-{r['years'][1]}, "
          f"theta {t[0]:+.3f} (95% CI {t[1]:+.3f} to {t[2]:+.3f})")


def main():
    extract()
    ci = pd.read_csv(INPUTS_FILE).set_index("iso3")
    apply(ci).reset_index().to_csv(INPUTS_FILE, index=False)
    print(f"  {INPUTS_FILE.relative_to(HERE)}: GHED government health spending, growth and GDP per person")
    write_spending()
    write_constant_gdp()
    write_regression()


if __name__ == "__main__":
    main()
