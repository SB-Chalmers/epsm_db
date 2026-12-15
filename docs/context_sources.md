# Add the DeSO and NVDB context sources

Statistical areas (DeSO 2025) and the national road database (NVDB) are context
layers for the lake. They are supplied as three GeoPackage files:

| File | Layer | Features | CRS |
| --- | --- | ---: | --- |
| `DeSO_2025.gpkg` | `DeSO_2025` | 6,160 | EPSG:3006 |
| `nvdb/Sverige_Vägbredd_GeoPackage.zip` | `NVDB_DK_O_31_Vagbredd` | 923,322 | EPSG:3006 |
| `nvdb/Sverige_Vägtrafiknät_GeoPackage.zip` | `NVDB_DK_O_88_Vagtrafiknat` | 2,498,565 | EPSG:3006 |

The counts are those of the October 2026 deliveries. In the national `epsm_lake`,
DeSO is published as `gis.deso` and NVDB as the `gis.roads` layers.

## Copy the files to the server

Put the files in one incoming directory on the database server, keeping the
`nvdb/` folder and its ZIP archives as delivered. For example, over SSH:

```bash
rsync -av --progress --partial /path/to/DeSO_2025.gpkg \
  USER@LAKE-HOST:/path/to/gis-lake-incoming/
rsync -av --progress --partial /path/to/nvdb/ \
  USER@LAKE-HOST:/path/to/gis-lake-incoming/nvdb/
```

Server SSH accounts are separate from the PostgreSQL reader accounts.

## Import into the new lake

`config/gis-context.toml` declares:

- **DeSO 2025:** area type `deso`, boundary edition `2025`, typed polygon geometry.
- **NVDB:** separate source declarations for the delivered road-width and road-network
  archives, with their exact layer names. Source FIDs, network identifiers,
  original attributes and geometries are preserved.

On the database server, set `EPSM_DATABASE_URL` to the GIS lake database. The
manifest uses the inspected layer names and explicit field mappings:

- DeSO: `desokod` is the area code, `kommunkod` the municipality and `regsokod`
  the parent RegSO code. The source revision is `2025_v1`, with boundary edition
  `2025`. All 6,160 DeSO codes are distinct. Parent references cover 3,363 RegSO
  codes, across 290 municipalities and 21 counties; matching RegSO polygons have
  not been supplied. `kommunnamn` is retained as a municipality attribute, not
  used as the name of each DeSO area.
- Both NVDB themes: `ELEMENT_ID` maps to the network reference, while
  `START_MEASURE` and `END_MEASURE` retain the source segment measures.
  `ELEMENT_ID` alone is not used as a feature key. Road widths (`Bredd`), network
  categories (`Nattyp`), validity dates and source extent lengths remain in
  `attributes`.
- The NVDB GeoPackages declare a generic geometry type. The importer preserves
  actual feature geometries and the GIS views select line, point and polygon
  features by geometry type; layer metadata alone does not establish that every
  feature has the same type.

```bash
cd /path/to/epsm_db
epsm-db init
epsm-db ingest config/gis-context.toml \
  --source-root /path/to/gis-lake-incoming \
  --kinds areas roads
epsm-db link
epsm-db publish
```

Every spatial layer must use EPSG:3006. A mismatched CRS produces a source error
rather than being assigned the wrong CRS silently. Zipped GeoPackages are
extracted to temporary files in bounded chunks; allow space for their uncompressed
size. Source checkpoints refer to the original archive. Resume follows the same
sorted member/layer/feature order; Parquet and ordinary vector sources also have
streaming readers.

In QGIS, use **gis.deso** or **gis.boundaries** for DeSO and **gis.roads** for
NVDB line features. Road themes can be filtered using `source_layer`. The
`attributes` JSON column retains the original source columns. Point/polygon
assets have **gis.road_points** and **gis.road_areas** layers; nonspatial NVDB
records remain inspectable through **gis.road_attributes**. `ELEMENT_ID` is retained
as a network reference, with no assumption that it uniquely identifies a theme
feature or event.

See [GIS lake access](gis_lake_access.md) for connection settings, extract
commands, source coverage and monitoring.
