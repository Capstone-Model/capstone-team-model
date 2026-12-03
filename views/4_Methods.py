"""
Methods: a full guide to how every number on the dashboard is calculated, where each input comes from, and which
values are assumptions. Key numbers (parameters, regression estimates) are read from the model's own files, so the
guide always matches what the model uses. The cross-checks use the country and scenario chosen on the dashboard.
"""
import io
import json
import textwrap

import pandas as pd
import streamlit as st

import health_model as hm
import model_section as ms
import scenarios as scn
import theme as th
from country_lists import dropdown_countries
from model_section import title_case

I = ms._inputs()
ctx = st.session_state.get("model_ctx", {})
names = dropdown_countries()
iso3 = st.session_state.get("sel_iso3", "KEN")
iso3 = iso3 if iso3 in names else "KEN"
country_name = names[iso3]
preset = st.session_state.get("sel_preset", scn.UI_PRESETS[0])
preset = preset if preset in scn.UI_PRESETS else scn.UI_PRESETS[0]
opts = ctx["opts"] if ctx.get("preset") == preset and ctx.get("opts") else scn.default_opts(preset, I["ci"])
fiscal_t = tuple(ctx.get("fiscal_t", scn.DEFAULT_FISCAL))
ptab_json = ctx.get("ptab_json", ms._default_params().to_json(orient="split"))
trend = ctx.get("trend", scn.DEFAULT_MORTALITY_TREND)
ptab = pd.read_json(io.StringIO(ptab_json), orient="split")

PRM = hm.load_params()                       # the parameter file the model reads (central / low / high / source)
C = PRM["central"].astype(float).to_dict()
UC = hm._uc_ref()                            # study costs in 2023 US$ (inflated from each study's cost year)
REG = json.loads((hm.MODEL_DIR / "regressions.json").read_text())
TH_C, TH_LO, TH_HI = hm.theta_historical(REG)
N_COUNTRIES = len(names)
N_MOD = {s: len(set(ms._inputs_for(s)["lines"].iso3)) for s in hm.SOURCES}   # model countries per aid source
IMM_DPC_MED = float(I["ci"].loc[I["ci"].index.isin(set(I["lines"].iso3)), "imm_dpc"].median())  # VIMC, model countries
FACT_YEAR = 2023                             # the header GDP / population year (views/1_Dashboard.py)
_ln = I["lines"].groupby(["iso3", "line"])["usd"].sum().unstack(fill_value=0.0)
_care = (_ln.get("hiv_care_ct", 0.0) / (_ln.get("hiv_art", 0.0) + _ln.get("hiv_care_ct", 0.0))).dropna()
CARE_SH = {"med": _care.median(), "min": _care.min(), "max": _care.max()}   # testing and care / (ART + testing and care), 2023 aid


def md(text: str):
    """Markdown from an indented block; '$' is escaped so it is never read as LaTeX."""
    st.markdown(ms._esc(textwrap.dedent(text).strip()))


def rng_txt(p: str, fmt: str = "{:g}") -> str:
    r = PRM.loc[p]
    return f"{fmt.format(float(r['central']))} ({fmt.format(float(r['low']))} to {fmt.format(float(r['high']))})"


def _u5_share_table() -> pd.DataFrame:
    """Under-5 share of malaria deaths by WHO region (World Malaria Report 2025, model_params.csv) with the rule and the
    modelled countries that use it (country_inputs.csv: who_region, malaria_u5_share_rule). Countries modelled with
    either data source (IHME or OECD), so Guyana and Panama (OECD only) are listed whichever source is selected."""
    ci = I["ci"]
    ci = ci[ci.index.isin(set().union(*(set(ms._inputs_for(s)["lines"].iso3) for s in hm.SOURCES)))]
    names = dropdown_countries()
    rows = []
    for reg, label in (("AFR", "African"), ("AMR", "Americas"), ("EMR", "Eastern Mediterranean"),
                       ("SEA", "South-East Asia"), ("WPR", "Western Pacific"), ("EUR", "European")):
        c = ci[ci["who_region"] == reg]
        if not len(c):
            continue
        par = f"mal_u5_share_{reg.lower()}"
        with_d = c[c["malaria_deaths"].fillna(0) > 0]
        rows.append({"WHO Region": label,
                     "Under-5 Share": (f"{PRM.loc[par, 'central']:.1%} ({PRM.loc[par, 'low']:.1%}-{PRM.loc[par, 'high']:.1%})"
                                       if par in PRM.index else "none"),
                     "Rule": c["malaria_u5_share_rule"].iloc[0].split(":")[0],
                     "Source": (PRM.loc[par, "source"].split(":")[0] if par in PRM.index
                                else "No WMR regional or global figure (no malaria deaths)"),
                     "Countries With Malaria Deaths": ", ".join(sorted(names.get(i, i) for i in with_d.index)) or "none"})
    return pd.DataFrame(rows).set_index("WHO Region")


def pct(p: str) -> str:
    return rng_txt(p, "{:.0%}")


st.title("Methods, Data and Limitations")
st.caption("A complete guide to how every number on the dashboard is calculated, where each input comes from, and "
           "which values are assumptions. Numbers quoted here are read from the model's own files.")

tabs = st.tabs(["Overview", "Dashboard Sections", "The Model, Step by Step", "Data Sources",
                "Assumptions & Limitations", "Parameters"])

# =========================================================================== #
# OVERVIEW
# =========================================================================== #
with tabs[0]:
    th.section_header("info", "What the Dashboard Does", rule=False)
    md(f"""
    For one country at a time, the Dashboard estimates what announced cuts to donor health aid do to HIV, TB,
    malaria and routine immunization services, and sets this against published data on the country's budget and
    health financing. Pages:

    - **Dashboard**: the simulation's headline and settings, then published data on the country (government revenue
      and spending; health spending by source; health aid by funder and by focus area), then the simulation's detail.
    - **All Countries**: the same simulation for every country.
    - **Reallocation**: a separate cross-country allocation model (see *Dashboard Sections*).

    **The simulation** has four steps (*The Model, Step by Step*):

    1. **Money**: the aid each service line loses, by donor and channel, 2026-2030.
    2. **Fiscal response**: the part the government replaces (none by default).
    3. **Coverage**: money not replaced ÷ cost per person = people-equivalents losing a service, shown as a coverage
       drop.
    4. **Deaths**: extra deaths from the lost coverage, 2026-2030.

    **Inputs that change every result.** *Aid data*: OECD CRS gross health ODA 2023 ({N_MOD['oecd']} model
    countries), shown as "Aid data: OECD" at the top of the page; the IHME inputs are kept in the code but cannot be
    switched on. The Reallocation page uses IHME Development Assistance for Health 2023. *Donor scenario*: Announced donor cuts (default) or Custom. Government health
    spending, its growth, health's share of government spending and GDP per person come from the WHO Global Health
    Expenditure Database (GHED) whichever aid source is selected.

    **Uncertainty.** Parameters are sampled 400 times (Monte Carlo); ranges are the 2.5th-97.5th percentiles and
    cover parameter uncertainty only (see *Uncertainty*).
    """)
    th.section_header("payments", "Units and Currency")
    md(f"""
    - **Dollars** are constant 2023 US$ (GHED's and IHME's unit), which removes each country's inflation and converts
      at 2023 exchange rates. OECD-source aid (constant 2024 US$) is divided by 1.02. In the projection workbooks, nominal
      announcements (US MOUs, Global Fund allocations, Gavi pledges, UK, Australian and Dutch budgets) are deflated
      at 2% a year before cut ratios are computed (workbook *Settings* sheet).
    - **GDP.** One GDP everywhere: IMF World Economic Outlook (WEO), constant 2023 US$. The header and the fiscal
      panel show 2023; in *Revenue and Spending*, other years are the 2023 WEO value moved with the WEO's own real GDP
      growth (formula below).
    - **Study costs** are brought to 2023 US$ with the US CPI-U from each study's cost year (x{hm.CPI_U[2023] / hm.CPI_U[2018]:.3f}
      from 2018; x{hm.CPI_U[2023] / hm.CPI_U[2014]:.3f} from 2014).
    - Displayed amounts are rounded ($1.2M, $3.4B); calculations use unrounded values.
    """)
    st.latex(r"\text{GDP}_y=\text{GDP}^{\text{WEO}}_{2023}\times\prod_{k=2024}^{y}(1+r_k)\ \ (y>2023;\ "
             r"\text{the inverse before 2023}),\qquad "
             r"\text{cost}_{2023}=\text{cost}_t\times\frac{\text{CPI-U}_{2023}}{\text{CPI-U}_t}")
    md("r = IMF WEO real GDP growth (NGDP_RPCH); t = the study's cost year.")
    th.section_header("schedule", "Time Periods")
    md("""
    | What | Years |
    |---|---|
    | Health aid by funder and focus area | IHME DAH, 2015-2023 (both charts; the model's aid is OECD 2023) |
    | Health spending by source | 2015-2023 (WHO GHED; 2024 is preliminary for a few countries and not shown) |
    | Government revenue and spending | default: the base year, 2023 (or the latest IMF revenue or COFOG year before 2023 if 2023 is missing: Venezuela, 2017), also the tax slider's starting value; other years selectable. The header GDP and the fiscal panel always use 2023 |
    | Aid baseline the model cuts | 2023 (OECD CRS) |
    | Model horizon | 2026-2030; deaths in 2031-2035 caused by 2026-2030 losses reported separately |
    | Fiscal-space growth rates | 2001-2023 (WHO GHED) |
    | Fiscal-response regression | 2002-2023 (WHO GHED) |
    | Malaria death trend | WHO estimated malaria deaths, 2015-2024 |
    """)
    th.section_header("event", "Data Years")
    md("""
    Each input's latest year is applied to 2026-2030 without projection, except the death-rate trends
    (*Already-changing death rates*).
    """)
    st.table(ms.data_years_table(I["ci"], sorted(set(I["lines"].iso3))))

