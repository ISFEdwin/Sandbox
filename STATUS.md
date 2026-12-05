# STATUS

**As of 24 Nov 2026.** Branch `main`, at `40b7d3f` (`Fix the three faults that only appear on Linux hosting.`), level with
`origin/main`. The comparison build is §9 (18 Nov), the government-criteria fit is §10 (23 Nov), and the public deployment is
§11 (24 Nov). The measurements in §2.1 were taken at `07a4d98` on 14 Nov and have not been re-run in full; `pytest -q` was
run again on 24 Nov during the deployment work and gave 303 passed, with the CI-style loop not re-run (§11.3). Later findings
are collected in §9–§11 rather than scattered through the earlier text.

What this file is: the measured state of the project — what runs today, what the chosen product is, and
which of those requirements exist. It is not a roadmap (see [TODO.md](TODO.md)) and not a pitch (see the deck).

**Main edges (ground truth, 23 Nov 2026).** The product is a broad-brush comparison tool. These five edges are the ones the demo and the next deck lead with. Deck v2 and the opening of [PLAN.md](PLAN.md) still lead with a coordination register; they are behind this section until revised.

| Edge | What it is | Where it stands |
|---|---|---|
| **1. Comparison across separate axes** | Two schemes, read side by side, each axis in its own units: drainage deficit and flood extent, surface heat, tide, greenery and impervious share, wind channel. No combined score and no pass/fail. | **On screen.** `POST /scenes/{id}/compare-schemes` scores A and B against one baseline and storm; `ComparisonPanel` prints A / B / B−A for seven rows and returns `combinedScore: null`. `/scenario/compare` still ranks whole scenarios separately. |
| **2. A shared picture follows from holding the schemes** | The schemes already on the table sit in one model, so the comparison is also what each project assumed about the others. The dated register is that side effect. It is not the product the demo opens on. | Toggles, swap and compare run today. Declarations, versions, roles and tenancy do not, and they are downstream of the comparison. |
| **3. Natural-language intervention** | A sentence such as "add a retention pond in the north" becomes a draft on the map. The site is chosen from the terrain, land cover and flood grid; the model cannot invent coordinates. The user confirms before the comparison scores it. A height or density request goes to the massing tool with an explicit scope. | **Built.** Routing is `app/agent/intent.py` (the model can raise a turn to an intervention and cannot lower one). Placement is `app/services/ai_plan.py`. Drafts stay drafts until confirm. |
| **4. Wind channel as a comparison axis** | The channel is drawn so a toggled scheme can be read against it. The default comparison row is the NE first-obstruction reading. The inflow is the Planning Department site-wind table, cited. With the 2.5D massing on, the drawing is a coarse OpenFOAM solve around those extruded footprints: an 8 m mesh, fifteen 8 m layers, about 400 threads for a bearing, seeded from 4 m up. The least-cost corridor remains the fallback, and it is what the textured 3D view draws. Neither drawing is a velocity ratio or a pass/fail. | **Solved, off the request path.** `scripts/openfoam_channel/run_channel.py` runs `simpleFoam` (k-epsilon) in the image `opencfd/openfoam-run:2512` (GPL-3.0). The Foundation tree is cited and not vendored. Obstacles are the 2.5D footprints: each building's surveyed ring and height rasterised at 8 m, with a cell solid only when its centre or a majority of probes falls inside the ring. The inlet, 2.922 m/s, is the PlanD annual 500 m NE bin midpoint (6.9095 m/s, cell 3463) times (10/500)^0.22; PlanD does not publish that 10 m speed. Sidecar `data/openfoam/channel_sidecar.json` is SOLVED, 26 Nov 2026. The compass selects the from-bearing (16 PlanD directions) and the season and height table. Each bearing is solved at its annual 500 m inlet; another table scales those speeds by the inlet ratio. The comparison row is still the geometric corridor. `POST /ventilation/diagnostic` stays a shelter index. The window also touches cells 3462, 3559 and 3560. Their annual 500 m roses are area-weighted in `hsk_site_wind_window.json`; `directionWeights=window` selects the headline from that merge (E on the committed tables) and does not enter the cell cost. The default corridor weight is still the AVRG73 combined 40.8% fact. The comparison board names the existing envelopes and the planned catalog (`GET /scenes/{id}/data-collection`, Guidance Note 6/2023 §21) and prints a wind-channel option table. SVR and LVR stay empty. The coarse solve is still not re-run per scheme. |
| **5. Screening, labelled** | Every figure says what was assumed and what is unknown. The engine is arithmetic on the schemes it was given. | The parameter card and the grounded chat do this today. |

---

## 1. Where the project stands

| | |
|---|---|
| **Stage** | Hack4SDG prototype complete; the comparison runs; the shared record around it does not |
| **Product** | A broad-brush comparison: 3D scene, project toggles, a natural-language intervention, then two schemes side by side on seven axes, a wind corridor, a storm playhead and a labelled gauge |
| **Model chosen** | **Comparison first.** Holding the schemes in one model is what makes the comparison a shared picture. The coordination register is that consequence, not the headline |
| **Biggest gap** | The comparison drew a panel of numbers; since 28 Nov it also draws the difference on the map (land-cover heat and routed flood, §14). What is still missing is the register around it: declarations, versions, roles, tenancy, and any attribution split |
| **Biggest risk** | No written signal that a public body intends to designate it, and no paying pilot. A voluntary record has a cold-start problem |
| **Next milestone** | A real developer's scheme declared into the sandbox next to a real neighbour, then one comparison demoed end to end |
| **This week** | The engineering base is now clean: the design storm is settled and the committed artefacts agree with the ledger, the whole suite is green on a clean checkout, the attribution *definition* exists as a spec, and the coverage guard has been moved to where it belongs — the consent layer |

---

## 2. What the prototype does today (verified 14 Nov 2026)

Verified by reading the route table and services, and by running the suites.

- **Scenario simulation.** `POST /scenes/{id}/run` executes the analysis. `sandbox_model.py` is pure numpy; the engine
  runs on a laptop in under a second per the project's own measurements.
- **Toggle, swap, compare.** Planned projects are selectable from a catalog with real footprints. `/scenarios`,
  `/scenario/compare` and `/scenario/evaluate` support alternatives; a run is refused if interventions rework more than
  40% of the study area.
- **Environmental variables.** Rainfall intensity and duration, surface temperature, sea level (`/sea-level`), heat
  field (`/heat-field`), ventilation (`/ventilation`, `/ventilation/corridors`), routed and hourly drainage
  (`/drainage/routed`, `/drainage/hourly`), design metrics (`/design-metrics`).
- **Assumption transparency.** `/parameter-card` exists as both a service (`services/parameter_card.py`) and a route
  (`routers/scenes.py:637`). Every run publishes the assumptions it used, including what it does not know.
- **Storage ledger.** `/ledger` reports the storage accounting for a run — this is the shape the register needs.
- **Grounded GenAI.** The model never produces numbers. `chat_service.py` checks every number in an answer card against
  the run outputs and re-prompts once on mismatch; unmatched values are flagged. Interventions are drafted, then
  confirmed by the user before anything is computed.
- **Pinning.** `/pins` and `/pins/{feature_id}/pin` let a feature persist across runs.
- **One design storm.** 50 mm, settled today (§6). The API, the run service, the suggester, the preview, the siting
  rule and the offline raster script all read it from `app.config.DEFAULT_RAINFALL_MM`. The committed raster set is
  generated at it and `tests/test_artefact_drift.py` fails if the two ever disagree.
- **A consent layer.** `app/services/consent.py` holds the coverage thresholds and what happens at them: an
  *undeclared* feature over the cap is refused as before; a *declared* one is applied and flagged for a
  counter-signature or a joint review. The declaration objects themselves are not built (§3).

### 2.1 Measured test status (run 14 Nov 2026, `backend/.venv313`, Python 3.13.12, pydantic 2.13.5)

