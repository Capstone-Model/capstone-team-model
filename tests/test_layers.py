"""Experimental maternal / child health (Layer 1) and health-systems (Layer 2) deaths: layer_model.py."""
import numpy as np
import pandas as pd
import pytest

import health_model as hm
import layer_model as lm
import scenarios as scn

PTAB = hm.load_params()
PJ = PTAB.to_json(orient="split")
P0 = {k: float(v[0]) for k, v in hm.draw_params(PTAB, 0).items()}


def ctl(preset=scn.ANNOUNCED, opts=None, fiscal=scn.DEFAULT_FISCAL, path=None):
    return {"preset": preset, "opts": opts or {}, "fiscal_t": fiscal, "ptab_json": PJ, "trend": True, "cut_path": path}


@pytest.mark.parametrize("src", ["ihme", "oecd"])
def test_caps_never_exceeded(src):
    """At a full loss of every area's aid, Layer 1 (+ Layer 2 on the same groups) never passes the caps."""
    d = lm.load(src)
    R, info = lm.rates(P0, d)
    full = R * d["base"]
    caps = info["caps"]
    mothers_nn = full[["maternal", "family_planning", "rmh_other"]].sum(axis=1)
    systems_on_groups = full["rmh_hss"] + full["nch_hss"]
    assert (mothers_nn + full["rmh_hss"] <= caps["mothers"] + caps["intrapartum"] + 1e-6).all()
    assert (full[["nutrition", "child_other"]].sum(axis=1) + full["nch_hss"] <= caps["child_all"] + 1e-6).all()
    assert (systems_on_groups >= 0).all() and (R >= 0).all().all()


def test_no_cut_no_deaths():
    """A Custom scenario with no cuts gives zero aid lost and zero deaths."""
    opts = scn.default_opts("Custom", hm.load_inputs(source="ihme")["ci"])
    opts["custom_direct"] = {k: 0 for k in opts["custom_direct"]}
    r = lm.country_results("KEN", "ihme", ctl("Custom", opts))
    assert r["rows"]["loss_usd"].sum() == 0 and r["totals"][1][0] == 0 and r["totals"][2][0] == 0


def test_announced_kenya_and_ranges():
    r = lm.country_results("KEN", "ihme", ctl())
    rows = r["rows"]
    assert (rows["loss_usd"] <= rows["base_usd"] + 1e-6).all()
    assert ((rows["lo"] <= rows["deaths"] + 1e-6) & (rows["deaths"] <= rows["hi"] + 1e-6)).all()
    assert r["totals"][1][0] > 0 and r["totals"][2][0] > 0


def test_replace_share_scales_losses():
    a = lm.yearly_loss("KEN", "ihme", ctl())
    b = lm.yearly_loss("KEN", "ihme", ctl(fiscal=("custom", 0.25, False, "pro_rata", "p75")))
    assert np.allclose(b.to_numpy(), 0.75 * a.to_numpy())


def test_new_parameters_leave_core_draws_unchanged():
    """The layer parameters sit at the end of model_params.csv, so every core parameter draw is unchanged."""
    core = PTAB[~PTAB.index.str.startswith("lay_")]
    a, b = hm.draw_params(core, 50), hm.draw_params(PTAB, 50)
    assert all(np.array_equal(a[k], b[k]) for k in core.index)


@pytest.mark.parametrize("src", ["ihme", "oecd"])
def test_area_cells_cuts_match_workbook_totals(src):
    """Area cells come from the same workbook rows as announcement_cuts.csv: every area cell has a matching
    country x donor group x channel group there, and no area's 2023 aid exceeds that group's total (2% tolerance:
    one OECD cell, Liberia / WHO own funds, is 1.3% over, as announcement_cuts.csv was built from an earlier copy of
    the workbook)."""
    c = pd.read_csv(hm.source_dir(src) / "area_cells.csv")
    a = pd.read_csv(hm.source_dir(src) / "announcement_cuts.csv").set_index(["iso3", "src_grp", "chan_grp"])
    g = c.groupby(["iso3", "src_grp", "chan_grp"])["usd"].sum()
    assert g.index.isin(a.index).all()
    assert (g <= a.loc[g.index, "base_kusd"] * 1e3 * 1.02 + 1).all()
