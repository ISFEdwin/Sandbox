# Direction review against Hong Kong planning and engineering practice

**Status:** review of the screening model's method against the primary HK documents.
**Date:** 5 December 2026.
**Verdict in one line:** the *stance* is right and unusually well grounded, but three
of the four scored quantities are computed in a way that a HK drainage engineer or
an AVA practitioner would not recognise, and one of them (heat) is built on a metric
the literature has now shown to be a poor surrogate.

This document answers two questions: **is the direction correct?** and **what
research should be integrated?** It cites only primary sources — the DSD manual, the
development bureau circulars, the HSK/HT planning documents, the AVA technical
circular, and peer-reviewed performance literature. Nothing here is a new dataset;
the point is that the gaps are *methodological*, not a shortage of data.

---

## 1. Verdict per axis

| Axis | What we do now | What HK practice does | Verdict | Action |
|---|---|---|---|---|
| Runoff / flood | SCS-CN over 5 m grid + D8 cascade; reports unstored volume, flood extent >0.30 m | Rational Method ≤1.5 km², else hydrograph + 1-D hydraulics; DIA reports hydrographs, flood **levels** and velocities at 2/10/50/200 yr [1][3][4] | **Overreach** — a runoff index presented as flood extent | Keep the volume delta; demote "flood extent" to a *relative surface-water index* and say it is not a DIA output |
| Design storm | 134 mm/h, 50-yr | HKO HQ 60-min 50-yr = **134 mm/h** [2] | **Correct** | Keep; add 2/10/100/200 yr and the climate allowance |
| Curve number | CN 72 for permeable paving on HSG D | SDM tabulates **no** curve numbers and uses C = 1.0 for developed urban areas [1] | **Invented parameter** | Relabel as a runoff-coefficient proxy, or switch the peak to the Rational Method |
| Tide | Tailwater boundary on the outfall | SDM §6.4: design flood level = higher of (T-yr sea level + X-yr rainfall) or (X-yr sea level + T-yr rainfall), X = 10 [1] | **Mechanism missing** | Implement the combined rule; it is the dominant driver on a Deep Bay polder |
| Heat | Landsat-anchored LST departure from site mean | UC-AnMap thermal load, **PET** (neutral 28.1 °C), HKHI / WBGT [32][34][35][36] | **Metric not defensible** | Report PET; keep LST as a supporting surface layer |
| Wind | Prevailing rose + streamlines + shelter allowance | VR = Vp/V∞ at 2 m; Initial vs Detailed AVA; SVR/LVR test points, 16 directions [16] | **Visualisation, not an assessment** | Report SVR/LVR; adopt the UCM 80 %/95 % test, labelled *proposed* |
| Interventions | Point efficiencies per measure | Blue-green drainage infrastructure as policy [5]; depth-dependent, computed volumes [22][23][28] | **Right family, wrong arithmetic** | Use ranges, make effectiveness decay with depth, compute tank/basin volumes |
| Screening stance | "Not a permit, not a DIA" | TC 1/06 itself: the framework "does not provide an absolute benchmark standard" [16] | **Correct and well aligned** | Keep; this is a strength, not a hedge |

---

## 2. Where the direction is right

**The screening stance is not a hedge — it is the same position the Government
takes.** The AVA technical circular says its own framework "does not provide an
absolute benchmark standard against which the air ventilation impacts can be
confirmed to be acceptable or unacceptable" [16]. A tool that refuses to issue a
determination is therefore aligned with HK practice, not apologising for itself.

**Two of the three design numbers are already correct.** The SDM's IDF tables give
HKO Headquarters 60-minute intensities of 72.5 / 107 / 134 / 145 / 155 mm/h at
2 / 10 / 50 / 100 / 200 years, and HSK/HT falls in the HKO HQ zone — only Tai Mo
Shan, West Lantau and North District get separate zones [2]. The committed
**134 mm/h 50-year** figure is right, and right for the right rainfall zone. The
Black Rainstorm threshold of ~70 mm/h is also correctly stated.

**The 7 Sep 2023 event is the correct calibration target.** Its published peak hour
of 158.1 mm exceeds the 50-year design intensity of 134 mm/h [2], which is exactly
why that night flooded: the storm outran the design standard. Using it as the
back-test is defensible in a way that using flood blackspots would not be — DSD has
retired the blackspot list in favour of **flood-prone areas**, and only 4 blackspots
remain after 127 were eliminated since 1995 [6][7].

