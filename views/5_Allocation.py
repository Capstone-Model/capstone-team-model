"""
Reallocation: the team's allocation model (v7). The same post-cut HIV, TB, malaria and immunization aid, re-divided each
year 2026-2030 so countries that can raise more money at home lose more aid, while countries where aid saves lives
cheaply and high-burden countries are protected; four scenarios run through this dashboard's engine.

Data: model_data/allocation/*.csv, written by allocation_model.py from "ALLOCATION MODEL/Allocation_model_v7_modelled_aid
.xlsx" (its ReadMe and Methodology sheets explain the method). The aid is this dashboard's IHME aid (the workbook's own
base), whatever source the rest of the dashboard shows. Nothing here runs the engine.

Page order: the headline; how the plan works; what it achieves (the four scenarios); who gains and loses aid; who carries
the funding gap; one country; services; what the plan assumes. Money is a yearly average over 2026-2030; deaths are the
2026-2030 total.
"""
import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import allocation_model as am
import model_section as ms
import theme as th
from country_lists import ALLOWED_COUNTRIES
from model_section import chart, money, num, pill_row, rng

e = html.escape

# scenario key -> (name, short name for chart axes, color). Order: the story (reallocation first, then new money)
SCEN = {"red": ("Current Split, No New Money", "Current Split,<br>No New Money", th.ROSE),
        "blue": ("Reallocated, No New Money", "Reallocated,<br>No New Money", th.BLUE),
        "yellow": ("Current Split + New Money", "Current Split<br>+ New Money", th.AMBER),
        "green": ("Reallocated + New Money", "Reallocated<br>+ New Money", th.TEAL)}
ORDER = list(SCEN)
SERVICE_NAMES = {"hiv_art": ("HIV Treatment (ART)", "people on ART"), "hiv_pmtct": ("Preventing Mother-to-Child HIV Transmission", "women"),
                 "tb_ds": ("TB Treatment", "courses"), "tb_dr": ("Drug-Resistant TB Treatment", "courses"),
                 "mal_itn": ("Bednets", "people"), "mal_irs": ("Indoor Spraying", "people"),
                 "mal_cm": ("Malaria Testing & Treatment", "cases treated"), "imm": ("Routine Immunization", "children")}
TIER_COLORS = {"High": "#3D3747", "Medium": "#857E92", "Low": "#B2AABF"}     # neutral: purple is TB and the brand
GAIN, LOSE = th.BLUE, th.ROSE
SOURCE_NOTE = "Team allocation model (v7); this dashboard's model, IHME aid."
N_MOVERS = 8                       # countries shown at each end of the "who gains and loses" chart
DIS_WORD = {"HIV": "HIV", "TB": "TB", "Malaria": "malaria", "Immunization": "immunization"}


@st.cache_data(show_spinner=False)
def _load(stamp: float):
    """The allocation results (model_data/allocation/); `stamp` = the files' change time, so a rebuild is picked up."""
    return am.load()


def dot(color: str) -> str:
    return f"<span class='dot' style='background:{color}'></span>"


def pct(x: float, d: int = 0) -> str:
    return f"{x:.{d}%}"


def m_usd(x_m: float) -> str:
    """US$ millions -> the dashboard's money format."""
    return money(x_m * 1e6)


def signed_m(x_m: float) -> str:
    return ("+" if x_m >= 0 else "−") + m_usd(abs(x_m))


def bn(x_m: float) -> str:
    """US$ millions -> '$25.9B' (the short style for running text and cards)."""
    if abs(x_m) < 0.5:
        return "$0"
    return f"${x_m / 1e3:,.1f}B" if abs(x_m) >= 1e3 else f"${x_m:,.0f}M"


def money_ticks(lo: float, hi: float, unit: str = "M", n: int = 6) -> dict:
    """Tick values and labels for a money axis ('$0', '−$500M', '$1B'): Plotly's own format writes '$0M'."""
    raw = (hi - lo) / n
    mag = 10 ** np.floor(np.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=raw)
    vals = np.arange(np.ceil(lo / step) * step, hi + 1e-9, step)
    return dict(tickvals=list(vals), ticktext=["$0" if abs(v) < 1e-9 else ("−" if v < 0 else "") + f"${abs(v):,.0f}{unit}"
                                               for v in vals])


def lower_dis(b: str) -> str:
    return b if b in ("HIV", "TB") else b.lower()


