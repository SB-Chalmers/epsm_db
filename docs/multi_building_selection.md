# Select many buildings for EPSM

A renovation study usually starts from a group of buildings: a municipality, a
district, or every multi-family house of one era. This page shows how to select
that group from the lake, check its size, load it in batches, and hand it to EPSM
as plain records. `tests/test_multi_building_selection_postgis.py` checks each step.

## 1. Choose the buildings

`Database.stock(...)` describes a selection. It does not query the database
until you count or load it.

```python
from epsm_db import Database

db = Database("service=epsm_lake", snapshot="2026.12")   # pin the evidence release

city = db.stock(municipality="1480")                      # "Göteborg" also works
district = db.stock(area_type="deso", area_code="1480C1010", boundary_version="2025")
rectangle = db.stock(bbox=(318000, 6398000, 322000, 6402000))   # EPSG:3006 metres
old_flats = city.cell(building_type="multi_family", era="SE.02")  # needs epsm_db[catalogue]
```

Filters given together intersect: `db.stock(municipality="1480", bbox=...)`
keeps buildings that match both. `stock.within_radius(geometry, radius_m=100)`
narrows a selection to the neighbourhood of a footprint.

Pinning to a [release snapshot](release_snapshots.md) is optional, but a study
should do it: every read then fails if the lake has changed since the snapshot,
instead of quietly returning other evidence.

## 2. Check the size first

```python
len(city)                 # number of buildings; one counting query
city.frame(limit=1000)    # a GeoDataFrame preview with a receipt in .attrs["receipt"]
```

A municipality can hold over a hundred thousand buildings. Look at the count and
a preview before loading full records.

## 3. Load the records

```python
for record in city.iter_records(batch_size=500):   # streams, a batch at a time
    ...

records = old_flats.records()   # a tuple; fine for a few thousand buildings
```

Each `BuildingRecord` holds the evidence for one building, loaded once:

| Attribute | What it is |
| --- | --- |
| `building_id` | Lantmäteriet's building UUID; stable across lake revisions |
| `geometry`, `crs` | The footprint as a Shapely geometry, in EPSG:3006 metres |
| `facts` | Construction year, building type, municipality, ventilation system and the selected EPC |
| `components`, `heights` | Footprint parts and every height observation for each |
| `certificates`, `observations` | Linked EPCs and their raw reported values |
| `receipt` | Where the evidence came from, which fields are present, and the snapshot |

`record.receipt.request` repeats the selection that produced the record, and
`record.receipt.snapshot["snapshot_id"]` names the evidence release. Missing
evidence stays missing; see [what the evidence means](evidence_contract.md).

## 4. Hand the records to EPSM

Records carry no database connection, so they can be passed to another process,
a worker on a cluster, or saved with a study:

```python
import json
from epsm_db import BuildingRecord

with open("selection.jsonl", "w") as out:
    for record in city.iter_records(batch_size=500):
        out.write(json.dumps(record.to_dict(), default=str) + "\n")

with open("selection.jsonl") as stream:
    records = [BuildingRecord.from_dict(json.loads(line)) for line in stream]
```

Today, EPSM builds physical models from records one at a time, through
`record.to_epsm(...)` or `stock.iter_epsm(...)`; the [stock API](stock_api.md)
describes the archetype and calendar options. A portfolio API in `epsm` that takes
a `Stock` or a list of records is planned for the December 2026 release and is not
available yet. It will use the same records and receipts shown here.

## What to record in a study

- The selection, as `stock.describe()` or `record.receipt.request`.
- The snapshot, as `db.snapshot().citation()`.
- The number of buildings selected and loaded, and the receipts of any that
  could not be converted to models.
