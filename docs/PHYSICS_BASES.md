# Physics bases — rainfall, surface temperature, drainage

Dated 2 December 2026. This file records the sources the next physics work
stands on, and the first code that reads them. [PIPELINE.md](PIPELINE.md) is
the preparation spec. If the two disagree about a stage or an acceptance
figure, PIPELINE.md wins. Nothing here is a scored result: the run still uses
the published design storm, the 134 mm/h rural drainage standard, and the
Landsat surface-temperature field.

The DeepTech100+ deck (slide "Time to market") puts the next engineering block
as months 1–3: refine the physics and simulation engine, and add phasing.
Phasing is still unbuilt (STATUS §3). This pass starts the physics refinement
only.

## What the scoring path already is

| Axis | What a run uses | What it is not |
|---|---|---|
| Rainfall | A named hyetograph. The default reconstructed 7 Sep 2023 series peaks at the published 158.1 mm hour. The 50-year rural block is 134 mm/h. The live Observatory current-weather feed is rainfall since midnight and is returned with `usableAsIntensity: false`. | A gauge trace of that storm. An intensity invented by dividing the since-midnight total. |
| Surface temperature | Landsat skin temperature, shown as the departure from the site mean, plus a capped wind-shelter allowance from frontal-area density. | Air temperature. A surface-energy-balance model. A velocity ratio. |
| Drainage | Curve-number runoff, on-site storage, and the DSD rural main-channel standard of 134 mm/h as a district-wide proxy. | A pipe network. An outfall rating. A Drainage Impact Assessment. |

Those three stay in their own units. This work does not add a combined score.

## Government sources, read on 2 December 2026

### Drainage records

