# Dashboard Audit: 2 December 2026

Status: COMPLETE. Phases: [x] Setup [x] 1 Model map [x] 2 Logic/math [x] 3 Visual/text [x] 4 Final verification

Setup record:
- Safety tags pushed: `pre-audit-main-20261202` (f100383, main after PR #9) and `pre-audit-coverage-20261202`
  (d29ccb1, coverage-not-deaths).
- Worktrees: coverage-not-deaths in `capstone-final/`, main in `capstone-main/`.
- `git diff main...coverage-not-deaths`: one commit (d29ccb1, "Dashboard tab: coverage instead of deaths"), touching
  `model_section.py`, `views/4_Methods.py`, `tests/test_announcement.py` and `tests/test_merge_deaths.py`.

## Summary
- **The model is sound.** An independent recompute written from the spec and raw data (no app code) matches the app on all 1,016 cells tested; 701 invariant checks (no cut = baseline, monotonic, 0-100% coverage, totals add up, no NaN) pass for all 71 countries on both data sources; a 5,600-row sweep under extreme settings found no errors. No calculation bug was found; results did not move.
- **Fixed (12 items):** a yellow Streamlit warning box that appeared on the projected Dashboard (plus 8 more widgets with the same latent bug); "funding gap" wording and a death-risk tooltip removed from the main slide (coverage branch only); takeaway chart titles, "$" on money axes, source lines with units, consistent number formats, a Custom donor table whose values were cut off at laptop/projector widths, a pandas warning, and inaccurate labels ("fastest sustained rise", "no published source").
- **Most important decisions for you:** D1 the deck's "reallocation prevents 38-48% of coverage loss" is not what the model gives (by disease: HIV, malaria, vaccines improve, TB gets much worse); D2 the US decline is one projection, not a range; D3 how the average coverage drop weights services (Cambodia ranks #1); D5 out-of-pocket / financial protection is context only, not modelled (debt servicing is wired in).
- **Branches:** coverage-not-deaths is pushed with every fix. **main was NOT pushed:** GitHub rejects direct pushes ("Changes must be made through a pull request"). Every check passed on main; its 11 audited commits are saved as tag `audit-main-ready-20261202` (and in the local `capstone-main` folder). To publish: open a PR from that tag (e.g. `git push origin audit-main-ready-20261202:refs/heads/audit-main-fixes`, then PR into main). Merging redeploys the live site.
- Screenshots (before = pre-audit tag, after = final; 5 countries x 3 window sizes x default/extreme, screen by screen) are in `audit/screenshots/` on this machine only (37 MB, kept out of git).

## Model map

### Data inputs (the dashboard's runtime files; all are built offline by `prepare_model.py` and the `*_inputs.py` scripts)

| File | Source | Year | Units |
|---|---|---|---|
| `model_data/sources/oecd/dah_lines.csv` (default) / `sources/ihme/dah_lines.csv` (toggle) | OECD CRS gross health ODA (sectors 121, 122, 123, 130) + Gates grants, via the team's projection workbook `OECD_aid_cut_projections.xlsx`; IHME DAH 2026 release for the toggle | 2023 base; yearly cuts 2026-2030 | constant 2023 US$ a year (OECD constant-2024 values ÷ 1.02) |
| `model_data/sources/<src>/announcement_cuts.csv` | same workbooks, all health areas | 2023 base, 2026-2030 | thousands of 2023 US$ |
| `model_data/country_inputs.csv` (71 rows) | WHO GHO (UNAIDS/WHO HIV, TB), WHO GHED (GGHE-D, GDP per person, external shares), MAP 2025 (malaria coverage, cases), WUENIC/WDI (DTP3), UN WPP 2024 (births), IMF WEO + WDI (interest), GHCC / Value TB / Stover / PEPFAR / Optima (unit costs), Global Fund GC7 budgets (unspecified-money split) | latest year per country, mostly 2023-2025 | counts, shares (`sh_*` columns are %), 2023 US$ |
| `model_params.csv` | literature + labelled assumptions | n/a | central / low / high |
| `unit_cost_reference.csv` | ART site costs, TB costs, IRS costs | various, inflated to 2023 with CPI-U | US$ |
| `ghed_spending/<ISO3>.csv` | WHO GHED Dec 2025 | 2015-2023 shown | thousands of constant 2023 US$ |
| `macro_data/<ISO3>.csv` | IMF WEO (GDP, revenue, expenditure; constant GDP via WEO real growth) | 2000-2031 | US$ bn |
| `model_data/sources/oecd/aid_history.csv` | OECD workbook Base_Projection | 2019, 2022, 2023 | 2023 US$ |

### Calculation, inputs to coverage (docs/SPEC.md sections 2-5; t = 0..4 is 2026..2030)

1. **Cut on each aid cell** (country × donor group × channel × service line): Announced donor cuts (default) uses the
   cell's own `cut_<year>` from the workbook. Custom: cut = 1 − (1 − x)(1 − y), with x = the donor's cut (direct or via
   multilaterals) and y = the channel cut; clipped to −1..1; times the path share p_t (Sudden: 1).
2. **Gross loss** G[l,t] = Σ cells usd × cut × p_t; negative = aid rises, recorded as a gain and set to 0.
3. **Money by service line** E[l,t]: direct line money + its share of unspecified money (split by the Global Fund GC7
   module shares) + κ × HIV testing-and-care money counted toward ART; systems money (σ = 0) is not converted into
   services. Money is conserved (the rest is "non-service").
4. **Government response** B_t = min(R_t + gov_add_t, L_t): none (default) / set share θ × L_t (optionally capped at
   fiscal capacity) / gradual budget increase (points of the health share × government spending). Fiscal capacity =
   GGHE-D 2023 × max(0, g_p75 − max(g_median, 0)) × clip(1 − (interest % revenue − 10)/40, 0.25, 1). B_t is spread
   pro rata over the lines (or by deaths per dollar under "Hypothetical best case (triage)").
5. **Net loss** N[l,t] = E[l,t] − replacement[l,t].
6. **People losing a service** units[l,t] = N / unit cost, except where the lost money would buy more than the
   donor-funded pool (covered × external share): then pool × N / E_base. TB: covered × f_t, with
   f_t = clip(min(s × L_TB/B_TB, L_TB/P), 0, 1). Then × (1 − continuity) (central 0), capped at the people covered,
   floored at 0.
7. **Coverage**: covered = coverage × need; coverage drop (points) cov_drop_pp_y = units_y / need × 100 (ART: need =
   PLHIV); shown as coverage now → coverage − drop by 2030. Dashboard headline (coverage branch): average of the
   services' 2030 drops, each service weighted equally.

### User controls (Dashboard tab; defaults first)

| Control | Range / options | Default |
|---|---|---|
| Aid Data Source (all pages) | OECD, IHME | OECD |
| Country | 71 countries | Kenya |
| Donor Scenario | Announced donor cuts; Custom | Announced donor cuts |
| Custom: donor table | 14 donor groups × (bilateral & NGO, via multilaterals), −50..100% step 5 | US 100% / 100%, others 0 |
| Custom: channel cuts | Global Fund, Gavi, WHO, UNICEF, 0..100% step 5 | 0 |
| How Funding Changes (Custom) | Sudden, Linear, Front-loaded, Back-loaded, S-curve, Custom (yearly 0..100% sliders) | Sudden |
| Government Response | No government replacement; Replace a set share; Gradual budget increase | None |
| Share of Lost Aid Replaced | 0..100% step 5 | 0% (no replacement; was 25% until 2 Dec) |
| Fiscal-Space Ceiling | 75th / 90th percentile growth | 75th |
| Cap Replacement at Fiscal Space | on/off | off |
| Where Replacement Money Goes | Pro-rata; Hypothetical best case (triage) | Pro-rata |
| Gradual: extra health share per year | 0..room to 15% (Abuja), step 0.1 pts | shape Steady |
| Budget sliders (bottom) | health share 0..30%, tax 0..40% of GDP, step 0.5 | today's values |
| Compare with a second scenario | toggle; B: scenario, response, θ, allocation | off (B default: "as much as fiscal space allows", triage) |
| Advanced: model parameters | the EDITABLE_PARAMS table (central/low/high in model_params.csv) | central |

### Branch differences
coverage-not-deaths = main + one commit: the third headline card is "Average Coverage Drop" instead of "Extra Deaths";
the service table has no deaths column (its Total row shows the average coverage drop); the four death-only settings are
hidden from Advanced; table notes and Methods wording drop deaths. `SHOW_DEATHS = False` in `model_section.py` gates it.
The model code (health_model.py), data and the Reallocation tab are identical on both branches.

## Auto-fixed

| ID | File:line | What was wrong | What I changed | Applied to | Effect on outputs | Commits (coverage / main) |
|---|---|---|---|---|---|---|
| F1 | views/1_Dashboard.py:140 | pandas FutureWarning (fillna downcast) on every Dashboard load | null-safe map instead of fillna | BOTH | none (warning gone) | 823bbce / cc237ee |
| F2 | model_section.py fiscal panel; paths_ui.py:198; views/4_Methods.py | "funding gap" framing: "Can Kenya Fill the Gap?", "The Gap and the Government Response", "Gap left", "$293M gap", "Unfilled Gap / Gap Filled" | "Can Kenya Replace the Lost Aid?", "Aid Lost and the Government Response", "Not replaced", "$293M lost", "Not Fully Replaced / Fully Replaced"; Methods row to match | COVERAGE-ONLY | visual/text only | e5b1cd0 / — |
| F3 | model_section.py ART_UNIT_NOTE | tooltip on "people who stop ART" said they "face the death risk" | phrase removed | COVERAGE-ONLY | text only | e5b1cd0 / — |
| F4 | paths_ui.py:242, health_model.py docstring, views/4_Methods.py:839 | caption called the 90th percentile of single-year changes the "fastest sustained rise" | "a strong yearly rise … (90th percentile of its 2001-2023 yearly changes)" | BOTH | text only | ea1eda8 / ac235da |
| F5 | model_section.py REENGAGE_TIP | said return-to-care rate has "no published source"; model_params.csv cites indirect evidence (Kranzer 2010 et al.) | says it rests on indirect evidence, not a programme restart | BOTH (visible on main only) | text only | ea1eda8 / ac235da |
| F6 | audit/ | the Oct 2026 recompute was written for a superseded model | archived; new independent recompute, invariant tests, all-country loop, live app check | BOTH | none (tooling) | b5e2a34, 88ef59b, 397f06f / c3ad0bb, 71703b8, 25898d0 |
| F7 | views/1_Dashboard.py:365, :676; model_section.py Scenario B, m_theta, m_cap, m_compare, channel sliders | yellow Streamlit warning box on the projected page ("The widget with key 'c4_year_KEN' was created with a default value but also had its value set via the Session State API"), and the same latent bug on 8 other widgets after a rerun or page switch | `th.init_state()` seeds each persisted widget through session state; no competing default argument | BOTH | visual (warning box gone); values unchanged | f2c6b15 / 5a4c2b7 |
| F8 | model_section.py loss charts, coverage grid, fiscal chart | chart and section titles named the variable, not the takeaway; money axes had no currency ("100M"); fiscal bar printed its total twice | "Aid Lost per Year: Most From HIV", "Who Cuts the Most: US · Bilateral", "Service Coverage, Year by Year: Largest Drop in Mother-to-Child Transmission (−32 pts by 2030)"; "$" tick prefix; inside label only when part is replaced | BOTH (main keeps its "gap" wording; conflict resolved by hand) | visual only | fc61f55 / 6f41aeb |
| F9 | model_section.py `num` | millions always had 2 decimals ("10.10M") while thousands use 3 significant figures ("158K") | 3 significant figures throughout (1.65M, 10.1M, 158M) | BOTH | display only (e.g. DRC "10.10M" -> "10.1M") | 2517064 / 992c9c0 |
| F10 | model_section.py Custom donor table | in its third-width column the cut values were scrolled out of view at 1280-1920 px | short headers ("Direct", "Multi", with tooltips) and fixed widths; all three columns visible | BOTH | visual only | fc84566 / cdbf22f |
| F11 | docs/SPEC.md:107; health_model.py FALLBACK_MORTALITY_TREND comment | SPEC's CPI-U list omitted 2010 and 2017 (used for IRS costs); comment said "%/yr" for a share | completed / corrected | BOTH | none | 40d2481 / 72393c3 |
| F12 | model_section.py known-vs-predicted chart, money-lost charts, fiscal pill | two charts had no source line or units; "Government Health Spending (2023)" vs "…, 2023" elsewhere | source lines with "constant 2023 US$"; label made consistent | BOTH | visual only | 5d1fbf1 / 3ac641a |

## Needs Nick's decision

### D1: The deck's "reallocation prevents 38-48% of coverage loss" is not what the current model gives
- Where: slides 6, 23, 31 of the WHO deck; Reallocation tab (`views/5_Allocation.py`), which still reports deaths and lives saved (kept on purpose, per Nick on 2 Dec).
- Issue: on OECD data (team plan, reallocation alone, no new money) the equal-weight average coverage loss across the 8 services rises from 3.2 to 3.7 points (TB treatment 6.1 -> 15.6 points lost); pooled over everyone in need it falls 72% (0.68 -> 0.19 points, mostly bednets); by disease, HIV, malaria and vaccines improve and TB gets much worse. No measure gives 38% or 48%.
- Why it matters: WHO asked for coverage, not lives; the deck's coverage percentages will be checked against the dashboard.
- Options: A) re-state the slides by disease ("HIV 6.3 -> 2.7 pts, malaria 0.9 -> 0.2, vaccines 1.5 -> 0.9, TB 4.3 -> 11.2") / B) quote the pooled figure (-72%) with its definition / C) keep the slides and say they come from the earlier v7 analysis.
- Recommendation: A; it is accurate and the TB trade-off is the kind of nuance WHO economists respect.
- Suggested branches: COVERAGE-ONLY (deck + Reallocation tab text, if it is switched to coverage later)
- DECISION: ____
- BRANCHES: ____