def html_block(s: str):
    st.markdown(s.replace("$", "&#36;"), unsafe_allow_html=True)


def list_words(xs: list) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


R = _load(max(p.stat().st_mtime for p in am.OUT.glob("*.csv")))
C = R["countries"]
Y = R["years"]
LEV = Y.iloc[0]
NK, EK, MAXCUT = float(LEV["need_k"]), float(LEV["eff_k"]), float(LEV["max_cut"])
N_ALL = len(C)

DD = am.deaths_by_disease(R)
TOT = DD.loc["Total"]
RANGE = {s: am.deaths_range(R, am.PLAN, None, s) for s in ORDER}
SAVED = TOT["red"] - TOT["blue"]
SAVED_R = am.deaths_range(R, am.PLAN, "red", "blue")
AID23 = C["aid_2023"].sum()
POOL = C["proj_avg"].sum()                   # projected aid, average a year 2026-2030
TOTAL_CUT = C["proj_cut_avg"].sum()
CAPACITY = C["capacity_avg"].sum()
AT_CAP = Y["at_cap"].astype(int)
fills = {"red": 0.0, "blue": 0.0, "yellow": C["new_money_yellow"].sum(), "green": C["new_money_green"].sum()}

# --------------------------------------------------------------------------- #
# Headline
# --------------------------------------------------------------------------- #
head = (f"Dividing the same HIV, TB, malaria and vaccine aid by ability to pay, cost per life saved and need would "
        f"{'cut' if SAVED >= 0 else 'raise'} extra deaths by {abs(SAVED) / TOT['red']:.0%}")
dek = (f"Aid for these four diseases to the {N_ALL} countries in the plan is set to fall from {bn(AID23)} in 2023 to "
       f"{bn(Y.at[2026, 'projected'])} in 2026 and {bn(Y.at[2030, 'projected'])} by 2030. Keeping each year's smaller "
       "total, this plan asks countries that can raise more money at home to give up more aid, protects countries where "
       f"aid saves lives cheaply and countries with a high disease burden, and cuts no country by more than "
       f"{MAXCUT:.0%}.")
big = [(num(TOT["red"]), "Extra Deaths, Current Split", "2026-2030, no new money"),
       (num(TOT["blue"]), "Extra Deaths, Reallocated", "same aid, no new money"),
       ((num(SAVED), "Lives Saved by Reallocation Alone", f"range {rng(*SAVED_R)}") if SAVED >= 0 else
        (num(-SAVED), "Extra Deaths From Reallocation Alone", f"range {rng(-SAVED_R[1], -SAVED_R[0])}")),
       (str(AT_CAP[2030]), f"Countries Cut the Maximum {MAXCUT:.0%}", f"of {N_ALL} in 2030 ({AT_CAP[2026]} in 2026)")]
html_block("<div class='ed-lede'><div class='ed-kicker'>Allocation Model · Who Should Absorb the Aid Cut?</div>"
           f"<div class='ed-headline'>{e(head)}</div><p class='ed-dek'>{e(dek)}</p></div>"
           "<div class='ed-bignums'>"
           + "".join(f"<div class='ed-bignum'><div class='v'>{e(v)}</div><div class='l'>{e(l)}</div>"
                     f"<div class='n'>{e(n)}</div></div>" for v, l, n in big) + "</div>")
