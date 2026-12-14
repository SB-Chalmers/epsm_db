# Build the national lake

This runbook builds the Swedish national GIS lake from source files, checks it,
and records it as a release that studies can cite. It is written for the
administrator who runs the import on the database server. The commands are the
same for a pilot municipality; only the source bundle differs.

The [GIS lake guide](gis_first_lake.md) explains the data model, source adapters
and linking rules. This page is the order of work and the checks between steps.

## What you need

- PostgreSQL 15 or newer with PostGIS, on a machine that can read the source files.
  The current national lake runs on the lab server described in
  [GIS lake access](gis_lake_access.md).
- An empty database owned by the ingestion administrator, with `EPSM_DATABASE_URL`
  pointing at it. Keep the password in `.pgpass`, not in the command.
- epsm_db installed from the release you are building with:
  `python -m pip install epsm_db` or `python -m pip install -e .` from a checkout.
- The source bundle laid out as `config/gis-lake.toml` expects, under one root:

| Source | Kind | Path under the root |
| --- | --- | --- |
| Lantmäteriet footprint components (prepared) | `components` | `prepared/components/components/*.parquet` |
| Lantmäteriet building register | `buildings` | `lantmateriet/buildings/xml/*.xml` |
| Lantmäteriet addresses | `addresses` | `lantmateriet/addresses/xml/*.xml` |
| Lantmäteriet property areas | `properties` | `lantmateriet/properties/fastighet_riks.gpkg` |
| Component heights from the LiDAR extraction | `heights` | `prepared/heights/component-stage/handoff/component-height-catalogue.parquet` |
| Boverket EPC exports, before and after form v2.6.0 | `epc` | `boverket/epc/fore_v260/data/*.txt`, `boverket/epc/efter_v260/data/*.txt` |

Boundaries, roads and SCB statistics are declared separately in
`config/gis-context.toml` and `config/scb-open-data.toml`; see
[Mac source transfer](mac_gis_sources.md) and [SCB open data](scb_open_data.md).

Source files must not change once imported. A changed file is a new source
release: give it a new `version` in the manifest.

## Run the import

Run each step and read its JSON result before the next. Each command prints
progress on stderr and a result on stdout; keep both in the run directory.

```bash
export EPSM_DATABASE_URL='postgresql://ubem_owner@127.0.0.1:55433/epsm_lake'
SOURCES=/path/to/source-bundle
mkdir -p run && cd run

epsm-db init

# 1. Geometry and heights first: they are usable before EPC matching.
epsm-db ingest ../config/gis-lake.toml --source-root "$SOURCES" \
  --kinds components heights --file-checksums 2> 1-geometry.log
epsm-db link && epsm-db publish

# 2. Register, addresses, properties and EPC.
epsm-db ingest ../config/gis-lake.toml --source-root "$SOURCES" \
  --kinds buildings addresses properties epc --file-checksums 2> 2-evidence.log
epsm-db link && epsm-db publish

# 3. Boundaries, roads and statistics.
epsm-db ingest ../config/gis-context.toml --source-root /path/to/gis-sources \
  --file-checksums 2> 3-context.log
epsm-db link && epsm-db publish

epsm-db status > status.json
```

Use `--file-checksums` for a release build. The release snapshot's digest then
covers each file's content, not only its size and row count.

An interrupted import resumes from its last committed batch when you run the same
command again. Only one import, link or publish runs at a time; readers keep
using the last published layers meanwhile.

## Check the result

Before you call the build done:

1. `status.json` has no `failures`, every file is `complete`, and
   `publication.source_revision` equals `linked_revision` and `published_revision`.
2. Count the evidence and read it as a reviewer would:

   ```bash
   mkdir coverage
   epsm-db coverage --output coverage
   ```

   Open `coverage/coverage.md`. Every municipality should be present. A
   municipality with far fewer footprints, heights or register years than its
   neighbours points to a missing or partial source file. Compare the national
   totals with the source deliveries' own counts (footprints, register objects,
   height rows, EPC certificates) and note any difference in the run record.
3. Spot-check a few buildings you know in QGIS or with
   `Database().building(id).record().completeness()`.

Coverage shows what evidence is present. It does not show that the evidence is
right: heights of houses built after the LiDAR scan are a
[known issue](gis_first_lake.md#known-issue-heights-of-houses-built-after-the-lidar-scan).

## Record the release

When the checks pass, record the revision as a release snapshot and keep a copy
of the database:

```bash
mkdir release-2026.12
epsm-db snapshot 2026.12 --note "National build for the December 2026 release" \
  --output release-2026.12
pg_dump --format=custom --file epsm_lake-2026.12.dump epsm_lake
sha256sum epsm_lake-2026.12.dump > epsm_lake-2026.12.dump.sha256
```

[Release snapshots](release_snapshots.md) explains what the snapshot records and
how studies pin and cite it. Then grant readers access with
`epsm-db grant ROLE` (see [remote user access](remote_user_access.md)).

## Update an existing lake

You do not need to rebuild to add sources or apply a fix:

- New source files or a new source release: `epsm-db ingest`, `link`, `publish`,
  then the checks and a new snapshot.
- A lake created before release snapshots: `epsm-db migrate` once.
- A parser fix that changes stored values: follow its release note, for example
  [re-reading building purposes](gis_first_lake.md#re-reading-building-purposes-after-a-parser-fix).

## Run record

Keep one record per national build: what was run, with which versions, and what
came out. Store it with the run directory and paste the summary into the release
notes.

| Item | Value |
| --- | --- |
| Date and operator | |
| epsm_db version and commit | |
| PostgreSQL and PostGIS versions | |
| Source bundle root and manifest versions | |
| Commands run, with start and end times | |
| Final `source_revision` | |
| Failed or skipped files, and why | |
| National coverage totals | from `coverage/coverage.json` |
| Snapshot id and digest | from `release-2026.12/snapshot.json` |
| Database dump file and SHA-256 | |

### National builds so far

- **October 2026, `epsm_lake` on the lab server.** National ingestion and
  publication finished on 17 October 2026 at source revision 10978, schema
  version 2. Later imports advanced the revision (the height analysis in the
  [GIS lake guide](gis_first_lake.md) used revision 13345). Release 0.6.1 (22
  November 2026) requires re-reading building purposes before model facts include
  community-function purposes. This build has no release snapshot yet. The first
  one is taken with `epsm-db migrate` and `epsm-db snapshot`, once `epsm-db status`
  confirms the purposes were re-read and the revision is published.
