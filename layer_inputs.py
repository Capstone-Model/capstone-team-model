"""Inputs for the experimental maternal / child health and health-systems layers (layer_model.py).

Writes:
  model_data/sources/<source>/area_cells.csv
      2023 aid and yearly cuts 2026-2030 for the areas the core model does not cover, by dashboard country x donor
      group x channel group x line, from the team's projection workbooks (sheet Base_Projection, both sources):
        maternal         IHME rmh_mh       skilled childbirth care (Layer 1, A1)
        family_planning  IHME rmh_fp       couple-years of protection (A2)
        rmh_other        IHME rmh_other    other reproductive health (A1/A2 average)
        nutrition        IHME nch_cnn      treatment of severe acute malnutrition (B1)
        child_other      IHME nch_other    community case management of pneumonia and diarrhoea (B2)
        rmh_hss, nch_hss IHME rmh_hss_*, nch_hss_*   health-systems parts of those areas (Layer 2)
        health_systems   IHME swap_hss_*   general health-systems / SWAp aid (Layer 2)
      Area US$ = row Baseline x the row's "Base share" of the area; projected US$ = Proj <year> x the row's
      "Projected share" (the workbook's own area-specific projection, e.g. the MOU shift between areas). Reproductive
      & maternal and newborn & child money is split into lines with the closest IHME 2023 program-area mix (country x
      donor group x channel group, else country x channel group, else country, else all countries). Vaccines (nch_cnv)
      are left out: the core model counts them. OECD reports health systems as its own area, so for OECD rows the
      rmh_hss / nch_hss parts are already in health_systems and the mix excludes them.
  model_data/layers/country.csv
      births, under-5 and maternal deaths and their trend, WHO/UNICEF MCEE under-5 deaths by cause (2023, with
      uncertainty; WHO-region median cause shares x the country's under-5 deaths where MCEE publishes nothing) and
      coverage of skilled birth attendance, care-seeking for ARI, ORS, contraception and wasting (World Bank WDI,
      latest year 2005-2024).

Data: model_data/country_inputs.csv; country_data/ (IHME DAH 2023 by program area); the two workbooks in the repo root;
ext_data/layers/ (WDI series from the open-numbers mirror; WHO GHO MORT_100 = MCEE under-5 deaths by cause, 2023
rows, from https://ghoapi.azureedge.net/api/MORT_100); ext_data/who_regions.csv.

Usage (from the repo root):  python layer_inputs.py
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "announcement_model"))
from prepare_model import DASHBOARD_ISO3, channel_group, source_group  # noqa: E402
import workbook_inputs as wi  # noqa: E402

EXT = REPO / "ext_data" / "layers"
YRS = range(2026, 2031)
SUB = {"rmh": {"maternal": ["rmh_mh"], "family_planning": ["rmh_fp"], "rmh_other": ["rmh_other"],
               "rmh_hss": ["rmh_hss_other", "rmh_hss_hrh", "rmh_hss_me"]},
       "nch": {"nutrition": ["nch_cnn"], "vaccines": ["nch_cnv"], "child_other": ["nch_other"],
               "nch_hss": ["nch_hss_other", "nch_hss_hrh", "nch_hss_me"]}}
AREA_COL = {"rmh": "Reproductive & maternal health", "nch": "Newborn & child health",
            "health_systems": "Health systems / SWAps"}
LINES = ["maternal", "family_planning", "rmh_other", "rmh_hss", "nutrition", "child_other", "nch_hss", "health_systems"]


# --------------------------------------------------------------------------- aid cells
def ihme_mix() -> pd.DataFrame:
    """IHME 2023 US$ by country x source group x channel group for every sub-line of RMH and NCH."""
    cols = sorted({c for g in SUB.values() for cs in g.values() for c in cs})
    raw = pd.concat(pd.read_csv(f, usecols=lambda c: c in {"year", "source", "channel", "recipient_isocode"}
                                | {f"{x}_dah_23" for x in cols}, na_values=["-"], low_memory=False)
                    for f in glob.glob(str(REPO / "country_data/*.csv")))
    raw = raw[raw.year == 2023].fillna(0.0)
    out = raw[["recipient_isocode", "source", "channel"]].rename(columns={"recipient_isocode": "iso3"})
    out["src_grp"], out["chan_grp"] = raw.source.map(source_group), raw.channel.map(channel_group)
    for g in SUB.values():
        for line, cs in g.items():
            out[line] = raw[[f"{c}_dah_23" for c in cs]].sum(axis=1).to_numpy()
    return out


def _shares(mix: pd.DataFrame, area: str, source: str) -> tuple:
    """(per-level share tables, all-country shares) of each sub-line within an area."""
    lines = [l for l in SUB[area] if not (source == "oecd" and l.endswith("_hss"))]
    levels = [["iso3", "src_grp", "chan_grp"], ["iso3", "chan_grp"], ["iso3"]]
    tabs = []
    for k in levels:
        g = mix.groupby(k)[lines].sum()
        g = g[g.sum(axis=1) > 0]
        tabs.append((k, g.div(g.sum(axis=1), axis=0)))
    w = mix[lines].sum()
    return lines, tabs, w / w.sum()


def area_cells(source: str, mix: pd.DataFrame) -> pd.DataFrame:
    bp = wi.load_rows(source)
    bp = bp[bp.iso3.isin(DASHBOARD_ISO3)].copy()
    rows = []
    for area, label in AREA_COL.items():
        base = bp.Baseline * 1e3 * bp[f"Base share: {label}"].fillna(0)
        proj = {y: bp[f"Proj {y}"] * 1e3 * bp[f"Projected share: {label}"].fillna(0) for y in YRS}
        if area == "health_systems":
            parts = {"health_systems": pd.Series(1.0, index=bp.index)}
        else:
            lines, tabs, world = _shares(mix, area, source)
            sh = pd.DataFrame(np.nan, index=bp.index, columns=lines)
            for k, t in tabs:
                m = bp[k].merge(t, left_on=k, right_index=True, how="left")[lines]
                m.index = bp.index
                sh = sh.fillna(m)
            sh = sh.fillna(world)
            parts = {l: sh[l] for l in lines if l != "vaccines"}
        for line, s in parts.items():
            d = bp[["iso3", "src_grp", "chan_grp"]].assign(line=line, usd=base * s,
                                                            **{f"proj_{y}": proj[y] * s for y in YRS})
            rows.append(d)
    c = pd.concat(rows).groupby(["iso3", "src_grp", "chan_grp", "line"])[["usd"] + [f"proj_{y}" for y in YRS]].sum()
    c = c[c.usd > 1.0]
    for y in YRS:
        c[f"cut_{y}"] = (1 - c[f"proj_{y}"] / c.usd).round(6)
    return c.drop(columns=[f"proj_{y}" for y in YRS]).reset_index()


# --------------------------------------------------------------------------- country table
CAUSES = {"Prematurity": "prem", "Birth asphyxia and birth trauma": "intrapartum",
          "Sepsis and other infectious conditions of the newborn": "neo_sepsis",
          "Acute lower respiratory infections": "alri", "Diarrhoeal diseases": "diarrhoea",
          "Severe acute malnutrition": "sam"}


def wdi_latest(name: str, isos, min_year=2005, max_year=2024) -> pd.Series:
    x = pd.read_csv(EXT / f"wdi_{name}.csv")
    x.columns = ["geo", "time", "value"]
    x["iso3"] = x["geo"].str.upper()
    x = x[x.time.between(min_year, max_year) & x.iso3.isin(isos)].sort_values("time")
    return x.groupby("iso3")["value"].last()


def mcee(isos, u5_deaths: pd.Series) -> pd.DataFrame:
    """MCEE under-5 deaths by cause, 2023 (central, low, high). Where MCEE publishes nothing for a country, each
    cause's share of under-5 deaths is the WHO-region median share of the MCEE countries, x the country's own under-5
    deaths, with a 0.75-1.33x band; mcee_imputed flags those countries."""
    v = pd.read_csv(EXT / "mcee_mort100_2023.csv")
    tot = v.groupby("iso3")["NumericValue"].sum()
    v["short"] = v["cause"].map(CAUSES)
    v = v.dropna(subset=["short"])
    piv = {suf: v.pivot_table(index="iso3", columns="short", values=col, aggfunc="sum")
           for col, suf in (("NumericValue", ""), ("Low", "_lo"), ("High", "_hi"))}
    share = piv[""].div(tot, axis=0)
    reg = pd.read_csv(REPO / "ext_data" / "who_regions.csv").set_index("iso3")["who_region"]
    med = share.assign(region=reg.reindex(share.index)).groupby("region").median()
    res = pd.DataFrame(index=pd.Index(isos, name="iso3"))
    for suf, p in piv.items():
        for c in p.columns:
            res[f"d_{c}{suf}"] = p[c].reindex(isos)
    miss = [i for i in isos if i not in piv[""].index]
    for i in miss:
        r = reg.get(i)
        for c in piv[""].columns:
            sh = med.at[r, c] if r in med.index else share[c].median()
            res.at[i, f"d_{c}"] = sh * u5_deaths[i]
            res.at[i, f"d_{c}_lo"], res.at[i, f"d_{c}_hi"] = sh * u5_deaths[i] * 0.75, sh * u5_deaths[i] * 1.33
    res["mcee_imputed"] = res.index.isin(miss)
    return res


def country_table() -> pd.DataFrame:
    isos = DASHBOARD_ISO3
    ci = pd.read_csv(REPO / "model_data" / "country_inputs.csv", index_col="iso3").reindex(isos)
    t = pd.DataFrame(index=pd.Index(isos, name="iso3"))
    t["births"] = ci["births"]
    t["u5mr"] = ci["sh_dyn_mort"]
    t["u5_deaths"] = ci["births"] * ci["sh_dyn_mort"] / 1000
    t["maternal_deaths"] = ci["sh_mmr_dths"]
    t["trend_u5mr"] = ci["trend_u5mr"]
    t["dah_share_the"] = ci["dah_share_the_2023"]
    t["pop_1564"] = ci["sp_pop_1564_to"]
    t["neonatal_deaths"] = wdi_latest("sh_dth_nmrt", isos, 2010)
    t["sba"] = wdi_latest("sh_sta_brtc_zs", isos) / 100
    t["ari_care"] = wdi_latest("sh_sta_aric_zs", isos) / 100
    t["ort"] = wdi_latest("sh_sta_orcf_zs", isos) / 100
    t["cpr"] = wdi_latest("sp_dyn_conu_zs", isos) / 100
    t["wasting"] = wdi_latest("sh_sta_wast_zs", isos) / 100
    return t.join(mcee(isos, t["u5_deaths"]))


def main():
    (REPO / "model_data" / "layers").mkdir(exist_ok=True)
    t = country_table()
    t.to_csv(REPO / "model_data" / "layers" / "country.csv")
    print(f"country.csv: {len(t)} countries, MCEE imputed for {int(t.mcee_imputed.sum())}")
    mix = ihme_mix()
    for s in ("ihme", "oecd"):
        c = area_cells(s, mix)
        c.to_csv(wi.OUT / s / "area_cells.csv", index=False)
        tot = c.groupby("line")["usd"].sum() / 1e6
        print(f"{s}: {c.iso3.nunique()} countries; 2023 US$m by line: {tot.round(0).to_dict()}")


if __name__ == "__main__":
    main()