**The intervention set is the officially encouraged approach.** DEVB's technical
circular on Blue-Green Drainage Infrastructure explicitly asks that DIA projects
"actively consider the incorporation of Blue-Green Elements", and names Sponge City,
SuDS and Low Impact Development as the same family [5]. The HSK/HT documents commit
to precisely these: "bio-swale, porous pavement, rain garden, green roof as well as
blue-green infrastructure will also be pursued" [11], and the EIA identifies
"rainwater harvesting, roadside bioretention swales, blue-green infrastructure,
flood retention facilities" [9]. The tool is modelling the right things.

---

## 3. Where it is wrong or overreaches

### 3.1 Flood depth and extent are not screening quantities in HK

A Drainage Impact Assessment must demonstrate that "with the implementation of
necessary mitigation measures, the project will not cause an unacceptable increase
in the risk of flooding", and must report "changes to surface runoff hydrographs for
2, 10, 50 and 200 years return period flood events", "change in flood storage", and
flood levels and velocities [3][4]. The SDM's method is the Rational Method up to
1.5 km², then hydrograph routing and 1-D hydraulic analysis [1].

SCS-CN produces a runoff **depth** with no timing. D8 produces a flow **path** with
no capacity. Neither produces a flood **level**, which is the quantity DSD assesses.
The model should keep the volume delta — a genuine, defensible *relative* index — and
stop calling the depth raster a flood extent. The SDM's own words give the honest
framing: "There is no single preferred method for runoff estimation. A chosen model
for any given application should be calibrated and validated with rainfall-runoff
data, whenever possible" [1]. That both licenses a screening method and demands the
validation we have not yet done.

### 3.2 The curve number is a US import with no HK basis

The SDM does not tabulate curve numbers at all, and uses a runoff coefficient of
**C = 1.0** for developed urban areas [1]. There is no published HK curve-number or
Hydrologic Soil Group mapping. `CN 72` is therefore not "an assumed mid value for
HSG D" — it is a parameter from a scheme HK drainage practice does not use, which
also implies materially less runoff than C = 1.0. Either relabel it as a
dimensionless runoff-coefficient proxy with a stated range, or move the peak-flow
calculation onto the Rational Method and keep CN only as the relative comparison
index it actually is.

### 3.3 The tide mechanism is the one that matters, and it is missing

SDM §6.4 requires the design flood level to be the higher of a T-year sea level
combined with X-year rainfall, or an X-year sea level with T-year rainfall, with
X = 10 where T = 50, 100 or 200 years [1]. HSK/HT is a flat, polderised Deep Bay
plain where the OZP itself records that "areas adjoining TSW New Town along Ping Ha
Road are located in the flood plain and flooding is evident" [11][12]. A
rainfall-only model with tide as a passive tailwater misses the dominant mechanism
at this site.

### 3.4 The climate allowance is absent

The SDM's 2024 corrigendum carries a design allowance for climate change of
**+11.1 %** (mid-century) and **+16.0 %** (end of century) [2]. Every depth and
volume in the tool is currently a present-day figure. Offering a climate-adjusted
case is a single multiplier and the most cheaply won credibility in the whole build.

### 3.5 Heat is the weakest axis, and the literature has recently settled why

HK planning measures heat in **air** terms: the Urban Climatic Map's thermal load,
PET as the "synergising indicator" with a neutral value of 28.1 °C for typical HK
summer conditions [32], and the Hong Kong Heat Index and WBGT operationally
[34][35][36]. Published HK UHI intensity is always a station air-temperature
difference — 2–3.5 °C average, above 10 °C in the urban centre, 12 °C extreme
[31][33].

A 2025 review states the problem directly: land surface temperature "is a poor
surrogate for near-surface air temperature, physiologically relevant human thermal
comfort, or direct human heat exposure", its daytime spatial correlation with air
temperature is "weak and sometimes absent", the diurnal cycle of the urban heat
island "is usually opposite for LST and SAT", and retrieval errors reach 3.0–5.0 °C
[37]. Reporting "departure from the site mean" compounds it: an anomaly deletes the
absolute reference a threshold needs, since +2 K means different risk at 28 °C and
at 34 °C.

Validation is available without new instrumentation: HKO's own station air
temperature and heat-index open data [34][35], and the 17-station Local Climate Zone
network that found past HK intensities "may have been underestimated" [38]. The only
HK precedent for validating satellite thermal data is night-time ASTER work with a
1.1 °C bias, valid only on calm clear winter nights [33] — which is the honest
accuracy claim to make, rather than an air-temperature equivalence.