st.markdown(th.source_html(None, f"Extra deaths from HIV, TB, malaria and immunization in the {N_ALL} countries, "
                                 f"2026-2030, relative to 2023 aid. Ranges: the {th.RANGE_LABEL} (2.5th-97.5th "
                                 "percentile of 400 draws). Aid: IHME 2023, as this dashboard holds it, and the "
                                 "dashboard's announced donor cuts for each year."), unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# 1. How the plan works
# --------------------------------------------------------------------------- #
th.section_header("lightbulb", "How the Plan Works", rule=False)
cards = [("One Pot of Aid", bn(POOL), "a year, average 2026-2030",
          f"That is {bn(TOTAL_CUT)} a year less than in 2023, under the announced donor cuts. Each year the plan keeps "
          "that year's total and only changes which countries absorb the cut."),
         ("Those Who Can Pay Give More", bn(CAPACITY), "a year they could raise, average 2026-2030",
          "New taxes and budget shifts toward health, counting only the share a country spends on HIV, TB, malaria and "
          "vaccines, and none in 2026. Countries give up aid in proportion to this, after protection."),
         ("Protection", "Need + Cost per Life", f"no cut above {MAXCUT:.0%}",
          "High-burden countries and countries where aid saves lives cheaply give up less. Within each country, the "
          "disease where a lost dollar costs the fewest lives is cut first.")]
html_block("<div class='ed-cards three'>" + "".join(
    f"<div class='ed-card' style='border-top-color:{th.BRAND}'><div class='t'>{e(t)}</div>"
    f"<div class='big' style='font-size:26px'>{e(v)}</div>" + (f"<div class='lbl'>{e(n)}</div>" if n else "")
    + f"<div class='why'>{e(w)}</div></div>" for t, v, n, w in cards) + "</div>")

st.markdown("")
with st.expander("The formula, step by step"):
    st.latex(rf"\begin{{aligned}}\text{{Cut}}_{{i,t}} &= \min\left({MAXCUT:g}\times\text{{Aid}}^{{2023}}_i,\;"
             rf"\lambda_t \times \text{{Effective}}_{{i,t}}\right)\\[6pt] \text{{Effective}}_{{i,t}} &= "
             rf"\text{{Capacity}}_{{i,t}} \times \dfrac{{1}}{{1+{NK:g}\,\text{{Need}}_i}} \times "
             rf"\dfrac{{1}}{{1+{EK:g}\,\text{{Efficiency}}_i}}\end{{aligned}}")
    best = C.loc[C["in_dashboard"]].sort_values("cost_per_life").iloc[0]
    st.markdown(ms._esc(f"""
1. **The pool: HIV, TB, malaria and immunization aid only.** The aid whose lives and coverage this dashboard models
   (IHME 2023, {bn(AID23)} to {N_ALL} countries). Other health aid is neither moved nor counted. Each year's total is
   the dashboard's announced-donor-cuts projection for that year.
2. **Capacity: what a country could raise for these diseases, US$ a year.** New tax revenue (the Benitez et al. ceiling,
   at the Akitoby et al. pace) at the health share reached after a budget shift, plus that shift: up to the country's
   own best 4-year rise in health's share of government spending, phased in over 2027-2030, half as large in countries
   with little fiscal space (Kharas & Sarkar). Then times the share of the country's whole health budget that goes to
   HIV, TB, malaria and immunization (median about 15%). 2026 uses 2027's capacity to share the cut, but no new money
   arrives until 2027.
3. **Need discount = 1 / (1 + {NK:g} × need).** Need is the team disease-burden model's index: 80% HIV, TB and malaria
   burden, 20% dependence on health aid.
4. **Efficiency discount = 1 / (1 + {EK:g} × efficiency).** Lives saved per US$1M of aid lost in this dashboard,
   divided by the highest ({best['country']}, {money(best['cost_per_life'])} per life saved). Countries the dashboard
   does not model take their income group's average.
5. **λ, one number a year** ({Y['lambda'].min():.2f} to {Y['lambda'].max():.2f}), set so the cuts add up to exactly
   that year's projected cut. No country loses more than {MAXCUT:.0%} of its 2023 aid in any year; the cut it cannot
   take is shared among the others.
6. **Within each country**, the cut is taken first from the disease where a lost dollar costs the fewest lives
   (malaria in most countries), each disease's aid lines cut evenly up to all of it before the next.

Need and efficiency strengths of {NK:g} gave the fewest extra deaths with no new money in the team's tests (every pair
from 0 to 1,000 gives within about 5% of each other).
"""))

# --------------------------------------------------------------------------- #
# 2. What it achieves: the four scenarios
# --------------------------------------------------------------------------- #
th.section_header("grid_view", "What It Achieves")
st.markdown(ms._esc(f"Extra deaths over 2026-2030 in the {N_ALL} countries, for each mix of two choices:"))


def mcell(s: str) -> str:
    name, _, col = SCEN[s]
    lo, hi = RANGE[s]
    chg = "" if s == "red" else f"<small>{TOT[s] / TOT['red'] - 1:+.0%}</small>".replace("-", "−")
    if s in ("red", "blue"):
        note = f"range {rng(lo, hi)}"
    else:
        note = f"range {rng(lo, hi)} · new money fills {bn(fills[s])} of the {bn(TOTAL_CUT)} a year cut"
    tip = f"{name}: {TOT[s]:,.0f} extra deaths 2026-2030 (range {lo:,.0f} to {hi:,.0f})."
    return (f"<div class='ed-mcell' style='border-left-color:{col}' title='{e(tip, quote=True)}'>"
            f"<div class='k' style='color:{col}'>{e(name)}</div><div class='v'>{num(TOT[s])}{chg}</div>"
            f"<div class='n'>{e(note)}</div></div>")


html_block("<div class='ed-matrix'>"
           "<div class='corner'></div><div class='hd'>No new money</div><div class='hd'>With new money</div>"
           "<div class='rh'>Current split<small>announced donor cuts</small></div>" + mcell("red") + mcell("yellow")
           + "<div class='rh'>Reallocated<small>ability to pay + cost per life + need</small></div>"
           + mcell("blue") + mcell("green") + "</div>")

fig = go.Figure()
for b in am.BUCKETS:
    fig.add_bar(name=b, x=[SCEN[s][1] for s in ORDER], y=[DD.at[b, s] for s in ORDER],
                marker_color=th.DISEASE_COLORS[b], width=0.55,
                hovertemplate=f"<b>{b}</b><br>%{{y:,.0f}} extra deaths<extra></extra>")
for s in ORDER:
    lab = f"<b>{num(TOT[s])}</b>" + ("" if s == "red" else
                                      f"  <span style='color:{th.MUTED}'>{TOT[s] / TOT['red'] - 1:+.0%}</span>".replace("-", "−"))
    fig.add_annotation(x=SCEN[s][1], y=TOT[s], text=lab, showarrow=False, yshift=12, font=dict(size=13, color=th.INK))
fig.update_layout(barmode="stack", height=440, showlegend=False,
                  title=th.title_sub("Extra Deaths by Disease, 2026-2030",
                                     th.color_key((b, th.DISEASE_COLORS[b]) for b in am.BUCKETS)),
                  yaxis=dict(tickformat=",.0f", range=[0, TOT.max() * 1.13]))
chart(fig, source=SOURCE_NOTE, note="% = change from the current split with no new money.")
dis_down = [b for b in am.BUCKETS if DD.at[b, "blue"] < DD.at[b, "red"]]
dis_up = [b for b in am.BUCKETS if DD.at[b, "blue"] > DD.at[b, "red"]]
if dis_up and dis_down:
    st.markdown(ms._esc(
        f"**The catch: {' and '.join(dis_up)} deaths rise.** Reallocation alone saves lives from "
        f"{list_words([lower_dis(b) for b in dis_down])}, but the plan cuts the disease where a lost dollar costs "
        f"the fewest lives first, so {list_words([lower_dis(b) for b in dis_up])} absorb{'s' if len(dis_up) == 1 else ''} "
        "more of the cut."))

with st.expander("How much of the gain comes from new money, and how much from reallocation?"):
    nm = ((TOT["red"] - TOT["yellow"]) + (TOT["blue"] - TOT["green"])) / 2
    ra = ((TOT["red"] - TOT["blue"]) + (TOT["yellow"] - TOT["green"])) / 2
    st.markdown(ms._esc(
        f"Going from the current split with no new money to reallocated aid plus new money saves about "
        f"{ms.round_words(TOT['red'] - TOT['green'])} lives. The two changes interact, so each one's share depends on "
        f"which comes first; averaging both orders gives **about {ms.round_words(nm)} to new money** and "
        + (f"**about {ms.round_words(ra)} to reallocation**." if ra >= 0 else
           f"**reallocation adds about {ms.round_words(-ra)} deaths**, which the new money more than makes up for.")
        + " This is an accounting split of these scenarios, not a causal estimate."))

# --------------------------------------------------------------------------- #
# 3. Who gains and who loses aid
# --------------------------------------------------------------------------- #
th.section_header("swap_vert", "Who Gains and Who Loses Aid",
                  help="Each country's aid under this plan compared with the announced cuts, US$ a year, average "
                       "2026-2030.")
dv = C["plan_avg"] - C["proj_avg"]
n_gain, n_lose = int((dv >= 0.05).sum()), int((dv <= -0.05).sum())
movers = pd.concat([dv.nlargest(N_MOVERS), dv.nsmallest(N_MOVERS).iloc[::-1]])
names = C.loc[movers.index, "country"].replace({"Democratic Republic of the Congo": "DR Congo"})
cdm = np.column_stack([C.loc[movers.index, "aid_2023"].map(m_usd), C.loc[movers.index, "proj_avg"].map(m_usd),
                       C.loc[movers.index, "plan_avg"].map(m_usd), C.loc[movers.index, "capacity_avg"].map(m_usd)])
fig = go.Figure(go.Bar(
    y=names, x=movers, orientation="h", width=0.68, marker_line_width=0,
    marker_color=[GAIN if v >= 0 else LOSE for v in movers], customdata=cdm,
    text=[("+" if v >= 0 else "−") + f"${abs(v):,.0f}M" for v in movers],
    textposition=["inside" if abs(v) >= 0.6 * movers.abs().max() else "outside" for v in movers],
    cliponaxis=False,
    insidetextanchor="end", insidetextfont=dict(size=12, color=th.SURFACE), outsidetextfont=dict(size=12, color=th.INK),
    hovertemplate=("<b>%{y}</b><br>%{x:+$,.1f}M a year vs the announced cuts<br>2023 aid %{customdata[0]} · announced "
                   "cuts %{customdata[1]} · this plan %{customdata[2]}<br>Could raise %{customdata[3]} a year"
                   "<extra></extra>")))
lo_x, hi_x = float(min(movers.min(), 0)), float(max(movers.max(), 0))
pad = (hi_x - lo_x) * 0.2                          # room for the value labels outside the bars
fig.update_layout(height=40 + 26 * len(movers) + 80, showlegend=False, margin=dict(t=80, l=10, r=40),
                  uniformtext=dict(minsize=12, mode="show"),
                  title=th.title_sub(f"The {N_MOVERS} Biggest Gains and Losses",
                                     "This plan minus the announced cuts, US$ a year, average 2026-2030"),
                  xaxis=dict(range=[lo_x - pad, hi_x + pad], **money_ticks(lo_x - pad, hi_x + pad)),
                  yaxis=dict(autorange="reversed", ticklabelstandoff=8))
chart(fig, source=SOURCE_NOTE, note="Hover for each country's aid and what it could raise at home.")
loser = C.loc[dv.idxmin()]
st.markdown(ms._esc(
    f"Compared with the announced cuts, **{n_gain} countries get more aid and {n_lose} get less**. The biggest loser is "
    f"{loser['country']}: its aid falls from {bn(loser['aid_2023'])} in 2023 to {bn(loser['plan_avg'])} a year "
    f"(announced cuts: {bn(loser['proj_avg'])}), but it could raise {bn(loser['capacity_avg'])} a year for these "
    "diseases at home."))

with st.expander(f"Every country's aid, split four ways (all {N_ALL})"):
    A = C.copy()
    A["model"], A["proj"] = A["plan_avg"], A["proj_avg"]
    A["keep"] = np.minimum(A["model"], A["proj"])
    A["gain"] = (A["model"] - A["proj"]).clip(lower=0)
    A["away"] = (A["proj"] - A["model"]).clip(lower=0)
    A["rest"] = A["aid_2023"] - np.maximum(A["model"], A["proj"])
    A = A.assign(rank=A["capacity_avg"] * A["need_disc"] * A["eff_disc"] / A["aid_2023"]).sort_values("rank")
    parts = [("keep", "Aid the country keeps", th.blend(th.BLUE, 0.38)),
             ("gain", "Aid gained in the reallocation", th.BLUE),
             ("away", "Aid moved away", th.ROSE),
             ("rest", "Rest of the cut", th.blend(th.ROSE, 0.4))]
    fig = go.Figure()
    cd = np.stack([A["country"], A["aid_2023"].map(m_usd), A["proj"].map(m_usd), A["model"].map(m_usd)], axis=-1)
    for k, lbl, col in parts:
        fig.add_bar(name=lbl, x=A["country"], y=A[k] / A["aid_2023"] * 100, marker_color=col, marker_line_width=0,
                    customdata=np.column_stack([cd, (A[k]).map(m_usd)]),
                    hovertemplate=("<b>%{customdata[0]}</b><br>" + lbl + ": %{y:.1f}% (%{customdata[4]})<br>"
                                   "2023 aid %{customdata[1]} · announced cuts %{customdata[2]} · this plan "
                                   "%{customdata[3]}<extra></extra>"))
    fig.update_layout(barmode="stack", bargap=0.12, height=480, margin=dict(t=110), showlegend=False,
                      title=th.title_sub("Each Country's 2023 Aid",
                                         th.color_key((lbl, col) for _, lbl, col in parts)),
                      xaxis=dict(showticklabels=False, title="← Least able to replace aid · most able →"),
                      yaxis=dict(range=[0, 104], ticksuffix="%", title="Share of 2023 aid, average 2026-2030"))
    chart(fig, source=SOURCE_NOTE,
          note="Ranked by what each country could raise, after protection, relative to its aid. Hover for each country.")

# --------------------------------------------------------------------------- #
# 4. Who carries the funding gap
# --------------------------------------------------------------------------- #
th.section_header("money_off", "Who Carries the Funding Gap",
                  help="Funding gap: aid lost since 2023 that new domestic money does not replace, US$ a year, average "
                       f"2026-2030, all {N_ALL} countries.")
gap = {s: C[f"gap_{s}"] for s in ORDER}
tiers = C["need_tier"]
fig = go.Figure()
for t in ["High", "Medium", "Low"]:
    fig.add_bar(name=f"{t} need", x=[SCEN[s][1] for s in ORDER],
                y=[gap[s][tiers == t].sum() / 1e3 for s in ORDER], marker_color=TIER_COLORS[t], width=0.55,
                hovertemplate=f"<b>{t} need</b><br>%{{y:$,.2f}}B a year<extra></extra>")
for s in ORDER:
    fig.add_annotation(x=SCEN[s][1], y=gap[s].sum() / 1e3, text=f"<b>{bn(gap[s].sum())}</b>", showarrow=False,
                       yshift=12, font=dict(size=13, color=th.INK))
fig.update_layout(barmode="stack", height=460, showlegend=False, margin=dict(t=100),
                  title=th.title_sub("Funding Gap Left Each Year, by Disease Need",
                                     th.color_key((f"{t} ({int((tiers == t).sum())})", TIER_COLORS[t])
                                                  for t in ["High", "Medium", "Low"])),
                  yaxis=dict(range=[0, TOTAL_CUT / 1e3 * 1.15], **money_ticks(0, TOTAL_CUT / 1e3 * 1.15, "B")))
chart(fig, source=SOURCE_NOTE,
      note=f"US$ a year, average 2026-2030, all {N_ALL} countries. Need groups (number of countries): thirds by the "
           "need index; countries tied at a fallback value share a third, so the groups are not equal.")
hi_r, hi_b = gap["red"][tiers == "High"].sum(), gap["blue"][tiers == "High"].sum()
lo_r, lo_b = gap["red"][tiers == "Low"].sum(), gap["blue"][tiers == "Low"].sum()
st.markdown(ms._esc(f"With no new money the total gap stays at {bn(TOTAL_CUT)} a year; reallocation only moves it. "
                    f"The high-need countries' share {'falls' if hi_b < hi_r else 'rises'} from {bn(hi_r)} to "
                    f"{bn(hi_b)}, and the low-need countries' {'rises' if lo_b > lo_r else 'falls'} from {bn(lo_r)} to "
                    f"{bn(lo_b)}."))

# --------------------------------------------------------------------------- #
# 5. One country
# --------------------------------------------------------------------------- #
th.section_header("public", "Look Up a Country",
                  help="Aid is HIV, TB, malaria and immunization aid (IHME), US$ a year, average 2026-2030 unless a "
                       "year is given.")
CR = am.country_results(R)
names_sorted = C["country"].sort_values()
cur = st.session_state.get("sel_iso3", "NGA")
if st.session_state.get("al_country") not in C.index:
    st.session_state["al_country"] = cur if cur in C.index else "NGA"
c1, _ = st.columns([1.3, 2])
with c1:
    iso = st.selectbox("Country", list(names_sorted.index), key="al_country", format_func=lambda i: C.at[i, "country"])
if iso in ALLOWED_COUNTRIES:
    st.session_state["sel_iso3"] = iso                 # the other pages follow (only countries they cover)
r = C.loc[iso]
a23 = r["aid_2023"]
pill_row([("2023 Aid", m_usd(a23), "a year, HIV, TB, malaria, vaccines"),
          ("Announced Cuts", m_usd(r["proj_avg"]), f"cut {pct(r['proj_cut_avg'] / a23, 1)}"),
          ("This Plan", m_usd(r["plan_avg"]), f"cut {pct(r['plan_cut_avg'] / a23, 1)}"),
          ("Change vs Announced Cuts", signed_m(r["plan_avg"] - r["proj_avg"]), "a year")], 4)
cpl_txt = (f"{money(r['cost_per_life'])} per life saved in this dashboard" if r["in_dashboard"] and
           pd.notna(r["cost_per_life"]) else f"Not modelled by this dashboard: the {str(r['income']).lower()} average")
pill_row([("Could Raise for These Diseases", m_usd(r["capacity_avg"]), "a year, average 2026-2030",
           f"New tax revenue and budget shift for health, times the {r['disease_share']:.1%} of its health budget "
           "spent on HIV, TB, malaria and immunization. None in 2026."),
          ("Disease Need", f"{r['need']:.2f}", f"discount × {r['need_disc']:.2f}", r["need_source"]),
          ("Cost-per-Life Score", f"{r['efficiency']:.2f}", f"discount × {r['eff_disc']:.2f}",
           "Efficiency, 0-1: lives saved per US$1M of aid relative to the best country. " + cpl_txt),
          ("Years at the Cap", f"{int(r['years_at_cap'])} of 5", f"cut {MAXCUT:.0%} of 2023 aid",
           f"Years in which the plan cuts this country by the maximum {MAXCUT:.0%}.")], 4)
order = [DIS_WORD[b] for b in str(r["cut_order"]).split(">") if b in DIS_WORD]
st.markdown(ms._esc(
    f"**How {r['country']}'s cut is set.** It could raise {m_usd(r['capacity_avg'])} a year for these diseases; "
    f"after the discounts (× {r['need_disc']:.2f} for need, × {r['eff_disc']:.2f} for cost per life) its cut each year "
    f"is that year's λ times what is left, but never more than {MAXCUT:.0%} of its 2023 aid. Its aid goes from "
    f"{m_usd(r['plan_2026'])} in 2026 to {m_usd(r['plan_2030'])} in 2030 (announced cuts: {m_usd(r['proj_2026'])} and "
    f"{m_usd(r['proj_2030'])})."
    + (f" The cut is taken first from {order[0]}, then {list_words(order[1:])}." if len(order) > 1 else "")))
if iso in CR.index:
    cr = CR.loc[iso]
    rise = cr["deaths_blue"] - cr["deaths_red"]
    st.markdown(ms._esc(
        (f"**Deaths rise here under this plan**, by {rise:,.0f}, because {r['country']} gives up more aid than under "
         "the announced cuts. " if rise >= 0.5 and r["plan_avg"] < r["proj_avg"] else "")
        + f"Extra deaths 2026-2030 in {r['country']}: **{cr['deaths_red']:,.0f}** with the current split and "
        f"**{cr['deaths_blue']:,.0f}** with reallocated aid, both with no new money; "
        + ("none" if max(cr["deaths_yellow"], cr["deaths_green"]) < 0.5 else
           f"{cr['deaths_yellow']:,.0f} and {cr['deaths_green']:,.0f}")
        + " once new money is added."))

with st.expander(f"All {N_ALL} countries in one table"):
    T = pd.DataFrame({
        "Country": C["country"].replace({"Democratic Republic of the Congo": "DR Congo"}), "Income Group": C["income"],
        "2023 Aid ($M)": C["aid_2023"], "Announced Cuts ($M/yr)": C["proj_avg"], "This Plan ($M/yr)": C["plan_avg"],
        "Change ($M/yr)": C["plan_avg"] - C["proj_avg"], "Could Raise ($M/yr)": C["capacity_avg"],
        "Need": C["need"], "Cost per Life Saved ($)": C["cost_per_life"], "Years at Cap": C["years_at_cap"],
        "Deaths, Current Split": CR["deaths_red"].reindex(C.index),
        "Deaths, Reallocated": CR["deaths_blue"].reindex(C.index)})
    T["Lives Saved"] = T["Deaths, Current Split"] - T["Deaths, Reallocated"]
    T = T.sort_values("Change ($M/yr)", ascending=False).round(
        {c: 1 for c in T.columns if "($M" in c} | {"Need": 2, "Cost per Life Saved ($)": 0, "Deaths, Current Split": 0,
                                                     "Deaths, Reallocated": 0, "Lives Saved": 0})
    for c in ["Deaths, Current Split", "Deaths, Reallocated", "Lives Saved", "Cost per Life Saved ($)", "Years at Cap"]:
        T[c] = T[c].astype("Int64")
    fm = st.column_config.NumberColumn
    st.dataframe(T, hide_index=True, height=420, **ms.WIDE, column_config={
        "Country": st.column_config.TextColumn(pinned=True, width="medium"),
        "2023 Aid ($M)": fm(format="localized"), "Announced Cuts ($M/yr)": fm(format="localized"),
        "This Plan ($M/yr)": fm(format="localized"), "Change ($M/yr)": fm(format="%+.1f"),
        "Could Raise ($M/yr)": fm(format="localized"), "Need": fm(format="%.2f"),
        "Cost per Life Saved ($)": fm(format="localized"), "Years at Cap": fm(format="%d"),
        "Deaths, Current Split": fm(format="localized"), "Deaths, Reallocated": fm(format="localized"),
        "Lives Saved": fm(format="localized")})
    st.markdown(th.source_html(SOURCE_NOTE, "Money: US$ millions a year, average 2026-2030. Deaths: no new money, "
                                            "2026-2030. Sorted by change versus the announced cuts."),
                unsafe_allow_html=True)
    st.download_button("Download This Table (CSV)", T.to_csv(index=False).encode(),
                       file_name="allocation_plan.csv", mime="text/csv", key="dl_alloc_table")

# --------------------------------------------------------------------------- #
# 6. Services and coverage
# --------------------------------------------------------------------------- #
th.section_header("medical_services", "Services and Coverage",
                  help=f"Coverage across the {N_ALL} countries, weighted by each country's population in need of the "
                       "service.")
COV, UN = am.coverage(R), am.units_lost(R)
head_cells = "".join(f"<th>{dot(SCEN[s][2])}{SCEN[s][1]}</th>" for s in ORDER)
body = []
for ln in am.SERVICES:
    nm_, unit = SERVICE_NAMES[ln]
    cells = []
    for s in ORDER:
        lost = UN.at[ln, s]
        cells.append(f"<td><span class='big'>{COV.at[ln, s]:.1%}</span><br>"
                     f"<span class='nm'>{num(lost) + ' lost' if lost >= 0.5 else 'none lost'}</span></td>")
    body.append(f"<tr><td class='svc'><b>{e(nm_)}</b><br><span class='sub'>units: {e(unit)} a year</span></td>"
                + "".join(cells) + "</tr>")
tot_cells = "".join(f"<td><b>{num(UN[s].sum())}</b></td>" for s in ORDER)
body.append(f"<tr class='tot'><td class='svc'><b>Service Units Lost a Year</b><br><span class='sub'>not unique "
            f"people: units differ and overlap</span></td>{tot_cells}</tr>")
html_block("<div class='ed-nyt-wrap'><table class='ed-nyt sticky' style='min-width:720px'><colgroup><col style='width:28%'>"
           + "<col style='width:18%'>" * 4 + f"</colgroup><thead><tr><th>Service</th>{head_cells}</tr></thead><tbody>"
           + "".join(body) + "</tbody></table></div>")
st.markdown(th.source_html(SOURCE_NOTE, "Coverage now minus the modelled drop, average 2026-2030; units lost a year "
                                        "relative to 2021-2023 coverage. The model counts losses only: money above "
                                        "2023 aid buys no extra coverage here."), unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# 7. What the plan assumes
# --------------------------------------------------------------------------- #
with st.expander("What this plan assumes"):
    st.markdown(ms._esc(
        "- **Only HIV, TB, malaria and immunization aid moves.** Maternal and child health, health systems and other "
        "aid stay where they are and are not counted.\n"
        "- **Targeting needs agreement.** Cutting the disease with the fewest lives per dollar first assumes donors and "
        "governments agree to protect the services that save the most lives. Much of the gain rests on this dashboard's "
        "low lives per dollar for malaria.\n"
        f"- **The {MAXCUT:.0%} cap and the strengths** (need {NK:g}, cost per life {EK:g}) were chosen in the team's "
        "tests because they gave the fewest extra deaths with no new money.\n"
        "- **New money is what countries could raise, not what they will.** It assumes the new money goes to these four "
        "diseases in proportion to what they spend on them today.\n"
        "- **Cost per life saved** comes from an earlier run of this dashboard (the workbook's values), so it can "
        "differ a little from the dashboard's current figures."))
    st.markdown(th.source_html(SOURCE_NOTE, "Method: the team workbook Allocation_model_v7_modelled_aid.xlsx (ReadMe "
                                            "and Methodology sheets)."), unsafe_allow_html=True)