# =========================================================================== #
# DASHBOARD SECTIONS
# =========================================================================== #
with tabs[1]:
    th.section_header("badge", "Country Header", rule=False)
    md(f"""
    | Pill | Definition | Source |
    |---|---|---|
    | Region | World Bank region (most common value recorded with the country) | World Bank region code as recorded in IHME DAH |
    | Income | World Bank income group; if missing, GDP per person < $1,150 low, < $4,500 lower-middle, else upper-middle | World Bank (Gapminder mirror) |
    | GDP | 2023, constant 2023 US$ (the GDP used everywhere on the Dashboard); latest earlier year if missing | IMF WEO |
    | Population | 2026 (IMF projection); latest earlier year if missing | IMF WEO |

    A locator map shows the country within its World Bank region.
    """)

    th.section_header("trending_down", "Headline and Scenario Settings")
    md(f"""
    | Element | Definition |
    |---|---|
    | Headline sentence | Announced donor cuts: health aid lost in 2026 and 2030, before government replacement; all health aid where the projection workbook covers the country, otherwise HIV, TB, malaria and vaccine aid. Custom: HIV, TB, malaria and vaccine aid lost a year and people-equivalents losing a service |
    | Aid Lost card | HIV, TB, malaria and vaccine aid lost a year, 2026-2030 average, **after** government replacement (= the Total row of *What Each Service Loses*) |
    | People Losing a Service card | People-equivalents losing a service a year, 2026-2030 average (= table total; HIV prevention excluded). Hover: treatment vs prevention |
    | Average Coverage Drop card | Coverage today minus coverage in 2030, in percentage points: the services in *What Each Service Loses* that have a coverage measure are averaged within each disease (HIV, TB, malaria, vaccines), then the diseases count equally (= the table's Total row). Underneath: the service with the largest drop. The Dashboard shows no deaths |
    | Aid lost each year (Announced donor cuts) | The headline's yearly aid lost, split into **known** (rules applying a published figure: US MOUs, Global Fund GC7/GC8 allocations, Gavi 6.0 pledges, exits, UK and Australian allocations, German and Dutch budgets), **predicted MOU cut** (US bilateral aid in countries without an MOU) and **predicted** (donor ODA outlooks) |
    | Announced phase-out, by funder | Share of each funder's 2023 aid to the country cut each year. At most seven lines: United States (all channels except the Global Fund and Gavi); Global Fund and Gavi (all donors' money through them); the two other donor governments with the largest 2030 loss; the remaining governments as one line (weighted by 2023 aid); foundations, banks and others. Source: team projection workbook |

    **Scenario settings.**

    | Control | Options (default first) |
    |---|---|
    | Donor Scenario | Announced donor cuts; Custom (donor and channel cuts set by the user; default: a 100% cut to US bilateral and NGO aid, which also covers US aid through the other direct channels (Gates direct and Other)) |
    | How Funding Changes (Custom only) | Sudden; linear, front-loaded, back-loaded, S-curve or custom phase-in (*Funding Paths*) |
    | Advanced: compare with a second scenario | Off; on (Scenario B: preset, response and allocation; uses A's ceiling and parameters) |
    | Advanced: model parameters | {len(ms.editable_keys(PRM))} editable parameters (low, central, high; *Parameters* tab); all others fixed at their defaults |

    **Government response settings** (*Change the Government Response*, at the top of *Can [Country] Replace the
    Lost Aid?*, the last section of the Dashboard).

    | Control | Options (default first) |
    |---|---|
    | Government Response | No government replacement; replace a set share (default 0%: no replacement, as in past aid declines); gradual budget increase |
    | Fiscal-Space Ceiling | 75th percentile growth (strong year); 90th (best years) |
    | Cap Replacement at Fiscal Space | Off; on (always on for Scenario B) |
    | Where Replacement Money Goes | Pro-rata; hypothetical best case (triage) |
    | Gradual budget increase | Extra points of government spending for health each year, set per year with sliders or by shape (Steady, Fast start, Slow start, Custom; default Steady, +0.1 points a year, illustrative, not an estimate), with a year-by-year chart, one sentence and the break-even rise (*Funding Paths*). Under Announced donor cuts, where the workbook covers the country, these use **all health aid lost**, as *Aid Lost and the Government Response* does |
    """)

    th.section_header("account_balance", "Revenue and Spending")
    md("""
    **Data.**

    | Part | Dataset | Variables |
    |---|---|---|
    | Size of each side | IMF WEO | general-government revenue, expenditure and net lending/borrowing (% of GDP); gross debt (% of GDP) |
    | Revenue mix | IMF World Revenue Longitudinal Data (WoRLD) | revenue by type (% of GDP) |
    | Spending mix | IMF Government Finance Statistics, COFOG | spending by function (% of outlays) |
    | Health | WHO GHED | government health spending (GGHE-D), constant 2023 US$, as everywhere else on the Dashboard |

    **Treemap.**

    1. Both sides are sized from the WEO general-government totals (`gov_revenue_pct_gdp`,
       `gov_expenditure_pct_gdp`).
    2. Borrowing (deficit) = spending - revenue (= -WEO net lending), drawn on the revenue side so both sides are
       equal; a surplus is drawn on the spending side.
    3. Each side's breakdown is at the level of government the IMF file covers that year, named in the side's
       label. General government: scaled to the WEO total. Central government: shown at its own size, with one
       grey box, "Other Levels of Government (no breakdown)", for the rest of the WEO total; if the central total
       exceeds the WEO total, the central breakdown is shown alone.
    4. Interest on public debt is its own box. If COFOG shares overshoot 100% by the interest share, interest is
       removed from General Public Services; any other deviation over 0.5 points is rescaled to 100%.
    5. US$ = share of GDP x GDP (constant 2023 US$). Without WEO totals, each side uses its own file's total.
    6. Health is WHO GHED government health spending, not COFOG health (one box, "Health (WHO GHED)"): COFOG can miss
       much of it (Kenya 2023: 0.6% of GDP in COFOG, 2.0% in GHED, where counties run most health services). The
       other functions and the grey box are scaled down in proportion, so the side still adds up to the WEO total.
       Health is GHED's value for the year shown, as % of that year's GDP; where GHED has none for that year (e.g.
       2024), its 2023 value (as % of 2023 GDP) is used and the box is labelled "Health (GHED 2023)". Where health's share of spending
       in the chart (GHED health ÷ IMF total spending) is more than a point from the Health Share pill (GHED health ÷
       GHED's government spending), a caption under the chart gives the GHED figure.

    **Budget sliders.** *Health Share of Government Spending* (s₀ → s₁) adds (s₁ - s₀) x government spending, where
    government spending = government health spending 2023 (WHO GHED) ÷ s₀. *Tax Revenue* (t₀ → t₁, % of GDP; WoRLD,
    base year, as the treemap's tax boxes show it) adds (t₁ - t₀) x GDP (constant 2023 US$) x s₁ for health. The total is phased in equally
    (20% in 2026 to 100% in 2030), drawn as "Added" boxes in the treemap and the *Added for Health by 2030* pill, and
    enters the simulation as extra government health spending.

    **Pills.** WEO general-government revenue, spending, and deficit (borrowing) or surplus for the selected year,
    and gross government debt (total owed at year end, not a yearly flow), each in US$ and % of GDP.
    """)

    th.section_header("payments", "Money Spent on Health")
    md("""
    **Data:** WHO Global Health Expenditure Database (December 2025 update), current health expenditure (CHE) by
    financing source, constant 2023 US$ (`*_usd2023`), 2015-2023 shown (2024 is preliminary for a few countries).

    | Bar | GHED variable | Meaning |
    |---|---|---|
    | Government | `gghed_usd2023` | Domestic general government health expenditure (GGHE-D) |
    | Prepaid Private | `pvtd_usd2023` minus out-of-pocket | Domestic private spending other than out-of-pocket: voluntary insurance, NGOs, employers |
    | Out-of-Pocket | `oops_che` x `che_usd2023` | Paid by households at the point of care |
    | External (Donor) Funding | `ext_usd2023` | Health spending financed from abroad (EXT), mostly donor aid as spent in the country |

    The four bars add up to CHE. Views: US$ total; US$ per person (GHED population); share of total. **Pills:** total
    health spending, 2023; external share = EXT ÷ CHE, 2023. GHED's external spending is aid as it is spent in the
    country, so it differs from the aid donors report (the OECD and IHME data in the next section).
    """)

    th.section_header("public", "Who Is Providing the Money")
    md("""
    **Data:** IHME (the OECD workbook has only 2019, 2022 and 2023): the Development Assistance for Health database (1990-2026 release, `Y2026M09D18`), `dah_23` (constant 2023
    US$) by year, source (who paid), channel (who delivered) and recipient, 2015-2023, with a Program Area selector
    within each category. A note under the chart gives the OECD 2023 aid the model uses and explains why IHME's
    total is larger (it also counts money private NGOs and foundations raise themselves).

    **Funders.** United States, Gates Foundation, Private Philanthropy (IHME "private other", "other private" and
    "corporate donations"), United Kingdom, Germany and France have fixed colors. Up to two or three other funders among
    the six largest in the selected category over 2015-2023 get spare colors (generic categories such as "Other"
    and "Unallocable" excluded); the rest are All Other Sources. IHME "debt repayments" is labelled World Bank
    Lending (Loan Repayments).

    **NGO / foundation channels.** Aid through US NGOs (`NGO`), international NGOs (`INTLNGO`), US foundations
    (`US_FOUND`) and the Gates Foundation directly (`GATES`) is drawn in a lighter shade of the funder's color. Neither source records whether a government knew of a flow, so the
    channel is a proxy, editable under Channel Settings.

    **Pills.** Total in 2023 (selected category); Largest Funders = the three funders with the most aid in the
    selected category in 2023 (generic categories excluded), with each one's share.

    **Where the Aid Is Spent.** Aid by focus area: HIV, TB, malaria, newborn & child health (incl. vaccines),
    reproductive & maternal health and health systems are shown; other infectious diseases, non-communicable
    diseases, "other" and unallocated aid are grouped as All Other. IHME, 2015-2023, and within one focus area the six largest program areas, the rest
    grouped with IHME's "Other" program area as Other. Shown in US$ or as a share of aid; the hover lists each
    group's members.
    """)

    th.section_header("monitor_heart", "How Aid Cuts Translate into Coverage")
    md("""
    | Output | Definition |
    |---|---|
    | Where the Money Is Lost | Left: aid lost a year per disease, 2026-2030 average, with the government-replaced part lighter. Right: the same loss by donor x channel (largest 11; the rest grouped) |
    | Service Coverage, Year by Year | One panel per service with a coverage figure, largest drop first: coverage now and each year 2026-2030 on a common 0-100% axis, with the start and 2030 values and the drop in points labelled; cost per person in the subtitle. Baseline coverage: UNAIDS/WHO 2025 (HIV), WHO 2024 (TB), Malaria Atlas Project 2025 (malaria), WUENIC (DTP3) |
    | What Each Service Loses | Per service line: donor aid now (2023); aid lost a year after replacement (2026-2030 average); cost per person; people-equivalents losing the service a year (5-year total underneath, except HIV treatment, where mostly the same people stay off ART); coverage now → 2030 (the Total row: services averaged within each disease, then the diseases equally). HIV testing & care has no row (its effect is counted under HIV treatment). An **Other Aid** row (HIV testing & care money, orphan support, and systems money not converted to services) and a **Total** row reconcile the table with the headline |
    | Government replacement sentence | People-equivalents kept by the replacement, compared with no replacement (shown when the government replaces money) |
    | Can [Country] Replace the Lost Aid? | Opens with the government response settings (*Change the Government Response*, above). Pills: government health spending 2023 (WHO GHED, GGHE-D); average yearly gross aid lost ÷ government health spending 2023; the same ÷ government revenue, 2023 (IMF WEO general-government revenue x IMF WEO GDP, the figures of the Revenue and Spending pills; IMF revenue file if WEO has none); health share of government spending (*Funding Paths*). Chart: averages a year 2026-2030 (and 2030 when different) of the aid lost before replacement, the part the government replaces (chosen response plus any budget increase) and the part not replaced. Under Announced donor cuts, where the workbook covers the country, these use **all health aid lost**, so they exceed the HIV, TB, malaria and vaccine figures above. The dashed line is fiscal space (*Step 2*), drawn when within 4x the aid lost |
    | Scenario A vs B (Advanced → Compare) | Aid at risk (gross loss), replaced by government, net aid lost and people losing a service for both scenarios, and net aid lost by disease |
    | All Countries page | Totals add country results; people losing a service per 100,000 = people-equivalents a year ÷ population x 100,000; budget exposure = gross loss ÷ government health spending |
    | Reallocation page | The team allocation model (v7): HIV, TB, malaria and immunization aid only (IHME 2023, 65 countries), each year 2026-2030 re-divided so each country's cut = λ x its capacity to replace aid (new tax revenue for health plus a budget shift, times the share of its health budget spent on those four diseases) x 1/(1 + 8 x need) x 1/(1 + 8 x efficiency), never more than 70% of its 2023 aid; λ makes each year's cuts sum to that year's announced-cuts total. Within a country the disease with the fewest lives saved per dollar is cut first. Efficiency = lives saved per US$1M in this model |

    **People-equivalents** are the services the lost money would have paid for in a year (money lost ÷ cost per
    person), not a headcount; for HIV treatment, patient-years of ART.
    """)