The heat axis is also **beyond what HSK assessed** — the EIA has no heat or thermal
chapter, and the only committed heat measure is district cooling for non-domestic
sites [8][9][10]. That is an opportunity, not a defect, but it must be labelled as
an addition rather than presented as a replication of the study.

### 3.6 Wind streamlines are a picture, not an assessment

HK's method is explicit. "Wind Velocity Ratio (VR) should be used as an indicator of
wind performance", defined as Vp/V∞ at pedestrian level [16]. An Initial Study may
use CFD and may reduce directions only if the retained set covers at least 75 % of
the year; a Detailed Study uses a wind tunnel, all 16 directions and their
probabilities, and reports Site VR over 30–50 perimeter points and Local VR over
50–80 points [16]. The HKUST/PlanD Urban Climatic Map proposes a pass test:
80 % of test points at ≥1 m/s annual and summer median, and 95 % at ≥0.6 m/s [17] —
though that criterion was **proposed, not adopted** into the circular [20]. Where a
quantitative study is not attempted at all, HK falls back to a prescriptive route:
ground coverage no more than 65 %, tower permeability per PNAP APP-152, and greenery
of no less than 30 % [17][18], with the planning guidelines asking schemes to
"identify and maintain existing district and local wind corridors" [19].

The wind *input* we already use is legitimate: PlanD's simulated site wind
availability data is a 10-year RAMS run at 0.5 km resolution, reported at 200, 300
and 500 m above terrain [21], which is why the site rose is worth having. The
problem is only what is done with it.

A prevailing rose is an *input* in this method and a streamline plot is an
*illustration*. Neither is an output. The tool is currently one step upstream of
even the qualitative Expert Evaluation. Reporting a probability-weighted VR over a
perimeter ring would convert it into a recognised screening output; that is a
contained piece of work, not a rebuild.

### 3.7 Point efficiencies applied to a design storm are the classic error

Every performance source shows the same shape: effectiveness is strongly
non-linear in rainfall depth. Green roofs retain an annual mean of 56 ± 20 % but
per-event retention ranges 0–100 % with a mean of 62 %, collapsing once the substrate
saturates [22][27]. Bioretention averages 56 % with underdrains and 89 % without
[25], and 63 ± 26 % across 50 field assets [26]. Detention basins reduce volume
34–85 % and peak 83–93 % [28], and USGS found outflow exceeded inflow in some storms
for several BMP categories [28]. Trees intercept 11.1–27.3 % of annual rainfall on
canopy area, which is millimetres per event, not a site-wide percentage [29][30].

Applying an annual-average percentage to a design storm is therefore the single most
common way these tools mislead. Two related errors to avoid: summing percentages
across stacked measures (they compete for the same runoff), and crediting a measure
across its whole footprint when it only receives runoff from a contributing area.

An underground tank is not a percentage at all — it stores its design volume, so the
honest treatment is a computed `area × depth × porosity` with a stated outlet
assumption, and void ratios of 0.30 for aggregate and above 0.90 for geocellular
units [23]. The HK pervious-paving trial is the best local evidence available: it
"retain[ed] all rainfall events during the whole monitoring period", with void ratio
around 0.4 for washed coarse aggregate [24]. Cool pavement has **no** hydrological
evidence and should score zero on runoff.

### 3.8 Two scale and citation problems

The committed HSK flood works are regional, not plot-level: "a regional park of
about 12 ha with flood storage lakes, a floodable district open space of about
8.8 ha", plus "drains of about 15.2 km long and box culverts of about 8.1 km long"
[14], with three retention sites identified in the P&E study [12]. A 1.5 m storage
polygon and a 14 m tank are a different object, and should be presented as
plot-scale analogues rather than equivalents. Cool surfaces and underground
reservoirs have no HSK counterpart at all [11][12].

Population is inconsistent across the source documents: 218,000 in the EIA and AVA
[8][13], 252,400 in the draft OZP explanation [11], and 183,900 *new* residents in
the 2024 paper [14]. The tool should quote one and name it. The approved plan is now
**S/HSK/4** (gazetted 29 September 2026, 707 ha), so citations to S/HSK/3 are
out of date.

One further context point: the plan is not uncontested. The Hong Kong Bird Watching
Society's submission on the Stage 3 engagement argued the roadmap "is likely to
promote or facilitate 'destroy first, build later' events" and objected to the loss
of "about 100 hectares of agricultural land" [15]. A screening tool that reports
environmental deltas without acknowledging the plan's contested status will read as
advocacy rather than analysis; noting it costs one sentence.

