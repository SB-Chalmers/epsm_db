"""The national build closing script runs its steps in order and stops on a failed check."""
import json
import shlex
import sys

import pytest

from scripts import close_national_build as closing

STUB = '''
import json, os, sys
command = sys.argv[1]
log = os.environ['STUB_LOG']
with open(log, 'a') as stream:
    stream.write(' '.join(sys.argv[1:]) + '\\n')
results = json.loads(os.environ['STUB_RESULTS'])
if command == 'reparse-purposes' and '--dry-run' in sys.argv:
    command = 'dry-run'
result = results.get(command, {})
if result == 'fail':
    print('boom', file=sys.stderr)
    sys.exit(1)
print(json.dumps(result))
'''

PUBLISHED = {'revision': 10990, 'linked_revision': 10990, 'published_revision': 10990, 'model_revision': 10990}
GOOD = {
    'dry-run': {'buildings_changed': 12, 'buildings_matched': 100},
    'reparse-purposes': {'buildings_changed': 12},
    'status': {'failures': [], 'imports': [{'name': 'buildings', 'state': 'complete'}], 'publication': PUBLISHED},
    'coverage': {'national': {'buildings': 1000, 'heights': 900}},
    'snapshot': {'snapshot_id': '2026.12', 'digest': 'abc123'},
}


def close(tmp_path, monkeypatch, results, *extra):
    stub = tmp_path / 'stub.py'
    stub.write_text(STUB)
    monkeypatch.setenv('STUB_LOG', str(tmp_path / 'calls.log'))
    monkeypatch.setenv('STUB_RESULTS', json.dumps(results))
    run_dir = tmp_path / 'run'
    code = closing.main(['config/gis-lake.toml', '--source-root', '/sources', '--run-dir', str(run_dir),
                         '--epsm-db', shlex.join([sys.executable, str(stub)]), *extra])
    calls = (tmp_path / 'calls.log').read_text().splitlines()
    return code, [call.split()[0] + (' dry' if '--dry-run' in call else '') for call in calls], run_dir


def test_full_close_runs_every_step_and_writes_the_record(tmp_path, monkeypatch):
    code, calls, run_dir = close(tmp_path, monkeypatch, GOOD, '--snapshot', '2026.12', '--note', 'December')
    assert code == 0
    assert calls == ['migrate', 'reparse-purposes dry', 'reparse-purposes', 'link', 'publish',
                     'status', 'coverage', 'snapshot']
    record = (run_dir / 'run-record.md').read_text()
    assert '| Final `source_revision` | 10990 |' in record
    assert '`2026.12`, `abc123`' in record
    assert '12 buildings updated' in record
    assert 'buildings 1,000' in record
    assert '| Outcome | closed |' in record
    assert (run_dir / '02-reparse-purposes-dry-run.json').exists()
    assert (run_dir / 'release-2026.12').is_dir()


def test_current_purposes_skip_the_rewrite(tmp_path, monkeypatch):
    results = dict(GOOD, **{'dry-run': {'buildings_changed': 0, 'buildings_matched': 100}})
    code, calls, _ = close(tmp_path, monkeypatch, results)
    assert code == 0
    assert calls == ['migrate', 'reparse-purposes dry', 'status', 'coverage']


@pytest.mark.parametrize('status, message', [
    ({'failures': [{'name': 'epc'}], 'imports': [], 'publication': PUBLISHED}, 'failed to import'),
    ({'failures': [], 'imports': [{'name': 'epc', 'state': 'loading'}], 'publication': PUBLISHED}, 'not complete'),
    ({'failures': [], 'imports': [], 'publication': dict(PUBLISHED, published_revision=10989)}, 'published_revision'),
])
def test_a_failed_check_stops_before_the_snapshot(tmp_path, monkeypatch, status, message):
    code, calls, run_dir = close(tmp_path, monkeypatch, dict(GOOD, status=status), '--snapshot', '2026.12')
    assert code == 1
    assert calls[-1] == 'status'
    record = (run_dir / 'run-record.md').read_text()
    assert 'stopped' in record and message in record


def test_a_failed_command_stops_the_run(tmp_path, monkeypatch):
    code, calls, run_dir = close(tmp_path, monkeypatch, dict(GOOD, migrate='fail'))
    assert code == 1 and calls == ['migrate']
    assert 'boom' in (run_dir / '01-migrate.log').read_text()


def test_a_used_run_directory_is_refused(tmp_path):
    (tmp_path / 'run').mkdir()
    (tmp_path / 'run' / 'old.json').write_text('{}')
    assert closing.main(['m.toml', '--run-dir', str(tmp_path / 'run')]) == 1
