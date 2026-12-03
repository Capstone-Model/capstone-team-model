"""Tests for the allocation model (allocation_model.py, workbook v7) and the Reallocation page. Run:  python -m pytest tests

The workbook's own lives results (Yearly_Results, 1 Dec 2026) were run on the engine of that day; the engine here
reproduces them within 1% (the audit fixes of 2 Dec 2026 moved them slightly). These tests check the plan re-solves
from the workbook's inputs, the aid matches the dashboard's IHME aid, and the saved results are in step with the engine.
"""
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
logging.disable(logging.WARNING)
import allocation_model as am  # noqa: E402
import health_model as hm  # noqa: E402

W = am.read_workbook()
R = am.load()
C = R["countries"]
Y = R["years"]


def test_workbook_levers_are_the_v7_plan():
    lev = W["lev"]
    assert (lev["need_k"], lev["eff_k"], lev["max_cut"]) == (8, 8, 0.7)
    assert lev["share_scaling"] == "Yes" and lev["share_floor"] == 0
    assert lev["targeting"] == "Lowest lives per US$1M first"


def test_pool_is_the_dashboards_modelled_ihme_aid():
    assert len(C) == 65
    assert C["aid_2023"].sum() == pytest.approx(9514.827, abs=1e-3)
    assert Y["projected"].round(1).tolist() == [7442.4, 6803.7, 6623.2, 6369.0, 5974.4]
    L = hm.load_inputs(source=am.AID_SOURCE)["lines"]
    assert np.allclose(L.groupby("iso3")["usd"].sum().reindex(C.index) / 1e6, C["aid_2023"])


def test_plan_resolves_from_the_workbook_inputs():
    plan, lams = am.resolve_plan(C, W["lev"])
    assert np.allclose(plan, C[plan.columns], atol=1e-4)
    for t in am.YEARS:
        assert C[f"plan_{t}"].sum() == pytest.approx(C[f"proj_{t}"].sum(), abs=1e-6)     # same pool each year
        cut = C["aid_2023"] - C[f"plan_{t}"]
        assert (cut >= -1e-9).all() and (cut <= 0.7 * C["aid_2023"] + 1e-6).all()     # the 70% cap
    assert Y["at_cap"].tolist() == [18, 28, 29, 29, 32]                                 # as the workbook


def test_targeting_takes_each_disease_in_turn():
    base = pd.Series({"HIV": 10.0, "TB": 5.0, "Malaria": 4.0, "Immunization": 1.0})
    r = am.disease_rates(base, ["Malaria", "HIV", "TB", "Immunization"], np.array([2, 4, 9, 18, 20.0]))
    assert r["Malaria"].tolist() == [0.5, 1, 1, 1, 1]
    assert r["HIV"].tolist() == [0, 0, 0.5, 1, 1]
    assert r["TB"].tolist() == [0, 0, 0, 0.8, 1]
    assert r["Immunization"].tolist() == [0, 0, 0, 0, 1]
    with pytest.raises(ValueError):
        am.disease_rates(base, ["Malaria"], np.array([5, 0, 0, 0, 0.0]))


def test_scenarios_are_ordered_and_close_to_the_workbook():
    d = am.deaths_by_disease(R).loc["Total"]
    assert d["red"] > d["blue"] > d["yellow"] > d["green"] > 0
    for s, ref in am.WORKBOOK_DEATHS.items():
        assert d[s] == pytest.approx(ref, rel=0.01), s


def test_coverage_never_rises_above_baseline():
    s = R["services"]
    assert (s["cov_drop_pp"].fillna(0) >= -1e-9).all()


def test_saved_results_match_the_current_engine():
    """Fails when the engine has changed since model_data/allocation was written: run python allocation_model.py."""
    I, P = hm.load_inputs(source=am.AID_SOURCE), hm.load_params()
    for iso, scen in [("KEN", "blue"), ("NGA", "green"), ("MOZ", "red")]:
        r = am.run_scenario(iso, scen, C, I, P)
        saved = R["disease"].query("scenario == @scen and iso3 == @iso")["deaths_5y"].sum()
        assert r["totals"]["deaths_5y"] == pytest.approx(saved, rel=1e-9), (iso, scen)


def test_page_renders():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "views" / "5_Allocation.py"),
                           default_timeout=120)
    at.run()
    assert not at.exception
    for iso in ["KEN", "AZE", "NGA", "IDN"]:            # a typical country, small aid, large, at the cap
        at.selectbox(key="al_country").set_value(iso).run()
        assert not at.exception


def test_no_unsettable_widget_uses_a_persisted_key():
    """app.py writes back every widget value whose key starts with PERSIST_PREFIXES, on every run. Streamlit refuses
    that for buttons, download buttons and file uploaders: with key 'al_dl_table' the Reallocation tab crashed as soon
    as a visitor changed a setting (seen in a browser; AppTest does not reproduce it). So none may use those keys."""
    import ast
    import re
    root = Path(__file__).resolve().parent.parent
    src = (root / "app.py").read_text()
    prefixes = ast.literal_eval(re.search(r"PERSIST_PREFIXES = (\(.*?\))", src).group(1))
    bad = []
    for f in [root / "app.py", root / "model_section.py", root / "budget_section.py", *(root / "views").glob("*.py")]:
        for m in re.finditer(r"st\.(?:download_button|button|file_uploader|form_submit_button)\((.*?)\)\s*$",
                             f.read_text(), re.S | re.M):
            for k in re.findall(r"key=f?[\"']([^\"']+)[\"']", m.group(1)):
                if k.startswith(prefixes):
                    bad.append((f.name, k))
    assert not bad, bad


def test_switching_pages_after_using_the_tab():
    """Smoke test through app.py: open the tab, change the country, move to another page and back."""
    from streamlit.testing.v1 import AppTest
    root = Path(__file__).resolve().parent.parent
    at = AppTest.from_file(str(root / "app.py"), default_timeout=300)
    at.run()
    at.switch_page("views/5_Allocation.py").run()
    assert not at.exception
    at.selectbox(key="al_country").set_value("KEN").run()
    assert not at.exception
    at.switch_page("views/4_Methods.py").run()
    assert not at.exception
    at.switch_page("views/5_Allocation.py").run()
    assert not at.exception and at.selectbox(key="al_country").value == "KEN"