# =========================================================================== #
# THE MODEL
# =========================================================================== #
with tabs[2]:
    th.section_header("account_tree", "Step 1: Money (What Aid Is Lost)", rule=False)
    md(f"""
    **Two aid data sources.** The switch at the top of every page selects one of the team's two projection
    workbooks. Both start from 2023 aid and apply the same rules to every recipient x donor x channel flow
    (workbook *README* and *Settings* sheets). **Published:** US America First MOU schedules; Global Fund GC7 (2026)
    and GC8 (2027-2028) country allocations; each donor's Gavi 6.0 pledge; the US exit from Gavi and WHO; UK and
    Australian country allocations; Swedish and UK country exits; the German bilateral health exit; the Dutch health
    budget. **Predicted:** US bilateral aid in a country without an MOU keeps 25%; US money through other
    multilaterals keeps 43%; Gates grows 2.9% a year; private own-raised flows and multilaterals' own funds are
    unchanged (OECD data: WHO's own funds follow its 2026-27 budget, about 24% lower); every other flow follows its donor's OECD total-aid outlook. Only the aid data differ:

    | | IHME | OECD |
    |---|---|---|
    | Workbook | `IHME_aid_cut_projections_announcements.xlsx` | `OECD_aid_cut_projections.xlsx` |
    | 2023 aid | IHME Development Assistance for Health, constant 2023 US$ (95 recipients) | OECD CRS gross health ODA disbursements, sectors 121, 122, 123 and 130, plus Gates; constant 2024 US$ ÷ 1.02 (144 recipients) |
    | Covers | Every donor IHME traces to a country, including money private NGOs and foundations raise themselves | What governments and multilaterals report to the OECD; multilaterals' own funds (IDA, EU, WHO, UNICEF, UNFPA, UNAIDS) are kept as their own donor |
    | Split into services | Each flow's own 2023 IHME program areas (below) | Each flow's HIV, TB and malaria shares, split into services with the country's IHME 2023 mix for the same donor and channel (else the country's channel mix, the country mix, or the all-country mix); vaccines = the flow's child-health money x IHME's vaccine share of non-systems child health (Gavi: 100%) |
    | Model countries | {N_MOD['ihme']} | {N_MOD['oecd']} |

    Neither workbook includes lending funded by debt repayments, China and other non-DAC donors, or Other /
    unallocable money. Guyana and Panama have no 2023 IHME aid and are modelled only with OECD data.

    **Baseline.** For each country, the selected workbook's 2023 aid is summed by **source group x channel group x
    service line**. Each such combination is a *cell*, and carries its own yearly cut from the workbook:
    """)
    st.latex(r"\text{cut}_{c,y} = 1 - \frac{\sum_{f \in c} \text{share}_{f,c}\,\text{Proj}_{f,y}}"
             r"{\sum_{f \in c} \text{share}_{f,c}\,\text{Baseline}_{f}} \quad"
             r"\text{(flows } f \text{ in the cell; share = the flow's money on that service line)}")
    md("""
    **Service lines** come from IHME program-area columns:

    | Service line | Bucket | IHME program-area columns |
    |---|---|---|
    | HIV treatment (ART) | HIV | `hiv_treat` |
    | HIV testing & care | HIV | `hiv_care` (care and support), `hiv_ct` (counselling and testing); no patients of its own: a share κ of its lost money counts as lost ART care (below) |
    | Prevention of mother-to-child transmission | HIV | `hiv_pmtct` |
    | HIV prevention | HIV | `hiv_prev` |
    | Orphans & vulnerable children | HIV | `hiv_ovc` |
    | HIV unspecified | HIV | `hiv_other`, `hiv_amr` |
    | HIV systems support | HIV | `hiv_hss_other`, `hiv_hss_hrh`, `hiv_hss_me` |
    | TB case finding & treatment | TB | `tb_treat`, `tb_diag` |
    | Drug-resistant TB | TB | `tb_amr` |
    | TB unspecified / systems | TB | `tb_other` / `tb_hss_*` |
    | Bednets & other vector control | Malaria | `mal_con_nets`, `mal_con_oth` |
    | Indoor residual spraying | Malaria | `mal_con_irs` |
    | Malaria testing & treatment | Malaria | `mal_diag`, `mal_treat`, `mal_comm_con` |
    | Malaria unspecified / systems | Malaria | `mal_other`, `mal_amr` / `mal_hss_*` |
    | Routine immunization | Immunization | `nch_cnv` (vaccines, newborn & child health) |

    **Source groups** (who paid): United States, United Kingdom, Germany, France, Japan, Canada, Netherlands,
    Nordics (Sweden, Norway, Denmark, Finland), Gates Foundation, Other private (private other, corporate
    donations) and Other DAC governments; with OECD data also Multilateral own funds (IDA, EU, WHO, UNICEF, UNFPA,
    UNAIDS).

    **Channel groups** (who delivered it): Bilateral agency (all `BIL_*`), NGOs (`NGO`, `INTLNGO`, `US_FOUND`),
    Gates direct, Global Fund, Gavi, WHO (incl. PAHO), UNICEF, UNFPA, UNAIDS, Unitaid, Development banks (World
    Bank IDA/IBRD, AfDB, AsDB, IDB), EU institutions, CEPI, Other. Bilateral, NGO, Gates-direct and Other are
    *direct* channels; the rest are *multilateral*.

    **Announced donor cuts** (default) uses each cell's yearly workbook cut above. **Custom**: the user sets each
    donor's cut on direct channels and through multilaterals, and optional cuts on the Global Fund, Gavi, WHO
    and UNICEF channels that hit every donor; they combine multiplicatively (default: a 100% cut to US bilateral and NGO aid, which also covers US aid through the other direct channels
    (Gates direct and Other); all else 0):
    """)
    st.latex(r"\text{cut}_c = 1-(1-\text{donor cut})\,(1-\text{channel cut}),\qquad \text{loss}_c = \text{baseline}_c \times \text{cut}_c")
    md(f"""
    **Money with no reported purpose.** Aid tagged unspecified (IHME `*_other` program areas: about 15% of HIV
    aid, 39-45% of TB aid and 28-30% of malaria aid, depending on the source) is split by purpose with the country's
    Global Fund grant budget by module (Grant Cycle 7, 2023-2025; Global Fund Data Explorer). Treatment share → the
    treatment lines (ART; TB and DR-TB treatment; malaria testing and treatment), prevention share → the prevention
    lines (HIV prevention and PMTCT; bednets and spraying), in proportion to the country's mix; testing share → HIV
    testing and care (TB and malaria: κ of it to treatment); systems share → systems money; programme-management
    share → no modelled service effect. Median shares (treatment / prevention / testing / systems / management): HIV
    35 / 23 / 6 / 11 / 22%; TB 49 / 1 / 21 / 10 / 17%; malaria 22 / 48 / 0 / 14 / 15%. Country-diseases without a
    Global Fund grant use the WHO-region median of the model countries (all-country median where the region has
    none).

    **Systems money** (labs, staff, monitoring, supply chain; IHME `*_hss_*`, plus the systems share of unspecified
    money) is not converted into services (σ = 0, a conservative *structural assumption*, fixed), so lost systems money
    has no modelled service effect: about $2.44B of HIV and malaria aid over 2026-2030 across all countries under
    Announced donor cuts (OECD data; $2.30B with IHME data). TB is unaffected, because all TB money counts toward the share of the national
    TB programme lost (Step 4).

    **HIV testing and care** (IHME "care and support" and "counseling and testing") pays for diagnosis and retention,
    not drugs, so it has no patients of its own. {ms.care_ct_note()} That part is added to the money lost on HIV
    treatment; the rest has no modelled effect. This is a proxy: the money funds a flow of diagnoses, not a stock of
    patients, and no published cost per new ART initiation was found. Whether ART aid exceeds the donor-funded pool
    (Step 3) is judged on treatment money only. Testing and care is about {CARE_SH['med']:.0%} (country range {CARE_SH['min'] * 100:.0f}-{CARE_SH['max']:.0%}) of
    combined ART plus testing-and-care aid.

    **TB is the exception:** all TB aid (service, unspecified and systems) counts toward the share of the national
    TB programme lost (Step 4), so σ and the purpose split do not limit TB losses.
    """)
    st.latex(r"\text{effective loss}_{\ell} = \text{direct}_{\ell} + U\,s_{p(\ell)}\,\text{mix}_{\ell \mid p(\ell)}"
             r" + \mathbb{1}[\ell=\text{treatment}]\,\kappa\,U\,s_{\text{test}} + \sigma\,(S + U\,s_{\text{sys}})\,\text{mix}_{\ell},\qquad \sigma = 0")
    md("U = unspecified money lost, S = systems money lost, s = the Global Fund purpose shares, mix_{ℓ|p} = the line's "
       "share of baseline aid among lines of purpose p. For HIV, the testing share joins HIV testing and care, of which "
       "κ counts toward ART.")
    md("""
    **Scenarios offered.** Announced donor cuts (default) and Custom (above). The code also keeps six presets for
    validation and sensitivity runs, not offered on the Dashboard: US bilateral exit + multilateral withdrawals;
    America First MOUs; IHME 2025 preliminary estimates; OECD-reported 2025 total-aid cuts; Global Fund & Gavi
    shortfalls; combined retreat.
    """)

    th.section_header("account_balance", "Step 2: Fiscal Response (What the Government Replaces)")
    md("""
    The gross loss in year t, G_t, is the sum over service lines of each line's loss, floored at zero (rises
    are not modelled). The government replaces, each year:

    - **No Government Replacement** (default): nothing.
    - **Replace a Set Share:** θ x G_t, θ set by the user (default 0%: historically governments did not replace lost aid; move the slider to test a policy response).
    - **Gradual Budget Increase:** see *Funding Paths*.
    - **As Much as Fiscal Space Allows:** all of G_t up to capacity (offered only for the second scenario under
      Advanced → *Compare with a Second Scenario*, where it is the default).

    Replacement is capped at **fiscal space**, the extra money the health budget could find in a year, only when
    *Cap Replacement at Fiscal Space* is selected (off by default) or under *As Much as Fiscal Space Allows*:
    """)
    st.latex(r"R=\min(\text{wanted},\ \text{capacity}),\qquad \text{capacity} = \text{GHES}_{2023}\times\max\!\big(0,\ g_{\text{strong}}-\max(g_{\text{typical}},0)\big)\times s")
    md("""
    - **GHES₂₀₂₃**: domestic general government health expenditure in 2023 (WHO GHED, GGHE-D, constant 2023 US$).
    - **g_typical**: the median real annual growth of government health spending in that country, 2001-2023 (WHO
      GHED, constant 2023 US$; consecutive years only).
    - **g_strong**: the 75th percentile of that growth (strong year; default) or the 90th (best years), set with
      the Fiscal-Space Ceiling control.
    - **s, the debt-stress factor**: 1 when interest takes 10% of revenue or less, falling linearly to 0.25 at 40%
      or more (*assumption*: no study measures the interest burden at which health budgets stop growing; fixed, not
      varied). Interest as % of revenue is the more recent of two sources (ties: World Bank): World Bank WDI
      interest payments (`GC.XPN.INTP.RV.ZS`), and IMF World Economic Outlook (October 2026) net interest = (primary
      balance - overall balance) ÷ revenue (`GGXONLB_NGDP`, `GGXCNL_NGDP`, `GGR_NGDP`), latest actual year. WEO's
      data API does not flag projections, so a year counts as actual only if it is before the country's first GDP
      estimate year. Net interest is interest paid minus interest received, so it can be a little below interest
      paid. Where neither source has a value, the median of the dashboard countries in the same income group is used.
    """)
    st.latex(r"s=\operatorname{clip}\!\Big(1-\frac{\text{interest \% of revenue}-10}{40},\ 0.25,\ 1\Big)")
    md(f"""
    **Why No Government Replacement is the default.** A two-way fixed-effects regression across {REG['fiscal_replacement']['n_countries']}
    countries ({REG['fiscal_replacement']['years'][0]}-{REG['fiscal_replacement']['years'][1]},
    {REG['fiscal_replacement']['n_obs']:,} country-years) relates the yearly change in domestic government health
    spending per person (GGHE-D) to falls (this year and last) and rises in external health spending per person
    (EXT), controlling for the change in GDP per person (all WHO GHED, constant 2023 US$; country and year fixed
    effects; country-clustered standard errors). The
    implied replacement rate is θ = -(b_fall + b_fall,lag) = {TH_C:+.2f} per $1 (95% CI {TH_LO:+.2f} to
    {TH_HI:+.2f}, from the clustered variance-covariance matrix of the two coefficients): governments did not, on average,
    replace falling aid.

    """)
    st.latex(r"\Delta\text{GHES}_{it}=b_{\text{fall}}\,\text{fall}_{it}+b_{\text{fall,lag}}\,\text{fall}_{i,t-1}"
             r"+b_{\text{rise}}\,\text{rise}_{it}+c\,\Delta\text{GDP}_{it}+\alpha_i+\gamma_t+\varepsilon_{it},\qquad "
             r"\theta=-(b_{\text{fall}}+b_{\text{fall,lag}})")
    md("All per person; fall and rise = the year's decrease and increase in aid per person; α, γ = country and year "
       "fixed effects.")
    md("""
    **Where replacement money goes** (Advanced). *Pro-rata* (default): in proportion to each service's loss.
    *Hypothetical best case (triage)*: lines are refilled in order of the model's deaths averted per dollar (usually
    TB treatment, vaccines and HIV treatment first); an optimisation rule, not observed government behaviour.
    """)

    th.section_header("groups", "Step 3: Coverage (Who Loses a Service)")
    md("""
    Donor money pays for a number of people: its baseline aid divided by the cost per person, but never more than the
    donor-funded pool, which is the people currently covered times the external (donor) share of the country's
    spending on that disease (`donor_share_*` in `country_inputs.csv`: WHO Global Health Expenditure Database
    external funding on HIV, malaria and immunization as a share of spending on each, latest year; WHO TB financing
    data for TB, Global Fund + USAID + other grants ÷ all funding received, latest year (2024 for most); otherwise the WHO-region median, or
    the all-country median (own values for HIV 40, TB 69, malaria 38 and immunization 48 of the 71 countries modelled
    with either data source). Bednets and
    spraying use the external share of *public* malaria spending (external ÷ (external + domestic government), GHED),
    because household spending on treatment dominates the all-source malaria total (87% in Nigeria). People losing
    the service are that number times the share of donor money lost:
    """)
    st.latex(r"\text{donor-funded}_{\ell}=\min\!\Big(\text{people covered}_{\ell}\times\text{external share}_{d(\ell)},\ \frac{\text{aid now}_{\ell}}{\text{cost per person}_{\ell}}\Big)")
    st.latex(r"\text{people losing service}_{\ell}=\text{donor-funded}_{\ell}\times\frac{\text{aid lost}_{\ell}}{\text{aid now}_{\ell}}\times(1-\text{continuity})")
    st.latex(r"\Delta\text{coverage}_{\ell}\ (\text{points})=100\times\frac{\text{people losing service}_{\ell}}{\text{people in need}_{\ell}},"
             r"\qquad \text{cost}_{\text{site}\to\text{full}}=\frac{\text{site cost}}{1-\text{above-service share}}")
    st.latex(r"\text{ART cost}=m\times\operatorname{clip}\!\big(\max(\min(a,\,b),\ \text{floor}),\ 50,\ 600\big),\qquad "
             r"\text{HIV prevention cost}=\text{CPIA}_{\text{ref}}\times\Big(\frac{1}{\text{incidence per 1,000}}\Big)^{0.5}")
    md("""
    When donor aid buys less than the donor-funded pool (most lines), this is aid lost ÷ cost per person. When it
    buys more (for example HIV treatment in Honduras, about twice the cost of ART for all patients), the excess is
    taken to pay for things other than the service, and the loss is the pool x the share of money lost. A spending
    share is not exactly the share of patients donors pay for (donors often buy commodities for everyone while
    governments pay staff); it is the closest external measure.

    **TB lines are the exception:** people not starting treatment = people starting treatment x share of the
    national TB programme lost x (1 - continuity) (Step 4); the TB costs per course below are used only by the
    legacy per-patient rule.
    """)
    md(f"""
    - **Continuity** = {C['continuity']:.0%} (range {PRM.loc['continuity', 'low']:.0%}-{PRM.loc['continuity', 'high']:.0%};
      *assumption*): the share of people who keep their service anyway (government facilities, other donors, cheaper
      delivery). The central value follows the published funding-cut models, which assume cuts are not replaced and
      services fall in proportion (Clark et al. 2025; Stover et al. 2025, *Lancet Global Health*; Mandal et al. 2025
      test partial absorption only as a sensitivity). Government replacement is the separate response setting (Step
      2). Evidence from the 2025 US cuts is indirect and comes from partial withdrawals with commodities still
      flowing: people on PEPFAR-supported ART were 20.3M in FY2025 Q4 vs 20.4M a year earlier (KFF, April 2026);
      treatment fell 22-32% at four defunded key-population NGOs in Uganda and Zimbabwe (Cust & Chabata 2026,
      *Lancet Global Health*); TB treatment was the least affected service in WHO's 17-country survey (Global TB
      Report 2025). None measures the share of patients who keep the same service, so 0.30 is the upper sensitivity
      value.
    - The result is **capped** at each line's people covered (coverage x people in need; for ART, excluding women
      counted under PMTCT).
    - **Coverage drop** (percentage points) = people losing the service ÷ people in need x 100.

    **Cost per person** (what donors spend per person served):

    | Service | Formula | Central value / source |
    |---|---|---|
    | HIV treatment | the lower of (a) GHCC-based full cost and (b) observed treatment spending per person on ART; floored and gated; x multiplier | (a) site cost per patient-year by country (`art_site_cost`: GHCC Unit Cost Study Repository records pooled with Rosen et al. 2021; own value for 7 countries, else the WHO-region, income-group or all-study-country median) ÷ (1 - above-service share {pct('asd_share')}), which gives $400 in most countries and up to $675. (b) total HIV spending (ten Brink et al. 2025 appendix Table B2 for the 15 Optima countries; WHO GHED elsewhere) x the country's Global Fund treatment-and-care module share ÷ UNAIDS people receiving ART, same year, in 2023 US$ (43 countries; elsewhere (a) x the regional median of (b)/(a), 0.50 in Africa). The lower is used because the model needs what a dollar of lost treatment money pays for per patient, and (a) exceeded total HIV spending per person on ART in Kenya and Uganda. Floor = the country's ARV drugs + one viral load test a year from the Stover HIV unit cost database (Stover et al. 2026, PLOS Glob Public Health 6(10):e0007360; github.com/JGStover/HIV-Unit-Costs; 2024 US$ put in 2023 US$ with US CPI-U, x 0.971), e.g. $60 in low-income countries and $119 in upper-middle-income countries, never below the global first-line price of $57.08 = TLD "under US$45 per person, per year" (Global Fund, 30 August 2023) + one viral load test at the "global access price from Roche of US$9.40 per test" (CHAI 2015, 2015 US$), $12.08 in 2023 US$ (x 1.286, US CPI-U). South Africa's ARVs use its national tender price (NDoH HP13-2025ARV, TLD $34 a year), which is lower than the database's, so it stays at $57: its national tender puts drugs + viral load at $45.55, so $57 already sits above its real drug cost and stays conservative. The floor sets the cost in Mauritius ($119), Niger ($60) and Indonesia ($416, its own ARV price in the database); gate $50-600. Median $274 (Kenya $308, Uganda $314, Mozambique $227, Malawi $199, Zimbabwe $129; South Africa at the floor because the Global Fund share understates its treatment share). Second floor: PEPFAR's own Care & Treatment spending per person on ART (FY2022-24, data.pepfar.gov), which the full cost cannot be below; it raises 8 countries: South Sudan $154 to $280, Angola $200 to $282, Jamaica $472, Rwanda $214, Dominican Republic $159, Sierra Leone $124, Namibia $123, Eswatini $106. Uncertainty: {PRM.loc['uc_art_mult', 'low']:.2f} x the value up to the higher of (a) and (b) within the gate |
    | PMTCT | per woman per year, including her ART | ${C['uc_pmtct']:,.0f} (range ${PRM.loc['uc_pmtct', 'low']:.0f}-${PRM.loc['uc_pmtct', 'high']:.0f}) per HIV+ pregnant woman under Option B+: her ART, testing, infant prophylaxis and infant diagnosis. *Health Policy and Planning* 2016;31(8):1133 review of Option B+ cost-effectiveness analyses (annual cost per woman: Gopalappa $114, Ishikawa $170, Ciaranello $179, Fasawe $194, Kuznik $470), median about $250 in 2023 US$: the median study cost, $179 (Ciaranello, 2008 US$), x 1.415 (US CPI-U 2008 to 2023) = $253; ARV prices have since fallen, so this is conservative |
    | HIV prevention | $ per infection averted = ${C['cpia_ref']:,.0f} x (1 ÷ incidence per 1,000)^0.5 | *Assumption*; incidence clipped to 0.05-10 per 1,000 |
    | Orphans & vulnerable children | per child-year | ${C['uc_ovc']:,.0f} (*assumption*); no mortality effect |
    | TB treatment (legacy rule only) | country cost per course x multiplier ÷ (1 - above-service share) | Provider cost per drug-susceptible course (`tb_ds_cost` in `country_inputs.csv`, 2023 US$): Value TB facility costing (Sweeney et al., 2018 US$; intensive + continuation phase, financial bottom-up): Ethiopia $218, India $105, Kenya $150, Philippines $120; South Africa $274 (Vassall et al. 2017, GHCC). Other countries: the median of those in their income group pooled with Laurence, Griffiths & Vassall 2015 ($275 low income, $135 lower-middle, $678 upper-middle). Range: {PRM.loc['uc_tb_mult', 'low']:.2f}-{PRM.loc['uc_tb_mult', 'high']:.2f} x |
    | Drug-resistant TB (legacy rule only for costs) | as above | Per MDR-TB course (`tb_dr_cost`): Value TB short regimen Kenya $2,818, Philippines $1,580; South Africa $9,256 (Vassall 2017; Cox 2015); others $1,568 / $2,818 / $8,028 by income group (same pooling). DR-TB need = WHO's RR-TB share of incidence (`tb_rr_share`, median 2.1%, up to 34%) and coverage = RR patients started on treatment ÷ RR incidence (`tb_rr_cov`, median 35%), replacing the global 4% and 45% |
    | Bednets | per person-year of net use | ${C['uc_itn']:.2f} (GiveWell: $4-6 per net, 1.8 people per net, ~2 years, ~63% used) |
    | Indoor spraying | per person-year protected | Country full program cost for 14 countries (Yukich et al. 2022, 2017 campaigns: Ghana, Mali, Mozambique, Uganda, Zambia; PMI 12-country analysis 2008-10: Angola, Benin, Burkina Faso, Ethiopia, Liberia, Madagascar, Malawi, Rwanda, Senegal; $3.2-15.5 in 2023 US$; range {PRM.loc['uc_irs_mult', 'low']:.2f}-{PRM.loc['uc_irs_mult', 'high']:.2f} x). Elsewhere ${C['uc_irs']:.2f} (PMI Mali 2012-14, $6.08-7.40 in 2014 US$ x 1.287) |
    | Malaria testing & treatment | per case treated (diagnosis + treatment) | ${C['uc_mal_cm']:.0f} (range ${PRM.loc['uc_mal_cm', 'low']:.0f}-${PRM.loc['uc_mal_cm', 'high']:.0f}): White et al. 2011, *Malaria Journal* 10:337, median financial cost per uncomplicated case treated $5.84 + diagnosis $4.32 (2009 US$) x 1.42 (US CPI-U to 2023). ACT and RDT prices have fallen since, so current costs may be lower |
    | Routine immunization | full cost per child immunized (vaccines + delivery) | ${C['uc_imm']:.0f}: delivery $45.6 per infant (Lydon et al. 2014, 2016-20) + vaccines $41.3 (MSF The Right Shot 2015, low end), both in 2023 US$; range $38 (Brenzel 2015, Gavi-country plans) to $104 (MSF high end). Check: donor vaccine aid per immunized child has a median of $40, below the full cost, as expected when governments co-finance |

    **People in need and current coverage.** HIV and malaria figures are the current WHO / UNAIDS estimates from
    the WHO Global Health Observatory (people living with HIV, ART and PMTCT coverage: UNAIDS 2025 round; malaria
    deaths and population at risk: World Malaria Report, 2024). Malaria coverage (treatment, bednets, spraying) and
    cases are Malaria Atlas Project 2025 values (data.malariaatlas.org, downloaded 13 October 2026). Where WHO
    publishes no estimate for a country the older derived value is kept and flagged with its source; this applies to
    people living with HIV in Côte d'Ivoire, Guatemala, Iraq, Jordan and Nicaragua.

    | Service | People in need | Current coverage |
    |---|---|---|
    | HIV treatment | People living with HIV, all ages, 2025 (UNAIDS/WHO, GHO `HIV_0000000001`) | ART coverage, 2025 (UNAIDS/WHO, GHO `HIV_ARTCOVERAGE`) |
    | PMTCT | Pregnant women living with HIV, 2025 = women receiving ARVs (GHO `HIV_0000000016`) ÷ PMTCT coverage (GHO `HIV_0000000020`, which the GHO catalogue names "number of pregnant women living with HIV" but which holds coverage in %); where coverage is top-coded at 100%, the larger of that and births x prevalence x 1.15 | PMTCT coverage, 2025 (UNAIDS/WHO) |
    | TB treatment | TB incidence, all forms, 2024 (WHO Global TB Report, via Gapminder) | TB treatment coverage, 2024, WDI `SH.TBS.DTEC.ZS` (WHO) |
    | Drug-resistant TB | WHO's RR-TB share of incidence, 2024 (`tb_rr_share`; median 2.1%; 4% where WHO has none) | RR-TB patients started on treatment ÷ RR-TB incidence, 2024 (`tb_rr_cov`; median 35%; 45% where WHO has none) |
    | Bednets | Population at risk, 2024 = WHO estimated cases ÷ incidence per 1,000 at risk (GHO `MALARIA_EST_CASES`, `MALARIA_EST_INCIDENCE`) | ITN use (share of people sleeping under a net), 2025, Malaria Atlas Project (31 African countries); elsewhere a household survey of children under 5 sleeping under a net (WDI `SH.MLR.NETS.ZS`) only if from 2015 or later; otherwise {C['mal_itn_default_use']:.0%} (*assumption*) |
    | Indoor spraying | Population at risk (as above) | Household IRS coverage, 2025, Malaria Atlas Project (modelled for Africa only; 0 in every year elsewhere, read as no estimate). Coverage used = the larger of MAP's estimate and the people donor IRS money pays for ÷ population at risk (the second alone where MAP has no estimate), so a cut removes the spraying it bought even where MAP shows little or none. MAP counts households sprayed; the model applies that share to people at risk, at a cost per person protected |
    | Malaria testing & treatment | Malaria cases needing treatment, 2025 = Malaria Atlas Project *P. falciparum* + *P. vivax* clinical cases (61 countries); elsewhere the WHO estimate (GHO `MALARIA_EST_CASES`) | Effective treatment per 100 malaria cases, 2025, Malaria Atlas Project: the share of cases that receive an effective antimalarial. Where MAP has no value: the latest fever-treatment survey (WDI `SH.MLR.TRET.ZS`) where malaria incidence is at least {hm.MAL_CM_MIN_INCIDENCE} per 1,000 at risk, else {C['mal_cm_default_cov']:.0%} (*assumption*); none of the dashboard's malaria countries needs this |
    | Routine immunization | Births = crude birth rate x population (WDI) | DTP3 coverage, WDI `SH.IMM.IDPT` |

    Where nobody is counted as in need (for example malaria treatment in Iraq), coverage cannot be calculated and the
    dashboard shows "Not Modelled".
    """)

    th.section_header("favorite", "Step 4: Lives (Extra Deaths)")
    md("Deaths = people losing a service x deaths per person who loses it, year by year over five years. The Dashboard "
       "tab does not show them: it reports coverage. They are used by the Reallocation tab (extra deaths under each "
       "scenario, and each country's cost per life saved).")
    md(f"""
    **HIV treatment.** The people counted are the people who stop ART: the full-cost equivalents of the lost money
    (lost ART money ÷ full cost per patient-year), each treated as a person who actually stops treatment. The share
    of people who stopped ART who die in year 1, 2, 3, 4 and 5 after stopping, beyond the deaths they would have had
    on ART, rises as CD4 falls: 1.3%, 2.5%, 3.7%, 4.9% and 6.0% (6.8%,
    7.2%, 7.3%, 7.1%, 6.7% in years 6-10, used after 2030), times an uncertain multiplier
    {rng_txt('art_hazard_mult')}. These come from a CD4-stage cohort calculation: people start in the CD4
    distribution of people on ART (ZIMPHIA 2020, Table 10.1: median 528 cells/µL, quartiles 366-706), progress at
    untreated rates and die at untreated stage-specific rates (Optima HIV: ten Brink et al. 2025, *Lancet HIV*,
    appendix Tables A1-A2), minus the deaths they would have had on suppressive ART; 18.4% die over five years
    (range: women with the lower Optima rates 12%, men with the higher rates 32%). Tracing studies of people lost to
    follow-up found higher mortality in sicker, earlier populations (40% in 2000-07 cohorts, Brinkhof, Pujades-Rodriguez
    & Egger 2009, *PLoS ONE* 4:e5790; 24% by 2011, Zürcher et al. 2017, *Trop Med Int Health* 22:375). People off ART also transmit HIV at the country's rate of new infections per person with
    unsuppressed viral load (UNAIDS 2025: new infections ÷ (people living with HIV - people with suppressed viral
    load); median 0.12 a year across the dashboard countries, Kenya 0.07, Mozambique 0.13; half in year 1), times
    {rng_txt('art_transmission_mult')}. The people they infect are unsuppressed for about
    {rng_txt('hiv_new_inf_unsup_years')} years on average (*assumption*, from the 2.6-year median time to diagnosis
    in sub-Saharan Africa, Giguère et al. 2021, *Lancet HIV* 8:e284) and transmit at the same rate: one further
    generation is counted. From 2031 funding is restored: people still off ART return to care at
    {rng_txt('art_reengage')} a year (Kranzer et al. 2010, *JAIDS* 55:e17; Kaplan et al. 2017, *PLoS Med*
    14:e1002407; Mody et al. 2026, *PLoS Med* 23:e1005052) and keep the year 6-10 excess hazard until they return.
    The earlier ART values are kept as the sensitivity switch `hiv_legacy_art_params` (off).
    """)
    st.latex(r"\text{deaths}_{y}=\sum_{c} n_c\, h_{a(c,y)}\, m,\qquad h=(0.013,\,0.025,\,0.037,\,0.049,\,0.060,\,0.068,\,0.072,\,0.073,\,0.071,\,0.067)")
    md("n_c = people who stopped ART in year c; a(c, y) = years since stopping. Deaths from the infections they "
       "transmit are added (see *New HIV infections*).")
    st.latex(r"I^{(1)}_y=\text{person-years off ART}_y\times\tau_c\times m_\tau,\qquad "
             r"I^{(2)}_y=\sum_{s<y} I^{(1)}_s\,w_{y-s}\,\tau_c\ \ \big(\textstyle\sum_k w_k=\text{years unsuppressed}\big)")
    st.latex(r"\text{PMTCT deaths}=\text{mothers losing PMTCT}\times\Delta v\times q_{2}")
    md("τ_c = the country's new infections per person with unsuppressed viral load; Δv = transmission averted by PMTCT; "
       "q₂ = death by age 2 if infected.")
    md(f"""
    **Mother-to-child transmission.** The PMTCT cost includes the mother's ART, so women on PMTCT are counted once:
    PMTCT money pays for them, they are taken out of the people the HIV treatment line's money can pay for or lose
    (people on ART minus women covered by PMTCT), and their own deaths are not added (conservative). IHME's program
    areas are separate columns, so no dollar is in both lines. Deaths per mother losing PMTCT = transmission averted
    {rng_txt('pmtct_vt_reduction')} (WHO Regional Office for Africa: transmission 15-45% without intervention, under
    5% with effective interventions) x death by age 2
    if infected {rng_txt('pmtct_infant_mort')} (Newell et al. 2004, *Lancet*: 52.5% by age 2 without ART; central
    lowered for current infant ART access, *assumption*).

    **TB** is modelled in shares of the national TB programme, as in the published TB models, so that losses are
    bounded by the size of each programme. The LSHTM TB model (Clark et al. 2025, *Lancet Global Health* 13:e1517;
    79 countries, 2025-2035) assumes a funding cut lowers the rate at which
    people start TB treatment in proportion to the share of the programme's budget lost, and runs a calibrated
    transmission model. This model borrows its results, as it does for vaccines (VIMC) and malaria (Lives Saved Tool):

    1. **Share of the programme lost** in a year, f = donor TB money lost after any government replacement ÷ the
       programme's funding from all sources (WHO TB financing data, funding received, the latest two years with
       domestic funding reported; `tb_prog_funding_usd`). Screens: a year over 4 times or under a quarter of the
       country's usual total is dropped (Timor-Leste 2024: US$309M against US$2-10M); where the domestic amount is
       copied forward unchanged and received funding falls short of expected funding, the budget file's expected
       funding is used (Iraq, South Africa, Burundi); a blank domestic entry is "not reported", not zero, so those
       countries take their WHO-region median (Liberia, Djibouti, Jamaica, Mauritius); Somalia, South Sudan and
       Madagascar report domestic funding as zero and are 100% external. f is never more than the external share
       (`tb_prog_ext_share`: Global Fund + USAID + other grants ÷ all funding) x the share of donor TB money lost. All
       TB money counts (treatment, testing, systems, unspecified), because the study cuts every budget item in
       proportion; the cap means money recorded beyond the programme can't remove more than its donor-funded part.
       Then x (1 - continuity), as for every service.
    2. **Fewer people starting treatment** = people starting TB treatment now (incidence x detection rate; for
       drug-resistant TB, RR-TB incidence x enrolment) x f.
    3. **Extra TB deaths** in that year = WHO TB deaths a year, all forms (HIV-negative + HIV-positive, latest year,
       `tb_deaths_who`; draws move it across WHO's 95% interval, `tb_deaths_unc`) x g(f), never more than the people
       not starting treatment x their case-fatality gap (the "never treated" ceiling; it binds only where few cases are
       detected, Djibouti), with the TB ramp-up below, where g is fitted to all 22 death results the study publishes (Tables 1-2: USAID termination,
       expected and full Global Fund cuts, the US cuts; by income group and WHO region), each predicted from the
       study's own country budget cuts (its code repository) weighted by TB deaths:
    """)
    st.latex(r"f_y=\min\!\Big(\text{ext}\times\frac{\text{donor TB aid lost}_y}{\text{donor TB aid}},\ "
             r"\frac{\text{donor TB aid lost}_y}{\text{programme funding}}\Big)(1-\text{continuity}),\qquad "
             r"\text{TB deaths}_y=\min\big(D_{TB}\,g(f_y),\ \text{not started}_y\times\Delta\text{CFR}\big)")
    st.latex(r"g(f)=m\,\big(0.371\,f+0.736\,f^{2}\big)")
    md(f"""
    So losing 10% of the programme raises TB deaths about 4%, 25% about 14%, half about 37%, all of it about 111%. A
    smaller cut does proportionally less harm because most people whose treatment start is delayed are still treated
    later; a cut to a programme's whole budget leaves many untreated. The fit is close (chi-squared 16.2 on 20 degrees
    of freedom; all 22 fitted values inside the published 95% intervals). m = {rng_txt('tb_resp_mult')}: the low end is the study's uncertainty
    intervals; the high end, twice the curve, covers the higher published evidence (Mandal et al. 2025; WHO's estimates
    for the COVID-19 disruption, about 0.15-0.2 TB deaths per missed diagnosis), so the ranges shown are wider above
    the central estimate than below it.
    A share {rng_txt('tb_transmission_share')} of the extra deaths come from extra TB cases (transmission): they arrive
    half one year and half two years after the year of the cut, and those after 2030 count as deaths set in motion.
    The share is the study's extra episodes x deaths per episode ÷ extra deaths (0.27 for USAID termination, 0.40 for
    full Global Fund termination). The deaths are split between drug-susceptible and drug-resistant TB in proportion
    to each line's people not starting treatment x its case-fatality gap (WHO Tables 4-5; drug-resistant
    {rng_txt('tb_dr_dcfr')}).

    The study reports results to 2035 for cuts that last; this model applies its average yearly effect to each year of
    a cut in 2026-2030. It has no country-level results, so one curve serves every country: it fits Europe (more
    drug-resistant and HIV-positive TB) less well, where the study's deaths rise less than the curve gives, and the
    Eastern Mediterranean, where they rise more. Where the aid data record less TB money than WHO's external funding
    (Indonesia, the Philippines), the dollar rule in step 1 gives the smaller share lost. The earlier per-patient rule
    (patients never treated = money lost ÷ cost per course, x the WHO case-fatality gap, plus {rng_txt('tb_secondary')}
    secondary cases per untreated patient) is kept as the sensitivity switch `tb_legacy_cfr` (off). TB deaths have no
    baseline death-rate trend.

    **Checks against the published models.** Our external shares agree with the ones the study used (correlation
    0.83, median difference 0.01, 48 shared countries). For the same US exit this model gives fewer TB deaths than
    the study's own country budget shares, because the aid data record less US money per programme than programmes
    report to WHO. Mandal et al. 2025 (*PLOS Global Public Health*, Avenir Health / Stop TB Partnership), whose
    cut also lowers detection, report +68% TB deaths over 2025-2030 for a high-dependency country losing over 37% of
    its programme for good, against +32% from this curve for a 45% loss. So the TB numbers here sit at the cautious end
    of the published models. The TB case detection rate (notifications ÷ WHO's incidence estimate) is capped at 100%.

    **Malaria** uses the Lives Saved Tool form. Coverage after the cut feeds a multiplicative death reduction:
    """)
    st.latex(r"D_1=D_0\times\frac{1-E_v C_{v,1}}{1-E_v C_{v,0}}\times\frac{1-E_c C_{c,1}}{1-E_c C_{c,0}}")
    md(f"""
    - D₀ = all-age malaria deaths, 2024, as estimated in WHO's World Malaria Report (GHO `MALARIA_EST_DEATHS`). Its
      trend is the country's 2015-2024 trend in the same WHO death series: see *Already-changing death rates*
      below.
    - Vector control is one intervention: C_v = 1 - (1 - bednet use) x (1 - spraying coverage). Bednet use and
      spraying coverage each fall by their own people losing the service ÷ population at risk, and the
      vector-control deaths are split between them by how much each one's fall lowers C_v.
    - E_v = {rng_txt('mal_vc_eff')}, the reduction in deaths at full vector-control coverage (Eisele, Larsen &
      Steketee 2010, *Int J Epidemiol*; the low end allows for insecticide resistance, GiveWell); E_c =
      {rng_txt('mal_cm_eff')} for case management: ACT treatment of uncomplicated malaria, 97% (86-99%) at 24-59
      months and 99% at 1-23 months; the low end, 82%, is the effect for severe malaria (Thwing, Eisele & Steketee
      2011, *BMC Public Health* 11(Suppl 3):S14).
    - The joint effect is divided between vector control and treatment in proportion to each one's separate effect.
    - Both are effect sizes for children aged 1-59 months. They apply in full to under-5 malaria deaths and are
      scaled by {rng_txt('mal_adult_effect_frac')} (`mal_adult_effect_frac`, an assumption: no published adult
      effect was found) for deaths at age 5 and over. The formula runs once for each age group and the two are added.
    - **Under-5 share of malaria deaths.** The share stated in WHO's *World Malaria Report 2025* for the country's WHO
      region (table below), with its range across parameter values (±5 points, *assumption*). The European Region
      has no WMR figure; its countries have no malaria deaths. A country-series rule (WHO/MCEE child malaria deaths
      2021 ÷ WHO all-age deaths 2024) is kept as the sensitivity switch `mal_u5_use_country_series` (off).
    - C₀ = current coverage; C₁ = C₀ - people losing the service ÷ people in need. C_c is the share of malaria
      cases that receive an effective drug (MAP), so E_c applies to treated cases only. Where no coverage estimate
      exists: bednet use {rng_txt('mal_itn_default_use')}, treatment coverage {rng_txt('mal_cm_default_cov')}
      (*assumptions*).
    - Because the vector-control and treatment effects multiply, losing both together costs slightly more lives than
      the sum of losing each alone.
    - **Rebound.** Once bednets and spraying stop, malaria transmission recovers over several seasons rather than
      returning at once to its old level (Cohen et al. 2012, *Malaria Journal* 11:122, review of 75 resurgence
      events). Deaths from lost vector control are multiplied by (1 + r)^(years since the cut started), with r =
      {rng_txt('mal_resurgence')} a year (*assumption*; the direction is documented, the speed varies widely). Lost
      malaria treatment is not affected.
    """)
    st.latex(r"C_v = 1-(1-\text{ITN use})(1-\text{IRS coverage}),\qquad "
             r"C_1 = C_0-\frac{\text{people losing the service}}{\text{people in need}},\qquad "
             r"\text{deaths}^{\,\text{vector}}_{t}\times(1+r)^{\,t-1}")
    st.table(_u5_share_table())
    md(f"""
    **Routine immunization.** Deaths averted per fully immunized child, by country, from the Vaccine Impact Modelling
    Consortium estimates (Toor et al. 2021, *eLife* 10:e67635, supplementary data). For each routine infant antigen the country uses (WUENIC 2025 coverage above zero: hepatitis B,
    Hib, pneumococcal, rotavirus, measles, rubella, yellow fever and meningitis A where in the schedule), deaths
    averted per vaccinated child = VIMC deaths averted by year of vaccination ÷ vaccinated children (WHO/UNICEF
    coverage x UN WPP 2024 surviving infants), averaged over the vaccination years 2015-2019 (the years VIMC based on
    reported coverage); for measles, meningitis A and yellow fever the lowest of the five years is used because the
    VIMC files do not separate campaigns from routine doses (campaigns inflate the mean by 10% for measles and yellow
    fever and 3.9x for meningitis A). The values are summed over the antigens and multiplied by the ratio of the
    country's WPP under-5 mortality (Q5) in 2026-2030 to 2015-2019 (*adjustment*, so they reflect current child
    mortality: 0.84 in Kenya, 0.81 in Nigeria, 0.62 in India). Each country-antigen value is checked against Toor et
    al. 2021 Table 3 (deaths averted per 1,000 fully vaccinated persons: measles 6.5, hepatitis B 7.7, Hib 2.4, PCV
    2.3, yellow fever 2.1, meningitis A 1.0, rotavirus 0.8, rubella 0.3); values outside 0.1-10x take the WHO-region
    median (38 of the 596 country-antigen values for the 111 of VIMC's 112 countries that have one; 15 of 373 in the 66 dashboard
    countries VIMC covers), as do the five dashboard countries VIMC does not cover (Botswana, Dominican Republic, Libya,
    Mauritius, Panama). Result: median {IMM_DPC_MED:.3f} deaths per fully immunized child over a lifetime
    across the dashboard countries (Kenya 0.021, Nigeria 0.059, Mozambique 0.030, South Africa 0.021, Uganda 0.027,
    India 0.012), of which about two thirds fall within ten years of vaccination (the rest are adult hepatitis B,
    meningitis A and yellow fever deaths, outside the model's window). Uncertainty: the VIMC 95% credible intervals,
    through {rng_txt('imm_dpc_mult')}. **Not covered:** DTP (pertussis, tetanus, diphtheria), polio and BCG are not
    in the VIMC estimates and no citable deaths-averted-per-child value by country or region was found (Shattock et
    al. 2024, *Lancet*, report totals by pathogen and region only), so vaccine deaths exclude them and are a
    conservative floor; HPV is an adolescent vaccine outside the infant schedule and the cost per child, and Japanese
    encephalitis has no WUENIC antigen. The earlier rule (Gavi's 0.020 deaths averted per child x 0.65 before age 5 x
    clip(U5MR / 50, 0.3, 2.5)) is kept as the sensitivity switch `imm_legacy_u5mr_scaling` (off).
    """)
    st.latex(r"\text{deaths per child}_{c}=\frac{Q5_{c,\,2026\text{-}30}}{Q5_{c,\,2015\text{-}19}}\sum_{a\in\text{antigens}_c}\ \overline{\left(\frac{\text{VIMC deaths averted}_{c,a,y}}{\text{coverage}_{c,a,y}\times\text{surviving infants}_{c,y}}\right)}_{y=2015..2019}")
    md(f"""
    **Timing.** Deaths build up over the five years. The share of the full yearly effect reached in years 1-5:

    | Service | Year 1 | Year 2 | Year 3 | Year 4 | Year 5 |
    |---|---|---|---|---|---|
    | PMTCT | 60% | 100% | 100% | 100% | 100% |
    | TB (both) | 70% | 100% | 100% | 100% | 100% |
    | Bednets (nets keep protecting ~1 year) | 50% | 100% | 100% | 100% | 100% |
    | Indoor spraying | 80% | 100% | 100% | 100% | 100% |
    | Malaria treatment | 100% | 100% | 100% | 100% | 100% |
    | Vaccines | by VIMC timing per pathogen (below) | | | | |

    **Vaccines by birth cohort.** Each year's missed birth cohort dies over the following years, by the VIMC timing
    for each pathogen: the distribution of deaths averted by years since vaccination, fitted by non-negative least
    squares to the VIMC calendar-year and birth-cohort series (2000-2019, all 112 VIMC countries). Of the under-5
    deaths averted, measles has 77% in the vaccination year and 23% the year after; rotavirus 64% / 36%; Hib and PCV
    57-59% / 23-24% / 7-9% / 4-8% / 3-6% over years 0-4; rubella 100% in year 0 (congenital rubella); hepatitis B
    42% / 21% / 16% / 13% / 9%; meningitis A 0% / 13% / 71% / 16% / 0%; yellow fever about 20% a year. The under-5
    share of each pathogen's lifetime deaths averted is the country's own (VIMC cohort file: 100% for Hib, PCV,
    rotavirus and rubella, 94% measles, 15% meningitis A, 8% yellow fever, 1.5% hepatitis B). Deaths in years 5-9
    after vaccination are counted where the fit identifies them (measles 1%, hepatitis B 0.4% of lifetime deaths);
    for meningitis A and yellow fever the deaths after age 5 are left outside the window (*assumption*, conservative).
    For a sudden cut, deaths in year t are the children missed in each year up to t times the per-child deaths at
    the matching lag (the legacy switch uses a fixed 40/75/95/100/100% ramp). Deaths of
    cohorts missed in 2026-2030 that fall in 2031-2035 are counted as further deaths, outside the 2026-2030 total; lifetime deaths
    after 2035 (mostly adult hepatitis B) are not counted anywhere.

    **Already-changing death rates** (always on). Baseline deaths are multiplied in each year Y = 2026-2030 by
    (1 + trend)^(Y - 2024), because the baseline death figures are for 2024 (exponents 2-6).
    - **Under-5 mortality** (vaccines): the VIMC per-child values already carry the country's 2026-2030 child
      mortality (the WPP Q5 ratio above), so no further trend is applied to vaccine deaths. Under the legacy vaccine rule (sensitivity switch) the earlier trend applies: the country's
      average annual change over 2010-2019 from a log-linear fit (at least 5 years of data), clipped to -8% to +2% a
      year; countries without data get the median; if still missing, -0.9% a year (Cavalcanti et al. 2025, Lancet,
      appendix 10.2).
    - **Malaria**: malaria has not kept falling. WHO's World Malaria Report 2025: "Between 2015 and 2024, malaria case
      incidence increased by 8.5%; in 2024 there were an estimated 610,000 malaria deaths, 12,000 more than in 2023,
      with Ethiopia among the largest increases." So each country's trend is the annual change in WHO's estimated
      malaria deaths over 2015-2024 (World Malaria Report, GHO `MALARIA_EST_DEATHS`; log-linear fit, at least 5
      years), clipped to ±5% a year; 0 where WHO has no series. The ±5% clip is an *assumption* (no published source),
      which keeps short, noisy series from projecting far. 12 of the 46 malaria countries reach it (4 at +5%:
      Madagascar, Pakistan, Djibouti, Bolivia; 8 at -5%, including India, Indonesia and Bangladesh).
    - The malaria rebound after vector control stops (`mal_resurgence`, above) is a separate *assumption*, applied
      only to deaths from lost bednets and spraying, on top of this baseline trend.
    - TB deaths scale with the country's TB deaths now, and HIV effects are per patient: neither has a trend.

    **New HIV infections.** HIV prevention turns money into infections averted, and people off ART transmit HIV
    (see *HIV treatment* above). Deaths from these adult infections are counted in the year they happen, up to 2035. Without
    treatment, time from infection to death follows a Weibull curve with shape {hm.HIV_WEIBULL_SHAPE} and median
    {rng_txt('hiv_survival_median')} years (Todd et al. 2007, *AIDS*, ALPHA network: 12.5 years if infected at 15-24,
    10.5 at 25-34, 8.6 at 35-44; the shape used in UNAIDS Spectrum), so about 2% of these deaths fall within 2 years
    of infection and about 10% within 4.5 years. The deaths in a year are scaled by that year's ART coverage: ART
    coverage x {rng_txt('hiv_inf_death_treated')} + (1 - coverage) x {rng_txt('hiv_inf_death_untreated')}, the chance
    of eventually dying of HIV with and without treatment. Untreated: almost everyone progresses (CASCADE: 0.5%
    progression-free 15 years after infection), so the share dying of HIV is 1 minus the chance of dying of another
    cause first; on the survival curve above that is 0.85 at other-cause adult mortality of 1.5% a year (0.95 at
    0.5%, 0.90 at 1%, 0.81 at 2%; the mortality rate is an *assumption*). Treated: *assumption* allowing for late diagnosis and
    interruptions. Deaths up to 2030 are added to the line that caused
    the infection (HIV treatment for infections from people off ART, HIV prevention for lost prevention); deaths in
    2031-2035 are counted as further deaths, outside the 2026-2030 total. Infant infections from lost PMTCT are not included here
    because their deaths are already counted under PMTCT. **Orphans and
    vulnerable children** support has no modelled effect on deaths.

    **Deaths after 2030.** Deaths in 2031-2035 caused by 2026-2030 losses (people still off ART, new HIV
    infections, TB transmission, missed vaccine cohorts) are reported separately from the 2026-2030 total. Because
    they depend mainly on `art_reengage`, the dashboard also shows them at its low and high values.
    """)
    st.latex(r"\text{vaccine deaths}_t=\sum_{s\le t}\text{children missed}_s\times\text{deaths per child}\times w_{t-s},"
             r"\qquad D_y = D_0\,(1+\text{trend})^{\,y-1}")
    st.latex(r"\text{HIV infection deaths}_y=\sum_{s\le y} I_s\,\big[F(y-s)-F(y-s-1)\big]\big(\text{cov}_y\,p_T+(1-\text{cov}_y)\,p_U\big),"
             r"\quad F(t)=1-e^{-(t/\lambda)^{k}},\ \lambda=\frac{\text{median}}{(\ln 2)^{1/k}}")
    md("w = the VIMC share of a cohort's deaths at each lag; I_s = new HIV infections in year s; k = the Weibull shape; "
       "p_T, p_U = the chance of eventually dying of HIV with and without treatment.")

    th.section_header("timeline", "Funding Paths Over 2026-2030")
    md("""
    Under Announced donor cuts each cell follows its workbook's yearly projection (c(t) = 1 below). Under Custom the
    cut is sudden by default (full from 2026 to 2030) and can be phased in with **How Funding Changes**. Under
    **Government Response** the government can add money gradually. Each year t = 1..5 (2026-2030) has:

    - **Share of the scenario's cut in force**, c(t) between 0 and 1. Aid lost in year t = full scenario loss x c(t).
    - **Extra government health money**, A(t), in US$.
    """)
    st.latex(r"\text{net gap}(t)=\max\big(0,\ \text{aid lost}\times c(t)-\text{government response}(t)-A(t)\big)")
    md(f"""
    The net gap is allocated to services exactly as for a sudden cut, and the people losing each service in year t
    follow from that year's gap (same costs per person and the same cap on what donor money pays for).

    **Shapes** of c(t) over N = 5 years:

    | Shape | c(t), t = 1..5 | 2026-2030 |
    |---|---|---|
    | Sudden (default) | 1 | {", ".join(f"{v:.0%}" for v in scn.path_shape("Sudden (default)"))} |
    | Linear phase-out | t / 5 | {", ".join(f"{v:.0%}" for v in scn.path_shape("Linear phase-out"))} |
    | Front-loaded | 1 - (1 - t/5)² | {", ".join(f"{v:.0%}" for v in scn.path_shape("Front-loaded"))} |
    | Back-loaded | (t/5)² | {", ".join(f"{v:.0%}" for v in scn.path_shape("Back-loaded"))} |
    | S-curve | logistic with midpoint year 3 (slope {scn.S_CURVE_STEEPNESS}), rescaled so year 5 = 1 | {", ".join(f"{v:.0%}" for v in scn.path_shape("S-curve"))} |
    | Custom | set year by year with the sliders | |

    **Gradual budget increase.** The government raises health's share of its total spending by a number of
    percentage points each year (cumulative): Steady p·t; Fast start 5p·(1 - (1 - t/5)²); Slow start 5p·(t/5)², never
    past the Abuja target of 15% (Abuja Declaration, 2001). Default: Steady, +0.1 points a year (illustrative, not an
    estimate). Extra money A(t) = points(t) ÷ 100 x total government
    spending, where total government spending = government health spending (WHO GHED, 2023) ÷ health's share of
    government spending (WHO GHED, 2023), which is GHED's general government expenditure.

    **Health's share of government spending** has one definition everywhere on the dashboard (the fiscal panel, the
    budget-increase sliders, the break-even rise and every points-to-dollars conversion): WHO GHED `gghed_gge`
    (domestic general government health expenditure as % of general government expenditure; the same series the
    World Bank publishes as `SH.XPD.GHED.GE.ZS`), latest year to 2023, shown as "Health Share of Government Spending,
    {{year}}"; "n/a" if GHED has none. No replacement share applies with the budget-increase option; money from the
    *Revenue and Spending* budget sliders, if moved, is added to A(t) (the break-even rise does not count it).

    **Aid lost under Announced donor cuts.** Where the workbook covers the country, the budget-increase chart, its
    sentence and the break-even rise use **all health aid lost** (as *Aid Lost and the Government Response* does),
    not only HIV, TB, malaria and vaccine aid; the people kept still come from the modelled services.

    **Break-even budget increase.** The smallest constant yearly rise s in health's share of government spending
    (cumulative: s points in 2026, 2s in 2027, ...) that keeps the net gap at or below zero in every year of the chosen
    funding path, on top of the chosen government response. Found by bisection between 0 and the rise that reaches
    15% in 2030; if even that falls short in some year, the sentence says keeping pace every year is not possible
    without passing the 15% Abuja target.

    **Assumptions.** New government money is spent as efficiently as donor money. The benchmark under the sliders is a strong yearly rise in health's share of the country's
    government spending: the 90th percentile of its 2001-2023 yearly changes (WHO GHED).
    """)
    st.latex(r"A(t)=\frac{\text{points}(t)}{100}\times\frac{\text{GHES}_{2023}}{\text{health share}},\qquad"
             r"\text{break-even } s^{*}=\min\big\{s:\ \text{net gap}(t\mid \text{points}(t)=s\,t)\le 0\ \ \forall t\big\}")

    th.section_header("casino", "Uncertainty")
    md("""
    Each parameter with low < high is drawn independently from a triangular distribution (low, central, high), 400
    times per country with a fixed seed (7); parameters with low = high (fitted TB curve coefficients, structural
    switches) are fixed. Headline numbers are the **central** run (every parameter at its central value); ranges
    are the 2.5th and 97.5th percentiles of the draws (**range across parameter values**). All-country ranges are the
    percentiles of the all-country total in each draw (the same draws in every country).

    Ranges include the published uncertainty of three inputs (WHO TB deaths, VIMC deaths averted, ART cost) but not
    that of aid amounts, people in need or coverage, nor structural uncertainty (for example, whether lost money
    means people stopping treatment entirely). They are not confidence intervals.

    The central run is not the middle of the draws: under Announced donor cuts (OECD data, all countries, 2026-2030)
    it falls at the 52nd percentile of the draws for all deaths, the 63rd for HIV, 40th for TB, 93rd for malaria and
    35th for immunization; malaria's sits high mainly because the range of the malaria treatment cost per case ($4-47
    around a central $14) lies mostly above the central value and fewer people lose treatment when it costs more, while
    the vector-control and treatment effect sizes have ranges mostly below their central values.
    """)
    st.latex(r"\theta_k \sim \text{Triangular}(\text{low}_k,\ \text{central}_k,\ \text{high}_k),\quad k=1..K;\qquad"
             r"\text{range}=\Big[P_{2.5},\ P_{97.5}\Big]\Big(\big\{\textstyle\sum_{c} \text{deaths}_c(\theta^{(i)})\big\}_{i=1}^{400}\Big)")

