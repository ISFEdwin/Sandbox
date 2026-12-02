# Surface balance — build plan

**2 December 2026.** This is the engineering plan for a solved skin temperature
on the existing 5 m grid. It follows
[research/coupled-physics-engine/coupled-physics-engine_final.md](../research/coupled-physics-engine/coupled-physics-engine_final.md)
and the data-rights table in
[deliverables/funding_data_rights_decision_memo.md](../deliverables/funding_data_rights_decision_memo.md).

[STATUS.md](../STATUS.md) wins if this file disagrees with it. Nothing here is
built until a slice lands and STATUS says so. The published Landsat heat field
and `DRAINAGE_STANDARD_MM_H = 134.0` stay on the scoring path.

## 1. What we are building

One bulk surface energy balance, one tile per 5 m cell, stepped hourly:

```
C_s · dT_s/dt = R_net − QH − QE − QG
```

- `R_net` is absorbed shortwave plus incoming longwave minus emitted longwave.
- `QH` is sensible heat. Wind enters only through the aerodynamic resistance
  `r_a ≈ 1/(C_h · U_local)`. An open cell has a larger `U_local` and loses
  heat faster than a sheltered cell.
- `QE` is latent heat. Rain raises a wetness fraction `β`. A wet cell
  evaporates more and cools relative to a dry cell. The same rainfall, in
  millimetres, remains the input to the existing drainage ledger.
- `QG` is heat stored in a thin surface layer.

The result is a **new skin-temperature field**, labelled as a screening
surface balance. It is not mean radiant temperature, not a comfort index, and
not the air temperature. SOLWEIG is the reference for sky-view and shade
geometry only. It is GPL-3.0 and it solves the wrong quantity, so it is not
imported and not used as the check.

The structure is that of TEB, SURFEX-Town, and SLUCM, reduced to one tile per
cell. The exact resistance coefficients in Masson (2000) and Kusaka et al.
(2001) were not readable (the journal pages are gated). This plan does not
copy those coefficients. `C_h`, albedo, and emissivity are **stated
assumptions on the parameter card**, each with a source line. A missing line
refuses the run. They are not fitted to the 41.3 °C Landsat mean.

SUEWS is MPL-2.0, so a named source file could be vendored later. This plan
does not vendor it. That choice is still Edwin's.

## 2. What stays where it is

| Published thing | Stays |
|---|---|
| Landsat-anchored heat picture and the temperature slider that pins its mean | The Heat control, until a later decision replaces it |
| `DRAINAGE_STANDARD_MM_H = 134.0` | The drainage proxy. The figure is the 50-year rural intensity in the Stormwater Drainage Manual, 4th edition, raised from 128 mm/h by the 2024 corrigenda. The number does not move. A comment may say "corrigenda", not "new edition". |
| Flood draping of flow accumulation | Unchanged. Its label is a separate honesty fix, not this balance. |
| DSD pipe geometry | Not read into a capacity grid. The catalogue is not open. |
| Air = skin − 12 °C | Stays on the old field. The new field does not use it. |

## 3. Real data this plan will use

Safe for a derived picture, with attribution, from the funding memo:

| Input | Source already in the project | Role |
|---|---|---|
| Terrain and the D8 receiver | Open3Dhk, Priority-Flood | Not recomputed |
| Land cover | ESA WorldCover 10 m, nearest neighbour to 5 m | Which cells are green or paved. The balance does not invent a soil class. Hydrologic soil group D stays an assumption on the drainage side only. |
| Buildings, sky view, shade, frontal area | The existing geometry | Shade multiplies the shortwave. Shelter reduces `U_local`. |
| Wind inlet | Planning Department site-wind table already committed | `U_inlet`. It is a 2000–2009 climatology, not a live observation. Say that on the card. |
| Skin check | The three clear Landsat scenes already measured | Check only. Never the field the balance overwrites. |

Constructed, and labelled as constructed:

| Forcing | How |
|---|---|
| Shortwave | FAO-56 clear-sky `Rso = (0.75 + 2×10⁻⁵ · z) · Ra`, times the King's Park bright-sunshine fraction `n/N`, times `(1 − shade)` from the mask the code already computes. King's Park sets the daily magnitude at one station about 20 km away. It is not a per-cell measured grid. |
| Wetness `β` | The scenario rainfall in mm/h, the same number the drainage ledger receives. No Hong Kong study was found that ties a design storm to a measured skin-temperature drop, so the cooling rests on `QE = E · L_v` and the output says so. |
| Local wind | `U_local = U_inlet × openness`, where openness comes from the shelter index already computed. A stored OpenFOAM speed may replace it later for a bearing that already has a solve. No CFD on a slider tick. URock is GPL and is not imported. |

