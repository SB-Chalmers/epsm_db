# Select buildings for a study

A renovation study usually starts from a group of buildings: a municipality, a
district, or every multi-family house of one era. This how-to shows how to
select that group from the building database, check what evidence it has, load
it, and hand it to EPSM as a portfolio. The selection steps are checked against
a test database in `tests/test_multi_building_selection_postgis.py`. The last
step runs without a database in `tests/test_select_buildings_doc.py`.

## Before you start

You need a reader account. See [database access for registered readers](remote_user_access.md).
Keep the connection details out of your code and notebooks. Put them in a
PostgreSQL service file or a password file on your own machine, and point
`EPSM_DATABASE_URL` at them. For example, with a service entry named `epsm_lake`:

```text
export EPSM_DATABASE_URL='service=epsm_lake'
```

`Database()` then reads the connection from the environment, and its printout
never shows it. See [GIS lake access](gis_lake_access.md) for the service file.

## 1. Pin the evidence release

<!-- not run: needs a database -->
```python
from epsm_db import Database

db = Database(snapshot="2026.12")
print(db.snapshot().citation())
```

The lake is updated as new evidence arrives. Pinning to a
[release snapshot](release_snapshots.md) means every read fails if the lake no
longer holds that release's evidence, instead of quietly returning other
evidence. Cite the snapshot in your study.

## 2. Choose the buildings

`Database.stock(...)` describes a selection. It does not query the database
until you count or load it.

<!-- not run: needs a database -->
```python
city = db.stock(municipality="1480")                      # "Göteborg" also works
district = db.stock(area_type="deso", area_code="1480C1010", boundary_version="2025")
rectangle = db.stock(bbox=(318000, 6398000, 322000, 6402000))   # EPSG:3006 metres
named = db.stock(building_ids=[first_id, second_id])      # buildings you already know
old_flats = city.cell(building_type="multi_family", era="SE.02")  # needs epsm_db[catalogue]
```

Filters given together intersect: `db.stock(municipality="1480", bbox=...)`
keeps buildings that match both. `stock.within_radius(geometry, radius_m=100)`
narrows a selection to the neighbourhood of a footprint.

## 3. Look before you load

<!-- not run: needs a database -->
```python
print(len(old_flats))              # number of buildings; one counting query
preview = old_flats.frame(limit=1000)   # GeoDataFrame, receipt in preview.attrs["receipt"]
print(old_flats.matrix())          # buildings per type and era
print(old_flats.ventilation_counts())
coverage = db.coverage(by="municipality")   # buildings with each kind of evidence
```

A municipality can hold over a hundred thousand buildings. Check the count, a
preview and the evidence coverage before loading full records. Evidence that is
missing stays missing: a building without an energy performance certificate has
no certificate values, not zeros. See [what the evidence means](evidence_contract.md).

## 4. Load the records

<!-- not run: needs a database -->
```python
import json

with open("selection.jsonl", "w") as out:
    for record in old_flats.iter_records(batch_size=500):   # a batch at a time
        out.write(json.dumps(record.to_dict(), default=str) + "\n")
```

Each `BuildingRecord` holds the evidence for one building:

| Attribute | What it is |
| --- | --- |
| `building_id` | Lantmäteriet's building UUID; stable across lake revisions |
| `geometry`, `crs` | The footprint as a Shapely geometry, in EPSG:3006 metres |
| `facts` | Construction year, building type, municipality, ventilation system and the selected EPC |
| `components`, `heights` | Footprint parts and every height observation for each |
| `certificates`, `observations` | Linked EPCs and their raw reported values |
| `receipt` | Where the evidence came from, which fields are present, and the snapshot |

Records carry no connection, so a saved selection can be read on another
machine, by a worker on a cluster, or years later with the study.
`old_flats.records()` returns them all at once, which is fine for a few thousand
buildings.

## 5. Hand them to EPSM

This step needs no database. It reads the selection saved above:

```python
import json

import epsm
from epsm_db import BuildingRecord

with open("selection.jsonl") as stream:
    records = [BuildingRecord.from_dict(json.loads(line)) for line in stream]

portfolio = epsm.Portfolio.from_stock(records, weather="gothenburg.epw")
print(portfolio)
for skipped in portfolio.skipped:
    print(skipped["building"], skipped["reason"])
```

`Portfolio.from_stock` also takes the selection itself
(`epsm.Portfolio.from_stock(old_flats, weather=...)`), which streams the records
from the database. It has two levels of detail:

- `detail="simple"` (the default) extrudes each footprint by its storey count and
  completes it with the Data archetype for its type and construction year.
- `detail="record"` uses what the record measured, such as roof shapes,
  basements, the certificate's heated area, ventilation and heating carrier.
  Mixed-use buildings can be zoned by storey with
  `ModelPolicy(zoning="stacked")`.

A record without a construction year, storey count or usable footprint is left
out and listed in `portfolio.skipped` with the reason. Each building lists what
was assumed in `portfolio.assumptions`. From here, follow the
[EPSM tutorial](https://github.com/SB-Chalmers/epsm/blob/dev/docs/tutorial.md)
to check the buildings and compare renovation packages.

## What to record in a study

- The selection, as `stock.describe()` or `record.receipt.request`.
- The snapshot, as `db.snapshot().citation()`.
- The number of buildings selected, loaded and skipped, with the reasons.

Never record connection details, host names or account names.