Catalogue: [Drainage Records](https://data.gov.hk/en-data/dataset/hk-dsd-dsd_psi_1-drainage-record),
package `hk-dsd-dsd_psi_1-drainage-record`. The CKAN `package_show` response
has `isopen: false` and no `licence_id`. The note on the package says the
release matches the pipes and manholes on Lands Department GeoInfo Map. The
field dictionary is the DSD
[Data Dictionary of Drainage Records](https://www.dsd.gov.hk/datagovhk/data_dict/Data_Dictionary_of_Drainage_Records_eng.pdf).
Width and height are millimetres. Invert levels are mPD.

The stormwater-pipe FeatureServer answered without a key:

`https://services3.arcgis.com/6j1KwZfY2fZrfNMR/ArcGIS/rest/services/Pipe_(Stormwater)_in_Hong_Kong/FeatureServer/0`

`maxRecordCount` is 2000. The layer spatial reference is EPSG:3857. The fields
actually returned are `FEAT_NUM`, `FR_PNT`, `TO_PNT`, `WIDTH`, `HEIGHT`,
`SHAPE_DESCRIPTION`, `US_IL`, `DS_IL`, `GEOMETRY__Length`. There is no
`MATERIAL` and no `CMPU_LEN` on this layer, so a roughness cannot be read from
the record and the length used in code is `GEOMETRY__Length`, treated as
metres because the layer is in Web Mercator.

A `returnCountOnly` query on the committed wet-grid bounds
`(113.9922, 22.431, 113.9994, 22.4363)` returned **412** stormwater pipes.
Three attribute rows from that extent, geometry not stored:

| FEAT_NUM | Shape | Width mm | Height | US_IL | DS_IL | Length m |
|---|---|---|---|---|---|---|
| SWD1036053 | Circular | 1200 | null | 2.64 | 8.37 | 2.76 |
| SWD1036287 | Circular | 600 | null | 8.21 | 7.72 | 12.55 |
| SWD1036082 | Circular | 375 | null | 8.17 | 8.08 | 1.75 |

The first row falls downstream-up. The capacity check refuses it. Circular
pipes in this layer leave height empty; the diameter is the width. That is the
observed schema, not a guessed diameter.

PIPELINE.md's acceptance line still says 414 pipes, 279 manholes and 4 box
culverts. The 412 figure does not replace that line. The manhole service
`Manhole_(Stormwater)_in_Hong_Kong` returned a count of 0 for the same
envelope, which is not yet explained, and the box-culvert path service was not
successfully queried in this pass. Neither count is treated as a result.

Raw pipe geometry is not written into the repository.

### Rainfall and tide

| Feed | URL | What it is |
|---|---|---|
| Rainfall in the past hour | `https://data.weather.gov.hk/weatherAPI/opendata/hourlyRainfall.php?lang=en` | Millimetres in the one hour ending at `obsTime`, per automatic station. Provisional. Usable as an hourly intensity, with that label. |
| Current weather | `https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en` | Already used. Rainfall since midnight is not an intensity. |
| Astronomical tide, Tsim Bei Tsui | `https://data.weather.gov.hk/weatherAPI/opendata/opendata.php?dataType=HHOT&station=TBT&year=2026&rformat=json` | Predicted hourly heights for Deep Bay. Named for a later tailwater. Not applied to the storm. |

The hourly feed on 2 December 2026, 15:15 HKT, listed 36 stations. Lau Fau Shan
(`RF001`) and Wetland Park (`RF002`) are the northwest New Territories names in
that list. Neither is selected as the Hung Shui Kiu gauge. Selecting one needs
a distance this pass did not compute.

Documentation: [HKO Open Data API](https://data.weather.gov.hk/weatherAPI/doc/HKO_Open_Data_API_Documentation.pdf).

### Place and terrain, already in the project

CSDI is the catalogue in front of the departmental services. The site-wind
grid already comes from Planning Department data on data.gov.hk. Terrain in
the committed window is Open3Dhk. Land cover is ESA WorldCover. Surface
temperature is anchored to one clear Landsat scene,
`LC08_L2SP_122044_20220903_02_T1`. Those stay the committed inputs. This pass
did not download a new scene.

## Open source we will not put on the runtime path

The scoring engine stays the arithmetic already in `sandbox_model.py` and
`temperature_field.py`. A second solver beside it would be a second physics,
and a GPL library imported into the service would put the service under that
licence. The tools below are reference checks and method notes.

| Tool | Licence, as published | Use |
|---|---|---|
| [pysheds](https://github.com/pysheds/pysheds) | GPL-3.0 | Priority-flood, D8 and accumulation. A notebook cross-check of `scripts/hydrology.py`. Not imported. |
| WhiteboxTools | PLAN.md already classes the open tools as reference-only | The same cross-check, especially breaching versus filling. Not added to `requirements.txt` in this pass. |
| [SOLWEIG / UMEP](https://github.com/UMEP-dev/solweig) | GPL-3.0 | Mean radiant temperature and thermal comfort from a DSM and a radiation budget. That is a different quantity from the Landsat skin temperature this project reports. Replacing the anchored field with it would move every heat number and would claim an energy balance the screening label refuses. |
| EPA SWMM | The public reference urban-drainage model | The network model this screening is not. A later comparison can ask whether layouts rank in the same order. It is not the engine. |

`richdem` is already recorded on the wet-grid sidecar as unusable on this
machine without GDAL headers. That note stands.

## What the code now does

| Module | Behaviour |
|---|---|
| `app/pipeline/sources/featureserver.py` | Pages on `resultOffset` until the feature count equals `returnCountOnly`. A short page is an error, not a layer. |
| `app/pipeline/sources/dsd.py` | Queries the stormwater-pipe service with `returnGeometry=false`. Builds one record per `FEAT_NUM`. |
| `app/pipeline/hydraulics.py` | Manning full-flow for a circular or rectangular section. Refuses a missing dimension, a missing roughness, an unknown shape, or a slope that is not positive. |
| `app/pipeline/sources/hko.py` | Parses `hourlyRainfall.php`. A missing station or a non-numeric value produces no rainfall number. |

`hourly_storm_simulation` does not call any of these. With no Manning n, every
pipe discharge is a refusal. Supplying an n is a stated assumption on that
call; it still does not change the district ledger.

## Still open

- Confirm the DSD licence before any derived `drainage_capacity.npy` is committed.
- Explain the zero manhole count, and read the box-culvert path with its real service name (`Box_Culvert_and_Tunnel_Path_(Stormwater)_in_Hong_Kong`).
- Choose a rainfall station by distance, then decide whether a provisional hourly reading may drive a run. It must stay labelled provisional.
- Add phasing (STATUS §3 row 16, TODO B6). This pass does not.
- Keep SOLWEIG, pysheds and SWMM off the request path. A ranking check against a detailed model is the deck's Prototype 1 accuracy gate, and it needs its own stated comparison, not a silent replacement of the screening numbers.