Held back until Edwin decides, and not required for the first slices:

| Input | Why it waits |
|---|---|
| Live Observatory current weather as a paid-study picture | data.gov.hk allows commercial use with attribution. The Observatory's own conditions ask for written authorisation and bar sale. The conflict is unresolved. Tests and the validation scenes use cached, cited files, not a live call inside a customer report. |
| Albedo and emissivity from MODIS | About a kilometre. Useless as a 5 m map of this window. A stated per-class assumption is the working choice below, printed on every output. |
| Soil moisture | Not published for Hong Kong at this resolution. Wetness comes from the rainfall scenario, not from a soil product. |
| Pipe capacity | Licence not open. |

**Working choice for the missing surface properties.** Each land class carries an albedo and an emissivity in a new reference file. The file's status line is `STATED_SCREENING_ASSUMPTION_NOT_A_HK_MEASUREMENT`. The run prints that line. The values are arguments to the stepper. They are not hidden in the formula. Changing them is a visible scenario edit. They are not adjusted to force the site mean onto 41.3 °C. If Edwin later chooses a named global fallback instead, only this file changes.

`C_h` is the same kind of entry: one number, one source line, required. The first tests pass their own fixture coefficient so the coupling can be proved before a site value exists. A grid run refuses while the source line is empty.

## 4. How a scenario moves the picture

The temperature control on the new field sets **air** temperature. It does not pin the skin mean. Rain, wind speed, and wind bearing have to change the pattern.

| Control | Must do |
|---|---|
| Wind speed | Widen the gap between an open cell and a sheltered cell. |
| Wind bearing | Rotate which cells are sheltered. |
| Rain | Cool a wet cell relative to the same cell when dry. The open cell cools more than the sheltered cell. |
| Air temperature | Move skin by less than the air change, and by a different amount in the open cell than in the sheltered cell. |
| Tide | Drainage only. The balance does not read it. |

A test that only checks the site mean is not an acceptance test.

## 5. Slices

Each slice is done only when its test is green and no scoring-path number has moved. `DRAINAGE_STANDARD_MM_H` stays 134. The Landsat field's tests stay green without editing their expected pictures.

### Slice 1 — the stepper

New module `backend/app/services/surface_balance.py`. One function, no I/O:

`step_skin(T_s, R_net, T_air, q_air, U_local, beta, alpha, epsilon, C_s, C_h, dt) → T_s`

Missing `alpha`, `epsilon`, or `C_h` raises. `U_local ≤ 0` raises rather than dividing by zero. The function does not read a land-cover table and does not know about Hong Kong.

**Done when** `tests/test_surface_balance.py` shows: an open cell ends cooler than a sheltered cell when the air is cooler than the skin; a wet cell ends cooler than the same cell dry; a missing albedo raises.

### Slice 2 — resistances and wetness

`r_a = 1/(C_h · U_local)` and `β` from a wetness store. Rain adds water up to a stated capacity. Evaporation removes it. Both the capacity and `C_h` are arguments.

**Done when** `r_a` falls as `U_local` rises, `β` moves from 0 to 1 with wetness, and the wet-versus-dry gap is larger for the open cell than for the sheltered cell.

### Slice 3 — shortwave from a real formula and a real sunshine file

`backend/app/services/clear_sky.py` implements FAO-56 `Ra` and `Rso` for a latitude, a day, and an elevation. A committed table holds King's Park bright-sunshine hours for the three Landsat scene dates already in `heat_class_calibration.json`, with the data.gov.hk URL and the retrieval date in the file header, and a line that commercial use of Observatory material is unresolved.

The shade mask already computed multiplies the flux. Cells in shade receive no direct shortwave from this term.

**Done when** a test reproduces a hand-computed `Rso` for a known day and latitude, and the sunshine fraction for 3 September 2022 is read from that file rather than typed in the test.

### Slice 4 — local wind from data already committed

`U_local` from the committed Planning Department inlet and the existing shelter field. The inlet's season and height are named on the card. The card says the table is a climatology, not today's wind.