---

## 4. Research worth integrating, ranked by value per unit of work

1. **DSD's flood-prone-area list, not blackspots, as the validation target** [6][7].
   DSD has replaced the blackspot list, and only 4 blackspots remain. This corrects
   the validation plan, not just the citation.
2. **SDM §6.4 combined fluvial–tidal design level plus the climate allowance**
   [1][2]. Two rules, both cheap, and together they are the difference between a
   rainfall calculator and something a drainage engineer will engage with.
3. **PET as the heat metric, HKHI/WBGT as the operational alternative** [32][34][35][36],
   with LST demoted to a supporting layer and the ±2–3 K daytime surface uncertainty
   stated [37].
4. **DEVB TC(W) 9/2020 as the policy hook** [5]. It turns "we invented some
   interventions" into "we model the measures the Government asks DIA projects to
   consider".
5. **VR-based wind reporting (SVR/LVR), with the UCM 80 %/95 % test labelled
   proposed** [16][17][20].
6. **Depth-dependent GI performance ranges** from C753, EPA, USGS and the
   meta-analyses, with computed volumes for tanks and basins [22]–[28].
7. **Scale-matched demonstration** using HSK's own committed measures — the 12 ha
   flood lake and 8.8 ha floodable open space [14] — so the showcase is recognisable
   to a reviewer who knows the plan.

---

## 5. Numbers to pin

| Quantity | Value | Source |
|---|---|---|
| 60-min rainfall, HKO HQ, 2/10/50/100/200 yr | 72.5 / 107 / 134 / 145 / 155 mm/h | [2] |
| 24-hour rainfall depth, 50/100/200 yr | 495 / 558 / 623 mm | [2] |
| Design return periods | trunk 200 yr; branch 50 yr; rural channel 50 yr; village/polder 10 yr | [1] |
| Climate change allowance | +11.1 % mid-century, +16.0 % end-century | [2] |
| Rational Method catchment limit | 1.5 km² | [1] |
| Runoff coefficient, developed urban | C = 1.0 | [1] |
| Permeable paving | no runoff for events ≤5 mm; void 0.30 (aggregate) / >0.90 (geocellular); ~0.4 HK washed aggregate | [23][24] |
| Bioretention volume reduction | 56 % underdrained / 89 % unlined; 63 ± 26 % field | [25][26] |
| Green roof retention | 56 ± 20 % annual; per-event 0–100 %, mean 62 % | [22][27] |
| Detention basin | volume 34–85 %; peak 83–93 % | [28] |
| Tree canopy interception | 11.1–27.3 % of annual rainfall on canopy area | [29][30] |
| Wind pass test (proposed) | 80 % of points ≥1 m/s; 95 % ≥0.6 m/s | [17][20] |
| HK Heat Index warning level | ~30 | [34] |
| PET neutral, HK summer | 28.1 °C | [32] |
| HK UHI intensity | 2–3.5 °C average; >10 °C centre; 12 °C extreme | [31][33] |

---

## 6. What this means for "the data is not quite there yet"

The reviewers are right, but not for the reason the phrasing suggests. The data is
there: terrain, land cover, buildings, rainfall, wind and the design standards are
all cited public sources, and the capability report now states that per axis. What is
missing is **method conformance** on three axes and **one validated event**.

The shortest credible path is therefore not more datasets. It is:

1. relabel the flood output as a relative surface-water index and stop implying a
   DIA-grade flood extent;
2. add the SDM combined fluvial–tidal rule and the climate allowance;
3. change the heat metric to PET;
4. report wind as VR at test points;
5. make GI effectiveness depth-dependent and compute tank volumes; and
6. run the 7 Sep 2023 event against DSD's flood-prone-area list as the L3 back-test.

Items 1–5 are relabelling and arithmetic. Item 6 is the only one that needs new
evidence, and the event is already in the model.

## 7. Limits of this review

The SDM's "C = 1.0" is an OCR artefact in the PDF and is paraphrased, not quoted.
The EIA's water-quality chapter returned only a frameset, so drainage discussion
inside it could not be confirmed. The S/HSK/4 Explanatory Statement is served only
through the statutory-plan viewer, so OZP quotes are from S/HSK/3. The UCM final
report is quoted at second hand from TPB Paper 8972. UTCI is represented only by a
paywalled abstract, so HK practice is characterised as PET- and HKHI-based. The
PlanD site-wind methodology report was not fetched.


## Sources

