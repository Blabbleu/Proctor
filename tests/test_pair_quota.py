"""Offline pair quota ledger tests: no broker or provider is involved."""
import copy
import datetime
import json
import sqlite3
import tempfile
import unittest
from decimal import ROUND_DOWN, localcontext
from pathlib import Path
from unittest import mock

from proctor import common, db

NOW = 1800000000.0
BINDING = 'a' * 64
SETTINGS = {'workflow_disk_capacity': {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1},
            'quota': {'enabled': True, 'max_5h': .85, 'max_7d': .90},
            'budget': {'per_task_usd': 5, 'per_day_usd': 20, 'per_month_usd': 30},
            'prices': {'gpt-6.1-terra': {'input': 1, 'output': 1, 'cache_read': 1, 'cache_write': 1}}}


class PairQuotaTests(unittest.TestCase):
    def setUp(self):
        from proctor import pair_quota
        self.pq = pair_quota
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        etc = root / 'etc'
        project = etc / 'projects' / 'example'
        project.mkdir(parents=True)
        (project / 'project.toml').write_text('id="example"\n[source]\npath="/unused"\nowner="developer"\n[harness]\nallowed=["codex"]\nmodels=["gpt-6.1-terra"]\n')
        p = mock.patch.object(common, 'ETC', etc)
        p.start()
        self.addCleanup(p.stop)
        self.path = root / 'db.sqlite'
        self.c = sqlite3.connect(self.path, isolation_level=None, timeout=0)
        self.c.row_factory = sqlite3.Row
        db.init(self.c)
        self.addCleanup(self.c.close)
        for job in ('j1', 'j2', 'j3', 'j4'):
            self.c.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at) VALUES (?, 'example','t','g','[]','codex','gpt-6.1-terra','queued',?)", (job, NOW))
        self.c.execute("INSERT INTO quota(id,ts,util_5h,util_7d,source) VALUES (2,?,?,?,'synthetic')", (NOW, .1, .2))
        self.settings = copy.deepcopy(SETTINGS)

    def reserve(self, jobs=('j1','j2'), run='run-1', binding=BINDING):
        return self.pq.reserve_pair(self.c, run_id=run, binding_sha256=binding, jobs=jobs, settings=self.settings, now=NOW)

    def test_tiny_usage_over_exact_cap_denied_initial_and_replay(self):
        import time
        self.settings['budget']['per_day_usd'] = 10
        day = time.strftime('%Y-%m-%d', time.localtime(NOW))
        for precision in (28, 2):
            for replay in (False, True):
                with self.subTest(precision=precision, replay=replay), localcontext() as ctx:
                    ctx.prec = precision
                    ctx.rounding = ROUND_DOWN
                    self.c.execute('BEGIN IMMEDIATE')
                    try:
                        if replay: self.reserve()
                        self.c.execute("INSERT INTO usage(job_id,attempt_id,ts,day,cost_usd) VALUES ('other','a',?,?,?)", (NOW, day, 1e-30))
                        with self.assertRaises(self.pq.PairQuotaError): self.reserve()
                        table = self.c.execute("SELECT 1 FROM sqlite_master WHERE name='pair_quota_reservations'").fetchone()
                        if replay:
                            self.assertEqual(self.c.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], 1)
                        else:
                            self.assertFalse(table)
                    finally:
                        self.c.rollback()

    def test_tiny_stored_reservation_exceeds_cap_on_replay(self):
        self.settings['budget']['per_day_usd'] = 10
        for precision in (28, 2):
            with self.subTest(precision=precision), localcontext() as ctx:
                ctx.prec = precision
                ctx.rounding = ROUND_DOWN
                self.c.execute('BEGIN IMMEDIATE')
                try:
                    self.reserve()
                    self.c.execute('INSERT INTO pair_quota_reservations VALUES (?,?,?,?,?,?)', ('run-2','b'*64,'j3','j4','1e-30',NOW))
                    with self.assertRaises(self.pq.PairQuotaError): self.reserve()
                    self.assertEqual(self.c.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], 2)
                    self.assertEqual(ctx.prec, precision)
                    self.assertEqual(ctx.rounding, ROUND_DOWN)
                finally:
                    self.c.rollback()

    def test_extreme_stored_amounts_fail_closed(self):
        self.c.execute('BEGIN IMMEDIATE')
        self.reserve()
        for amount in ('1e999999', '1e-999999', '1e101', '1e-101'):
            with self.subTest(amount=amount):
                self.c.execute('SAVEPOINT altered')
                try:
                    self.c.execute('INSERT INTO pair_quota_reservations VALUES (?,?,?,?,?,?)', ('run-2','b'*64,'j3','j4',amount,NOW))
                    with self.assertRaises(self.pq.PairQuotaError): self.reserve()
                finally:
                    self.c.execute('ROLLBACK TO altered'); self.c.execute('RELEASE altered')
        self.c.rollback()

    def test_durable_reservation_replay_and_conflict(self):
        self.c.execute('BEGIN IMMEDIATE')
        first = self.reserve()
        self.assertEqual(first, self.reserve())
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve(jobs=('j2','j1'))
        self.c.commit()
        self.c.close()
        self.c = sqlite3.connect(self.path, isolation_level=None, timeout=0)
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.execute('BEGIN IMMEDIATE')
        self.assertEqual(first, self.reserve())
        self.c.commit()

    def test_rollback_and_quota_failures_leave_no_claim(self):
        self.c.execute('BEGIN IMMEDIATE')
        self.reserve()
        self.c.rollback()
        for values in [(None,.1), (.1,None), (.85,.1), (.1,.90), (-.1,.1)]:
            with self.subTest(values=values):
                self.c.execute('UPDATE quota SET util_5h=?, util_7d=? WHERE id=2', values)
                self.c.execute('BEGIN IMMEDIATE')
                with self.assertRaises(self.pq.PairQuotaError):
                    self.reserve()
                self.c.commit()
        self.c.execute('UPDATE quota SET util_5h=.1,util_7d=.1,ts=? WHERE id=2', (NOW-601,))
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_expired_supplied_reset_blocks_lab_pair_and_replay(self):
        from proctor import broker
        headers = [('x-codex-primary-used-percent', '10'), ('x-codex-secondary-used-percent', '20'),
                   ('x-codex-primary-window-minutes', '300'), ('x-codex-secondary-window-minutes', '10080')]
        with mock.patch.object(broker, 'now', return_value=NOW):
            self.c.execute('BEGIN IMMEDIATE')
            broker.record_quota(self.c, headers, provider='openai-codex', reset_deadline=NOW+601)
            self.reserve()
            for deadline in (NOW, NOW-1, NOW+600, 'invalid'):
                with self.subTest(deadline=deadline):
                    broker.record_quota(self.c, headers, provider='openai-codex', reset_deadline=deadline)
                    with self.assertRaises(self.pq.PairQuotaError):
                        self.reserve()
            self.c.rollback()

    def test_shared_budget_and_real_lock_contention(self):
        self.c.execute('BEGIN IMMEDIATE')
        self.reserve()
        self.c.commit()
        self.settings['budget']['per_day_usd'] = 19
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve(('j3','j4'), 'run-2')
        self.c.rollback()
        other = sqlite3.connect(self.path, isolation_level=None, timeout=0)
        self.addCleanup(other.close)
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(sqlite3.OperationalError):
            other.execute('BEGIN IMMEDIATE')
        self.c.rollback()

    def test_invalid_transaction_and_inputs(self):
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.execute('BEGIN IMMEDIATE')
        for jobs, run, binding in [(('j1','j1'),'run-1',BINDING), (['j1','j2'],'run-1',BINDING), (('j1','j2'),'bad/run',BINDING), (('j1','j2'),'run-1','A'*64)]:
            with self.subTest(jobs=jobs, run=run, binding=binding):
                with self.assertRaises(self.pq.PairQuotaError):
                    self.reserve(jobs, run, binding)
        self.assertTrue(self.c.in_transaction)
        self.c.rollback()

    def test_missing_approval_quota_and_isolation(self):
        self.c.execute('BEGIN IMMEDIATE')
        for mutate in (lambda s: s.pop('workflow_disk_capacity'),
                       lambda s: s['quota'].update(enabled=False),
                       lambda s: s['quota'].update(max_5h=.99),
                       lambda s: s['prices'].clear()):
            self.settings = copy.deepcopy(SETTINGS)
            mutate(self.settings)
            with self.assertRaises(self.pq.PairQuotaError):
                self.reserve()
        self.settings = copy.deepcopy(SETTINGS)
        self.c.execute('DELETE FROM quota')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()
        self.c.execute('UPDATE quota SET ts=?', (NOW+1,))
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_prior_usage_and_live_tokens_or_launches(self):
        for table, insert in [('usage', "INSERT INTO usage(job_id,attempt_id,ts,day,cost_usd) VALUES ('j1','x',1,'2027-01-15',1)"),
                              ('tokens', "INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES ('x','other','x',1)"),
                              ('detached_launches', "INSERT INTO detached_launches(attempt_id,daemon_id) VALUES ('x','d')")]:
            with self.subTest(table=table):
                self.c.execute('BEGIN IMMEDIATE')
                self.c.execute(insert)
                with self.assertRaises(self.pq.PairQuotaError):
                    self.reserve()
                self.assertEqual(self.c.execute('SELECT count(*) FROM '+table).fetchone()[0], 1)
                self.c.rollback()

    def test_project_model_allowlist_is_enforced(self):
        project = common.ETC / 'projects/example/project.toml'
        project.write_text(project.read_text().replace('gpt-6.1-terra', 'gpt-other'))
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_usage_consumes_shared_headroom(self):
        import time
        day = time.strftime('%Y-%m-%d', time.localtime(NOW))
        self.c.execute("INSERT INTO usage(job_id,attempt_id,ts,day,cost_usd,reserved_usd) VALUES ('other','x',?,?,6,5)", (NOW, day))
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_replay_rechecks_all_claims_and_headroom(self):
        import time
        self.c.execute('BEGIN IMMEDIATE')
        original = self.reserve()
        self.c.commit()
        for record in [('bad/run','b'*64,'j3','j4','5',NOW),
                       ('run-2','bad','j3','j4','5',NOW),
                       ('run-2','b'*64,'j3','j3','5',NOW),
                       ('run-2','b'*64,'j3','j4','NaN',NOW),
                       ('run-2','b'*64,'j3','j4','0',NOW),
                       ('run-2','b'*64,'j3','j4','5',NOW+1),
                       ('run-2',BINDING,'j3','j4','5',NOW),
                       ('run-2','b'*64,'j3','j1','5',NOW)]:
            with self.subTest(record=record):
                self.c.execute('BEGIN IMMEDIATE')
                self.c.execute('INSERT INTO pair_quota_reservations VALUES (?,?,?,?,?,?)', record)
                with self.assertRaises(self.pq.PairQuotaError):
                    self.reserve()
                self.c.rollback()
        self.c.execute('BEGIN IMMEDIATE')
        self.settings['budget']['per_day_usd'] = 9
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.settings['budget']['per_day_usd'] = 10
        self.assertEqual(original, self.reserve())  # exactly once, not twice
        self.c.execute("INSERT INTO usage(job_id,attempt_id,ts,day,cost_usd) VALUES ('other','a',?,?,1)", (NOW, time.strftime('%Y-%m-%d', time.localtime(NOW))))
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_rejects_cross_project_harness_and_unknown_token(self):
        project = common.ETC / 'projects/example/project.toml'
        original = project.read_text()
        project.write_text(original.replace('allowed=["codex"]', 'allowed=["mock"]'))
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()
        project.write_text(original)
        other = common.ETC / 'projects/other'
        other.mkdir()
        (other/'project.toml').write_text(original.replace('id="example"', 'id="other"'))
        self.c.execute("UPDATE jobs SET project='other' WHERE id='j2'")
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()
        self.c.execute("UPDATE jobs SET project='example' WHERE id='j2'")
        self.c.execute("INSERT INTO tokens(hash,job_id,attempt_id,created_at,revoked) VALUES ('x','other','x',1,2)")
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_invalid_and_future_usage_dates_rejected(self):
        for date in ('2027-02-30', '9999-12-31', 'not-a-date'):
            with self.subTest(date=date):
                self.c.execute('BEGIN IMMEDIATE')
                self.c.execute("INSERT INTO usage(job_id,attempt_id,ts,day,cost_usd) VALUES ('other','a',?,?,1)", (NOW,date))
                with self.assertRaises(self.pq.PairQuotaError):
                    self.reserve()
                self.c.rollback()

    def test_real_broker_headers_zero_percent_and_no_extra_credits(self):
        from proctor import broker
        headers = [('x-codex-primary-used-percent', '0'), ('x-codex-secondary-used-percent', '0'), ('x-codex-credits-has-credits', 'false')]
        with mock.patch.object(broker, 'now', return_value=NOW):
            broker.record_quota(self.c, headers, provider='openai-codex')
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()
        headers += [('x-codex-primary-window-minutes', '300'), ('x-codex-secondary-window-minutes', '10080')]
        with mock.patch.object(broker, 'now', return_value=NOW):
            broker.record_quota(self.c, headers, provider='openai-codex')
        self.c.execute('BEGIN IMMEDIATE')
        self.reserve()
        self.c.rollback()
        self.c.execute("UPDATE quota SET overage_status='credits=true'")
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_quota_provenance_and_completeness_initial_and_replay(self):
        from proctor import broker
        from types import SimpleNamespace
        self.c.execute('BEGIN IMMEDIATE'); self.reserve(); self.c.commit()
        for replay in (False, True):
            for source, u5, u7 in [('gateway', .1, .2), ('gateway', None, .2), ('gateway', .1, None),
                                   ('synthetic', None, 0), ('synthetic', 0, None),
                                   ('hermes usage', 0, .2), ('derived', .1, .2),
                                   ('unknown', .1, .2), ('Gateway', .1, .2),
                                   (' gateway', .1, .2), ('', .1, .2), (None, .1, .2)]:
                with self.subTest(replay=replay, source=source, u5=u5, u7=u7):
                    self.c.execute('BEGIN IMMEDIATE')
                    try:
                        if not replay: self.c.execute('DELETE FROM pair_quota_reservations')
                        self.c.execute('UPDATE quota SET source=?,util_5h=?,util_7d=?', (source,u5,u7))
                        with self.assertRaises(self.pq.PairQuotaError): self.reserve()
                        self.assertEqual(self.c.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], int(replay))
                    finally: self.c.rollback()
        for headers in [[('x-codex-primary-used-percent', '0')],
                        [('x-codex-secondary-used-percent', '0')]]:
            with mock.patch.object(broker, 'now', return_value=NOW):
                broker.record_quota(self.c, headers, provider='openai-codex')
            self.c.execute('BEGIN IMMEDIATE')
            with self.assertRaises(self.pq.PairQuotaError): self.reserve()
            self.c.rollback()
        for windows, expected in [([{'label':'Session', 'used_percent':0}], (0, None)),
                                  ([{'label':'Weekly', 'used_percent':0}], (None, 0))]:
            doc = {'provider': 'openai-codex', 'fetched_at': datetime.datetime.fromtimestamp(NOW, datetime.timezone.utc).isoformat(), 'windows': windows}
            with mock.patch.object(broker.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps(doc))), mock.patch.object(broker, 'now', return_value=NOW):
                broker.handle_quota(self.c, None, {'provider':'openai-codex'})
            row = self.c.execute('SELECT util_5h,util_7d,source FROM quota WHERE id=2').fetchone()
            self.assertEqual(tuple(row), (*expected, 'hermes-usage-fresh-v1'))
            self.c.execute('BEGIN IMMEDIATE')
            with self.assertRaises(self.pq.PairQuotaError): self.reserve()
            self.c.rollback()

    def test_linked_activity_initial_and_replay(self):
        self.c.execute('BEGIN IMMEDIATE'); self.reserve(); self.c.commit()
        cases = ["INSERT INTO gateway_blocks(job_id,ts,kind,reason) VALUES ('j1',1,'quota','x')",
                 "INSERT INTO outbox(job_id,created_at,body) VALUES ('j1',1,'x')",
                 "INSERT INTO events(job_id,ts,kind,msg) VALUES ('j1',1,'start','x')",
                 "INSERT INTO events(job_id,ts,kind,msg,data) VALUES ('j1',1,'submit','submitted by x via cli','{}')"]
        for replay in (False, True):
            for query in cases:
                with self.subTest(replay=replay, query=query):
                    self.c.execute('BEGIN IMMEDIATE')
                    try:
                        if not replay: self.c.execute('DELETE FROM pair_quota_reservations')
                        self.c.execute(query)
                        with self.assertRaises(self.pq.PairQuotaError): self.reserve()
                        self.assertEqual(self.c.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], int(replay))
                    finally: self.c.rollback()

    def test_unrelated_and_second_job_activity(self):
        self.c.execute('BEGIN IMMEDIATE')
        try:
            self.c.execute("INSERT INTO gateway_blocks(job_id,ts,kind,reason) VALUES ('other',1,'quota','x')")
            self.c.execute("INSERT INTO outbox(job_id,created_at,body) VALUES ('other',1,'x')")
            self.c.execute("INSERT INTO events(job_id,ts,kind,msg) VALUES ('other',1,'start','x')")
            self.reserve()
            for table, statement in [('gateway_blocks', "INSERT INTO gateway_blocks(job_id,ts,kind,reason) VALUES ('j2',1,'quota','x')"),
                                     ('outbox', "INSERT INTO outbox(job_id,created_at,body) VALUES ('j2',1,'x')"),
                                     ('events', "INSERT INTO events(job_id,ts,kind,msg) VALUES ('j2',1,'start','x')")]:
                with self.subTest(second_job=table):
                    self.c.execute('SAVEPOINT dirty'); self.c.execute(statement)
                    with self.assertRaises(self.pq.PairQuotaError): self.reserve()
                    self.c.execute('ROLLBACK TO dirty'); self.c.execute('RELEASE dirty')
        finally: self.c.rollback()

    def test_actual_cmd_submit_event_and_event_shape(self):
        from proctor import commands
        from types import SimpleNamespace
        args = SimpleNamespace(project='example', role=None, model='gpt-6.1-terra', harness='codex',
                               mock='good', accept=['A concrete acceptance'], goal='A sufficiently long fixture goal',
                               title='fixture', key=None, quiet=True, retry_of=None, json=True)
        with mock.patch.object(commands, 'load_settings', return_value=self.settings), mock.patch.object(commands, 'new_job_id', return_value='real-submit'), mock.patch.object(commands, 'out'):
            commands.cmd_submit(args, self.c)
        event = self.c.execute("SELECT kind,msg,data FROM events WHERE job_id='real-submit'").fetchone()
        self.assertEqual(event['kind'], 'submit')
        self.assertEqual(json.loads(event['data']), {'harness':'codex', 'model':'gpt-6.1-terra'})
        self.c.execute('BEGIN IMMEDIATE')
        first = self.reserve(('real-submit','j2'))
        self.assertEqual(first, self.reserve(('real-submit','j2')))
        for replay in (False, True):
            for mutation in ["UPDATE events SET kind='start' WHERE job_id='real-submit'",
                             "UPDATE events SET msg='submitted' WHERE job_id='real-submit'",
                             "UPDATE events SET data='{}' WHERE job_id='real-submit'",
                             "INSERT INTO events(job_id,ts,kind,msg,data) SELECT job_id,ts,kind,msg,data FROM events WHERE job_id='real-submit'"]:
                with self.subTest(replay=replay, mutation=mutation):
                    self.c.execute('SAVEPOINT dirty')
                    if not replay: self.c.execute('DELETE FROM pair_quota_reservations')
                    self.c.execute(mutation)
                    with self.assertRaises(self.pq.PairQuotaError): self.reserve(('real-submit','j2'))
                    self.c.execute('ROLLBACK TO dirty'); self.c.execute('RELEASE dirty')
        self.c.rollback()

    def test_untouched_and_model_approval_required(self):
        self.c.execute("UPDATE jobs SET cancel_requested=1 WHERE id='j1'")
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()
        self.c.execute("UPDATE jobs SET cancel_requested=0,model='other' WHERE id='j1'")
        self.c.execute('BEGIN IMMEDIATE')
        with self.assertRaises(self.pq.PairQuotaError):
            self.reserve()
        self.c.rollback()

    def test_retry_and_image_are_not_untouched_in_either_row_mode(self):
        for factory in (None, sqlite3.Row):
            self.c.row_factory = factory
            for column in ('retry_of', 'image'):
                with self.subTest(factory=factory, column=column):
                    self.c.execute('BEGIN IMMEDIATE')
                    self.c.execute('UPDATE jobs SET ' + column + '=? WHERE id=?', ('prior', 'j1'))
                    with self.assertRaises(self.pq.PairQuotaError):
                        self.reserve()
                    self.c.rollback()

    def test_metadata_rejects_lifecycle_unknown_and_invalid_json_on_initial_and_replay(self):
        self.c.execute('BEGIN IMMEDIATE')
        original = self.reserve()
        self.c.commit()
        markers = ('quota_wait', 'finish_pending', 'internal_errors', 'sync_req', 'data',
                   'baseline', 'report', 'candidate_tree', 'publish_req', 'unknown')
        bad = [json.dumps({key: value}) for key in markers for value in (None, False, 0, '', [], {})]
        bad += ['null', '[]', '"text"', '{', '{"role":"a","role":"b"}',
                '{"workflow_base_guard":{"key":"a","key":"b"}}',
                '{"workflow_base_guard":{"key":NaN}}', '{"role": Infinity}',
                '{"role":1e999}', '{"role":{"report":false}}']
        for replay in (False, True):
            for raw in bad:
                with self.subTest(replay=replay, raw=raw):
                    self.c.execute('BEGIN IMMEDIATE')
                    try:
                        self.c.execute('UPDATE jobs SET meta=? WHERE id=?', (raw, 'j1' if replay else 'j3'))
                        with self.assertRaises(self.pq.PairQuotaError):
                            self.reserve() if replay else self.reserve(('j3', 'j4'), 'run-2', 'b' * 64)
                        self.assertTrue(self.c.in_transaction)
                        self.assertEqual(self.c.execute('SELECT count(*) FROM pair_quota_reservations').fetchone()[0], 1)
                    finally:
                        self.c.rollback()
        self.c.execute('BEGIN IMMEDIATE')
        self.assertEqual(self.reserve(), original)
        self.c.rollback()