### D2: US aid decline is a single projection, not a range of scenarios
- Where: Donor Scenario "Announced donor cuts" (`scenarios.py` PRESETS, the workbook rules); Dashboard headline.
- Issue: the dashboard offers one announced projection (e.g. US bilateral aid in countries without an MOU keeps 25%) plus Custom. The wording is conditional ("If donors cut aid as announced, Kenya would lose ..."), but there is no low/high US path, although slide 7 says the total cut ranges 24-44% depending on disbursement.
- Why it matters: WHO asked for the US decline to be shown as uncertain scenarios, not a fixed sunset.
- Options: A) add US low / central / high presets (e.g. US keeps 50% / 25% / 0% outside MOUs) / B) keep one preset but add a one-line note under the headline that it is the central projection and give the 24-44% range / C) no change.
- Recommendation: B for Thursday (text only, no model change); A afterwards.
- Suggested branches: BOTH
- DECISION: B (implemented, see Implemented)
- BRANCHES: ____

### D3: How the "Average Coverage Drop" headline weights services
- Where: `model_section.py` `coverage_summary` (headline card 3 and the table's Total row), coverage branch only.
- Issue: each service counts equally, so a tiny service can dominate. Cambodia ranks #1 of 71 (18.6 points) with aid only 8% of government health spending, because malaria treatment (765 cases) loses 46 points and PMTCT 38 points. Across all countries the average still tracks aid dependence (rank correlation 0.63 with aid / GGHE-D for the dashboard's measure; see the correlation note under Checked and OK).
- Why it matters: a WHO economist comparing countries will ask why Cambodia looks worst.
- Options: A) keep equal weights (as slide 23 does) / B) weight by people in need (bednets dominate; drops look small) / C) show the largest service drop as the headline and the average underneath / D) average by disease first (HIV, TB, malaria, vaccines), then across diseases.
- Recommendation: D; it matches the "differs across diseases" message and stops 3 malaria lines outweighing 1 vaccine line.
- Suggested branches: COVERAGE-ONLY
- DECISION: D (implemented, see Implemented)
- BRANCHES: ____