[1] https://www.dsd.gov.hk/EN/Files/Technical_Manual/technical_manuals/SDM_2018_5th.pdf
[2] https://www.dsd.gov.hk/EN/Files/Technical_Manual/technical_manuals/Corrigendum_No.1_2024_Stormwater_Drainage_Manual.pdf
[3] https://www.dsd.gov.hk/EN/Files/Technical_Manual/dsd_Guidelines/Advise_Note_1.pdf
[4] https://www.devb.gov.hk/filemanager/technicalcirculars/en/upload/17/1/C-2006-02-0-1.pdf
[5] https://www.devb.gov.hk/filemanager/technicalcirculars/en/upload/377/1/C-2020-09-01.pdf
[6] https://www.dsd.gov.hk/EN/Flood_Prevention/Our_Flooding_Situation/Flood_Prone_Areas/index.html
[7] https://www.dsd.gov.hk/uploads/page/Publicity_and_Publications/DSD%20in%20Brief%2023-24%20Eng%20%28website%29.pdf
[8] https://www.epd.gov.hk/eia/files/applications/en/pp_291/eia_1886/progress/action_1883/ES/Eng/ES%20%28Eng%29.htm
[9] https://www.epd.gov.hk/eia/files/applications/en/pp_291/eia_1886/progress/action_1883/EIA/Text/HTML/15%20Conclusion.htm
[10] https://www.epd.gov.hk/epd/sites/default/files/epd/english/boards/advisory_council/files/EIA-Paper-7-2016.pdf
[11] https://www.tpb.gov.hk/en/plan_making/S_HSK_3/s_hsk_3_e.pdf
[12] https://www.legco.gov.hk/yr16-17/english/panels/dev/papers/dev20161108cb1-1192-2-e.pdf
[13] https://www.pland.gov.hk/file/resources/ava_register/government/pdf/AVRG143_Details.pdf
[14] https://www.legco.gov.hk/yr2024/english/panels/dev/papers/dev20240123cb1-48-3-e.pdf
[15] http://hkbws.org.hk/web/chi/documents/conservation_submissions/PublicEngagement/20150916_HSK_NDA_PE3_HKBWS.pdf
[16] https://www.devb.gov.hk/filemanager/en/content_679/hplb-etwb-tc-01-06.pdf
[17] https://www.tpb.gov.hk/en/papers/TPB/1001-tpb_8972.pdf
[18] https://www.bd.gov.hk/doc/en/resources/codes-and-references/practice-notes-and-circular-letters/pnap/APP/APP152.pdf
[19] https://www.pland.gov.hk/file/tech_doc/hkpsg/sum/pdf/sum_ch11_en.pdf
[20] https://www.cuhk.edu.hk/research/SED/publication/2020_Edward_BldgEnv.pdf
[21] https://www.pland.gov.hk/pland_en/resources/site_wind/site_wind/index.html
[22] https://www.sciencedirect.com/science/article/pii/S2772411522000301
[23] https://media.marshalls.co.uk/image/upload/v1581417015/The_SuDs_manual.pdf
[24] https://www.dsd.gov.hk/EN/Files/Technical_Manual/RnD_reports/RD1079.pdf
[25] https://www.epa.gov/system/files/documents/2021-11/bmp-bioretention-rain-gardens.pdf
[26] https://www.sciencedirect.com/science/article/pii/S002216942501501X
[27] https://www.sciencedirect.com/science/article/pii/S0921344921001841
[28] https://pubs.usgs.gov/sir/2014/5037/pdf/sir2014-5037.pdf
[29] https://www.chesapeakebay.net/files/documents/utc_literature_synthesis_update_aug31_draft_attachment_b.pdf
[30] https://hess.copernicus.org/articles/23/3865/2019
[31] https://www.hko.gov.hk/en/publica/reprint/files/r923.pdf
[32] https://www.cuhk.edu.hk/research/SED/publication/Lau2022_Chapter_UrbanClimaticMap.pdf
[33] https://journals.ametsoc.org/view/journals/apme/48/4/2008jamc2001.1.xml
[34] https://www.weather.gov.hk/en/Observatorys-Blog/101805/Knowing-more-about-Very-Hot-Weather-Warning
[35] https://pubmed.ncbi.nlm.nih.gov/26546311
[36] https://www.labour.gov.hk/common/public/oh/Heat_Stress_GN_en.pdf
[37] https://arxiv.org/abs/2509.16568
[38] https://pmc.ncbi.nlm.nih.gov/articles/PMC3613573