# =========================================================================== #
# DATA SOURCES
# =========================================================================== #
with tabs[3]:
    th.section_header("database", "Datasets", rule=False)
    md("""
    | Dataset | Provider and version | Variables used | Used in |
    |---|---|---|---|
    | Development Assistance for Health | IHME, 1990-2026 (`Y2026M09D18`), constant 2023 US$ | Aid (`dah_23`) by source, channel, recipient, focus and program area | *Who Is Providing the Money* and *Where the Aid Is Spent* (2015-2023); Reallocation page; the 2023 split of each flow's disease money into services (both sources: OECD reports no program areas) |
    | Creditor Reporting System | OECD, 2023 gross health ODA disbursements, sectors 121/122/123/130, plus Gates (via `OECD_aid_cut_projections.xlsx`) | Aid by recipient, donor and channel | OECD aid source |
    | Preliminary 2025 ODA | OECD, April 2026 | Each donor's change in total ODA | Donor outlooks in the projection workbooks |
    | Announcement-based aid projections | The team's two workbooks: `IHME_aid_cut_projections_announcements.xlsx` and `OECD_aid_cut_projections.xlsx` (sheet Base_Projection) | 2023 aid and projected 2026-2030 aid by recipient x donor x channel, with each flow's rule and health-area shares | Model baseline and Announced donor cuts (OECD workbook on the Dashboard); Reallocation 2023 and 2026-2030 aid (IHME workbook) |
    | Global Health Expenditure Database | WHO, December 2025 update (data to 2023), `datasets/WHO_GHED/GHED_data_2025-12-12.xlsx`; extract `ext_data/ghed/ghed_extract.csv` (`ghed_inputs.py`) | Current health expenditure by source (GGHE-D, PVT-D, OOPS, EXT), health share of government spending, GDP per person, all constant 2023 US$; disease spending by source | Money Spent on Health; government health spending, its growth and the health share (fiscal panel, budget increase); GDP per person (staff-cost scaling, income fallback); fiscal-response regression; donor shares of disease spending |
    | World Economic Outlook real GDP growth | IMF (`NGDP_RPCH`), DataMapper API, downloaded 1 December 2026; `ext_data/imf/weo_ngdp_rpch.csv` | Real GDP growth, % a year | Constant-2023-US$ GDP in Revenue and Spending |
    | World Economic Outlook | IMF | GDP, population, general-government revenue, expenditure, net lending and gross debt (% of GDP) | Header; Revenue and Spending totals; fiscal panel (2023 revenue and GDP); tax slider |
    | World Revenue Longitudinal Data | IMF | Revenue by type, % of GDP | Revenue mix; tax revenue for the budget slider |
    | Government Finance Statistics (COFOG) | IMF | Spending by function, % of outlays | Spending mix |
    | World Development Indicators | World Bank, via Gapminder's open-numbers mirror | See the table below | Model inputs |
    | Global Health Observatory | WHO (UNAIDS 2026 estimates, 2025 data, for HIV; World Malaria Report for 2024 malaria) | People living with HIV; ART and PMTCT coverage; women receiving ARVs for PMTCT; malaria deaths, cases and incidence per 1,000 at risk | Model inputs (people in need, coverage, malaria deaths and trend) |
    | Systema Globalis | Gapminder (WHO estimates) | TB incidence (all forms, HIV-positive); child (1-59 months) malaria, measles and pneumonia deaths (WHO/MCEE) | People starting TB treatment; malaria baseline deaths where WHO has none; Validation regressions; legacy malaria under-5 switch |
    | Country classifications | World Bank (Gapminder mirror) | Income group | Header; cost fallbacks |
    | WHO Global TB Programme | WHO, 2024 files | TB burden (deaths, 95% interval), notifications, drug resistance, programme financing | TB deaths and the share of the TB programme lost |
    | TB funding-cut model | Clark et al. 2025 results and repository (LSHTM, github.com/lshtm-tbmg/tbmod-pub-funding-impacts) | Deaths by scenario; country budget cuts | TB deaths curve |
    | Vaccine impact estimates | VIMC, published with Toor et al. 2021 (2015-2019 vaccination years) | Deaths averted by year of vaccination, calendar year and birth cohort | Vaccine deaths per child and timing |
    | WUENIC | WHO/UNICEF, 2025 | Coverage by antigen | Which antigens each country uses |
    | World Population Prospects | UN, 2024 | Surviving infants; under-5 mortality (Q5) | Vaccine deaths per child |
    | AIDSinfo | UNAIDS, 2026 release (2025 data) | New infections; people with suppressed viral load | HIV transmission rate |
    | Global Health Expenditure Database | WHO, December 2025 | External share of spending on HIV, malaria and immunization | Donor-funded pool (Step 3) |
    | Global Fund Data Explorer | Global Fund, Grant Cycle 7 budgets | Budget by module | Purpose split of unspecified money; HIV/TB/malaria split of OECD Global Fund flows |
    | Unit-cost sources | GHCC Unit Cost Study Repository; Value TB; Stover HIV unit-cost database (2025 file); PEPFAR Spotlight FY2022-24 | Costs per patient | Costs per person (Step 3) |
    | MOU / co-financing sheet | Capstone team | US reference funding 2021-25 and 2026-2030 schedules (nominal US$, as written in the MOU) | US MOU rule in the projection workbooks |
    | KFF Tracker: America First MOU Bilateral Global Health Agreements | KFF, data as of 8 October 2026 | Countries with a signed MOU (36) | Which countries' US bilateral aid follows an MOU schedule |
    | World Economic Outlook, October 2026 (fiscal balances) | IMF, api.imf.org SDMX (dataflow IMF.RES:WEO), downloaded 13 October 2026 | Primary net lending/borrowing, net lending/borrowing and revenue, % of GDP (`GGXONLB_NGDP`, `GGXCNL_NGDP`, `GGR_NGDP`) | Net interest % of revenue for the debt-stress factor, where more recent than the World Bank figure |
    | Malaria Atlas Project national unit data | MAP (data.malariaatlas.org), downloaded 13 October 2026 | Effective treatment per 100 cases; ITN use; household IRS coverage; *P. falciparum* and *P. vivax* clinical cases (2000-2025) | Malaria coverage and cases (2025) |
    | Allocation model workbook v7 | Capstone team, 1 December 2026 (`Allocation_model_v7_modelled_aid.xlsx`) | Cost per life, need index, fiscal-space scores (Kharas & Sarkar 2026), tax revenue projections (Benitez et al. 2023; Akitoby et al. 2020) | Reallocation page |
    | World Malaria Report 2025 | WHO | Under-5 share of malaria deaths by WHO region; 610,000 deaths in 2024; incidence trend 2015-2024 | Malaria under-5 shares; Validation page; malaria trend rationale |

    *Money Spent on Health* uses WHO GHED; *Who Is Providing the Money* and *Where the Aid Is Spent* use
    IHME. GHED's external spending (aid as spent in the country) and donor-reported aid measure different things,
    so their totals differ.
    """)
    th.section_header("table_chart", "World Development Indicators Used")
    md("""
    Each value is the most recent year available from 2010 (2005 for malaria survey indicators) to 2024.

    | Code | Meaning | Used for |
    |---|---|---|
    | `SH.DYN.AIDS.ZS` | HIV prevalence, ages 15-49 (%) | Fallbacks for people living with HIV and HIV+ pregnancies where UNAIDS publishes no estimate; Validation regressions |
    | `SH.HIV.ARTC.ZS` | ART coverage (% of people living with HIV) | Fallback where the GHO has no 2025 value |
    | `SH.HIV.INCD.TL` | New HIV infections | HIV incidence (prevention cost) |
    | `SH.HIV.0014` | Children 0-14 living with HIV | Fallback for people living with HIV |
    | `SH.HIV.PMTC.ZS` | PMTCT coverage (%) | Fallback for PMTCT coverage |
    | `SH.TBS.DTEC.ZS` | TB treatment coverage (%) | TB coverage |
    | `SH.MLR.INCD.P3` | Malaria incidence per 1,000 at risk | Whether fever-treatment surveys measure malaria treatment; fallback for malaria cases |
    | `SH.MLR.NETS.ZS` | Children under 5 sleeping under nets (%) | Bednet use where MAP has no estimate, only if surveyed in 2015 or later |
    | `SH.MLR.TRET.ZS` | Children with fever receiving antimalarials (%) | Malaria treatment coverage only where MAP has no estimate |
    | `SH.IMM.IDPT` | DTP3 immunization (%) | Immunization coverage |
    | `SH.DYN.MORT` | Under-5 mortality per 1,000 | Legacy vaccine rule only (sensitivity switch); Validation |
    | `SP.DYN.CBRT.IN` | Crude birth rate | Births |
    | `SP.POP.TOTL`, `SP.POP.1564.TO` | Population, total and 15-64 | People in need; per-person rates |
    | `GC.REV.XGRT.GD.ZS` | Revenue excluding grants (% of GDP) | Government revenue where IMF WEO has none |
    | `GC.XPN.INTP.RV.ZS` | Interest payments (% of revenue) | Debt-stress factor (or IMF WEO net interest, whichever is more recent) |

    Health's share of government spending comes from WHO GHED (`gghed_gge`), not from WDI.
    """)
    th.section_header("menu_book", "References")
    md("""
    Studies and reports cited on this page and in the parameter table (*Parameters* tab, Source column).

    - Abuja Declaration on HIV/AIDS, Tuberculosis and Other Related Infectious Diseases. 2001. Organisation of African Unity (15% health budget target).
    - Akitoby B et al. 2020. Tax revenue mobilization episodes in developing countries (allocation workbook tax projections).
    - Benitez JC, Mansour M, Pecho M, Vellutini C. 2023. *Building Tax Capacity in Developing Countries*. IMF Staff Discussion Note (allocation workbook tax projections).
    - Brenzel L. 2015. *Vaccine* (costs and financing of routine immunization, Gavi countries' multi-year plans).
    - Brinkhof MWG, Pujades-Rodriguez M, Egger M. 2009. *PLoS ONE* 4:e5790 (mortality after loss to follow-up).
    - Cavalcanti DM et al. 2025. *Lancet* (USAID impact; mortality trend; Poisson method).
    - CHAI. 2015. Viral load access price (US$9.40 per test, Roche).
    - Clark RA, McQuaid CF, Richards AS et al. 2025. *Lancet Global Health* 13:e1517-24 (LSHTM TB model, donor
      funding cuts).
    - Cohen JM et al. 2012. *Malaria Journal* 11:122 (malaria resurgence, 75 events).
    - Cox H et al. 2015; Vassall A et al. 2017. TB treatment costs, South Africa (Global Health Cost Consortium
      repository).
    - Cust H, Chabata ST. 2026. *Lancet Global Health* (service volumes at defunded key-population NGOs).
    - Donnell D et al. 2010. *Lancet* 375:2092 (HIV transmission, serodiscordant couples).
    - Eisele TP, Larsen DA, Steketee RW. 2010. *Int J Epidemiol* (Lives Saved Tool: vector control effect).
    - CASCADE Collaboration. Long-term non-progression after HIV seroconversion (0.5% progression-free at 15
      years); reported at IAS 2010 and in *Lancet HIV*.
    - Gaba, Razavi, Kates, Nandakumar. 2025. *Which PEPFAR Investments Drive HIV Outcomes?* KFF.
    - Gaspar V, Jaramillo L, Wingender P. 2016. *Tax Capacity and Growth: Is there a Tipping Point?* IMF Working Paper 16/234 (the 15%-of-GDP tax benchmark).
    - Giguère K et al. 2021. *Lancet HIV* 8:e284 (Shiny90: time to HIV diagnosis).
    - GiveWell. Insecticide-treated net cost-effectiveness analysis.
    - Glaubius R et al. 2021. *J Int AIDS Soc* 24:e25784 (disease progression and mortality with untreated HIV).
    - Glaziou P et al. WHO TB burden estimation methods, technical appendix (case fatality, Tables 4-5).
    - Global Fund. 30 August 2023 news release (TLD price under US$45 per person-year).
    - Kaplan SR et al. 2017. *PLoS Med* 14:e1002407 (return to care; mortality after loss to follow-up).
    - Kates J, Rouw A, Nandakumar R. April 2026. PEPFAR-supported ART under the 2025 cuts. KFF.
    - Kharas H, Sarkar S. 2026. Fiscal space scores (allocation workbook).
    - Kranzer K et al. 2010. *JAIDS* 55:e17 (return to HIV care).
    - Laurence YV, Griffiths UK, Vassall A. 2015. *PharmacoEconomics* (TB treatment costs by income group).
    - Lydon P, Gandhi G, Vandelaer J, Okwo-Bele JM. 2014. *Bull World Health Organ* 92:382-384 (cost of delivering
      routine vaccination).
    - Mandal S et al. 2025. *PLOS Global Public Health* (Avenir Health / Stop TB Partnership; TB funding cuts).
    - Médecins Sans Frontières. 2015. *The Right Shot*, 2nd edition.
    - Mody A et al. 2026. *PLoS Med* 23:e1005052 (return to HIV care).
    - Newell ML et al. 2004. *Lancet* (mortality of HIV-infected infants, pooled analysis).
    - PEPFAR Spotlight. Budgets and expenditures (Care & Treatment) and MER TX_CURR, FY2022-24 (data.pepfar.gov).
    - PMI Africa IRS project, Mali 2012-14. *Malaria Journal* 2018 (s12936-017-2168-2); PMI/RTI. An economic
      analysis of the costs of IRS in 12 PMI countries, 2008-2010.
    - Review of Option B+ cost-effectiveness analyses. *Health Policy and Planning* 2016;31(8):1133.
    - Rosen S et al. 2021. *Gates Open Research* 5:177 (AMBIT: cost of HIV treatment delivery).
    - South Africa National Department of Health. Contract HP13-2025ARV (ARV tender prices).
    - Stover J et al. 2025. *Lancet Global Health* (impact of funding cuts on HIV, TB, malaria and immunization).
    - Stover J et al. 2026. HIV unit cost database. *PLOS Global Public Health* 6(10):e0007360.
    - Sweeney S et al. Value TB patient-level costing dataset (Ethiopia, India, Kenya, Philippines; 2018 US$).
    - ten Brink D et al. 2025. *Lancet HIV* (Optima HIV; appendix Tables A1-A2).
    - Thwing J, Eisele TP, Steketee RW. 2011. *BMC Public Health* 11(Suppl 3):S14 (Lives Saved Tool: case
      management effect).
    - Todd J et al. 2007. *AIDS* 21(Suppl 6) (ALPHA network: survival after HIV infection without treatment).
    - Toor J et al. 2021. *eLife* 10:e67635 (VIMC: deaths averted by vaccination, 10 pathogens, 112 countries).
    - White MT et al. 2011. *Malaria Journal* 10:337 (malaria intervention costs, systematic review).
    - WHO. 2025. *Global Tuberculosis Report 2025*.
    - WHO Regional Office for Africa. Elimination of mother-to-child transmission of HIV
      (afro.who.int/health-topics/hivaids/emtct, accessed 1 December 2026).
    - WHO. 2025. *World Malaria Report 2025*.
    - Yukich J et al. 2022. *Malaria Journal* 21:185 (NgenIRS costs, Table 4).
    - ZIMPHIA. 2020. Zimbabwe Population-based HIV Impact Assessment (Table 10.1).
    - Zürcher K et al. 2017. *Trop Med Int Health* 22:375-387 (outcomes after loss to follow-up).

    Legacy sensitivity switches only: Gavi progress reports and Li X et al. 2021, *Lancet* (legacy vaccine rule);
    Styblo K 1991 and Vynnycky E, Fine PEM 1997 (legacy TB rule). Reviewed but not used for a value: Shattock AJ et
    al. 2024, *Lancet* (no per-child deaths averted for DTP, polio or BCG).
    """)