### D4: HIV prevention row reports infections averted (an outcome beyond coverage)
- Where: "What Each Service Loses" table, HIV Prevention row ("$8K per infection averted", "1.7K" a year).
- Issue: every other row stops at coverage; this row's unit is infections averted, an epidemiological endpoint. It has no coverage measure ("No Single Target Group").
- Options: A) keep / B) keep the money columns and show "Not Modelled" for people and coverage / C) drop the row into Other Aid.
- Recommendation: B; keeps the money reconciling and the endpoint at coverage.
- Suggested branches: COVERAGE-ONLY
- DECISION: B (implemented, see Implemented)
- BRANCHES: ____

### D5: Financial protection (out-of-pocket spending) is shown but not modelled
- Where: Dashboard "Money Spent on Health" chart (GHED out-of-pocket share, 2015-2023); the model (`health_model.py`) has no OOP or catastrophic-spending step.
- Issue: WHO asked for financial protection in the model. Today OOP is context only; a cut never moves OOP. Debt servicing IS wired in: interest as % of revenue (World Bank WDI / IMF WEO) scales fiscal capacity through the debt-stress factor (see D6).
- Options: A) say clearly on the slide that OOP is context, not modelled / B) add a simple OOP pass-through (share of lost services people pay for themselves) as a labelled assumption / C) add a GHED-based catastrophic-spending indicator per country (context).
- Recommendation: A now; C after Thursday.
- Suggested branches: BOTH
- DECISION: A (implemented, see Implemented)
- BRANCHES: ____