**Done when** rotating the bearing changes which fixture cells are sheltered, and a faster inlet widens the open-versus-sheltered skin gap from slice 1. No network call.

### Slice 5 — one hour on the real grid, as a separate field

A function `solve_skin_hour(grids, scenario)` runs slice 1 over the 117 by 148 cells. Scenario carries air temperature, humidity, rainfall, bearing, and speed. Albedo and emissivity come from the stated per-class file. The return value includes:

- `skinC` and `anomalyC` (departure from the solved mean, not from the Landsat mean)
- `status`: `SCREENING_SURFACE_BALANCE_NOT_A_FORECAST`
- the assumption register: stated albedo, emissivity, `C_h`, King's Park sunshine rather than a local pyranometer, no Hong Kong wet-event check, soil group not used
- `furtherInformation` if a class has no albedo row

It does not write the Landsat heatmap and does not read or write the drainage standard.

**Done when** a test runs one hour on a tiny fixture grid cut from the real land-class and shelter arrays, the screening label is present, an empty albedo source raises, and `DRAINAGE_STANDARD_MM_H` is still 134.

### Slice 6 — the Landsat check, which does not tune

A script compares green cells with paved cells on each of the three clear scenes, using the land-class split already used for `heat_class_calibration.json`. It prints the solved gap and the measured gap (1.1–2.8 °C). It does not modify albedo, emissivity, or `C_h`.

The absolute site mean on 3 September 2022 is printed next to 41.3 °C and is not a pass/fail target. Matching it by editing the assumptions is a failed check, even if the number lands.

**Done when** the script exits 0 if it produced the report, including when the gap is outside 1.1–2.8 °C. A wrong-sign gap (green warmer than paved) exits 1. Being outside the band is a reported result, not a silent retune. Jia and Wang (2024) bracket a district-scale greenspace effect of about 0.27–1.56 °C and a city-scale effect of about 3.08 °C. Those are areal means. This check is a within-window cell contrast. The report says that, and it does not compare against an air-temperature figure or against SOLWEIG.

### Slice 7 — show it, under its own name

A new overlay, not the Heat toggle. The control reads **Solved skin**. The caption states screening surface balance, stated albedo and emissivity, King's Park sunshine, and that the Heat toggle is still the Landsat departure. The picture is the solved field drawn continuously. It does not use the ±0.4 °C cutoff that hides the Landsat anomaly.

The rainfall and wind controls for this overlay are the scenario on the balance. The existing Heat slider continues to pin the Landsat mean until Edwin decides otherwise.

**Done when** both pictures can be on screen, each caption names its quantity, and a wind-speed change on Solved skin moves the open-versus-sheltered contrast. The browser check is that change, not a single screenshot.

## 6. What this plan will not do

- Import SOLWEIG, UMEP, URock, pysheds, or OpenFOAM into the service.
- Re-solve CFD when a slider moves.
- Vendor a SUEWS file before Edwin accepts MPL-2.0 in the running service.
- Commit DSD pipe geometry or a `drainage_capacity` grid.
- Draw Deep Bay buffer zones, NEF 25 contours, or Schedule 2 areas. They are not published as geometry.
- Replace the Heat toggle, the 12 °C air offset, or the 134 mm/h proxy.
- Set a percentage accuracy target. The ranking check against a pipe-network model is a drainage exercise in the funding memo, not this balance.
- Claim a forecast, a comfort index, or a Drainage Impact Assessment.

## 7. Still Edwin's

1. Whether a stated albedo and emissivity are acceptable, or whether a coarse global product must be used instead. This plan proceeds with the stated card so the engine can run. Reversing it changes one file.
2. Whether `C_h` may be a stated bulk coefficient. The grid run stays refused until that source line is filled.
3. Whether the solved skin field may later replace the Landsat scoring field, and what evidence would allow it. Until then it is a second picture.
4. Whether Observatory feeds may appear in a paid study. Development uses cached cited files either way.
5. Whether one MPL-2.0 SUEWS file may be vendored for the storage or radiation closure.
6. Whether the Planning Department wind table, already in the product, may force this field. This plan uses the committed table and keeps the climatology label.

## 8. Order

Slice 1, then 2, then 3 and 4 in either order, then 5, then 6, then 7. Slice 6 does not block slice 7. A gap outside 1.1–2.8 °C is shown, not tuned away. No slice changes a number on the current Heat or Flood path.