# =========================================================================== #
# ASSUMPTIONS AND LIMITATIONS
# =========================================================================== #
with tabs[4]:
    th.section_header("rule", "Values That Are Assumptions", rule=False)
    a = PRM[(PRM["status"] == "assumption") & (PRM["unit"] != "switch")].reset_index()
    md("These parameters have no single published source; they are reasoned assumptions with wide ranges (or fixed):")
    st.table(a[["label", "central", "low", "high", "unit", "source"]].rename(columns=lambda c: title_case(c))
             .set_index("Label"))
    md("""
    Fixed structural assumptions:

    - Systems money is not converted into services (σ = `hss_service_share` = 0, fixed; Step 1); TB is unaffected (Step 4).
    - Debt-stress thresholds (10% and 40% of revenue; floor 0.25) (Step 2).
    - Malaria population at risk is 95% of the population in sub-Saharan Africa and 35% elsewhere where WHO publishes
      no estimate.
    - Where UNAIDS publishes no estimate, HIV+ pregnancies = births x adult prevalence x 1.15.
    - Unless a funding path says otherwise, the cut lasts 2026-2030 and funding is restored from 2031; no other
      funder steps in beyond the chosen government response.
    - 2023 aid is the "before" level for every country.
    """)
    th.section_header("report", "Limitations")
    md("""
    - **Average, not marginal, costs.** Cuts usually hit the most expensive or least essential services first, and
      some cut services are cheaper than average. The model uses average costs per person.
    - **Donor money and service cost do not always line up.** In many country-service lines donor aid is more than
      the modelled cost of serving everyone covered; the excess is assumed to pay for
      things other than the service, which may understate or overstate what a cut does to those lines.
    - **No second-round effects.** Drug resistance, outbreaks (for example measles), health-worker layoffs and supply
      chain breakdowns are not modelled.
    - **No re-allocation by other donors** beyond the government response.
    - **Post-2023 aid is not observed by recipient.** Neither source has a 2024-2025 country split for these flows,
      so the model's baseline is 2023, and aid already lost after 2023 is counted as part of the 2026-2030 cuts.
    - **Inputs come from different years** and are applied to 2026-2030 without projection (see *Data Years*): aid is
      2023, coverage is mostly 2024-2025, government health spending is 2023 (death-rate trends are the exception:
      *Already-changing death rates*).
    - **Malaria coverage is modelled.** Treatment, bednet and spraying coverage are Malaria Atlas Project 2025
      estimates (MAP's 2025 values repeat 2024 for treatment and bednets). Outside MAP's bednet countries, surveys
      from 2015 on or a default are used and flagged with the source and year next to each value.
    - **Program-area tags are partial**, so unspecified HIV and malaria money is split by purpose with the country's
      Global Fund grant mix (an assumption that unclassified donor money looks like the Global Fund's); TB uses all
      TB money.
    - **Announced cuts are partly predicted.** Where no published figure exists, a flow follows its donor's OECD
      total-aid outlook (Step 1); the *Aid lost each year* chart separates known from predicted.
    - **One TB response curve for all countries.** It is fitted to the LSHTM study's regional and income-group
      results and fits the European and Eastern Mediterranean regions less well (Step 4).
    - **The regressions are associations, not causes.** Aid goes where deaths are high, which can hide or reverse a
      protective effect.
    - **Treat results as scenario estimates, not forecasts.**
    """)

