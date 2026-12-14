# What the national evidence means

This page records how to read the national source evidence in the lake: what a
building identity is, what each source field measures, and which shortcuts give
wrong answers. Read it before you use lake values as model inputs or count
coverage for a study.

It carries over the source contract from the `database/national_stock` design
starter that used to live in epsm_workflows. See
[What came from the Workflows starter](#what-came-from-the-workflows-starter).

## Building identity

- A building is identified by Lantmäteriet's `objektidentitet` UUID, stored as
  `lake.building.external_id` (`building_id` in records and model facts). It is
  separate from the property, the EPC and any archetype.
- Joining on the UUID finds a building. It does not prove that two sources used
  the same version of its footprint. The register keeps the highest object
  version and date; height extraction used the footprint delivery it was run on.
  A height measured on an old footprint is still evidence for that footprint
  version, not automatically for a changed one.
- Keep every footprint, even without a register match. "No register record" and
  "register record without a construction year" are different states.

## Values and missing values

- Missing means unknown. It never means zero, false or "not renovated".
- Observed, derived and assumed values stay distinguishable. Records report the
  source state and the model state of each field separately
  (`Receipt.completeness`). An archetype default completes a model; it does not
  increase observed coverage.
- Conflicting source values are kept, with the rule that chose one.

## Field meanings

| Evidence | How to read it |
| --- | --- |
| Footprint geometry | Planar EPSG:3006 polygon, area in m². Geometric validity says nothing about positional accuracy. |
| LiDAR height | Metres above the inferred local ground. Representative, eave and ridge heights are different quantities. Ground elevation is not building height. Acquisition dates can be missing. |
| Height status | `determined` means the extractor produced a height. A `warning` quality status flags excluded negative points or an unusually tall result. Neither is a validated confidence level. |
| Construction year | Register and EPC years are separate observations. A current, non-future year needs object status `Gällande` and a year no later than the reference year. |
| Atemp | Heated floor area in m² for the certificate's scope, which can cover several buildings. Atemp is not footprint × storeys. |
| EPC use shares | `EgenAtemp*` use fields (offices, schools and so on) are percentages despite their names. `EgenAvarmgarage` is an area; a garage share is derived. |
| Storeys | `EgenAntalPlan`: storeys above ground. `EgenAntalKallarplan`: basement storeys heated above 10 °C. Flag implausible counts; presence is not validity. |
| Design ventilation flow | `EgenProjVentFlode` is in L/s per m² of the stated area. It is not air changes per hour and not infiltration. |
| Heating | Positive heating-energy fields name the reported carriers. They do not give equipment capacity, COP or distribution efficiency. |
| Energy performance | Delivered energy, specific energy and primary energy are different metrics with their own units, corrections and form versions. Do not compare primary energy with unweighted delivered energy. |
| Renovation | EPC recommendations are not completed measures. Missing renovation evidence does not mean an original component. |
| Population and income | SCB values describe an area, not the people in a building. Confidentiality-protected grid counts need not add up across categories. |

## Coverage and denominators

A coverage figure is only meaningful with its denominator. The lake's
[coverage reports](release_snapshots.md#what-the-counts-mean) always divide by all
published buildings in the area. Other populations a study may need, and that
must not be mixed up:

1. All national footprints.
2. Buildings with an accepted EPC link.
3. Buildings whose EPC covers exactly one building.
4. A study's selected EPC cohort (for example measured energy for a full year).
5. Buildings inside a completed height-extraction scope.
6. Buildings for which a model was attempted, including failures.

A selected cohort's completeness is conditional on its selection; it is not
national coverage. The register's broad `Verksamhet` purpose is not an office
inventory, so national office coverage is still unknown and must be reported as
unknown, not zero.

## Checks for a national import

These checks belong in the [national build runbook](national_ingest.md):

- Source files keep their recorded size and checksum; a changed file is a new
  source release.
- Building UUIDs are unique and valid; municipality codes keep their leading zeros.
- Polygons have the declared SRID and are not empty; invalid ones are kept and
  flagged, not dropped.
- Unmatched and ambiguous links are kept and counted, never deleted to make a
  join succeed.
- Statistics that SCB suppresses or does not publish stay missing.
- Lake totals per municipality are compared with the source deliveries' own
  counts, and differences go in the run record.

## What came from the Workflows starter

In October 2026, epsm_workflows held a design starter for a separate national
stock database (`database/national_stock`: a Docker Compose file, SQL schemas, a
source contract and an EPSM adapter proposal). The GIS lake in this repository
replaced it. In December 2026 its useful parts moved here, and the folder was
removed from Workflows.

| Starter part | Outcome |
| --- | --- |
| Source contract: identity, field meanings, missing values, denominators, import checks | This page |
| Immutable published stock snapshots that studies pin | [Release snapshots](release_snapshots.md) |
| Coverage reports with explicit numerators and denominators | [Coverage reports](release_snapshots.md#read-coverage) |
| Separate `epsm_stock` schemas (`meta`, `stock`, `geo`, `epc`, `qa`, `api`), Compose file and smoke tests | Not adopted. The lake's `lake` and `gis` schemas cover the same evidence and are already deployed. |
| EPSM adapter proposal (model assembly, scenarios, run storage) | Not adopted here. Building models belong to the `epsm` integration layer, and runs at scale to epsm_workflows. |
| Per-field lineage tables and a variable dictionary | Not adopted yet. Records keep source file and row references; a generated variable dictionary is a possible later addition. |
| Local delivery paths and counts from the 2026-10-05 inspection | Not carried over. They describe one laptop's files at one date. |

The original files remain in the epsm_workflows history before their removal.
