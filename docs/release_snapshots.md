# Coverage reports and release snapshots

A study must be able to say exactly which building evidence it used, and how
complete that evidence was. epsm_db gives each published lake revision two
things for this:

- A **coverage report** counts, for each area, how many buildings have each
  kind of evidence: a footprint, a height, a construction year, an EPC and so on.
- A **release snapshot** records one published revision under a short name, such
  as `2026.12`, with a content digest, the list of imported source files, row
  counts and the coverage report. Studies record the name and digest, and can
  open the lake pinned to it.

A snapshot is a record, not a copy. The lake keeps changing when new sources are
imported. To read a snapshot's evidence after the lake has moved on, restore the
archived database copy made when the snapshot was taken (see
[Keep a copy of each release](#keep-a-copy-of-each-release)).

## Read coverage

Any registered reader can count the current publication:

```python
from epsm_db import Database

db = Database("service=epsm_lake")
report = db.coverage()                 # by municipality; also "county", "building_type", "national"
report.national()["with_core_inputs"]  # national totals of each count
report.table(shares=True)              # one row per municipality, with shares
report.export("coverage-2026-12")      # coverage.json, coverage.csv, sources.csv, coverage.md
```

A national count reads every published building once and takes a few minutes.
The report stored with a snapshot is available without a new count:
`db.snapshot("2026.12").coverage`.

From the command line, `epsm-db coverage --output DIR` prints the national totals
and writes the same four files. `DIR` must exist; existing report files are kept
unless you pass `--overwrite`.

### What the counts mean

Every count is a number of buildings. Shares divide by `buildings` in the same row.

| Count | Buildings that have |
| --- | --- |
| `buildings` | A row in the published model facts, including register buildings without a footprint |
| `with_footprint` | A footprint geometry |
| `with_valid_geometry` | A valid footprint geometry |
| `with_construction_year` | A register construction year |
| `with_building_type` | A type other than `unknown` |
| `with_components` | At least one footprint component |
| `with_determined_height` | At least one component whose latest height is determined |
| `with_property` | At least one matched property |
| `with_address` | At least one linked address |
| `with_epc` | At least one linked energy performance certificate (EPC) |
| `with_single_building_epc` | A selected EPC that covers exactly this one building |
| `with_core_inputs` | A footprint, a determined height, a construction year and a building type |

`with_core_inputs` is the evidence an archetype-based EPSM model starts from. It
does not mean a model was built, simulated or checked against measurements.
Missing evidence stays missing: the counts never include imputed or assumed values.

The `sources` part of a report lists, per source, the number of files, how many
are complete, failed or have a recorded checksum, and the imported rows and bytes.

## Create a release snapshot

An administrator creates a snapshot once ingestion, linking and publication have
finished:

```bash
epsm-db status                       # no failed or incomplete files; revisions agree
epsm-db snapshot 2026.12 --note "December 2026 release" --output release-2026.12
```

`--output` (optional) must be an existing directory without report files. It
receives `snapshot.json` and the coverage report. The command refuses, and writes
nothing, when:

- the revision has not been linked and published, or a source file is incomplete;
- the name is taken, or this revision already has a snapshot;
- the name is not 3–64 lower-case letters, digits, `.` or `-`.

Snapshots are immutable. The database refuses to update or delete them; a
correction is a new import, a new publication and a new snapshot.

A lake created before snapshots existed needs `epsm-db migrate` once. It adds the
snapshot table and two reader views, `gis.release_snapshots` and
`gis.source_files`, and grants them to existing readers. No source is reimported.

### What identifies a snapshot

`snapshot.digest` is the SHA-256 of a manifest with:

- the lake schema version and source revision;
- every imported source (name, kind, version, options) and file (path, size,
  checksum, imported rows, state);
- row counts of the evidence tables;
- the national coverage totals.

The manifest leaves out the database name, the publication time and the
epsm_db version, so a restored copy of the same evidence has the same digest.
File checksums are only present when ingestion ran with `--file-checksums`;
without them, file size and row counts identify each file.

## Pin and cite a snapshot in a study

```python
db = Database("service=epsm_lake", snapshot="2026.12")
stock = db.stock(municipality="1480")
frame = stock.frame()
frame.attrs["receipt"].snapshot["snapshot_id"]    # "2026.12"
db.snapshot().citation()                          # what to record in the study
```

A pinned `Database` checks the source-file manifest once and the revision on every
read. When the lake has moved on, reads raise `SnapshotMismatchError` instead of
returning different evidence. An unknown name raises `SnapshotUnavailableError`.

Every receipt names the snapshot of the publication it was read from, pinned or
not, in `receipt.snapshot["snapshot_id"]` and `["snapshot_digest"]`. Both are
`None` when the current revision has no snapshot.

Record `citation()` in the study's provenance: the snapshot name, digest, source
revision, schema version and publication time. `db.snapshots()` lists all
snapshots of a lake.

## Keep a copy of each release

Pinning protects a study from reading changed evidence. It cannot bring old
evidence back. Right after `epsm-db snapshot`, before the next import, keep a copy:

```bash
pg_dump --format=custom --file epsm_lake-2026.12.dump epsm_lake
sha256sum epsm_lake-2026.12.dump > epsm_lake-2026.12.dump.sha256
```

Restore it into a new database to reproduce the study; `Database(url,
snapshot="2026.12")` then reads it without a mismatch. Where to keep the dumps,
and for how long, is a deployment decision.