| | Result |
|---|---|
| `cd backend && ./.venv313/bin/python -m pytest -q` | **256 passed**, 112 warnings, 2 m 45 s |
| CI-style per-file loop (`.github/workflows/ci.yml`'s runner) | **27 suites, all pass** — the loop, not `pytest -q`, is what CI runs |
| `cd frontend && npx tsc --noEmit && npm run lint` | clean (`eslint --max-warnings 0`) |
| `cd frontend && npm test` (vitest) | **111 passed**, 11 files |
| `cd frontend && npm run build` | built |

**The CI-vs-pytest distinction, which matters.** Most of the backend suites are standalone scripts with a `_run()`
main, so `pytest` collects nothing from them; a few are pytest-style files, so `pytest` collects nothing from those.
Neither runner alone covers the suite, and the CI job says so in a comment. The number above is therefore two
numbers: **256** pytest checks and **27** CI-style suites, not "256 tests".

**Before this week's work, the same commands gave:** `pytest -q` → 247 passed; the CI-style loop → **5 suites
failing** (`test_ai_plan`, `test_building_fit`, `test_hydrology`, `test_proposal_contract`, `test_sandbox`). Two of
those five failed for a committed reason — the committed raster set was generated at 450 mm while the engine
computed at 50 mm. The other three failed only on a machine with runtime residue in the store (§2.2).

### 2.2 The suite's environment, which had to be fixed before the numbers meant anything

Two things made a developer's result differ from CI's, both now fixed:

- **The store.** The file store is a runtime store (`.gitignore` says so), but the test isolation copied the whole
  tree into the temp store — residue and all. A hand-poked staged scenario (10 unconfirmed AI drafts, 7 of them
  pinned) claimed 37% of the district as prior work, so the proposer had no free ground left to offer any kind of
  site. The copy is now pruned to the files git tracks, so the suites boot from exactly the state CI boots from.
- **The model.** `data/llm_config.json` (the operator's live model settings, written by `PUT /api/llm-config`) was
  inherited too: the `Settings` singleton is built at import time, before the redirect, so the suites ran against a
  real model while CI runs the heuristic. The model settings are reset to the `.env` baseline.

**The `.venv` trap.** `backend/.venv` was Python 3.10.9 with pydantic 2.9.2 and no pytest — off-pin, and the
environment the committed `contracts/openapi.json` was once rendered under. It was **deleted on 28 Nov 2026**. The
guards stay: `backend/conftest.py` refuses to run the suite on an environment that does not match `requirements.txt`,
and `app/export_openapi.py` refuses to render the contract off-pin, with the message naming the fix. So a stale venv
recreated at that path fails loudly instead of quietly producing a second contract.

---

## 3. What the register model requires, and what exists

The model needs the sandbox to hold a *record*, not just a *result*. Capability by capability:

| # | Register capability | Status | Basis |
|---|---|---|---|
| 1 | Simulate coordinated projects (toggle / swap / compare) | **Built** | Routes + README features |
| 2 | Publish every assumption a run used | **Built** | `/parameter-card` |
| 3 | Storage accounting per run | **Built** | `/ledger` |
| 4 | Multi-hazard layers, separate axes, no combined score | **Built (partial)** | Flood, heat, sea level, ventilation present; the wind channel adds a coarse OpenFOAM overlay on the 2.5D massing, off the request path |
| 5 | **Declared inputs, signed by the declaring party** | **Not built** | No declaration object anywhere in the schema. The *consent seam* exists (`app/services/consent.py`) and the guard now reads `params.declarationId` / `declarationStatus`, but nothing writes them yet |
| 6 | **Hash + timestamp per declaration** | **Not built** | No signing or provenance layer |
| 7 | **Versioned baseline, queryable "as at" a date** | **Not built** | Scenarios are saved, not versioned |
| 8 | **Attribution: inherited vs caused, per project** | **Defined, not built** | The *definition* now exists: `docs/ATTRIBUTION.md` (three-term decomposition, leave-one-out marginal, interaction term). The code object, endpoint and reconciliation test are not written |
| 9 | Roles: developer, QP, submission coordinator, agency | **Not built** | No authentication or authorisation layer at all |
| 10 | Joint lock-then-declare across parties | **Not built** | Single-user model throughout. The consent layer now *flags* a district-scale composition for joint review; the joint lock is not built |
| 11 | Agency review surface (comments, written direction) | **Not built** | No review workflow |
| 12 | Amendment / resubmission | **Not built** | Plans are editable; there is no submission lifecycle |
| 13 | Tiered disclosure (aggregate public, detail restricted) | **Not built** | Everything is visible to every user |
| 14 | Public read-only aggregate view | **Not built** | — |
| 15 | Multi-tenant store | **Not built** | `STORE_MODE=file` is the only working mode; `db.py` raises on `postgis` |
| 16 | Construction phasing / overlapping timelines | **Not built** | Listed as future work in the deck; projects toggle but carry no dates |

**Reading of this table:** rows 1–4, together with natural-language intervention, are the comparison product. Rows 5–15 are the shared record that appears once several parties compare inside the same model. They stay listed because the record is real work. They are not the headline, and they are not what the demo leads with.

---

## 4. Business model status

### 4.1 Decided

**The product is the comparison.** The five edges above are the ground truth. The coordination register is what that comparison becomes once the schemes in it belong to more than one party. It is one product, and the record is the consequence of holding the plans.

| Role | Party | Relationship |
|---|---|---|
| Keeper | District coordinator / project office (public sector) | Anchor customer; holds the register; liable for record integrity only |
| Licensee | Developer companies | Company licence plus per-project registration above a size threshold |
| Submitter | Consultants / QPs | Prepare and declare on the developer's behalf; not separately charged |
| Supplier | Every project in the district | Free read access to the aggregate baseline; declares its own inputs |

**Why government is the anchor rather than a customer among equals:** a private company cannot compel participation,
and the party causing downstream flood risk has no incentive to join a system that documents it. Only a convener can
write the condition.

**Liability position (decided):** the register does not certify risk. The declaring party signs its inputs; the engine
computes on those inputs and is liable for nothing because it is arithmetic; the keeper is liable only for the record's
integrity. This is what allows a public body to adopt it — it never owns a hydrology verdict.

### 4.2 Not decided, and blocking

| # | Open item | Why it blocks | Owner |
|---|---|---|---|
| B1 | Which public body, and does it intend to designate? | Everything downstream depends on it | Edwin |
| B2 | Tariff route: contracted schedule vs pass-through vs voluntary standard | Determines whether revenue is contractual or discretionary | Edwin |
| B3 | Entity: incorporate now, or run pilots as individuals? | Gates incubatee status, which gates PSTS | Edwin |
| B4 | Governance: who signs off the Code of Practice and the fee schedule | A vendor-written rulebook will not be adopted | Team |
| B5 | Attribution definition: what exactly counts as "caused" vs "inherited" | It is the claim of the shared record, which follows the comparison. The comparison itself does not wait on it | Engineering |

**B5, as of 14 Nov 2026:** a draft spec now exists — `docs/ATTRIBUTION.md` — defining the three terms, the
leave-one-out basis for "caused", the interaction term, and the axes that are *not* attributed per project. What B5
still needs is Engineering's **sign-off on four points** (§7.4), not a rewrite: the tolerance the reconciliation test
asserts, cell-ownership precedence, whether flood extent is published per project at all, and whether `n + 1` run
evaluations per attribution is affordable at the pilot's scale.

Fee levels, competitor positioning and market sizing are held in the internal planning notes, not in this repository,
because this repository is public.

---

## 5. Known constraints

| Constraint | Effect | Trigger to fix |
|---|---|---|
| `STORE_MODE=file` | Cannot serve two concurrent customers; no tenancy boundary | Before the second register participant |
| No auth layer | Cannot have roles, so cannot have declarations or review | Before the first real declaration |
| Single 43.5 ha window | Fine for a pilot, useless for a district licence | Before a second study area |
| Estimated soil/land-cover inputs | Weakens any number quoted to an authority | Before any output reaches a submission |
| LLM dependency on an external provider | Rate limits in a paid session are a churn event | Before charging anyone |
| Screening-grade hydrology | Cannot be sold as an assessment; every output must say so | Never — this is the design, not a gap |
| The design storm is a *stated* input, not an ambient default | Every published figure must carry the storm it was computed under, or it is not comparable with anything | Never — this is the design, not a gap |
| Runtime residue in the local store | The app on a developer machine may start with a staged scenario nobody confirmed; the *suites* are now immune, the app is not | Before the next demo on that machine |
| A project enters the scene by editing `backend/data/projects/<id>.json` and re-running `scripts/seed_projects.py` | A third party cannot add a scheme without a developer and a redeploy, so every "bring your scheme" conversation is a demo request. The contract for a route exists (`docs/PROJECT_IMPORT.md`); the route does not | Before A1 can be a data entry rather than a commit — TODO H1 |
| No view from below the development | Pitch is clamped to −88…−8 deg and collision detection keeps the eye above ground, so no pose looks up at an underside; and because both tilesets, the three projection models and the globe are all `backFaceCulling: true`, anything from beneath renders as background. Only the extruded 2.5D masses are closed volumes with a bottom | Before an underground tank or a foundation is shown to anyone as a volume — TODO H10/H11 |
| `data/rasters/comparison/` is written but never pruned | Both `scheme_diff` and `wind_diagnostic` write there; `_prune_run_dir` covers `wetgrid_*` and `heatmap_*` only. The diff is content-addressed, so a new pair of PNGs lands whenever either scheme's inputs change. Under `STORE_MODE=file` the directory only grows, and the failure mode is every raster 404ing at once rather than one file going stale | Before the public demo carries a comparison that changes often — TODO A12 |
| Public-repo fee disclosure (E3; rule conflict resolved 28 Nov 2026, location audit open 1 Dec 2026) | E3 and AGENTS.md rule 4 now agree that a fee-bearing figure belongs under `deliverables/` only. The grep found product/competitor fee figures outside it in `.gitignore`, `scripts/deck_diff.py`, `scripts/build_deeptech_deck.py`, and TODO DEC7; no files were moved | Before G17 can close: explicitly disposition those fee-bearing comments/source strings; decks stay reproducible via `scripts/build_deeptech_deck.py` |

---

## 6. Decisions log

| Date | Decision | Note |
|---|---|---|
| 2026-10-06 | `STORE_MODE=file` chosen deliberately | No Docker/PostGIS on the target machine. Recorded as configuration, not architecture (ADR-020) |
| 2026-10-18 | Six revenue models examined, four ranked | Superseded |
| 2026-11-14 | **Pivot: coordination register, government-anchored, developer-licensed** | Supersedes the consultancy-first sequence |
| 2026-11-14 | **Sell attribution, not simulation** | The engine is a component; the dated declaration record is the product |
| 2026-11-14 | **Developers are free users, not the first customer** | Their submissions are the data inventory; the convener is the buyer |
| 2026-11-14 | **Baseline design storm = 50 mm (D5 settled)** | The API, the run service, the suggester, the preview and the ledger already agreed on 50; 450 mm was a 24-hour event, and the committed raster set was generated at it while the engine computed at 50 — the map disagreed with the ledger by an order of magnitude (16.8 ha of pictured water against 0.8 ha computed). The artefacts are regenerated at 50 and `tests/test_artefact_drift.py` makes the pairing unfalsifiable |
| 2026-11-14 | **The reservoir siting threshold is a share of the district's runoff, not an absolute volume** | The old 300 m³ was a 450 mm number wearing no label; at 50 mm every inflow fell ~20× and the rule refused every face on the site. As a fraction it is storm-invariant: the same four faces are selected at either storm (verified — the same four clear both thresholds) and only the volume quoted for each face changes |
| 2026-11-14 | **Prior work is work the engine scores** | A staged row the engine skips (a `road`: no land-cover effect) claimed 6,482 cells — 37% of the district — as ground already taken, so the proposer had no free ground left to offer. "Claimed" means "the cells the run would rework", which a skipped row does not |
| 2026-11-14 | **The coverage cap belongs to the consent layer** | A declared project over the cap is applied and flagged for a counter-signature or a joint review; an undeclared one is refused as before. Refusing a declaration would drop exactly what the register exists to hold |
| 2026-11-14 | **The suggestion card offers one site per axis, never the same site twice** | The flood axis was added after the "at most three" check was written and the cap was never updated; the axes draw on overlapping pools, so the same footprint could be offered twice under two labels |
| 2026-11-18 | **Comparison is the product; the register is the side effect** | Supersedes the 14 Nov headline. The demo and the next deck lead with scheme-against-scheme on drainage, heat, tide, greenery and the wind channel, plus a natural-language intervention. Deck v2 still titles itself as the coordination register and is behind this decision |
| 2026-11-28 | **The as-of-right envelope is a side type, not a catalog plan** | DEC1, settled by Edwin (TODO). `compare-schemes` gains a side kind (`{"kind": "as-of-right", "siteId": ...}`) rather than gaining a synthetic row in `ProjectCatalog`. The catalog means "what someone brought"; a permitted maximum is what nobody brought and could still build, so putting it in the list would let a reader mistake a permission for a proposal — the same error F5 warns about for imports. Cost accepted: the contract moves and the panel gains a side label |
| 2026-11-28 | **The neighbour baseline is one chosen site now, adjoining-to-a-buffer later** | DEC2, settled by Edwin (TODO). A10 compares against one named envelope whose plot ratio and height cap are typed in; A13 adds the entitlement mode over buildings within a stated buffer of the scheme. Not claimed: a parcel-by-parcel as-of-right sweep — no parcel layer and no plot-ratio field exist in this repository, so that version is a data project. The buffer, ratio and cap are stated assumptions on the parameter card, never read from a register |

---

## 7. Open questions and things not verified

1. **Does attribution exist in code?** No. `/scenario/compare` computes deltas between scenarios, but nothing expresses
   "this share is mine, that share I inherited" as an object. The *definition* now exists (`docs/ATTRIBUTION.md`); the
   code is F5. This is still the single most important code question in the project.
2. **Number of HK projects above the 20,000 m² SBDG threshold.** Not published as far as this research found. It is the
   number that decides whether the market is under-priced or under-covered.
3. **Whether anything comparable exists for inter-project cumulative screening in HK.** No product found; absence of
   evidence is not evidence of absence, and this should be re-checked before it is claimed on a slide.
4. **The four points in the attribution spec that need a decision, not a rewrite** (from `docs/ATTRIBUTION.md` §7):
   the tolerance the reconciliation test asserts (1e-9 m³ is the proposal); cell-ownership precedence where two
   projects changed the same cell, which is settled by the requirement that it reproduce the leave-one-out marginal;
   whether flood extent is published per project at all (the spec's answer is no — aggregate only, with the
   per-project margin as a range); and whether `n + 1` run evaluations per attribution is affordable at the pilot's
   scale.

---

## 8. Maintenance

Update this file when a row in §3 changes status, when a §4.2 item is decided, or when the model changes. The
"verified / inherited / unverified" distinction must survive edits — an unverified claim written as fact here will be
quoted as fact later.

The team board (<https://trello.com/b/Bz0W639T/sandbox>) mirrors §5 and TODO.md across Done / Pending / Blocked / To Do,
populated on 26 Nov 2026. It is a view, not a record: a capability counts as moved when it is written here, and the board
is stale until it is copied across.

---

## 9. Update — 18 Nov 2026: competition entry readiness

### 9.1 What moved since 14 Nov 2026

| | |
|---|---|
| **Code** | **Landed 18 Nov, uncommitted.** The comparison surface (§9.6): `routers/compare.py`, `services/comparison.py`, `wind_diagnostic.py`, `storm_playback.py`, `weather.py`, the `ComparisonPanel` / `StormPlayback` / `WeatherGauge` components, the wind corridor layer, and 9 new backend tests. 265 backend and 115 frontend tests pass; `tsc` and `vite build` are clean |
| **Business / deck** | Moved outside this repo: `03_business/Sandbox_Business_Model_v2_2026-11-14.md`, `Sandbox_Coordination_Register_Model_2026-11-14.md`, `Sandbox_Competitive_Landscape_2026-11-14.md`; deck rebuilt as `04_submission/Sandbox_Pitch_v3_2026-11-18.pptx` (15 slides, comparison-first). The v2 deck remains as `Sandbox_Pitch_v2_2026-11-16.pdf` |
| **Deck honesty** | The new deck states its own limits on slide 4: **4/16 register capabilities built · 0 declarations · 0 paid pilots · 1 study window · file-based store**. It does not claim the register exists |
| **Competition scouting** | `02_planning/2026-27_competition_pipeline.md` and `2026-27_entry_readiness_todo.md` produced 18 Nov |
| **Tests** | §2.1's numbers are 14 Nov measurements, **not re-run since**. Re-run before any competition demo (TODO E1) |

### 9.2 Gap against competition entry requirements

| Competition · deadline | Existing asset | Gap that blocks a strong entry | Severity |
|---|---|---|---|
| **Cyberport CCMF GBA YEP** · 27 Nov | Individual eligibility is likely met (age / institution) | **No Guangdong or Macau resident teammate identified.** Stage 1 is a 2-hour individual form; Stage 2 needs a cross-region team (≥50% HKID) | ⚠️ Stage 1 can still be entered; Stage 2 cannot |
| **Cyberport CCMF HK** · 1 Dec | 15-slide comparison-first deck v3; digital-tech project; working demo | No 6-month milestone plan; no HK$100k line-item budget; no explicit 3-month time-to-market; no incorporation decision (individual route is available and unblocks this) | 🔴 Must write in the next 7 days |
| **Techathon+ 11th** · 11 Jan | Working engine; parameter card; grounded chat; 14 Nov test evidence | **Team on the deck has 5 members** — fine for Techathon+ (2–6), but the same 5 cannot enter Hult or Imagine Cup. Project must also be free of HKSTP funding — do not take Ideation first | 🟡 Form a 4-person subset |
| **Hult Prize** · 28 Feb | For-profit B2G model; SDG framing available | No 4-minute pitch video, no one-pager, no ≤4 team locked. Hult takes ~10% equity — decide before entering | 🟡 |
| **Imagine Cup** · 28 Feb | Product runs on Azure-compatible stack | **No company** (must be founded on/after 2 Nov 2024), **no Azure usage on 10 services**, no business verification. 4–6 weeks of lead time | 🔴 Effectively unreachable if not started now |
| **13th HK University Student Innovation & Entrepreneurship** · ~Mar | Deck-only submission; cross-institution teams allowed | Call not published. Need to choose 创新 vs 创业 track and decide company-registration cut-off category | 🟡 Watch January |
| **IMC Prosperity / WorldQuant IQC** · ~Mar–Apr | CEng + Finance team profile fits | No team, no BRAIN accounts, no Python harness or practice alphas | ⚪ Optional side track |

### 9.3 Three conflicts to settle before any submission

1. **Team of 5 vs team of 4.** Deck v2 names Bernice Leung, Edwin Fang, Chen Xu, Chloe Chik, Katie Chu. Hult allows 2–4; Imagine Cup allows ≤4 official members; IQC 1–4; Techathon+ 2–6; IMC ≤5. A **4-person subset** satisfies all of them. Do not submit five names to Hult or Imagine Cup.
2. **TODO A6 is almost certainly misnamed.** It reads "Cyberport CIP application — deadline 1 Dec 2026". Cyberport's published intake table gives the **CCMF Hong Kong Programme** a 1 Dec 2026 deadline for the Feb 2027 intake; the Incubation Programme's Oct 2026 intake closed 3 Aug 2026. ⚠️ Verify on the Cyberport portal, but prepare the **CCMF** application, not CIP.
3. **The deck sells attribution; the code does not have it.** STATUS §3 row 8 and §7.1 still hold: `docs/ATTRIBUTION.md` is a definition, not an endpoint. Any competition question that asks for a live "inherited vs caused" split must be answered as *designed, not yet built* — slide 4 supports that answer, a live demo does not.

### 9.4 Reusable assets already in hand

- `04_submission/Sandbox_Pitch_v3_2026-11-18.pptx` — 15-slide comparison-first deck; `Sandbox_Pitch_v2_2026-11-16.pdf` is the prior version
- `04_submission/deck/build_pitch_deck.py` — reproducible deck build; slide/style profiles alongside it
- `T1/docs/ATTRIBUTION.md` — the central product claim in written form
- `03_business/Sandbox_Competitive_Landscape_2026-11-14.md` and the three business notes — market and positioning material
- `04_submission/Team 1 – T1.md`, `workbuddy_usecases.md` — prize report and prompt register
- The verified test state in §2.1 — usable as evidence, only after a fresh run

### 9.5 The product decision moved the same day

§1 now leads with the comparison. The register gap is unchanged and is no longer the headline: no real declaration has been entered, and attribution exists only as a spec. A1 and A2b remain the work that turns the shared picture into a record. They are not the edges the demo leads with. Those are the five rows at the top of this file.

### 9.6 The comparison surface, built 18 Nov 2026

| Surface | Route / file | What it answers, and what it refuses to claim |
|---|---|---|
| Comparison board | `POST /api/scenes/{id}/compare-schemes` · `services/comparison.py` | A vs B on drainage deficit, routed flood extent, heat index, greenery, impervious share, wind obstruction and tide tailwater. `combinedScore` is always `null`; `whyNoCombinedScore` says why |
| Sensitivity | `POST /api/scenes/{id}/sensitivity` · same service | Rainfall at ±20% through the same ledger. Three readings, one `swingM3`, one sentence naming the assumption that moved. Not an uncertainty analysis |
| Wind corridor | `/ventilation/corridors` · `view/corridorLayer.ts` · `view/openfoamLayer.ts` | The least-cost path, plus the OpenFOAM streamlines when 2.5D massing is on and `data/openfoam/channel_streamlines.geojson` is present. Colour on those lines is the solved speed from that coarse run, not a velocity ratio |
| Shelter diagnostic | `POST /api/scenes/{id}/ventilation/diagnostic` · `wind_diagnostic.py` | Share of the upwind path blocked by massing, as a PNG + sidecar (`DIAGNOSTIC_SHELTER_INDEX_NOT_A_SPEED`). URock / pyqes named as the external check; neither vendored |
| Storm playhead | `POST /api/scenes/{id}/storm/playback` · `storm_playback.py` | One PNG per hour from the existing `hko_2023_09_07` march. Mass balance `rain_in == stored_gain + drained + standing_end` enforced (`residualM3: 0.0`), screening label kept on screen |
| Gauge | `GET /api/scenes/{id}/weather/current?mode=recorded\|live` · `weather.py` | Recorded storm (deterministic) or HKO `rhrread` with its own units. Live rainfall since midnight is returned as `usableAsIntensity: false`, never converted into an intensity |

Verified on 18 Nov by running the app against the seeded scene: the panel printed A / B / B−A for all seven rows with B = HSK Park + HSK MTR station, the shelter PNG was fetched and draped, the sensitivity strip returned 4,339 / 7,335 / 10,352 m³, and the playhead fetched frames h02–h07 as it advanced.

Two defects found and fixed in that pass:

1. The playhead wrote the new overlay URL from inside a React `setFrame` updater, which updated `SandboxViewer` while `StormPlayback` rendered. React warned and the map kept frame 0 while the readout advanced. The frame index now moves first; one effect applies the frame from committed state.
2. Generated overlays landed outside `.gitignore`; `backend/data/rasters/comparison/` and `.../storm/` now sit with `.../run/` as transient render output.

---

## 10. Update — 23 Nov 2026: government-criteria fit

A declaration can be read against the published gates. The output is a broad-brush fit read. It is not an environmental permit and not a section 16 decision. Primary sources stay in [the screening-criteria note](../01_research/HK_Government_Screening_Criteria_Urban_Planning.md). The product page is [docs/GOVERNMENT_CRITERIA_FIT.md](docs/GOVERNMENT_CRITERIA_FIT.md).

| Surface | Where | What it says, and what it refuses to say |
|---|---|---|
| Intake | `POST /api/declarations/intake` · `services/government_fit.py` | `governmentFit` plus a pasteable `screeningBasisAnnex`. The route does not store a declaration |
| Thresholds | `backend/data/reference/hk_screening_thresholds.json` | Value, unit, source URL, effective date, superseded-by. Repealed entries stay. A live entry that reuses a superseded value fails the drift guard |
| Panel | `frontend/src/components/GovernmentFitPanel.tsx` | With the comparison, above the storm. The closed state is four rows — air ventilation, sustainable building design, drainage, and the EIA Ordinance — each naming who set the rule, what this sandbox screens, and one limit. Cap. 499 facts sit behind Show. A blank is not sent. After Read fit the EIA row shows Schedule 3, Schedule 2 item codes, town planning, section 4(4), plan identity, and “HKPSG noise, check only”, with the screening label. Assumptions, the annex and the unknowns stay closed until asked. No velocity ratio, no SBDG concession, no sewage-capacity reading of the ledger, no cumulative-impact finding |
| Liability | `docs/CODE_OF_PRACTICE.md` · `docs/SCREENING_BASIS_ANNEX.md` | What a fit assertion is. Dropping the screening label or `furtherInformation` fails `tests/test_government_fit.py` |

Schedule 3 is urban development or redevelopment of more than 50 ha (L.N. 77 of 2023, commenced 30 June 2023). The 20 ha test, the 100,000-population test, the engineering-feasibility wording and P.2 do not fire. A.1 is road class only. A share of the district is converted to hectares when the district area is supplied; on this study window, 30% is not 50 ha. HKPSG Chapter 9 is a check, never a pass or a fail. 20/10/5 m stays the open-space separation.

Hung Shui Kiu–Ha Tsuen is recorded as plan **S/HSK/4**, approved 29 September 2026, gazetted 9 October 2026. Zone Notes, Deep Bay overlap, receiver distances and section 5(9)–(11) were not read. Those gaps stay in `furtherInformation`.

Checked in the running app on 23 Nov: 60 ha and a trunk road returned Schedule 3 **Review** and Schedule 2 **A.1**, with the label and the unknowns list on the panel. `tests/test_government_fit.py` (24) and `frontend/src/api/governmentFit.test.ts` (9) pass. §2.1’s full-suite counts were not re-run for this pass.

Data collection, same day: `GET /api/scenes/{id}/data-collection` lists the 396 existing envelopes and the planned catalog (HSK Park, HSK MTR station). Committed projects are not held. The duties it cites are the excerpts in `backend/data/reference/regulatory_duties.json`. GN 6/2010 §21 is kept and not applied; GN 6/2023 §21 is the live paragraph, and the sentence is unchanged. The comparison board's east-channel card reads the area-weighted window rose for cells 3462, 3463, 3559 and 3560. Annual east is 15.1% and leads the sixteen directions. Summer east is 6.5% and ranks 7th, behind SSW. Winter east is 18.8% and ranks 2nd, behind NE. The card also names each cell's PlanD table, the centroid cell 3463 inlet (2.3009 m/s at 10 m; PlanD does not publish that speed), and 347 solved east streamlines, off the request path. Scheme A and B are compared by east first-obstruction height and path length, in metres. It does not report a site or local velocity ratio.

CI, same day: the workflow actions are `actions/checkout@v5`, `actions/setup-node@v5`, `actions/setup-python@v6` and `dorny/paths-filter@v4`, each on the Node.js 24 runtime. The contract job runs `oasdiff breaking` v1.39.0 against the base OpenAPI file. Adding the data-collection route is not a breaking change.

Wind and heat, 24 Nov: the compass sets a 10 m speed. PlanD follows the selected table. HKO Signal 3, 8 and 10 use the published onsets, 41, 63 and 118 km/h, sustained near sea level. The drawn threads are the coarse annual paths, with display traces filled in where two solved paths stay close. Colour follows the solved fast and slow threads, and a signal onset pushes that same band hotter. `POST /api/scenes/{id}/wind-heat` redraws the heat picture for that bearing as the departure from the temperature slider, so the cooling stays on the map. Open cells cool more than sheltered cells, capped at 3 °C, and the comparison board adds a surface-mean row in °C. The same picture is what a full run writes. Changing the temperature, the bearing, or which projects are on re-reads it. The land-cover heat index stays its own row. This is a screening allowance. It is not a re-solved channel and not a velocity ratio.

Checked again on 24 Nov, in the running app: the closed panel is the four rows, with the comparison and above the storm. 60 ha and a trunk road put Schedule 3 **Review**, Schedule 2 **A.1**, plan **S/HSK/4** and the screening label on the EIA row. The unknowns list stayed closed. An empty read stayed labelled and did not place the site in Deep Bay. The same two test files were run again (24 and 9). §2.1’s full-suite counts were not re-run.

Still open, and not claimed here: G4 has no map layer; G7 has not copied the rest of the statutory texts into the repo; G8 has not read the site-specific Notes; G9 has not edited the deck. A1 is still unmet: the panel does not store a declaration. B11 is still partial: the corridor cost is geometry, and the coarse channel is not solved per scheme.

---

## 11. Update — 24 Nov 2026: the app is publicly deployed

The comparison now runs on the public internet, not only on a laptop. Nothing in §3 changed: this is a deployment, not a
capability. It moves no register row, and A1 is still unmet.

| | |
|---|---|
| App | <https://sandbox-azure-five.vercel.app> |
| API | <https://sandbox-api-t1.azurewebsites.net> (`/health`, `/docs`) |
| Frontend | Vercel, static Vite build run from the repository root |
| Backend | Azure App Service, Linux, Python 3.13, B1, `italynorth` |
| Commits | `0364159` (Vercel and Render config), `2c7f91e` (Azure deploy), `40b7d3f` (the Linux-only faults) |

### 11.1 Why it is split across two hosts

The API cannot run on a serverless host. The unzipped dependency set is ~265 MB against Vercel Functions' 250 MB package
limit, and the file store writes rasters to disk between requests. So the frontend is static and the backend is a
container-backed web app. The frontend build runs from the repo root rather than `frontend/` because
`frontend/src/api/intentVocabulary.test.ts` imports `contracts/intent_vocabulary.json` from the root, and `.vercelignore`
keeps the ~476 MB tile set out of the upload. `render.yaml` is kept as an unused free-plan alternative; it is not the live
deployment and its filesystem is ephemeral.

### 11.2 Three faults that only Linux exposed

All three passed on macOS and failed on the deployed host. That is the reason to keep a standing deployment, and the
reason the numbers in §2.1 were never a substitute for one.

1. **Windows separators in the committed paths.** `heatmap_path` and its siblings are stored as
   `rasters\heatmap_hsk.png`. `public_url()` normalised them, but the existence check ran first: on POSIX a backslash is a
   legal filename character, so macOS quietly returned "absent" and Linux raised `OSError [Errno 22]`, turning
   `GET /api/scenes/{id}` into a **500**. Fixed in `services/scene_service.py` for both the overlay and the project
   resolvers; the route went 500 → 200.
2. **The operator's model settings travelled in the payload.** `data/llm_config.json` is gitignored but present in a
   working tree, so a zip deploy shipped it — and with it a live vendor key — into the container. `/health` reported
   `configured: true, baseUrl: api.deepseek.com`. It is now excluded from the payload, refused by the preflight, and
   removed on boot unless `ALLOW_LLM_OVERRIDES=1`. `/health` reports `provider: heuristic` again. **The key was exposed
   and should be treated as burned.**
3. **Startup sequencing.** Oryx installs into `antenv` and only activates it on its own default path, so a custom command
   got `uvicorn: not found` (exit 127). Separately, `app/main.py` mounts `/static/model` only if the directory exists at
   import time, so seeding 476 MB before `exec` both overran the startup probe and risked skipping the mount entirely —
   tiles would have 404'd. The directory is created first and the copy runs detached behind a marker.

A fourth fault was in the packaging, not the app: `deploy_azure.sh` excluded `scripts/`, which the API imports as
top-level modules (`from _overlay_common import ...`). The container died with `ModuleNotFoundError` before binding. The
script now keeps that directory and asserts `app/main.py` and two `scripts/` modules are in the zip before uploading.

### 11.3 What was verified, and on what

- **End to end, from the deployed page.** The browser's own resource timeline, read after load, shows every request the
  app makes returning 200: the scene, terrain, plans, parameter card, weather, pins, both tilesets, the DEM raster, and
  real tile payloads (`0composite0.cmpt`, `0material0_0.b3dm`). The 3D district renders.
- **Cross-origin.** A credentialed preflight from the Vercel origin returns `200` with
  `access-control-allow-origin: https://sandbox-azure-five.vercel.app`. The wildcard would be rejected by the browser,
  so the origin is listed explicitly.
- **Backend suite.** `pytest -q` on 24 Nov: **303 passed**, 86 s, on Python 3.13.12. This is one runner, not both: the
  CI-style per-file loop (§2.1) was **not** re-run.
- **Not verified:** any load test, any second visitor, mobile layout, Safari, or a run left in the store by someone else.

### 11.4 Constraints of this deployment

| Constraint | Effect |
|---|---|
| One worker, file store, no auth | A visitor's run writes to the same store another visitor reads. It is a demo endpoint, not a tenancy boundary |
| Keyless provider | Chat answers from templates and labelled heuristics; the AI path is not exercised in public |
| Student credit | B1 is ~US$13/month against a US$100 credit, so roughly seven months of runway |
| Region `italynorth` | Azure for Students permits five regions and appears to carry App Service quota in one. `francecentral` and `germanywestcentral` reject a B1 plan. ~200 ms from Hong Kong |
| Python 3.13, not 3.14 | CI runs 3.14; the deployed runtime is 3.13, the version the local suites ran on |

The first row is the one that matters for §3: being reachable does not make the store multi-tenant, and it does not make
a declaration storable. Rows 5–15 remain "Not built".

---

## 12. Update — 26 Nov 2026: the import path is specified, not built

A third project currently enters the scene by editing `backend/data/projects/<id>.json` and re-running
`scripts/seed_projects.py`. A project is data rather than code, so that path works: the plan carries
`params.projectId`, `ProjectCatalog` lists it because it reads the plans, and the run scores it through the ordinary
`plan_ids` field. What it does not survive is a third party — it needs a developer and a redeploy.

[docs/PROJECT_IMPORT.md](docs/PROJECT_IMPORT.md) is the contract for closing that gap: a two-phase
`POST /api/scenes/{sceneId}/imports` with `dryRun`, an `ImportReport` that names the cells, the coverage fraction, the
building overlap, the axes that will move, the assumptions and what is unknown, and an explicit refusal list. It is
specification only. No route, no panel, no asset upload exists.

**Nothing in §3 changes.** Importing a scheme is not declaring one: no hash, no signature, no "as at", no tenancy.
An import is a staged scheme at the same trust level as a hand-drawn intervention. B3 and B4 remain unbuilt.

Two defects were recorded while writing it, and both predate the document:

1. **Extruded interventions have no base height.** `view/interventionLayer.ts::applyStyle` sets `extrudedHeight` and
   `heightReference = NONE` but never `height`, so a 1.5–2 m feature on ground at 3.4–17.3 m starts at ellipsoid zero
   and is buried. Only the two ground-clamped underground tanks draw. `footprintLayer` already samples the DEM and
   does it correctly; the intervention and draft layers do not. TODO H3.
2. **The engine never checks a scene's bbox against its rasters.** `sandbox_model.load_grids()` is
   `@lru_cache(maxsize=1)` over fixed `*_hsk.npy` names. A second scene created anywhere on earth is scored against
   the HSK/HT grid with no error. That is the second-study-area blocker (§5), and it is also why an import must clip
   and refuse rather than trust the caller.

Measured state is unchanged: §2.1's suite numbers were not re-run for this pass, and none of it was verified in the
running app because there is nothing to verify yet.

### 12.1 The underside view, requested the same day

The request was to stop limiting the viewport so a user can see the underside of the development. Checked against the
running app, the limit is not where it looks:

- **Pitch never rises above the horizon.** `cameraRig.ts` clamps tilt to −88…−8 deg, and `geometry.test.ts` asserts
  `MAX_PITCH_DEG < 0`, so *no* interaction can look up at the site from below.
- **The eye cannot go underground.** `enableCollisionDetection = true` keeps the camera above the terrain, which is
  correct for a 139 m relief surface and fatal for an undercroft view.
- **Nothing is two-sided.** Queried live: both `Cesium3DTileset`s, the three projection `Model`s and `scene.globe`
  all report `backFaceCulling: true`. From beneath, terrain, textured buildings and GLBs rasterise nothing.
- **The clipped globe gives a floor with no underside.**

So this is a two-part job, recorded as TODO H10 (the pose) and H11 (the visible mass). H10 is a small change to a
deliberate invariant; H11 spends render budget and should be measured against the same opening frame the model-asset
budget is judged on. Neither is built.

---

## 13. Update — 26 Nov 2026: DeepTech100+ submission

HKU TEC and HKSTP run **DeepTech100+**; Cohort 8 closes **29 Nov 2026, 23:59 HKT**. The application is a Qualtrics
form, a pitch deck of **at most 15 slides** (English or Chinese), and proof of the Person-in-Charge's HKU
association. The programme feeds the HKSTP Ideation (up to HK$100k, three milestone tranches) and Incubation (up to
HK$1.29M) programmes, HK$1.39M in total. Incorporation is not required to apply; a successful applicant must
incorporate a Hong Kong limited company, and HKU members must hold at least 20% of it.

The deck in `deliverables/` was built for the CCMF Hong Kong Programme: 17 slides, a CCMF cover, a CCMF
10k/45k/45k disbursement schedule and a six-month timeline. It could not be submitted as it stood.

**What changed.** `deliverables/Sandbox Pitch Deck (DeepTech100+) v1.pptx` is a 15-slide cut of it, made by a script
so the change is reproducible and the CCMF file is untouched. **It is an interim content base, not the submission
file:** the team is producing a separate submission version, so no gate below is closed by it.

- Two slides removed: the product overview (its facts sit on the how-it-works, value-proposition and buyer slides)
  and the illustrative Hung Shui Kiu scenario with its example 18%. Their content survives in the speaker notes.
- Cover reads "HKU DEEPTECH100+ · COHORT 8"; the ask reads "Ideation funding", with milestone 1/2/3 labels and a
  route into HKSTP Incubation, up to HK$1.29M. The speaker note says the 10/45/45 split is our proposal, not a
  published schedule.
- Timeline relabelled from calendar quarters to months 1–12 of the Ideation year, with the DeepTech100+ result in
  Jan–Feb 2027 and HKSTP (not Cyberport) Incubation.
- Proof slide recomputed on 26 Nov 2026: 47 `/api` paths, 333 collected backend tests, 212 commits. The old 46 /
  247 / 185 were stale or counted by a method the repository does not reproduce.
- Approval-path footnote now carries G9's line: two gates, EIAO and town planning, broad-brush fit read only.

**Verified in this pass.** At HEAD on 26 Nov 2026: `pytest` 333 passed (82 s), the per-file dual-runner loop 0
failures, frontend 133 tests passed, `tsc --noEmit` and `eslint --max-warnings 0` clean, and
`sandbox-azure-five.vercel.app` returns 200. The deck converts to PDF cleanly and its 15 pages carry the expected
titles in order.

**Still not done, and not a code change:**

- The Qualtrics form, the HKU affiliation proof and the choice of Person-in-Charge are human actions.
- The submission version of the deck is being produced separately; v1 is its content base and may be replaced
  wholesale. `scripts/deck_diff.py` is the check to run when it lands: it reports slide count against the 15-slide
  limit, a page-number break, foreign-programme wording, and any proof-slide count that no longer matches the
  repository, then diffs the text against the CCMF source.
- The CCMF deck is still 17 slides and still says a six-month project while its timeline shows four quarters. That
  inconsistency matters if the 1 Dec CCMF form is also submitted; it is not touched here.


---

## 14. Update — 28 Nov 2026: the comparison has a picture, not only a panel

**What changed.** `POST /scenes/{id}/compare-schemes` now returns a `mapDiff` block, and the
comparison panel drapes it: the two per-cell fields the rows were reduced from are differenced
and written as PNGs over the study area. `backend/app/services/scheme_diff.py` is the whole
implementation.

Two layers, each named after the rows it explains:

| Layer | Differences | When it is refused |
|---|---|---|
| `heat` | the land-cover heat index, from the same `HEAT_INDEX` table the `heat` row reads | never — the class grid always exists |
| `flood` | the routed fill-and-spill depth in metres, the same pass the flood-extent row reads | when either side has no routed depth |

The panel draws the heat layer by default, because it is the one that is always drawable. A
refused layer keeps its chip visible and disabled with the reason attached: a chip that vanishes
reads as "nothing changed", which is a different answer from "this could not be compared".

**Four rules the layer keeps.**

1. **No second physics.** `_scheme_metrics` builds each side's scored land-class grid and routed
   depth to produce the rows; the diff reads those same arrays. It does not re-run the ledger,
   re-apply interventions or re-route the flood.
2. **Refused, not blank.** A routed depth is never differenced against a fill-only one, because
   the colour would then come from the method rather than from the scheme. A grid-shape
   mismatch is refused rather than broadcast.
3. **A tolerance decides what counts as moved.** 2 cm for depth, 0.002 for the heat index. Without
   it every comparison looks like it changed something. A taller-only scheme shows a flat heat
   diff, which is arithmetic and is stated in the layer's `limitation`.
4. **Content-addressed pictures.** The filename carries a digest of the two arrays, so a repeated
   comparison reuses its PNG instead of accumulating another one, and a link does not get
   replaced underneath a reader.

**Verified in this pass (28 Nov 2026).** `tests/test_scheme_diff.py` adds 11 checks, including
that the painted cells equal the intervention's applied cells and that the painted band lands
on the band's own columns rather than a transposed or mirrored shape. Whole suite: `pytest -q`
**344 passed** (84 s); the per-file dual-runner loop **0 failures**; frontend **135 tests
passed**; `tsc --noEmit`, `eslint --max-warnings 0` and `npm run build` clean;
`contracts/openapi.json` regenerated — one description line changed, no route or schema, because
the route still returns a dict.

**What this does not change.** `combinedScore` is still `null`. A cell coloured here says one
scheme is wetter or hotter *at that cell*, not which scheme is better — two axes can move in
opposite directions on the same cell, and that trade is what the comparison exists to show. The
attribution split (A2b) is still not implemented, so the picture is a difference between two
staged schemes and not a statement about who caused what.

---

## 15. Update — 28 Nov 2026: government-criteria fit hardened (G10–G17)

Eight items landed, each its own commit. The screening label and the `furtherInformation` list survive
every change; nothing added asserts a permit, a s. 16 / s. 12A decision, or a s. 4(4) aggregation.

| Item | Deliverable | Evidence |
|---|---|---|
| G10 | `scripts/check_threshold_freshness.py` + a named CI step; `READ_ON_MAX_AGE_DAYS = 90`; closes G7 citation completeness | 9 tests; clean file 0 errors/0 warnings; backdated `readOn` fails and names the file |
| G11 | Optional `submissionDate`; pure `_post_screen_boundaries` (180-day window); advisory annex block | 10 tests; absent date omits the field and leaves the annex unchanged |
| G12 | **Documented gap**, not a verification feature: no committed designation layer and no site coordinates; declared distances now emit named `cannot-verify` unknowns | 8 tests; no fabricated layer |
| G15 | `declaredVsDerived` on the fit + a "Declared vs. derived" annex block, before the closing caveat | 7 tests; derived area == `schedule3.siteAreaHa`; split/gate disagreement fails validation |
| G13 | On-demand evidence pack via `?evidencePack=true`, labelled `EVIDENCE_PACK_NOT_A_DECLARATION`, no persistence | 6 tests; thresholds hash round-trips; default response unchanged |
| G14 | `POST /declarations/intake/export?format=markdown|docx`, read-only; `python-docx==1.2.0` pinned | 6 tests; identical figures across API/Markdown/DOCX |
| G16 | `docs/CODE_OF_PRACTICE.md` gains inputs / size bands / disclosure / dispute path; closes A4 | Documentation only |
| G17 | E3 rewritten as a dated location rule; AGENTS.md rule 4 and E3 agree; recorded in §5 | Documentation only; **rule conflict resolved, location audit open**: fee figures were found in comments, the deck builder and TODO DEC7 |

**Verification (1 Dec 2026, `.venv313`, Python 3.13.12, pydantic 2.13.5).** After the negative-control
copy was created, the CI-style per-file loop was rerun over **38 committed suites, 0 failures** (the dual
`__main__`-vs-pytest runner, not `pytest -q` alone), explicitly excluding the uncommitted
`test_government_fit_negative_control.py`; no committed file had neither a `__main__` guard nor `def test_*`.
The negative controls went red as required: dropping the label produced 3 failures and emptying
`furtherInformation` produced 8. The original liability suite then passed 24 checks. `contracts/openapi.json`
was regenerated with the pinned pydantic. Against `origin/main` it has **319 additions and 2 deletions**; the
deletions are one existing comparison-route description line and one pre-existing request-schema `required` marker;
no fit-read field is removed. Added fit-read fields are `submissionDate`,
`postScreenBoundaries`, `declaredVsDerived` and `evidencePack`, plus the export route. No `additionalProperties`
drift was found. Local `oasdiff` is not installed, so the breaking-change classifier was not run locally; the CI
job retains it.

**Default-behaviour changes, proved by before/after captures (1 Dec 2026).** A scratch harness extracted
only `backend/app` and `backend/data/reference` from the commits immediately before and after each feature and
ran both with the same pinned interpreter. For G11 (`8b70ff6`→`8dd71c1`), G13 (`cc4befd`→`1770b61`) and G14
(`1770b61`→`5b5ce23`), the complete no-option intake JSON and annex were identical; the before/after hashes were
`1b33f404…35c97b` / same for G11 and `4030e017…9f329f18` / same for G13 and G14. G15's before/after changed
only by `declaredVsDerived` and seven additive annex lines. The final no-option response versus pre-G10 likewise
differs only by that G15 field and block. Separately, G12 adds exactly one cannot-verify unknown for the declared
150 m `stpReceiverM` fixture. No computed figure changed.

With no `submissionDate`, `postScreenBoundaries` is absent; with no `evidencePack=true`, `evidencePack` is
absent. G11 and G13 therefore add no default-response field, and G14 adds only a separate opt-in export route.
G15 adds `declaredVsDerived` and the annex's "Declared vs. derived" block. G12 adds cannot-verify
`furtherInformation` entries only when a corresponding geographic fact is declared.

**No silent number moves.** No threshold figure and no on-screen number changed; the frontend was not
touched, so no §5 figure note is required for these items.

**Not closed honestly.** G12 is a documented gap: closing it as a real geographic verification needs a
sourced designation layer plus site coordinates on the intake, neither of which exists. G17's rule conflict is
resolved, but its fee-location audit is not clean: the occurrences outside `deliverables/` are named in TODO E3 and
remain for explicit disposition. Neither residual gap is claimed as complete.

---

## 16. Update — 2 Dec 2026: physics bases started, scored drainage unchanged

The DeepTech deck's first R&D block is a refinement of the physics engine, then phasing. Phasing is still the
unbuilt row in §3. The rainfall, surface-temperature and drainage engines on the scoring path are unchanged:
the design storm and the 134 mm/h rural standard stay as published, and the surface field stays the Landsat
anomaly plus the labelled wind-shelter allowance.

What landed is the preparation for a later drainage reading, not that reading. A DSD stormwater-pipe query
pages until the count matches, keeps attributes and drops geometry, and a Manning full-flow check refuses to
invent a roughness the layer does not carry. The Observatory hourly-rainfall feed is parsed as millimetres in
the past hour; the since-midnight report is still not turned into an intensity. Government endpoints, the
open-source tools that stay off the runtime path, and the measured pipe count are in
[docs/PHYSICS_BASES.md](docs/PHYSICS_BASES.md). No on-screen figure moved, so §5 needs no number note.

## 17. Update — 2 Dec 2026: solved skin is a separate map layer

The build plan is [docs/SURFACE_BALANCE.md](docs/SURFACE_BALANCE.md). What runs is a bulk skin step,
`C_s dT_s/dt = R_net − QH − QE − QG`, in `backend/app/services/surface_balance.py`, with FAO-56 clear-sky
shortwave scaled by the three cached King's Park sunshine days. Wind is the committed Planning Department
inlet times the existing shelter fraction. Rain changes a wetness store. Albedo, emissivity, and the bulk
transfer coefficient are stated screening assumptions in `surface_assumptions.json`, labelled as not Hong
Kong measurements and not copied from TEB or SLUCM. A card with an empty source line still refuses.
Checks in `tests/test_surface_balance.py` cover the open-versus-sheltered gap, the
wet-versus-dry gap, the hand-computed 3 September clear-sky flux, a refusal when a source line is
empty, and a rotated footprint whose occupied cells are the polygon. The local map has a separate
**Skin** layer (`POST /scenes/{id}/solved-skin`). The temperature slider is read there as air = slider − 12 °C.
Rainfall intensity wets the hour. Wind speed and bearing change the local wind. The massing on that
layer is the building polygon: a cell is a roof only when its centre sits inside the outline, the roof
is not its own shadow, and the shelter march uses that height. The skin solve itself is on a 1.25 m
grid (four times the analysis grid). Land cover is still the 5 m class, repeated, because a finer
survey is not held. The scored heat path still uses the 5 m axis-aligned envelope. A Run also
traces wind threads around the building outline: a sparse district sheet, a street sheet,
and finer sheets added beside the buildings as the view comes closer. Every extruded
box turns the thread; the line is drawn in the gap, about 2 m clear of the wall.
Beside a short box the line stays under that eave. Beside a taller box it climbs
to that box's own height. The box is the 90th percentile of the city-tile surface:
the two towers are 94 m against a 99 m tile (ratio 1.05) and the ordinary tall
blocks are 40–45 m against a peak near 50 m (ratio about 1.15). The thread uses
that same height and stops at 100 m, the tallest tile. The drawn line is averaged
over about 10 m and the corners are cut, so the cell walk is a curve. A point
that would enter a box stays on the walk. Open ground, with no box
nearby, stays at 16 m. A closer view adds threads; it does not remove the street
threads already drawn. The city-tile mesh and these outlines agree to about a
metre horizontally; the channel uses the outlines.
Each thread is one line at that height, on the same ground as the massing. That trace is
not a CFD solve and does not replace the stored OpenFOAM channel until a run has produced it. The Landsat Heat layer is still the scored picture, and `DRAINAGE_STANDARD_MM_H`
is still 134. Albedo, emissivity, and the transfer coefficient on that layer are stated screening
assumptions, not Hong Kong measurements. No scored number moved, so §5 needs no number note.

## 18. Update — 3 Dec 2026: the wind threads follow the street, and the close sheets appear

This supersedes the thread description in §17. The stored threads were a cell walk: a thread stepped
cell to cell, was pushed 2.4 m off a wall, then averaged over about 10 m to hide the staircase. Measured
against the committed outlines, the drawn lines sat a median 13.7 m from the nearest footprint and 7.7 m
above its roof, which is why they read as ribbons floating beside the massing rather than air in the
street. Averaging cannot hug a wall; it pulls the line into the middle of the gap.

What runs now, in `backend/app/services/wind_layers.py`:

- The thread is advected, not walked. A deflection field is built from the same outline raster the 2.5D
  boxes extrude: the distance to the nearest box gives a normal, the part of the inlet bearing heading
  into that wall is replaced by a slide along it, and the effect fades over 12 m. Open air is the plain
  bearing. A second-order step of 1.5 m draws a curve, so no averaging pass is needed. A thread stops at
  a wall instead of passing through it.
- Height is a roof field, not a nearest-neighbour lookup. A maximum filter at growing radii, scaled down
  with distance, holds the local roof flat across a street up to about 24 m wide and ramps toward a tower
  over roughly 30 m. The line rides that roof, floored at 8 m so a low shed does not put it on the
  pavement, capped at 100 m. On the committed scene the lines now sit a median 0.2–2.6 m from the nearest
  footprint and 1–2 m above its roof; the tallest reaches 94.2 m, which is exactly the `bldg-0372` box.
- A thread carries at most 200 vertices. The four sheets total about 58k points against the previous
  build's payload, and `picture_for_scene` takes about 1.3 s.

The close sheets had a separate fault. `windRange` asked `scene.globe.pick`, and `SandboxViewer` hides the
globe while the terrain tileset is the floor, so the pick returned nothing and the range fell back to
camera altitude. The range now reads the depth buffer first, then the globe, then the ellipsoid. Verified
in the local app at 487 / 367 / 209 / 164 m camera height, the shown counts were 180, 295, 295, 544 — street,
then street and building, then the facade sheet — so zooming now adds detail instead of only narrowing the
view. The per-frame check is throttled to 150 ms because the depth readback is a GPU stall; `moveEnd` still
updates immediately.

Checks: `tests/test_wind_layers.py` (9) covers a unit deflection field, a line sliding along a face without
entering the box, no lateral drift far from a box, the street roof height, the ramp toward a tower, the
vertex thinning, and the climb to 94 m. `frontend/src/view/windLodLayer.test.ts` (7) covers the depth,
globe and ellipsoid fallbacks. Backend suite and 152 frontend tests green on 3 Dec. The thread model is
still not a CFD solve, and no scored number moved, so §5 needs no number note.

## 19. Update — 5 Dec 2026: full manual audit of the running app, and the maths are cooked in three places

### 19.1 What was verified end-to-end today

Backend and frontend were started locally (`127.0.0.1:8000`, `localhost:5173`), scene
`51e03c37-5360-43b0-a094-fbaca38cd70b`, and every endpoint was driven plus the app driven in a real
Chromium. A 6-chunk manual test matrix (~60 checks not covered by the automated suites) lives at
`~/Desktop/Coding/Projects/Hack4sdg/output/sandbox_manual_test_matrix.md`, with per-chunk results in
`output/test_results/chunk1–chunk6.md`.

| Chunk | Result |
|---|---|
| 1 Drainage, flood extent, water mass balance | 11/11 PASS |
| 2 Heat field, Landsat anchoring, solved skin | 8/9 PASS + 1 re-adjudicated PASS (dual anchor: HKO sanity band on /heat-field, Landsat LST provenance on the heatmap sidecar — by design) |
| 3 Wind channel, FAD, corridors | 8 PASS + H16/H17 confirmed (drawn corridor ≠ scored board field; OpenFOAM sidecar is base-city only) |
| 4 Screen, layout, interaction | driven in-browser: cold load black 60–100 s with no progress; panel overlap <800 px wide |
| 5 API contract, refusals, receipts, deployment | 5 PASS / 5 BLOCKED by read-only rule; production missing /api/receipts endpoints |
| 6 Project import readiness | all checks PASS; blocker is H1 import route unbuilt |

Full backend suite: **46/46 files pass** (3 failures in `test_sandbox.py` were the LLM key now being
configured so `get_provider("auto")` returns DeepSeek instead of the deterministic heuristic; fixed by
making the test's `_ai_plan` helper use `provider="heuristic"`). Frontend: `tsc`, `lint`, 146 tests,
production build all clean.

### 19.2 What is cooked in the mathematics model

Three structural defects in the water/heat path, each measurable today:

**1. The drainage axis is structurally dead.** `DRAINAGE_STANDARD_MM_H = 134` (DSD 50-yr rural design
rainfall) is used as a *district-wide volume rate*: `0.134 m × 17,316 cells × 25.122 m² = 58,292 m³/h`.
Measured from `GET /drainage/hourly` (record 7 Sep 2023 storm, 450 mm): `standingM3 = 0.0` at every
hour, `peakStandingM3 = 0.0`, even though hour 4 generates 54,313 m³. The capability exceeds every
hour's generation, so the flood axis can never respond to drainage or tide. Fix: replace the constant
with a head-driven outfall (weir/orifice rating, tide as downstream level), then flood appears when
inflow exceeds outfall capacity.

**2. Two water numbers on one screen.** The bathtub level-pool (`scripts/make_wetgrid.py::_fill_to_volume`)
reports "wet area 0.83 ha"; the D8 cascade (`hydrology.fill_and_spill`) reports "flood extent 0.11 ha".
Same 9,057 m³ volume, two engines, no sentence on screen separating them. Fix: make fill-and-spill the
authoritative engine fed by *generated* runoff (not post-retention), report one stored/discharged/standing
vocabulary, retire the bathtub to a diagnostic volume only.

**3. Heat is one satellite scene, hand weights, off the scoring path.** The scored heat index is
`0.5·landIndex + 0.3·(1 − SVF) + 0.2·(1 − shaded)` anchored to Landsat `LC08_L2SP_122044_20220903_02_T1`
(3 Sep 2022, 14:00) with hand-authored land weights. `surface_balance.py` has a real bulk energy balance
but it is *not* what the scored axis reads. Fix: drive `surface_balance` from hourly HKO forcing, validate
against the Landsat anomaly, keep anomaly display as a band.

### 19.3 What is cooked in the project-import path

**`POST /api/scenes/{id}/imports` now returns 501** with a clear message pointing at
`docs/PROJECT_IMPORT.md` — previously a bare 404. The import contract, the
``ImportReport``, the coverage guard and the consumer registry are still
unbuilt; `POST /imports` exists so the API is honest about the gap. Import today
still means editing `backend/data/projects/<id>.json`, re-running
`scripts/seed_projects.py`, redeploying. `app/pipeline/` (1,918 lines) still has
zero consumers and an empty stage registry; TODO.md still has no item for
implementing it. `load_grids()` gained a `bounds_match` field and a
`check_bounds_match()` helper (TODO H18 scaffolding), but it is still an
`lru_cache` singleton on fixed `*_hsk.npy` files — area-keyed rasters wait for
Pipeline Increment A.

### 19.4 Branch and production state

`origin/main` was merged into local `main` (merge commit `e035a8a`, no conflicts).
Local `main` now carries the receipt/claim ledger (`d5cda96`, `0908422`, `423f6ae`,
`d164dc3`) **plus** the two remote fixes (`a2d97de` CORS raster loading,
`a9f6e09` tile revalidation). Production (`sandbox-api-t1.azurewebsites.net`,
`sandbox-azure-five.vercel.app`, both 200) is still built from remote `main` and
lacks the receipt/claim endpoints — production is behind local `main` by the
receipt commits plus this session's fixes.

Recommended order: push local `main`, then Layer 2 (outfall + tide), then
Pipeline Increment A → H1 import route → H3/H16/H17.

## 20. Update — 5 Dec 2026: fixes landed this session

### 20.1 Layer 1 — the cascade now routes generated runoff (not post-retention)

`routed_ledger` (`backend/app/services/sandbox_model.py`) and the run service
(`backend/app/services/run_service.py`) now route **generated** runoff
(pre-retention) through `fill_and_spill` instead of the post-retention unstored
volume. Retention now happens physically — water ponds in DEM depressions as it
flows downhill — instead of being subtracted per-cell before routing, where a
green cell's 20 mm allowance could only absorb its own rain.

Measured on the live API at 50 mm:

| Axis | Before (post-retention) | After (generated) |
|---|---|---|
| `runoffInM3` | 9,056.8 (unstored) | 17,379.4 (generated) |
| `storedM3` | 2,728.4 | 3,692.2 |
| `dischargedM3` | 6,328.4 | 13,687.2 |
| `wetCells` | ~330 | 2,036 |
| flood extent ≥0.30 m | 0.11 ha | **0.17 ha** |
| level-pool wet area | 0.83 ha | 0.83 ha (unchanged, diagnostic) |

The flood axis now responds: more water routed → more depressions filled →
0.17 ha flooded vs 0.11 ha. Mass balance holds (`residualM3 ≈ 0`), and the
reconciliation identity is now `runoffInM3 == levelPool.runoffM3` (generated)
instead of `runoffInM3 == levelPool.unstoredM3`.

### 20.2 Import route — honest about the gap

`POST /api/scenes/{id}/imports` now returns **501** with a clear message pointing
at `docs/PROJECT_IMPORT.md` and explaining what import requires (geometry in,
staged scheme out; coverage check H18; consumer registry H14; onboarding
pipeline H22). Previously a bare 404. `contracts/openapi.json` regenerated.

### 20.3 `load_grids()` bounds scaffolding (H18)

`Grids` gained a `bounds_match` field and a `check_bounds_match()` helper so
the import path can verify a scheme footprint is inside raster coverage before
scoring — instead of silently scoring an out-of-window project against HSK
rasters.

### 20.4 Test fixes

- `backend/tests/test_sandbox.py`: `_ai_plan` and the empty-region post now pass
  `provider="heuristic"` instead of relying on `get_provider("auto")`, which
  resolves to the live LLM (DeepSeek key configured) and returns 1 proposal
  instead of the deterministic heuristic's 4.
- `backend/tests/test_hydrology.py` and `test_ledger.py`: the shared-identity
  assertion updated from `runoffInM3 == unstoredM3` to
  `runoffInM3 == runoffM3` (generated), matching the Layer 1 fix.

**Backend suite: 46/46 files pass.** Frontend `tsc`/`lint`/146 tests/build all
clean (verified before this session; the cascade change is backend-only).

## 21. Update — 5 Dec 2026: Layer 2 — head-driven outfall so the tide slider binds

### 21.1 What was wrong

The drainage axis used a flat district-wide capability of 58,292 m³/h (DSD 134 mm/h ×
district area) as the hourly drain cap. That exceeded every hour's generation, so
`standingM3` was 0.0 at every hour of even the 450 mm record storm and the flood
axis could never respond to drainage or tide. Tide was also structurally inert: the
HKO tide levels are in mCD (max 2.2 mCD) while the DEM is in mPD (ground minimum
3.41 mPD), so tide was below the whole site and could never submerge an outfall.

### 21.2 What changed

**`backend/app/services/sandbox_model.py`**
- Replaced the flat `drained_m3_per_hour` cap with a head-driven outfall weir:
  each grid-edge outlet cell (`receiver == -1`) drains at `Q = C_d · L · h^1.5`
  (broad-crested weir, `C_d = 1.7`, stated assumption), where head `h = max(0,
  standing_surface − max(outfall_invert, tide_mPD))`. Drained water comes only
  from standing surface storage, never from a retention pool. The standing
  surface is solved each hour with the same level-pool bisection (`_level_for_volume`).
- Added `TIDE_DATUM_OFFSET_M = 1.35` (stated assumption: HK Principal Datum ≈
  Chart Datum + 1.35 m near Quarry Bay) so tide in mCD converts to mPD and can
  actually bind against ground elevation. Added `OUTFALL_NOTE` labelling the
  weir rating as a screening assumption, not surveyed outfall geometry.
- The reported `drainageCapability.drainedM3PerHour` is still the DSD 134 mm/h
  volume (the capability read); only the *applied* drain became head-driven.
- Added `tailwater_m` parameter to `hourly_storm_simulation` (default 0.0).

**`backend/app/services/run_service.py`**
- Converts `tailwater_m` from mCD to mPD (`+ TIDE_DATUM_OFFSET_M`) before passing
  it to `fill_and_spill`, so the static cascade's outlet ponding capacity is
  tide-aware too.

**`backend/app/routers/scenes.py`**
- `GET /scenes/{id}/drainage/hourly` now accepts `tideState`/`tideState` (low/mean/high)
  and passes the tailwater to the hourly simulation. Imported `TIDE_STATES`.

**`backend/app/services/comparison.py`**
- The comparison board's flood extent now routes **generated runoff** (pre-retention)
  through `fill_and_spill`, matching `run_service.py`. Previously it routed
  post-retention unstored volume, so the comparison board (0.11 ha) disagreed with
  the run card (0.17 ha) for the same baseline. One water picture now.

### 21.3 Measured effect

Hourly march at the 450 mm record storm (standing end state):
- low tide: standing 68,976 m³, drained 30,156 m³
- mean tide: standing 68,976 m³, drained 30,156 m³
- high tide: standing 69,019 m³, drained 30,114 m³

High tide reduces drainage by ~43 m³ and raises standing by ~43 m³ — small but real,
and physically honest: for this site's elevations most outfall inverts (3.41–17 mPD)
sit above tide (1.35–3.55 mPD after the datum offset), so tide can only affect the
lowest-lying outlets. The mechanism is in place and ready for real outfall geometry
when pipe/outfall data is imported (the weir coefficient and outlet widths are the
places to substitute real values).

Run card and comparison board now agree: both 0.17 ha flood extent for today's
baseline at 50 mm (was 0.11 ha on the comparison board, 0.17 ha on the run card).

**Backend suite: 46/46 files pass.** `contracts/openapi.json` regenerated (new
`tideState` query params). Frontend untouched — `tsc`/`lint`/146 tests/build remain
clean.
