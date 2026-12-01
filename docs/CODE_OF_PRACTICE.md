# Code of Practice — what a government-criteria fit assertion is

**Status.** This is the Code of Practice TODO A4 asks for: the liability section (G5) plus the four
operating sections — inputs, size bands, disclosure rules, and the dispute path (G16, 28 Nov 2026).
**As at 28 November 2026.**

## What a fit assertion is

A fit assertion is a broad-brush reading of facts a party has declared, against the figures in `backend/data/reference/hk_screening_thresholds.json`. It names the Schedule 3 area test, any Schedule 2 item those facts meet, the planning-permission column if one was supplied, and whether an environmental assessment may be required on the TPB section 16 Guidance Notes. It carries the screening label, the assumption register, and the `furtherInformation` list.

The label is `BROAD_BRUSH_FIT_READ_NOT_A_STATUTORY_DETERMINATION`. `notADetermination` is true on every result.

## What a fit assertion is not

It is not an environmental permit, a section 16 decision, a section 12A decision, or a determination under the Environmental Impact Assessment Ordinance or the Town Planning Ordinance.

A current section 16 planning permission is not an environmental permit. Section 9(1) still requires an environmental permit for a Schedule 2 project. Section 9(2)(a) exempts only a permission granted before 1 April 1998. Section 9(5) means a Schedule 3 listing does not remove that need. The read does not determine whether section 9 has been contravened. Contravention of section 9 is an offence under section 26(1); naming that offence is not a finding that anyone has committed it.

A section 4(4) flag means contiguous projects by the same or associated persons may be specified. The read does not make that specification.

An HKPSG Table 1.3 note is a prompt to check against the guideline. It is not a pass and it is not a fail. The drainage deficit, the frontal-area figure, and the attribution interaction term are not substituted for a declared capacity, a noise buffer, or a specification.

A competition deck does not describe this read as a shipped statutory screening decision. F5 still holds.

## The label and the unknowns list

Every fit result and every screening-basis annex keeps both the screening label and the `furtherInformation` list. The assumption register is kept with them. Removing the label or the unknowns list fails validation (`tests/test_government_fit.py`). A commercial request to drop either one is a no, for the same reason E2 already gives: the label is the liability architecture, not decoration.

If a fact the threshold needs is absent, the result says so. It does not choose a figure that would make a gate fire, and it does not choose one that would make a gate go quiet.

---

## Inputs

**What a declaration may contain.** The fields on `DeclarationIntake`: site area in hectares; a
coverage fraction with the district area it is a share of; population and flat count; sewerage status;
the OZP column (`1` / `2` / `neither`); road class, length and screening; reclamation area and its
specified-area and residential distances; dredging volume and distances; sewage-treatment capacity and
receiver distance; channel width and named-area distance; the Deep Bay buffer zone; the use; New
Territories exempted-house status; sensitive-area and rock-cavern facts; the section 4(4) contiguity
and association statement; the Annex B environmental-assessment limbs; road and rail receiver
distances and rail type; the NEF 25 statement; and a planning-permission date. An optional
`submissionDate` drives the advisory post-screen boundary read only.

**What a declaration may not contain.** A figure the party does not hold; a zone column guessed from a
land-use colour; a distance or a designation read off a map the repository does not carry; a negative
measure; a coverage fraction outside 0–1. A declaration is a set of *stated* facts. It is not a signed
record — there is no hash, signature or "as at" on a staged scheme (B3/B4 are separate, unbuilt work).

**A missing fact is `furtherInformation`, never a default.** When a threshold needs a fact the
declaration does not hold, the read names the gap and does not apply that limb. It does not substitute
zero, a typical value, or a figure that would make a gate fire or go quiet. An absent optional field is
omitted, not sent as a blank.

**Declared is not verified.** Every figure the party supplies is labelled a declared input and is not
independently verified. Where a designation layer exists the read can compare a declared distance
against a computed one; where none exists (the present case for Deep Bay, the specified areas and the
receiver points), the distance stays `furtherInformation` and is never turned into a pass.

## Size bands

The read is **broad-brush and screening-grade**. It is valid only inside the bounds the tool actually
holds, and it says so on every result.

