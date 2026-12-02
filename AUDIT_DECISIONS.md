# Dashboard Audit: 2 December 2026

Status: IN PROGRESS. Phases: [x] Setup [x] 1 Model map [x] 2 Logic/math [ ] 3 Visual/text [ ] 4 Final verification

Setup record:
- Safety tags pushed: `pre-audit-main-20261202` (f100383, main after PR #9) and `pre-audit-coverage-20261202`
  (d29ccb1, coverage-not-deaths).
- Worktrees: coverage-not-deaths in `capstone-final/`, main in `capstone-main/`.
- `git diff main...coverage-not-deaths`: one commit (d29ccb1, "Dashboard tab: coverage instead of deaths"), touching
  `model_section.py`, `views/4_Methods.py`, `tests/test_announcement.py` and `tests/test_merge_deaths.py`.

## Summary
(written at the end)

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
| Share of Lost Aid Replaced | 0..100% step 5 | 25% |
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

## Needs Nick's decision

## Checked and OK

## Remaining risks / open questions
