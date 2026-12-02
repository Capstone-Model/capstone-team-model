"""Every dropdown country x both aid sources x every coverage service under default and extreme settings (audit,
2 Dec 2026). Records errors, NaN / inf, and implausible values:
- a coverage drop above 50 points,
- a service losing more people than its lost money could pay for (units x cost > money lost; TB is checked against
  the share of TB money lost instead, as TB works in programme shares),
- coverage after the cut below 0 or above 100%.

    python audit/all_country_loop.py   -> audit/all_country_loop.csv (one row per country x source x scenario x line)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import health_model as hm                      # noqa: E402
import scenarios as scn                        # noqa: E402
from country_lists import ALLOWED_COUNTRIES    # noqa: E402

P = hm.load_params()
COV = ["hiv_art", "hiv_pmtct", "tb_ds", "tb_dr", "mal_itn", "mal_irs", "mal_cm", "imm"]


def scenarios(ci):
    out = {"announced": (scn.build_scenario(scn.ANNOUNCED, scn.default_opts(scn.ANNOUNCED, ci), ci),
                         hm.Fiscal(*scn.DEFAULT_FISCAL), None)}
    o = scn.default_opts("Custom", ci)
    o["custom_direct"] = {s: 100 for s in o["custom_direct"]}
    o["custom_multi"] = {s: 100 for s in o["custom_multi"]}
    o["custom_chan"] = {"Global Fund": 100, "Gavi": 100, "WHO": 100, "UNICEF": 100}
    allcut = scn.build_scenario("Custom", o, ci)
    out["all_donors_100"] = (allcut, hm.Fiscal(*scn.DEFAULT_FISCAL), None)
    out["all_donors_100_gov100"] = (allcut, hm.Fiscal("custom", 1.0, False, "pro_rata", "p75"), None)
    out["all_donors_100_triage"] = (allcut, hm.Fiscal("custom", 0.5, True, "lives_first", "p90"), None)
    out["us_exit_backloaded"] = (scn.build_scenario("Custom", scn.default_opts("Custom", ci), ci),
                                 hm.Fiscal(*scn.DEFAULT_FISCAL), "Back-loaded")
    return out


def main():
    rows, errors = [], []
    for src in ("oecd", "ihme"):
        I = hm.load_inputs(source=src)
        have = set(I["lines"].iso3)
        for name, (sc, fis, shape) in scenarios(I["ci"]).items():
            path = scn.path_shape(shape) if shape else None
            for iso in ALLOWED_COUNTRIES:
                if iso not in have:
                    continue
                try:
                    r = hm.run_country(iso, sc, fis, I, P, n_draws=0, cut_path=path)
                except Exception as ex:                                   # noqa: BLE001
                    errors.append((src, name, iso, repr(ex)))
                    continue
                L = r["lines"].set_index("line")
                tb_money = r["buckets"].set_index("bucket").loc["TB"]
                tb_frac = tb_money["net_loss_usd"] / tb_money["base_usd"] if tb_money["base_usd"] > 0 else 0.0
                for l in COV:
                    if l not in L.index:
                        continue
                    x = L.loc[l]
                    money = x["net_loss_usd"] + (L.loc["hiv_care_ct", "net_loss_usd"] * float(P.loc["hss_kappa", "central"])
                                                 if l == "hiv_art" and "hiv_care_ct" in L.index else 0.0)
                    flags = []
                    vals = [x[c] for c in ("units_lost", "cov_drop_pp", "cov_drop_pp_2030", "cov0", "need")]
                    if x["need"] > 0 and any(not np.isfinite(v) for v in vals):
                        flags.append("nan/inf")
                    if x["cov_drop_pp_2030"] > 50:
                        flags.append(">50 pts")
                    if x["need"] > 0 and np.isfinite(x["cov0"]):
                        after = x["cov0"] - x["cov_drop_pp_2030"] / 100
                        if after < -1e-9 or after > 1 + 1e-9:
                            flags.append("coverage outside 0-100%")
                    if l in ("tb_ds", "tb_dr"):
                        if x["need"] > 0 and x["cov0"] > 0 and x["cov_drop_pp"] / 100 / x["cov0"] > tb_frac + 1e-6:
                            flags.append("TB share lost > TB money share lost")
                    elif x["units_lost"] * x["unit_cost"] > money * (1 + 1e-6) + 1:
                        flags.append("people lost exceed money lost / cost")
                    rows.append({"source": src, "scenario": name, "iso3": iso, "line": l, "need": x["need"],
                                 "cov0": x["cov0"], "units_lost": x["units_lost"], "cov_drop_pp": x["cov_drop_pp"],
                                 "cov_drop_pp_2030": x["cov_drop_pp_2030"], "net_loss_usd": x["net_loss_usd"],
                                 "unit_cost": x["unit_cost"], "flags": "; ".join(flags)})
    d = pd.DataFrame(rows)
    d.to_csv(ROOT / "audit" / "all_country_loop.csv", index=False)
    print(f"{len(d)} rows; {d['iso3'].nunique()} countries; errors: {len(errors)}")
    for e in errors:
        print("ERROR", e)
    f = d[d["flags"] != ""]
    print(f"flagged rows: {len(f)}")
    if len(f):
        print(f.groupby(["flags", "scenario", "line"]).size().to_string())
    return len(errors), f


if __name__ == "__main__":
    n_err, _ = main()
    sys.exit(1 if n_err else 0)
