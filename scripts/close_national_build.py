"""Close a national lake build: re-read purposes, check, snapshot and record it.

Run this on the database server once an ingest has finished. It runs the
``epsm-db`` commands of ``docs/national_ingest.md`` in order, stops at the first
failed check, keeps every result and log in one run directory, and writes a
filled-in ``run-record.md``.

Example::

    export EPSM_DATABASE_URL=postgresql://OWNER@localhost:PORT/epsm_lake
    python scripts/close_national_build.py config/gis-lake.toml \\
        --source-root /path/to/source-bundle --snapshot 2026.12 \\
        --note "National build for the December 2026 release" \\
        --run-dir runs/close-2026.12 --dump
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

REVISIONS = ('linked_revision', 'published_revision', 'model_revision')


class BuildCheckError(RuntimeError):
    """A check between two steps failed; the run stops there."""


class Run:
    """Run ``epsm-db`` steps and keep their output in ``directory``.

    Parameters
    ----------
    directory : pathlib.Path
        Existing run directory. Each step writes ``NN-name.json`` and ``NN-name.log``.
    command : list of str
        How to call the ``epsm-db`` command line.
    database_url : str or None
        Passed on as ``--database-url`` when given.
    """

    def __init__(self, directory, command, database_url=None):
        self.directory = directory
        self.command = command
        self.database_url = database_url
        self.steps = []

    def epsm_db(self, name, *arguments):
        """Run one ``epsm-db`` subcommand and return its JSON result."""
        argv = [*self.command, name, *arguments]
        if self.database_url:
            argv += ['--database-url', self.database_url]
        number = len(self.steps) + 1
        stem = f'{number:02d}-{name}' + ('-dry-run' if '--dry-run' in arguments else '')
        started = dt.datetime.now(dt.timezone.utc)
        print(f'[{number:02d}] epsm-db {name} {" ".join(arguments)}', file=sys.stderr, flush=True)
        with open(self.directory / f'{stem}.log', 'w', encoding='utf-8') as log:
            completed = subprocess.run(argv, stdout=subprocess.PIPE, stderr=log, text=True, check=False)
        finished = dt.datetime.now(dt.timezone.utc)
        (self.directory / f'{stem}.json').write_text(completed.stdout, encoding='utf-8')
        shown = ['epsm-db', name, *arguments]
        self.steps.append((shlex.join(shown), started, finished, completed.returncode))
        if completed.returncode:
            raise BuildCheckError(f'epsm-db {name} exited with {completed.returncode}; see {stem}.log')
        return json.loads(completed.stdout or 'null')


def check_status(status):
    """Raise unless every file imported and all revisions are published.

    Parameters
    ----------
    status : dict
        The result of ``epsm-db status``.

    Returns
    -------
    int
        The published source revision.
    """
    if status.get('failures'):
        raise BuildCheckError(f"{len(status['failures'])} source files failed to import; see the status result")
    unfinished = [row for row in status.get('imports', []) if row.get('state') != 'complete']
    if unfinished:
        names = sorted({row['name'] for row in unfinished})
        raise BuildCheckError('Source files not complete: ' + ', '.join(names))
    publication = status.get('publication') or {}
    revision = publication.get('revision')
    behind = [key for key in REVISIONS if publication.get(key) != revision]
    if revision is None or behind:
        raise BuildCheckError(f'Revision {revision} is not fully published: {", ".join(behind)} behind')
    return revision


def sha256(path):
    """Return the hex SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def database_versions(run):
    """Return PostgreSQL and PostGIS versions, or a note when ``psql`` is missing."""
    target = run.database_url or os.environ.get('EPSM_DATABASE_URL') or os.environ.get('UBEM_DATABASE_URL') or ''
    try:
        completed = subprocess.run(['psql', '-w', '-At', '-d', target,
                                    '-c', 'SELECT version()', '-c', 'SELECT postgis_lib_version()'], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return 'psql not found; fill in by hand'
    lines = [line.split(' on ')[0] for line in completed.stdout.splitlines() if line]
    if len(lines) == 2:
        lines[1] = 'PostGIS ' + lines[1]
    return '; '.join(lines) if completed.returncode == 0 and lines else 'not read; fill in by hand'


def git_commit():
    """Return the checkout's commit, or ``unknown`` outside a git checkout."""
    completed = subprocess.run(['git', '-C', str(Path(__file__).resolve().parent), 'rev-parse', '--short', 'HEAD'],
                               capture_output=True, text=True, check=False)
    return completed.stdout.strip() or 'unknown'


def write_record(run, args, facts):
    """Write ``run-record.md`` in the table layout of ``docs/national_ingest.md``."""
    commands = '<br>'.join(f'`{command}` {start:%Y-%m-%d %H:%M}–{end:%H:%M} UTC'
                           + ('' if code == 0 else f' (exit {code})')
                           for command, start, end, code in run.steps)
    rows = [
        ('Date and operator', f"{dt.date.today():%Y-%m-%d}, {args.operator or 'fill in'}"),
        ('epsm_db version and commit', facts.get('version', 'unknown') + ', ' + git_commit()),
        ('PostgreSQL and PostGIS versions', facts.get('database', 'not read')),
        ('Source bundle root and manifest versions', f'`{args.source_root or "manifest root"}`, `{args.manifest}`'),
        ('Commands run, with start and end times', commands),
        ('Final `source_revision`', str(facts.get('revision', 'not reached'))),
        ('Failed or skipped files, and why', facts.get('failures', 'none')),
        ('Purposes re-read', facts.get('purposes', 'not reached')),
        ('National coverage totals', facts.get('coverage', 'not reached')),
        ('Snapshot id and digest', facts.get('snapshot', 'not reached')),
        ('Database dump file and SHA-256', facts.get('dump', 'not requested')),
        ('Outcome', facts.get('outcome', 'stopped')),
    ]
    lines = ['# National build run record', '', '| Item | Value |', '| --- | --- |']
    lines += [f'| {item} | {value} |' for item, value in rows]
    (run.directory / 'run-record.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def close_build(run, args, facts):
    """Run the closing steps, filling ``facts`` for the run record as they pass."""
    from importlib.metadata import PackageNotFoundError, version
    try:
        facts['version'] = version('epsm_db')
    except PackageNotFoundError:
        facts['version'] = 'not installed'
    facts['database'] = database_versions(run)

    run.epsm_db('migrate')
    source = [args.manifest] + (['--source-root', args.source_root] if args.source_root else [])
    preview = run.epsm_db('reparse-purposes', *source, '--dry-run')
    changed = preview.get('buildings_changed', 0)
    if changed:
        result = run.epsm_db('reparse-purposes', *source)
        run.epsm_db('link')
        run.epsm_db('publish')
        facts['purposes'] = f"{result.get('buildings_changed', 0):,} buildings updated, then linked and published"
    else:
        facts['purposes'] = f"already current ({preview.get('buildings_matched', 0):,} buildings checked)"

    status = run.epsm_db('status')
    facts['failures'] = 'none'
    facts['revision'] = check_status(status)

    coverage_dir = run.directory / 'coverage'
    coverage_dir.mkdir(exist_ok=True)
    coverage = run.epsm_db('coverage', '--output', str(coverage_dir))
    national = coverage.get('national') or {}
    facts['coverage'] = ', '.join(f'{key} {value:,}' if isinstance(value, int) else f'{key} {value}'
                                  for key, value in national.items()) or 'see coverage/coverage.md'

    if args.snapshot:
        snapshot_dir = run.directory / f'release-{args.snapshot}'
        snapshot_dir.mkdir(exist_ok=True)
        extra = ['--note', args.note] if args.note else []
        citation = run.epsm_db('snapshot', args.snapshot, *extra, '--output', str(snapshot_dir))
        facts['snapshot'] = f"`{citation['snapshot_id']}`, `{citation['digest']}`"
    else:
        facts['snapshot'] = 'not requested (--snapshot)'

    if args.dump:
        database = args.dump_database or 'epsm_lake'
        dump = run.directory / f'{database}-{args.snapshot or facts["revision"]}.dump'
        target = run.database_url or os.environ.get('EPSM_DATABASE_URL') or database
        print(f'pg_dump {database} -> {dump.name}', file=sys.stderr, flush=True)
        subprocess.run(['pg_dump', '--format=custom', f'--file={dump}', target], check=True)
        digest = sha256(dump)
        Path(str(dump) + '.sha256').write_text(f'{digest}  {dump.name}\n', encoding='utf-8')
        facts['dump'] = f'`{dump.name}`, `{digest}`'
    facts['outcome'] = 'closed'


def build_parser():
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('manifest', help='The GIS lake TOML manifest the build was imported from')
    parser.add_argument('--source-root', help='Source bundle root, if it differs from the manifest')
    parser.add_argument('--snapshot', help='Snapshot id to record, for example 2026.12')
    parser.add_argument('--note', help='One sentence for the snapshot')
    parser.add_argument('--run-dir', required=True, help='New or empty directory for results and the run record')
    parser.add_argument('--operator', help='Name for the run record')
    parser.add_argument('--dump', action='store_true', help='Also write a pg_dump and its SHA-256')
    parser.add_argument('--dump-database', help='Database name used in the dump file name (default epsm_lake)')
    parser.add_argument('--database-url', help='Defaults to EPSM_DATABASE_URL')
    parser.add_argument('--epsm-db', default=None, help=argparse.SUPPRESS)
    return parser


def main(argv=None):
    """Close the build; return 0 when closed, 1 when a check stopped it."""
    args = build_parser().parse_args(argv)
    directory = Path(args.run_dir)
    if directory.exists() and any(directory.iterdir()):
        print(f'Error: {directory} is not empty; use a new run directory', file=sys.stderr)
        return 1
    directory.mkdir(parents=True, exist_ok=True)
    command = shlex.split(args.epsm_db) if args.epsm_db else [sys.executable, '-m', 'epsm_db.lake.cli']
    run = Run(directory, command, args.database_url)
    facts = {}
    try:
        close_build(run, args, facts)
        code = 0
    except (BuildCheckError, subprocess.CalledProcessError) as error:
        facts['outcome'] = f'stopped: {error}'
        print(f'Stopped: {error}', file=sys.stderr)
        code = 1
    finally:
        write_record(run, args, facts)
    print(f'Run record: {directory / "run-record.md"}', file=sys.stderr)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