### D6: Debt-stress thresholds (10% / 40% of revenue, floor 0.25) have no source
- Where: `health_model.py:520` `fiscal_space`; also stated in the fiscal panel tooltip.
- Issue: labelled assumptions (SPEC and DATA_SOURCES already say "unsourced"); they change fiscal capacity in about 38 countries. Only matters for the optional "cap at fiscal space" / fiscal-space ceiling settings, not default results.
- Options: A) keep, label as assumption / B) anchor to the IMF-World Bank LIC-DSF interest-to-revenue benchmarks / C) drop the factor.
- Recommendation: A for Thursday, B later.
- Suggested branches: BOTH
- DECISION: A (implemented, see Implemented)
- BRANCHES: ____

### D7: Where IHME is still used
- Where: (1) the Aid Data Source toggle (OECD default; IHME optional, every page); (2) the split of OECD disease money into service lines (ART vs PMTCT vs prevention, etc.) uses the IHME programme-area mix, because OECD has no programme detail (`announcement_model/workbook_inputs.py`); (3) the hidden Validation page regressions; (4) the Gavi shortfall slider note ("US$2.06B in IHME's data", preset not offered in the UI); (5) the GBD-2019 HIV death share (Validation only); (6) the legacy test inputs (`model_data/dah_lines.csv`). Spending, growth, GDP, health share and the replacement regression no longer use IHME.
- Options: A) keep the toggle / B) hide the IHME toggle for the WHO presentation (one line in `app.py`) / C) also replace the programme-mix split with Global Fund GC7 module shares.
- Recommendation: B for the presentation; C later.
- Suggested branches: BOTH
- DECISION: B (implemented, see Implemented)
- BRANCHES: ____

