"""Compare audit/recompute.py (independent, no app imports) with the app's own model (health_model.run_country,
central run, OECD source) for the same countries and scenarios. Any cell more than 0.5% (or 0.01 points) apart is a
finding.

    python audit/recompute.py && python audit/recompute_vs_app.py   -> audit/recompute_compare.csv
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import health_model as hm          # noqa: E402
import scenarios as scn            # noqa: E402


def app_scenario(name: str, ci) -> tuple:
    if name == "baseline":
        return hm.Scenario(name="none"), hm.Fiscal(*scn.DEFAULT_FISCAL)
    if name in ("announced", "announced_gov25"):
        sc = scn.build_scenario(scn.ANNOUNCED, scn.default_opts(scn.ANNOUNCED, ci), ci)
        fis = hm.Fiscal("custom", 0.25, False, "pro_rata", "p75") if name == "announced_gov25" else \
            hm.Fiscal(*scn.DEFAULT_FISCAL)
        return sc, fis
    opts = scn.default_opts("Custom", ci)
    opts["custom_multi"] = {s: (100 if s == "United States" else 0) for s in opts["custom_multi"]}
    opts["custom_chan"] = {"Global Fund": 50, "Gavi": 50, "WHO": 0, "UNICEF": 0}
    return scn.build_scenario("Custom", opts, ci), hm.Fiscal(*scn.DEFAULT_FISCAL)


def main():
    ind = pd.read_csv(ROOT / "audit" / "recompute_results.csv")
    I = hm.load_inputs(source="oecd")
    P = hm.load_params()
    rows = []
    for (iso, name), g in ind.groupby(["iso3", "scenario"], sort=False):
        sc, fis = app_scenario(name, I["ci"])
        L = hm.run_country(iso, sc, fis, I, P, n_draws=0)["lines"].set_index("line")
        for r in g.itertuples():
            a = L.loc[r.line] if r.line in L.index else None
            for col, app_col in (("units_lost", "units_lost"), ("cov_drop_pp", "cov_drop_pp"),
                                 ("cov_drop_pp_2030", "cov_drop_pp_2030"), ("net_loss_usd", "net_loss_usd")):
                x = float(getattr(r, col))
                y = float(a[app_col]) if a is not None else (0.0 if col != "cov_drop_pp" else np.nan)
                if np.isnan(x) and np.isnan(y):
                    continue
                diff = abs(x - y)
                rel = diff / abs(y) if y else (0.0 if diff < 1e-6 else np.inf)
                bad = not (rel <= 0.005 or (col.startswith("cov") and diff <= 0.01) or diff < 1e-6)
                rows.append((iso, name, r.line, col, y, x, rel, bad))
    d = pd.DataFrame(rows, columns=["iso3", "scenario", "line", "metric", "app", "independent", "rel_diff", "mismatch"])
    d.to_csv(ROOT / "audit" / "recompute_compare.csv", index=False)
    bad = d[d["mismatch"]]
    print(f"{len(d)} cells compared; {len(bad)} mismatches")
    if len(bad):
        print(bad.to_string(max_rows=80))
    return len(bad)


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
