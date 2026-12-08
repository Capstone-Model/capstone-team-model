"""WHO Global Health Expenditure Database inputs (ghed_inputs.py, December 2026): they replace IHME's health-spending
and GDP data, so these tests check every derived number against the GHED extract it comes from. Run:
python -m pytest tests"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ghed_inputs as gi  # noqa: E402
import health_model as hm  # noqa: E402

E = gi.load()
E24 = E[E.year == 2024].set_index("iso3")      # GHED_YEAR: the latest year used
CI = pd.read_csv(ROOT / "model_data" / "country_inputs.csv").set_index("iso3")


def test_default_aid_source_is_oecd():
    assert hm.DEFAULT_SOURCE == "oecd" and list(hm.SOURCES)[0] == "oecd"


def test_government_health_spending_and_gdp_are_ghed_2024():
    assert gi.GHED_YEAR == hm.GHES_YEAR == 2024
    assert CI["ghes_2023"].notna().all() and (CI["ghes_2023_year"] == 2024).all()
    for iso in ("KEN", "MWI", "NGA", "PAN"):
        assert CI.at[iso, "ghes_2023"] == pytest.approx(E24.at[iso, "gghed_usd2023"] * 1e6)
        assert CI.at[iso, "ghes_pc_2023"] == pytest.approx(E24.at[iso, "gghed_usd2023_pc"])
        assert CI.at[iso, "gdp_pc"] == pytest.approx(E24.at[iso, "gdp_usd2023_pc"])
    assert not any(c in CI.columns for c in gi.IHME_ONLY)
    assert CI["ghes_2023_source"].str.startswith("WHO Global Health Expenditure Database").all()


def test_growth_rates_are_consecutive_year_real_growth():
    g = E[E.iso3 == "KEN"].set_index("year")["gghed_usd2023"]
    r = (g / g.shift(1) - 1).loc[2001:2024].dropna()
    assert CI.at["KEN", "ghes_growth_median"] == pytest.approx(r.median())
    assert CI.at["KEN", "ghes_growth_p75"] == pytest.approx(r.quantile(0.75))
    assert CI.at["KEN", "ghes_growth_p90"] == pytest.approx(r.quantile(0.9))


def test_health_share_and_government_spending_are_one_ghed_year():
    """gov_spend = GGHE-D / (GGHE-D as % of GGE) is GHED's own general government expenditure, same year."""
    for iso in ("KEN", "MWI"):
        hs = hm.health_share(iso)
        assert hs["year"] == 2024 and hs["share_pct"] == pytest.approx(E24.at[iso, "gghed_gge"])
        assert "GHED" in hs["source"]


def test_spending_chart_files_add_up_to_current_health_expenditure():
    for iso in ("KEN", "MWI"):
        d = pd.read_csv(ROOT / "ghed_spending" / f"{iso}.csv").set_index("year")
        parts = d[["gov_total", "ppp_total", "oop_total", "ext_total"]].sum(axis=1)
        assert np.allclose(parts.loc[2015:2024], d.loc[2015:2024, "che_total"], rtol=2e-3)
        assert d.at[2024, "gov_total"] == pytest.approx(E24.at[iso, "gghed_usd2023"] * 1e3)


def test_fiscal_regression_reproduces_from_ghed():
    saved = json.loads((ROOT / "model_data" / "regressions.json").read_text())["fiscal_replacement"]
    now = gi.fiscal_regression()
    assert now["n_obs"] == saved["n_obs"] and now["years"] == saved["years"]
    for k, v in saved["coef"].items():
        assert now["coef"][k] == pytest.approx(v, abs=1e-6)
    th, lo, hi = hm.theta_historical({"fiscal_replacement": saved})
    assert th < 0 and lo < 0                  # governments did not replace falling aid on average (with 2024 in the
                                              # panel the 95% CI includes zero: -0.42 to +0.05)


def test_constant_gdp_follows_weo_real_growth():
    m = pd.read_csv(ROOT / "macro_data" / "KEN.csv").set_index("year")
    g = pd.read_csv(gi.WEO_GROWTH)
    g = g[g.iso3 == "KEN"].set_index("year")["ngdp_rpch"]
    assert m.at[2023, "gdp_usd_bn_2023"] == pytest.approx(m.at[2023, "gdp_usd_bn"])
    assert m.at[2024, "gdp_usd_bn_2023"] / m.at[2023, "gdp_usd_bn_2023"] == pytest.approx(1 + g[2024] / 100)
    assert m.at[2023, "gdp_usd_bn_2023"] / m.at[2022, "gdp_usd_bn_2023"] == pytest.approx(1 + g[2023] / 100)


def test_ghed_money_is_converted_to_constant_2023_dollars():
    """The December 2026 GHED is in constant 2024 US$; the extract must be in constant 2023 US$, so in 2023 it equals
    the raw file's current US$ (2023 prices at the 2023 exchange rate). Needs the raw file; skipped without it."""
    if not gi.RAW.exists():
        pytest.skip("raw GHED workbook not in datasets/")
    raw = pd.read_excel(gi.RAW, "Data", usecols=["code", "year", "gghed_usd", "ext_usd", "gdp_usd"])
    raw = raw[raw.year == 2023].set_index("code")
    e23 = E[E.year == 2023].set_index("iso3")
    for iso in ("KEN", "NGA", "MWI", "ETH"):
        for c in ("gghed", "ext", "gdp"):
            assert e23.at[iso, f"{c}_usd2023"] == pytest.approx(raw.at[iso, f"{c}_usd"], rel=1e-9)