### D8: Panama's ART cost uses the old fallback rule
- Where: `model_data/country_inputs.csv` (PAN has no `art_cost_full` or `art_site_cost`); `health_model.unit_costs`.
- Issue: Panama was added after the ART cost build, so its cost per patient-year is the legacy ARVs + income-scaled non-ARV x markup (about US$360), not the GHCC / observed / PEPFAR rule used for the other 70 countries.
- Options: A) rerun `batch34_inputs.py --art` (and the PEPFAR floor) for Panama / B) keep and note it.
- Recommendation: A (changes Panama's HIV numbers only).
- Suggested branches: BOTH
- DECISION: A (implemented, see Implemented)
- BRANCHES: ____

### D9: Defaults with no stated source
- Where: "Share of Lost Aid Replaced" default 25% (`model_section.py:687`), gradual increase default 0.5 points a year (`paths_ui.py:27`), dose-response chart's 100 draws vs 400 elsewhere (`model_section.py:142`).
- Options: A) keep and say "illustrative default" in the tooltip / B) tie 25% to the historical replacement estimate (corrected: θ = −0.30 from the GHED regression, i.e. governments did not replace falling aid, so it cannot anchor 25%).
- Recommendation: A.
- Suggested branches: BOTH
- DECISION: A (implemented, see Implemented)
- BRANCHES: ____
- UPDATE (2 Dec, Nick): the replacement default is now **0%** (no replacement), not an illustrative 25%. The slider tooltip reads: "Default: no replacement. Historically, governments have not replaced lost aid (−0.30 per $1 lost, GHED regression). Move the slider to test a policy response." The 0.5 pt/yr gradual default stays (still labelled illustrative).

### D10: Disease colours are reused for other meanings
- Where: "Money Spent on Health" (External = HIV rose, Government = TB purple, Prepaid private = malaria blue, Out-of-pocket = vaccine teal); "Health Aid by Funder" (US = TB purple, Gates = vaccine teal, France = HIV rose, UK = malaria blue).
- Issue: each disease has one colour everywhere (checked; colourblind-safe: min ΔE 14-16 under protan/deutan/tritan simulation), but the same four colours mean other things on the spending and funder charts, which can mislead on a projector.
- Options: A) keep / B) give financing sources and funders a neutral palette (greys and the brand purple) so the four disease colours mean diseases only.
- Recommendation: B.
- Suggested branches: BOTH
- DECISION: B, implemented then reverted on 2 Dec at Nick's request (R3)
- BRANCHES: ____

### D11: Making "coverage change differs across countries and diseases" obvious on the main slide
- Where: Dashboard tab, between the headline cards and the scenario box.
- Issue: the country view shows coverage by service (grid sorted by drop) and the takeaway heading now names the largest drop, but there is no single picture comparing diseases, and no cross-country comparison on the main slide (it is on the All Countries page).
- Options: A) leave as is / B) add one compact chart under the headline cards: coverage drop by 2030 for HIV, TB, malaria, vaccines in this country, next to the median of all 71 countries / C) move a small "where this country ranks" strip (its average drop vs the 71) into the header.
- Recommendation: B; one chart answers both comparisons at a glance.
- Suggested branches: COVERAGE-ONLY
- DECISION: B (implemented, see Implemented)
- BRANCHES: ____

## Implemented (2 Dec 2026, Nick's decisions on D2-D11)

One commit per decision on coverage-not-deaths; BOTH items cherry-picked with -x onto local main (not pushed; Nick pushes
main). D6 and D7 conflicted on main only because main keeps its "gap" wording and has no coverage-only switches; resolved
by hand keeping main's wording. Re-verified on both branches after all changes: 459 tests, 701 invariants, recompute 0
mismatches on 1,016 cells, all-country loop 0 errors (5,600 rows), live app clean.