# =========================================================================== #
# PARAMETERS
# =========================================================================== #
with tabs[5]:
    th.section_header("tune", "Every Model Parameter", rule=False)
    md(f"""
    Parameters with low < high are drawn from a triangular distribution (low, central, high); those with low = high
    are fixed. **Status:** *sourced* = published value; *assumption* = no single published source; *legacy* or
    *switch* = used only by a sensitivity switch that is off by default. **Editable:** the {len(ms.editable_keys(PRM))}
    parameters that can be changed under Advanced on the Dashboard; all others are fixed at these values.
    """)
    params = PRM.reset_index()
    params.insert(params.columns.get_loc("status") + 1, "editable",
                  params["param"].map(lambda k: "Yes" if k in ms.editable_keys(PRM) else ""))
    legacy_only = {"tb_secondary", "imm_deaths_per_child_ref", "imm_u5_share", "art_transmission"}   # legacy rules only
    params["status"] = params.apply(lambda r: "switch" if r["unit"] == "switch" else
                                    "legacy" if r["param"] in legacy_only else r["status"], axis=1)
    st.table(params.rename(columns={c: title_case(c.replace("_", " ")) for c in params.columns}).set_index("Param"))
    th.section_header("functions", "Regression Estimates")
    rows = []
    v = REG["fiscal_replacement"]                      # the only regression that enters the model
    for x in v["x"]:
        rows.append({"Term": x, "Coefficient": f"{v['coef'][x]:+.3f}", "Standard Error": f"{v['se'][x]:.3f}"})
    md(f"""
    **Fiscal replacement** (Step 2): outcome `{v['y']}` (yearly change in domestic government health spending per
    person); {v['n_countries']} countries, {v['years'][0]}-{v['years'][1]}, {v['n_obs']:,} country-years, within
    R² {v['r2_within']:.3f}. Data: WHO GHED (GGHE-D, external health spending EXT and GDP per person, constant 2023
    US$; `model_data/panel_ghed.csv`). θ = -(b_fall + b_fall,lag) = {TH_C:+.2f} (95% CI {TH_LO:+.2f} to {TH_HI:+.2f}).
    """)
    st.table(pd.DataFrame(rows).set_index("Term"))
    md("Two-way (country and year) fixed effects by iterative demeaning, standard errors clustered by country; the "
       "95% CI of θ uses the full clustered variance-covariance matrix of the two fall coefficients.")