- **One study window.** The only prepared area is the Hung Shui Kiu–Ha Tsuen window, about **43.5 ha**.
  That is the mapped comparison window, **not a maximum declaration size**. Schedule 3 applies the
  reference-file test of **more than 50 ha** to the declared or consistently derived project area; it
  does not truncate a larger declaration to the study window. A declared share of the study district is
  converted to hectares and compared against that threshold; on this grid that share is not 50 ha, and
  the tool does not present it as one. A mapped run is valid only where its rasters cover the project;
  a second district is a calibration project, not a parameter.
- **Areas, not surveys.** Site area is a stated figure or a stated fraction of a stated district area.
  The tool does not survey a boundary, and a disagreement between a declared area and a derived one is
  reported, not resolved by choosing a winner.
- **Screening-grade hydrology, no piped network.** The drainage read is a coarse surface ledger. It has
  no piped-network model, so it cannot answer a piped-capacity question, and it is not an assessment.
- **Wind is geometry, not a velocity ratio.** Site and local velocity ratios (SVR/LVR) are deliberately
  left null: Technical Circular 1/06 Annex A defines them from pedestrian test points this screening
  does not hold. Frontal-area density and the coarse channel solve are not substituted for them.
- **Outside these bands the read does not extend itself.** A second district, a mapped run whose rasters
  do not cover the site, a piped network, a real AVA, or a surveyed distance is out of scope, and the tool
  says so rather than extrapolating. A declaration area larger than the mapped window is not by itself a
  reason to invent a Schedule 3 result: the arithmetic uses the declared area, while any map-based claim
  still needs coverage.

## Disclosure rules

A fit read and its annex may be shared with a client or an agency **only as a whole**.

- **Always attach the label and the unknowns list.** The screening label
  `BROAD_BRUSH_FIT_READ_NOT_A_STATUTORY_DETERMINATION`, `notADetermination: true`, the assumption
  register and the `furtherInformation` list travel with every copy. A figure quoted without them is a
  misstatement of the read.
- **Never present a flag as a decision.** "Flag", "advisory", "may be required" and "not a
  determination" are the only permitted framings. A fit read is not an environmental permit, a s. 16
  decision, a s. 12A decision, or a s. 4(4) aggregation, and no share of it may be described as one.
- **Keep the provenance attached.** The declared-vs-derived split (who supplied each figure) and the
  as-at dates are part of the read. The optional evidence pack (`?evidencePack=true`) bundles the
  inputs, the tool version, the as-at block, the thresholds-file hash and the annex; it is an audit
  artefact, not a declaration, and it proves what the tool read, never that a determination was made.
- **Export rather than retype.** Where the annex goes into a submission bundle, use the Markdown or
  DOCX export so no figure is hand-entered. A figure that is retyped is a figure that can drift.
- **This is not legal advice.** The read supports a consultant's own professional judgement; it does not
  replace it, and it does not discharge any statutory duty.

## Dispute path

The read is **advisory**. When a party disagrees with a flag, the disagreement must be recorded **in the
project office's or consultant's case file**, not adjudicated by the tool. The intake route stores
nothing: it does not itself create a dispute record, assign a reviewer, or adjudicate evidence.

1. **Name the disagreement.** Identify the gate and the figure in dispute — a declared input the party
   says is wrong, or a derived figure it says is miscomputed.
2. **Correct the input, not the flag.** If the dispute is about a declared fact, the party supplies the
   corrected figure and the read is recomputed. The tool does not overwrite a declared value to make a
   flag go away, and it does not pick a winner between two conflicting figures — it reports both and
   keeps the gap in `furtherInformation`.
3. **Record externally, do not resolve.** The operator records the disputed flag and its basis in the case
   file and keeps it with the disclosed annex. The tool does not decide the dispute, and it does not lower a
   flag because someone objects to it.
4. **The decision stays with the authority.** A disagreement about whether an instrument applies, a
   designation, or a permit is for the relevant department or the Town Planning Board, on the party's
   own professional advice. The fit read neither makes nor overturns such a decision.

A vendor-written rulebook is not adopted by being written. This Code of Practice takes effect for a
project office when that office adopts it; the governance body in TODO C4 is where it would be
co-signed.