| ID | Option | Branches | What changed | Effect on outputs | Commit (coverage / main) |
|---|---|---|---|---|---|
| D2 | B | BOTH | One line under the Announced donor cuts headline: "Central projection." plus the 2030 range if US bilateral and NGO aid outside a signed MOU kept 50% or nothing instead of 25%. Computed from the workbook cells: the cells carrying the predicted US cut (a flat 75%) get 50% / 100%, every other cell keeps its announced cut (a pure Custom run would have dropped every other donor's announced cuts). Countries with a signed MOU say the US part has no range. No new presets. | Text only. Haiti 2030: $91M central, $64M-$118M; Benin $39M, $33M-$45M; Kenya, Malawi, Nigeria, DRC: signed MOU, no range | 24acb11 / 8ef8b74 |
| D3 | D | COVERAGE-ONLY | Average Coverage Drop (headline card and table Total row): services averaged within each disease, then the four diseases equally; card note "4 diseases weighted equally", tooltip, table note, Methods row updated. | Default OECD scenario: Cambodia stays #1 (18.6 -> 17.5 pts; its TB treatment -25, PMTCT -38 on 555 pregnancies and malaria treatment -46 on 765 cases are all large); rank correlation with aid / GGHE-D 0.59 -> 0.63. Top 10 before: Cambodia, Lesotho, Zimbabwe, Laos, Uganda, Rwanda, Tanzania, Kenya, Malawi, Eswatini; after: Cambodia, Lesotho, Zimbabwe, Tanzania, Uganda, Laos, Kenya, Rwanda, Eswatini, Malawi. Kenya 11.6 -> 11.8 | 5f8f9a2 / — |
| D4 | B | COVERAGE-ONLY | HIV Prevention row keeps Donor Aid Now and Aid Lost; cost, people and coverage show Not Modelled. "Infections averted" removed from the table note, the comparison-mode and All Countries tooltips; the prevention-cost setting (cpia_ref, affects infections only) hidden from Advanced. | Display only; totals unchanged and still reconcile (Kenya $471.4M / $122.5M / 1.65M people) | 70c9704 / — |
| D5 | A | BOTH | Note under Money Spent on Health: "Out-of-pocket spending is shown for context; the model does not change it." | Text only | 8bb5517 / 3325bde |
| D6 | A | BOTH | Debt-stress thresholds labelled "assumption" in the fiscal panel tooltip, EXPLAINER and DATA_SOURCES (Methods and SPEC already said so). | Text only | 9ff4f77 / 8a754c9 |
| D7 | B | BOTH | IHME toggle hidden (`SHOW_SOURCE_TOGGLE = False` in app.py; the page shows "Aid data: OECD"); "Service split uses IHME programme-area shares; OECD lacks programme detail." under the coverage grid, the service table, the new disease chart (coverage only) and the Reallocation services table; Channel Settings help no longer names IHME. | No number changes (OECD was already the default) | d168810 / d5db626 |
| D8 | A | BOTH | Panama added to the ART cost evidence tables (`audit/batch34_art_costs.py` and `audit/batch4b_art_check.py` now cover every dashboard country), then `batch34_inputs.py --art`, the Batch 4b rebuild and `--art-pepfar` (PEPFAR floor does not bind). Raw GHCC / Value TB / Stover / UNAIDS files were linked read-only from `capstone_nick/datasets` for the run, then unlinked. OECD precomputed results rebuilt. | Panama ART cost $373 -> $400 per patient-year (GHCC-based $400 x AMR observed/GHCC ratio, gated); ART coverage drop by 2030 6.8 -> 6.3 pts (people stopping ART 2,128 -> 1,984 a year); PMTCT unchanged. Only Panama's rows changed in country_inputs.csv (8 ART columns) and in every OECD results file; the other 70 countries are identical | 71f4778 / b5070b8 |
| D9 | A, then 0% default | BOTH | Tooltips: the Extra Health Share sliders say "Illustrative default: +0.5 points ... a year" (unchanged). The "Share of Lost Aid Replaced" sliders (A and B) first said "Illustrative default: 25%"; superseded on 2 Dec by a **0% default** (row R1 below) with the tooltip "Default: no replacement. Historically, governments have not replaced lost aid (−0.30 per $1 lost, GHED regression). Move the slider to test a policy response." The historical estimate is −0.30 per $1 lost (95% CI −0.51 to −0.09), read from the regression. Draw counts untouched. | Text only | 9f2429c / 093f508 |
| D10 | B | BOTH | Funders (funder chart, who-cuts chart, phase-out lines) and financing sources (spending chart) use greys plus the brand's dark purple (#3E2466, for the US / external funding; the lighter brand purple #63458A was too close to TB). Disease colours now mean diseases only. Colourblind recheck (protan / deutan / tritan simulation): spending min ΔE 11.9; dark purple vs TB purple ≥ 16.9; adjacent funder greys ≥ 6.6 (greys separate by lightness only; every funder is labelled directly). | Visual only | 94ba9cb / 9e4378d |
| D11 | B | COVERAGE-ONLY | Compact chart under the headline cards: coverage drop by 2030 for HIV, TB, malaria and vaccines in the country (disease colour) next to the median of all 71 countries (same colour, lighter), same donor scenario, funding path and government response (the country-specific gradual budget increase is not applied to the median; the note says so). Disease values use the D3 averaging. Checked at 1920x1080 and 1366x768: no overlap. First load computes the 71 countries (about 2 s), then cached. | New chart; e.g. Kenya HIV -27 pts vs median -11, TB -14 vs -6.2 | 207e4df / — |
| — | — | BOTH | Audit outputs refreshed after D8 (Panama rows only) | none beyond D8 | df47a0e / 3b8286a |
| R1 | Nick, 2 Dec | BOTH | "Share of Lost Aid Replaced" default 25% -> **0%** (A and B sliders, session-state defaults); D9 "illustrative default" wording removed from that slider; a 0% set share is labelled "No Government Replacement" (scenario label, kicker, phrases) and the Aid Lost tooltip no longer says "the government replaces $0"; Methods and EXPLAINER say default 0% (EXPLAINER also corrected: Cap Replacement at Fiscal Space defaults off). Presets, precomputed files and tests already used no replacement (the tests' `custom25` cases test a 25% response on purpose and are unchanged). | Default view unchanged (its response was already No Government Replacement): Kenya $122.5M / 1.65M / −12 pts, Haiti $60.2M / 206K / −11, Cambodia $22.5M / 503K / −18, Uganda $171.8M / 8.61M / −13; top 10 unchanged. Choosing "Replace a set share" now starts at no replacement instead of 25% (e.g. Kenya −8.9 -> −12 pts, Uganda −9.5 -> −13 pts until the slider is moved) | 5f4d444 / 6e8588a |
| R2 | Nick, 2 Dec | BOTH | "Where the Aid Is Spent" uses IHME 2015-2023 for this chart only (OECD splits aid by health area for 2023 alone; WHO GHED disease accounts cover about half the countries, mostly 2016-2019, in national currency), with its own source line; every other aid chart stays OECD | Chart shows 2015-2023 again; no model output changes | 27fa636 / 6365bf8 |
| R3 | Nick, 2 Dec | BOTH | D10 reverted: funders, financing sources and phase-out lines are back to their original colours | Visual only | 3d7d4b8 / 5dfe4d1 |
| R4 | Nick, 2 Dec | COVERAGE-ONLY | D11 chart moved from under the headline cards to below the service coverage charts | Visual only | 3eade15 / — |

Screenshots retaken after D2-D11 (audit/screenshots/after: 5 countries x 3 sizes x default/extreme, 30/30 clean; main_after: 3 countries x 2 sizes x default/extreme, 12/12 clean). Residual noted, not changed: the "Aid lost each year" chart still colours "Predicted MOU cut" in the malaria blue (it shows cut types, outside D10's funders / financing sources scope).

Remaining "IHME" text on the coverage-not-deaths Dashboard: only the required service-split source line (D7). No "lives", "deaths", "mortality", "averted", "saved" or "funding gap" in any rendered state checked (default, set share, gradual, comparison, Custom; Kenya and Haiti).

## GHED 2024 (7 Dec 2026, Nick's decision)
- WHO GHED December 2026 update (`GHED_data_2026-12-01.xlsx`, data to 2024) replaces the December 2025 update. Government
  health spending, health's share of government spending, GDP per person and the Money Spent on Health chart now use
  2024 (all 71 model countries have 2024); growth rates and the fiscal regression run to 2024.
- **Dollars stay constant 2023 US$.** GHED now publishes constant 2024 US$ (2024 exchange rates); `ghed_inputs.py`
  converts with each country's 2023 ratio of current to constant-2024 US$ (exact: one factor per country for every
  series). IMF revenue and GDP stay 2023 (`hm.BASE_YEAR`), so the fiscal panel shows 2024 health spending beside 2023
  revenue; its health % of GDP is now GHED's own same-year ratio.
- **Fiscal regression**: theta -0.19 (95% CI -0.42 to +0.05), 96 countries 2002-2024 (was -0.30, CI -0.51 to -0.09,
  97 countries 2002-2023). Revisions to past years alone give -0.25; adding 2024 gives -0.19. Mexico drops out. The CI
  now includes zero; the default (no replacement) and the wording "on average did not increase" still hold. Slides
  that quote theta need -0.19.
- Results with no government response are unchanged (snapshot diff); only fiscal capacity, the fiscal panel and runs
  with a government response move. Disease-level GHED (donor shares) still uses the December 2025 extract.

## Checked and OK
- **Independent recompute** (`audit/recompute.py`, no app imports, from SPEC sections 2-5 and the raw CSVs): matches the app on all 1,016 cells (8 countries from Malawi to Iraq x no cut / announced / announced + 25% replacement / severe x 8 services x people lost, coverage drop mean and 2030, money lost). Two first-run mismatches were in my script (scenario definition; Panama's fallback ART cost), not the app.
- **Invariants** (`audit/test_invariants.py`, 701 checks, 71 countries x both sources): no cut = baseline; bigger cuts never lose less; replacement never raises losses; coverage within 0-100%; totals = sum of parts (base, gross, replaced, net, per disease, 5-year = sum of years); no NaN / inf.
- **All-country loop** (`audit/all_country_loop.py`, 5,600 rows: 71 countries x 2 sources x 5 settings incl. every donor and channel cut 100%, full replacement, triage, back-loaded): 0 errors, 0 NaN, 0 coverage outside 0-100%, no service losing more people than its lost money buys. Drops above 50 points only under extreme cuts, plus Haiti ART under the default (see risks).
- **Sense of the rankings**: average coverage drop rises with aid dependence (rank correlation **0.63** with aid / GGHE-D; see the correlation note below); median drop low-income 8.2 points, lower-middle 5.8, upper-middle 3.5; HIV services fall most (median 11.6 points), then TB (5.2), vaccines (2.2), malaria (0.4).
- **Correlation note (2 Dec):** the three figures reported (0.66 in the audit, 0.59 before D3, 0.63 after) differ by
  method, not by year, denominator or country set. All use the default OECD scenario, coverage drops by 2030, the same 71
  countries and the same denominator (2023 HIV / TB / malaria / vaccine aid in the dashboard's aid lines ÷ GGHE-D 2023).
  0.666 averaged every service with a coverage measure, including services where the country gets no aid (drop 0; 19
  countries have such services); the Dashboard averages only the services in its table (those with aid): 0.587 with
  services weighted equally, **0.635 with D3's by-disease average, the current headline measure** (unchanged by the 0%
  replacement default, since the default view replaces nothing). With all health aid as the denominator it is 0.54.
- **Units and years**: all money constant 2023 US$ (OECD constant-2024 values ÷ 1.02; GHED constant 2023; WEO real growth for GDP); MOU amounts nominal but used only as ratios; coverage drop = people lost ÷ people in need (ART: ÷ PLHIV) in points, not percent.
- **Debt servicing is wired in**: interest as % of revenue (more recent of World Bank WDI and IMF WEO) sets the debt-stress factor in fiscal capacity, shown in the fiscal panel tooltip (thresholds: D6).
- **Text claims recomputed**: OECD scope "93%" (93.0%), IHME "89%" (88.8%), 400 draws, malaria trend clip ±5%, regression years, OECD years 2019/2022/2023, workbook settings (US keeps 25% outside MOUs; Gates +2.9% a year).
- **Disease colours**: one definition (`theme.DISEASE_COLORS`) used by every chart; distinguishable under simulated protan / deutan / tritan vision (min ΔE 14-16).
- **Headline wording is conditional** ("If donors cut aid as announced, Kenya would lose ...").
- **Live app**: loads with no exception, error box, warning box, console error or server warning for every country tried (Kenya, Malawi, DRC, Iraq, Haiti, Panama), default and extreme, at 1920x1080, 1366x768, 1280x720, on both branches.

## Remaining risks / open questions
- **Haiti**: ART coverage 85% -> 32% by 2030 under the default announced cuts (US funds most HIV treatment there). Direction is plausible; be ready to explain that people losing ART are full-cost equivalents of the lost money, not a headcount at donor sites.
- **Cambodia** looks worst on the equal-weight average because of tiny malaria caseloads (765 cases) - see D3.
- **No coping in the central case**: continuity = 0 (range 0-30%), so central coverage losses are an upper-end estimate; aid increases are not modelled as gains.
- **Systems money does not cut services** (σ = 0): lowers losses where much aid is health-systems money; a WHO health-systems audience may challenge this either way.
- **OECD constant-2024 to 2023 dollars** uses one factor (÷ 1.02) for all donors.
- **Reallocation tab** still reports deaths and lives saved on both branches (kept on purpose); its "cost per life" protection factor is a mortality-based ranking even when the outputs are shown as coverage.
- **State of main (report only)**: main still shows deaths on the Dashboard tab (third headline card "Extra Deaths", the table's "Extra Deaths, 2026-2030 Total" column, death-only settings in Advanced, the "death risk" ART tooltip), "funding gap" wording in the fiscal panel, lives saved / cost per life on the Reallocation tab, and the deaths step on Methods.
