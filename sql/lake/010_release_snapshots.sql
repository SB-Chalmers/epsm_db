-- Release snapshots: a citable, immutable record of one published lake revision.
-- A snapshot stores the source-file manifest, row counts and coverage of that revision.
-- It does not copy evidence; the lake keeps changing after the snapshot is taken.

-- Reader-safe source manifest. Paths are relative to the manifest root of each import.
CREATE OR REPLACE VIEW gis.source_files AS
 SELECT f.file_id AS fid,s.name,s.kind,s.version,s.options,f.path,f.byte_size,f.checksum,
        f.committed_rows,f.state
 FROM lake.source s JOIN lake.import_file f USING(source_id);

CREATE TABLE lake.release_snapshot (
 snapshot_id text PRIMARY KEY CHECK(snapshot_id ~ '^[a-z0-9][a-z0-9.\-]{1,62}[a-z0-9]$'),
 digest text NOT NULL UNIQUE CHECK(digest ~ '^sha256:[0-9a-f]{64}$'),
 sources_digest text NOT NULL CHECK(sources_digest ~ '^sha256:[0-9a-f]{64}$'),
 source_revision bigint NOT NULL UNIQUE,
 schema_version integer NOT NULL,
 published_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 created_with text NOT NULL,
 note text,
 manifest jsonb NOT NULL,
 coverage jsonb NOT NULL
);
COMMENT ON TABLE lake.release_snapshot IS
 'One immutable row per published revision that studies may pin and cite. Rows are never updated or deleted.';

CREATE FUNCTION lake.refuse_snapshot_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Release snapshots are immutable; create a new snapshot instead'
  USING ERRCODE = 'restrict_violation';
END $$;
CREATE TRIGGER release_snapshot_immutable BEFORE UPDATE OR DELETE ON lake.release_snapshot
 FOR EACH ROW EXECUTE FUNCTION lake.refuse_snapshot_change();
CREATE TRIGGER release_snapshot_no_truncate BEFORE TRUNCATE ON lake.release_snapshot
 FOR EACH STATEMENT EXECUTE FUNCTION lake.refuse_snapshot_change();

CREATE VIEW gis.release_snapshots AS
 SELECT snapshot_id,digest,sources_digest,source_revision,schema_version,published_at,created_at,
        created_with,note,manifest,coverage
 FROM lake.release_snapshot;

-- Readers see which snapshot, if any, matches the current publication.
CREATE OR REPLACE VIEW gis.publication_status AS
 SELECT p.revision AS source_revision,p.linked_revision,p.published_revision,p.linked_at,p.published_at,
  p.published_revision IS DISTINCT FROM p.revision AS refresh_needed,
  EXISTS(SELECT 1 FROM lake.import_file WHERE state<>'complete') AS incomplete_source_files,
  p.model_revision,r.snapshot_id,r.digest AS snapshot_digest
 FROM lake.publication p
 LEFT JOIN lake.release_snapshot r ON r.source_revision=p.revision AND p.published_revision=p.revision;
