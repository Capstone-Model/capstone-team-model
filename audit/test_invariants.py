"""Invariants of the coverage model (audit, 2 Dec 2026). Run: python -m pytest -q audit/test_invariants.py

Every country in the Dashboard dropdown, both aid data sources, central parameters:
- no cut -> nothing lost, coverage stays at baseline
- a bigger cut never loses less (people, coverage, money), line by line
- coverage before and after stays within 0-100%
- totals equal the sum of their parts; replacement never exceeds the loss
- no NaN or inf where a value is expected; every country runs without error
"""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import health_model as hm                      # noqa: E402
import scenarios as scn                        # noqa: E402
from country_lists import ALLOWED_COUNTRIES    # noqa: E402

SOURCES = ["oecd", "ihme"]
NONE = hm.Fiscal(*scn.DEFAULT_FISCAL)
P = hm.load_params()
_I = {s: hm.load_inputs(source=s) for s in SOURCES}
COV = ["hiv_art", "hiv_pmtct", "tb_ds", "tb_dr", "mal_itn", "mal_irs", "mal_cm", "imm"]


def countries(src):
    """Dropdown countries the source has aid data for (the rest show an explanatory message instead)."""
    have = set(_I[src]["lines"].iso3)
    return [c for c in ALLOWED_COUNTRIES if c in have and c in _I[src]["ci"].index]


def announced(src):
    ci = _I[src]["ci"]
    return scn.build_scenario(scn.ANNOUNCED, scn.default_opts(scn.ANNOUNCED, ci), ci)


def severe(src, scale=1.0):
    ci = _I[src]["ci"]
    opts = scn.default_opts("Custom", ci)
    opts["custom_multi"] = {s: (100 if s == "United States" else 0) for s in opts["custom_multi"]}
    opts["custom_chan"] = {"Global Fund": 50, "Gavi": 50, "WHO": 0, "UNICEF": 0}
    sc = scn.build_scenario("Custom", opts, ci)
    sc.scale = scale
    return sc


def run(src, iso, sc, fis=NONE):
    return hm.run_country(iso, sc, fis, _I[src], P, n_draws=0)


CASES = [(s, c) for s in SOURCES for c in countries(s)]


def test_dropdown_countries_have_inputs():
    assert len(ALLOWED_COUNTRIES) == 71
    assert set(countries("oecd")) == set(ALLOWED_COUNTRIES)          # OECD (default) covers every dropdown country


@pytest.mark.parametrize("src,iso", CASES)
def test_zero_cut_is_baseline(src, iso):
    sc = announced(src)
    sc.scale = 0.0
    r = run(src, iso, sc)
    L = r["lines"]
    assert r["totals"]["gross"] == pytest.approx(0, abs=1e-6) and r["totals"]["net"] == pytest.approx(0, abs=1e-6)
    assert np.nansum(L["units_lost"].abs()) == pytest.approx(0, abs=1e-6)
    assert np.nansum(L["cov_drop_pp"].abs()) == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("src,iso", CASES)
def test_bigger_cut_never_loses_less(src, iso):
    prev = None
    for k in (0.25, 0.5, 0.75, 1.0):
        L = run(src, iso, severe(src, k))["lines"].set_index("line")
        cur = L[["units_lost", "cov_drop_pp", "gross_loss_usd"]].fillna(0)
        if prev is not None:
            assert (cur.values >= prev.values - 1e-6 * (1 + np.abs(prev.values))).all(), (iso, k)
        prev = cur


@pytest.mark.parametrize("src,iso", CASES)
def test_replacement_never_raises_losses(src, iso):
    a = run(src, iso, announced(src))["lines"].set_index("line")
    b = run(src, iso, announced(src), hm.Fiscal("custom", 0.5, False, "pro_rata", "p75"))["lines"].set_index("line")
    assert (b["units_lost"].fillna(0) <= a["units_lost"].fillna(0) + 1e-6).all()


@pytest.mark.parametrize("src,iso", CASES)
def test_coverage_within_bounds_and_finite(src, iso):
    for sc in (announced(src), severe(src)):
        r = run(src, iso, sc)
        L = r["lines"]
        C = L[L["line"].isin(COV) & (L["need"] > 0) & L["cov0"].notna()]
        assert ((C["cov0"] >= 0) & (C["cov0"] <= 1)).all()
        for col in ["cov_drop_pp"] + [f"cov_drop_pp_{y}" for y in range(2026, 2031)]:
            assert np.isfinite(C[col]).all(), (iso, col)
            after = C["cov0"] - C[col] / 100
            assert (after >= -1e-9).all() and (after <= 1 + 1e-9).all(), (iso, col)
            assert (C[col] >= -1e-9).all()
        for k in ("base", "gross", "replaced", "net"):
            assert np.isfinite(r["totals"][k]), (iso, k)
        assert np.isfinite(L["units_lost"].dropna()).all()


@pytest.mark.parametrize("src,iso", CASES)
def test_totals_equal_sum_of_parts(src, iso):
    r = run(src, iso, announced(src), hm.Fiscal("custom", 0.25, False, "pro_rata", "p75"))
    T, B, L = r["totals"], r["buckets"], r["lines"]
    tol = 1e-6 * max(T["base"], 1.0)
    assert T["base"] == pytest.approx(r["cells"]["usd"].sum(), abs=tol)
    assert T["base"] == pytest.approx(B["base_usd"].sum(), abs=tol)
    assert T["gross"] == pytest.approx(B["gross_loss_usd"].sum(), abs=tol)
    assert T["net"] == pytest.approx(T["gross"] - T["replaced"], abs=tol)
    assert T["net"] == pytest.approx(B["net_loss_usd"].sum(), abs=tol)
    assert -tol <= T["replaced"] <= T["gross"] + tol
    assert (L["net_loss_usd"] - (L["gross_loss_usd"] - L["replaced_usd"])).abs().max() < tol
    # service lines are part of their disease's money (the rest is non-service money)
    lb = L.groupby("bucket")["gross_loss_usd"].sum()
    for b, g in lb.items():
        assert g <= float(B.set_index("bucket").at[b, "gross_loss_usd"]) + tol
    # the 5-year total is the sum of the years; the mean is their average
    for row in L[L["line"].isin(COV)].itertuples():
        yrs = [getattr(row, f"units_lost_{y}") for y in range(2026, 2031)]
        if np.isfinite(row.units_lost):
            assert row.units_lost_5y == pytest.approx(sum(yrs), rel=1e-9, abs=1e-9)
            assert row.units_lost == pytest.approx(np.mean(yrs), rel=1e-9, abs=1e-9)
