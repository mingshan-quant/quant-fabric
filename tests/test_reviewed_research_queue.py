"""Drive the original resident, input publisher, reservation and restart cursor."""
import json
from pathlib import Path
import sys
import threading
import unittest
from subprocess import CompletedProcess
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tests'), str(ROOT/'tools'), str(ROOT),
                str(ROOT/'core/producer'), str(ROOT/'producer')]
import build_research_queue as builder
import continuing_plan as C
import input_versions as I
import loop as L
import result_delivery as D
import supply_core as S
import test_r55_native_fresh_catalogue as fixtures


class ReviewedQueue(unittest.TestCase):
    def test_archive_seed_uses_pinned_bytes_through_the_existing_publisher(self):
        base = fixtures.FreshCatalogue('test_complete16_frozen_once_with_one_preheat_wait')
        base.setUp()
        self.addCleanup(base.doCleanups)
        root = base.root
        old_version = I.current(root)["input_version"]
        old_publications = I.committed_native_inputs(root)
        profile = S.load(ROOT / 'producer/node_research_v1.json')
        profile.update(schema_version=2, training_clock="FIXED_CLOSED_UTC_WINDOW",
                       training_interval="20260111-20260117", preheat_hours=240,
                       minimum_training_days=6, pairs=["AAVE/USDT:USDT"])
        profile = C.research_configuration(profile)
        entry = {"value": profile, "sha256": S.digest(S.canonical(profile) + b"\n")}
        left = int(I.day("20260101").timestamp() * 1000)
        right = int(I.day("20260117").timestamp() * 1000)
        hours = range(left, right, 3600000)
        candles = [[stamp, 100., 102., 98., 101., 1.] for stamp in hours]
        events = [dict(symbol="AAVEUSDT", fundingTime=stamp, fundingRate="0.0001",
                       markPrice="101", rateType="Regular") for stamp in hours[::8]]
        payloads = {f"AAVE_USDT_USDT-1h-{kind}.json": S.canonical(value) + b"\n"
                    for kind, value in (("futures", candles), ("mark", candles), ("funding_rate", events))}
        raw = S.canonical(dict(schema_version=1, download_timerange="20260101-20260117",
                               archive_manifest_sha256="f" * 64,
                               files={name: dict(bytes=len(body), sha256=S.digest(body))
                                      for name, body in payloads.items()})) + b"\n"
        seed = S.digest(raw)
        path = root / I.archive_seed_manifest(seed)
        S.exclusive(path, raw)
        for name, body in payloads.items():
            S.exclusive(path.with_name(name), body)
        config = root / C.NODE_RESEARCH_PATH
        S.atomic(config, dict(schema="fixed_development_queue_v1", profiles=[entry],
                             archive_seeds={entry["sha256"]: seed}))
        plan = I.make_native_plan(root)
        self.assertEqual(plan["identity"]["sources"][I.archive_seed_manifest(seed)], seed)
        wrong = path.with_name("AAVE_USDT_USDT-1h-funding_rate.json")
        wrong.write_bytes(S.canonical(events[:-1]) + b"\n")
        with patch.object(I.subprocess, "run", return_value=CompletedProcess([], 0, "2026.10\n", "")), \
             patch.object(I.subprocess, "Popen", side_effect=AssertionError("archive_must_not_download")), \
             patch("urllib.request.urlopen", side_effect=AssertionError("archive_must_not_access_network")):
            self.assertEqual(I.child(root, plan, sys.executable), 1)
            failed = S.load(root / f"state/input_download/{plan['execution_id']}.receipt.json")
            self.assertEqual(failed["failure_reason"], "input_archive_seed_file")
            self.assertEqual(I.current(root)["input_version"], old_version)
            wrong.write_bytes(payloads[wrong.name])
            plan = I.make_native_plan(root, attempt=2)
            self.assertEqual(I.child(root, plan, sys.executable), 0)
        receipt = S.load(root / f"state/input_download/{plan['execution_id']}.receipt.json")
        self.assertEqual(receipt["seed"]["archive_seed_sha256"], seed)
        self.assertEqual(receipt["funding_completion"][wrong.name]["event_count"], len(events))
        version = I.publish(root, plan, receipt)
        self.assertEqual(I.publish(root, plan, receipt), version)
        publications = I.committed_native_inputs(root)
        self.assertEqual(publications[:-1], old_publications)
        self.assertEqual(Path(publications[-1][0]["path"]).parent.name, version)
        self.assertEqual(I.current(root)["input_version"], version)

    def test_reservation_snapshot_with_original_seed_publisher(self):
        base = fixtures.FreshCatalogue('test_complete16_frozen_once_with_one_preheat_wait')
        base.setUp()
        self.addCleanup(base.doCleanups)
        root = base.root
        old_version = I.current(root)["input_version"]
        old_publications = I.committed_native_inputs(root)
        profile = S.load(ROOT / 'producer/node_research_v1.json')
        profile.update(schema_version=2, training_clock="FIXED_CLOSED_UTC_WINDOW",
                       training_interval="20260111-20260117", preheat_hours=240,
                       minimum_training_days=6, pairs=["AAVE/USDT:USDT"])
        profile = C.research_configuration(profile)
        entry = {"value": profile, "sha256": S.digest(S.canonical(profile) + b"\n")}
        left = int(I.day("20260101").timestamp() * 1000)
        right = int(I.day("20260117").timestamp() * 1000)
        hours = range(left, right, 3600000)
        candles = [[stamp, 100., 102., 98., 101., 1.] for stamp in hours]
        events = [dict(symbol="AAVEUSDT", fundingTime=stamp, fundingRate="0.0001",
                       markPrice="101", rateType="Regular") for stamp in hours[::8]]
        payloads = {f"AAVE_USDT_USDT-1h-{kind}.json": S.canonical(value) + b"\n"
                    for kind, value in (("futures", candles), ("mark", candles), ("funding_rate", events))}
        raw = S.canonical(dict(schema_version=1, download_timerange="20260101-20260117",
                               archive_manifest_sha256="f" * 64,
                               files={name: dict(bytes=len(body), sha256=S.digest(body))
                                      for name, body in payloads.items()})) + b"\n"
        seed = S.digest(raw)
        path = root / I.archive_seed_manifest(seed)
        S.exclusive(path, raw)
        for name, body in payloads.items():
            S.exclusive(path.with_name(name), body)
        config = root / C.NODE_RESEARCH_PATH
        S.atomic(config, dict(schema="fixed_development_queue_v1", profiles=[entry],
                             archive_seeds={entry["sha256"]: seed}))
        import research_reservation_snapshot as R
        def with_reservation(plan):
            R.capture(root, plan)
            plan['plan_id'] = S.digest(plan['identity'])
            plan['execution_id'] = plan['plan_id'] + '-%04d' % plan['attempt']
            return plan
        plan = with_reservation(I.make_native_plan(root))
        self.assertEqual(plan["identity"]["sources"][I.archive_seed_manifest(seed)], seed)
        wrong = path.with_name("AAVE_USDT_USDT-1h-funding_rate.json")
        wrong.write_bytes(S.canonical(events[:-1]) + b"\n")
        with patch.object(I.subprocess, "run", return_value=CompletedProcess([], 0, "2026.10\n", "")), \
             patch.object(I.subprocess, "Popen", side_effect=AssertionError("archive_must_not_download")), \
             patch("urllib.request.urlopen", side_effect=AssertionError("archive_must_not_access_network")):
            self.assertEqual(I.child(root, plan, sys.executable), 1)
            failed = S.load(root / f"state/input_download/{plan['execution_id']}.receipt.json")
            self.assertEqual(failed["failure_reason"], "input_archive_seed_file")
            self.assertEqual(I.current(root)["input_version"], old_version)
            wrong.write_bytes(payloads[wrong.name])
            plan = with_reservation(I.make_native_plan(root, attempt=2))
            self.assertEqual(I.child(root, plan, sys.executable), 0)
        receipt = S.load(root / f"state/input_download/{plan['execution_id']}.receipt.json")
        self.assertEqual(receipt["seed"]["archive_seed_sha256"], seed)
        self.assertEqual(receipt["funding_completion"][wrong.name]["event_count"], len(events))
        conflicting = dict(profile, training_interval='20250101-20250107',
                           reserved_intervals=['20260105-20260107'])
        conflicting = C.research_configuration(conflicting)
        raw = S.canonical(conflicting) + b'\n'
        path = root/'freeze/research_configs'/(S.digest(raw)+'.json')
        S.exclusive(path, raw)
        with self.assertRaisesRegex(ValueError, 'research_reserved_overlap'):
            I.publish(root, plan, receipt)
        path.unlink()
        version = I.publish(root, plan, receipt)
        self.assertEqual(I.publish(root, plan, receipt), version)
        publications = I.committed_native_inputs(root)
        self.assertEqual(publications[:-1], old_publications)
        self.assertEqual(Path(publications[-1][0]["path"]).parent.name, version)
        self.assertEqual(I.current(root)["input_version"], version)

    def test_resident_takes_each_declared_arm_and_keeps_restart_identity(self):
        self.exercise_queue(append_compression=False)

    def test_settled_queue_accepts_a_reviewed_extension_without_replaying(self):
        self.exercise_queue(append_compression=True)

    def test_compact_queue_keeps_cursor_and_predeclared_successors(self):
        self.exercise_queue(append_compression=True, compact_prefix=True)

    def test_six_settled_arms_accept_mark_deviation_without_replaying(self):
        self.exercise_queue(append_compression=True, append_deviation=True)

    def test_eight_settled_arms_resume_utc_hour_study_without_new_download(self):
        self.exercise_queue(append_compression=True, append_deviation=True, append_utc_hour=True)

    def test_typed_special_publishes_resolves_reuses_and_refuses_nonraw_successor(self):
        self.exercise_queue(append_compression=False, typed_special=True)

    def exercise_queue(self, *, append_compression, append_deviation=False,
                       append_utc_hour=False, typed_special=False, compact_prefix=False):
        base = fixtures.FreshCatalogue('test_complete16_frozen_once_with_one_preheat_wait')
        base.setUp()
        self.addCleanup(base.doCleanups)
        root = base.root
        # The reused legacy fixture predates schema-2's full parent identity.
        prior = S.jobs(root)[-1]
        result_path = root/'items'/prior['item']/'result.json'
        prior_result = dict(S.load(result_path), candidate_hash=prior['candidate_hash'])
        S.atomic(result_path, prior_result)
        S.update_job(root, prior['candidate_hash'], result_sha256=S.file_hash(result_path))
        originals = S.jobs(root)
        slot = root / C.NODE_RESEARCH_PATH
        slot.parent.mkdir(exist_ok=True)
        raw = builder.build(ROOT/'producer/research_profiles', with_range_compression=append_deviation,
                            with_mark_price_deviation=append_utc_hour or typed_special)
        if typed_special:
            # Start with two legal RAW consumers; no non-RAW predecessor is
            # allowed to adopt a Special fee merely to prepare this fixture.
            bundle = json.loads(raw)
            bundle['profiles'] = bundle['profiles'][-2:]
            raw = S.canonical(bundle)+b'\n'
        slot.write_bytes(raw)
        entries = C.research_queue(root)
        original_count = len(entries)
        extended = builder.build(ROOT/'producer/research_profiles', with_range_compression=True,
                                 with_mark_price_deviation=append_deviation, with_utc_hour=append_utc_hour)
        expected = json.loads(extended)['profiles'] if append_compression else entries
        # The same resident may keep its existing transport while researching
        # a reviewed queue; the original loop lock still has exactly one owner.
        stop = threading.Event()
        worker = Mock()
        def tick(*args, **kwargs):
            with self.assertRaises(BlockingIOError):
                with S.lock(root/'state/.core-loop.lock', wait=False):
                    pass
            stop.set()
            return 'PROGRESS'
        with patch.object(L, 'SideWork', return_value=worker), \
             patch.object(L, 'native_iteration', side_effect=tick):
            L.native_resident(root, signer=object(), opener=lambda: None, stop=stop)
        worker.start.assert_called_once()
        worker.close.assert_called_once()

        acquired = []
        download_attempts = []
        jobs = []
        retired_profiles = {}
        real_advance = I.advance

        def acquire(root, plan, python):
            path = root/'state/input_download'/(plan['execution_id']+'.receipt.json')
            acquired.append(plan['identity']['research_configuration']['sha256'])
            # Appending reviewed questions retains the exact frozen market snapshot.
            boundary = append_compression and len(acquired) == original_count + 1
            if download_attempts:
                prior = I.resolve(root, {'input_version':plan['identity']['previous_input_version']})
                shifted = dict(plan, download_timerange='20241223-20260101')
                self.assertIsNone(I.seed_reviewed_snapshot(root, shifted, prior))
                if boundary:
                    order = plan['identity']['reviewed_profile_order']
                    for wrong_order in (order[1:], list(reversed(order)), order[:original_count-1]):
                        changed = dict(plan, identity=dict(plan['identity'], reviewed_profile_order=wrong_order))
                        self.assertIsNone(I.seed_reviewed_snapshot(root, changed, prior))
                version = CompletedProcess([], 0, '2026.10\n', '')
                with patch.object(I.subprocess, 'run', return_value=version), \
                     patch.object(I.subprocess, 'Popen', side_effect=AssertionError('snapshot_reuse_must_not_download')) as download, \
                     patch.object(I, 'complete_public_funding') as funding:
                    self.assertEqual(I.child(root, plan, python), 0)
                    self.assertFalse(download.called or funding.called)
                receipt = S.load(path)
                self.assertEqual(receipt['seed']['state'], 'REUSED_REVIEWED_CLOSED_SNAPSHOT')
                self.assertEqual(receipt['seed']['source_input_version'], prior['input_version'])
                self.assertEqual(receipt['closed_snapshot'], prior['manifest']['download_receipt']['closed_snapshot'])
                self.assertEqual(receipt['funding_completion'], prior['manifest']['download_receipt']['funding_completion'])
                return

            stage = I.stage_path(root, plan)/'futures'
            stage.mkdir(parents=True)
            left, right = [int(I.day(day).timestamp()*1000) for day in plan['download_timerange'].split('-')]
            download_attempts.append(plan['execution_id'])
            for name in I.input_names(plan):
                if name.endswith('-funding_rate.json'):
                    continue
                rows = [[t, 100., 101., 99., 100., 1.] for t in range(left,right,3600000)]
                (stage/name).write_bytes(S.canonical(rows)+b'\n')

            def public_funding(url):
                query = parse_qs(urlsplit(url).query)
                cursor = int(query['startTime'][0])
                symbol = query['symbol'][0]
                stamps = [t for t in range(left, right, 4*3600000) if t >= cursor]
                events = [{'symbol':symbol,'fundingTime':t,'fundingRate':'0.0001',
                           'markPrice':'100','rateType':'Regular'} for t in stamps]
                if typed_special:
                    at = left+4*3600000
                    if at >= cursor:
                        events.append({'symbol':symbol,'fundingTime':at,'fundingRate':'0.0003',
                                       'markPrice':'110','rateType':'Special'})
                    events.sort(key=lambda event:event['fundingTime'])
                return S.canonical(events[:int(query['limit'][0])])

            with patch.object(I.time, 'sleep'):
                funding = I.complete_public_funding(root, plan, deadline=I.time.monotonic()+20, read=public_funding)
            receipt = dict(status='EXITED',exit_code=0,resource_stop=None,engine_version='2026.10',
                           plan_id=plan['plan_id'],execution_id=plan['execution_id'],attempt=plan['attempt'],
                           funding_completion=funding,closed_snapshot=I.freeze_closed_snapshot(root,plan))
            S.atomic(path,receipt)

        def advance(root, python):
            return real_advance(root, python, at=base.at, run=acquire)

        def run(root, job, python):
            jobs.append(job)
            if len(jobs) == 2 or job.get('research_funding_contract'):
                result = dict(item=job['item'], attempt_id=job['attempt_id'],
                              candidate_hash=job['candidate_hash'], research_status='LOCAL_UNSIGNED_COMPLETE',
                              runs=[{'metrics':{'trades':0, 'Absolute profit':0.}}])
                if job.get('research_funding_contract'):
                    # Even all-positive projected SDK stages cannot certify the
                    # raw settlement contract or stop the next declared arm.
                    result['runs'] = [{'metrics':{'trades':40, 'Absolute profit':10.}} for _ in range(7)]
                    result.update(C.research_result_fields(result, job))
                path = root/'items'/job['item']/'result.json'
                S.atomic(path,result)
                S.update_job(root,job['candidate_hash'],status='LOCAL_RESULT_READY',result_sha256=S.file_hash(path))
            else:
                # Hold the reservation across another poll to exercise restart.
                S.update_job(root,job['candidate_hash'],status='RECONCILE_REQUIRED')

        with patch.object(I, 'advance', side_effect=advance), \
             patch.object(I, '_download_admission', return_value={'ok':True}), \
             patch.object(D, '_capacity', return_value={}), patch.object(D, '_budget'), \
             patch.object(L, '_local_runtime'):
            for position, entry in enumerate(expected):
                if append_compression and position == original_count:
                    self.assertEqual(L._native_after_registered(root,None,sys.executable,run),
                                     'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
                    raw = extended
                    if compact_prefix:
                        profiles = ROOT/'producer/research_profiles'
                        raw = builder.build(profiles, with_range_compression=True,
                                            retain_from=expected[position-1]['sha256'])
                        tail = json.loads(raw)
                        self.assertLess(len(raw), len(extended))
                        self.assertEqual(tail['profiles'], expected[position-1:])
                        retired_profiles = {
                            root/'freeze/research_configs'/(item['sha256']+'.json'):
                            S.canonical(item['value'])+b'\n' for item in expected[:position-1]}
                        # An updated holdout protects the queue without replacing its
                        # committed cursor or treating old recipes as new attempts.
                        seal = ["2026-08-19T19:43:00Z", "2026-11-17T19:43:00Z"]
                        with_seal = dict(tail, sealed_interval_utc=seal)
                        slot.write_bytes(S.canonical(with_seal)+b'\n')
                        self.assertEqual(C.research_queue(root), tail["profiles"])
                        self.assertIn("/".join(seal), C.research_reserved_windows(root))
                        self.assertEqual(I.make_native_plan(root)["identity"]["research_configuration"],
                                         expected[position])
                        slot.write_bytes(S.canonical(dict(tail, sealed_interval_utc=seal[::-1]))+b'\n')
                        with self.assertRaisesRegex(ValueError, "research_sprint_sealed_interval"):
                            I.make_native_plan(root)
                        raw = S.canonical(with_seal)+b'\n'
                        for omitted in (expected[position:], [expected[position-2], *expected[position:]]):
                            slot.write_bytes(S.canonical(dict(tail, profiles=omitted))+b'\n')
                            with self.assertRaisesRegex(ValueError, 'reviewed_profile_rotation_(anchor|cursor)_required'):
                                I.make_native_plan(root)
                    slot.write_bytes(raw)
                    entries = C.research_queue(root)
                self.assertEqual(L._native_after_registered(root,None,sys.executable,run),'PROGRESS')
                self.assertEqual(jobs[-1]['research_config_sha256'],entry['sha256'])
                self.assertEqual(I.current(root)['research_configuration'],entry['value'])
                self.assertEqual(slot.read_bytes(),raw)
                if compact_prefix and position == original_count:
                    order = I.current(root)['manifest']['identity']['reviewed_profile_order']
                    self.assertEqual(order, [item['sha256'] for item in expected])
                    tail = json.loads(raw)
                    slot.write_bytes(S.canonical(dict(tail, profiles=tail['profiles'][:-1]))+b'\n')
                    with self.assertRaisesRegex(ValueError, 'reviewed_profile_order_changed'):
                        I.make_native_plan(root)
                    slot.write_bytes(raw)
                if len(jobs) > 1:
                    self.assertEqual(jobs[-1]["research_decision"]["parent_item"],jobs[-2]["item"])
                if len(jobs) == 1:
                    reordered = json.loads(raw)
                    reordered['profiles'][0:2] = reversed(reordered['profiles'][0:2])
                    slot.write_bytes(S.canonical(reordered))
                    with self.assertRaisesRegex(ValueError,'reviewed_profile_order_changed'):
                        I.make_native_plan(root)
                    slot.write_bytes(raw)
                if S.jobs(root)[-1]['status'] == 'RECONCILE_REQUIRED':
                    self.assertEqual(L._native_after_registered(root,None,sys.executable,run),
                                     'WAIT_NATIVE_NEW_FROZEN_INPUT')
                    self.assertEqual(acquired[-1], entry['sha256'])
                    # Known failure settles this research without claiming a return.
                    S.update_job(root,jobs[-1]['candidate_hash'], status='FAILED')
                self.assertTrue(all((root/'freeze/research_configs'/(item['sha256']+'.json')).is_file()
                                    for item in entries))
            for _ in range(2):  # no in-memory cursor; simulate the next/restarted poll
                self.assertEqual(L._native_after_registered(root,None,sys.executable,run),
                                 'WAIT_PREREGISTERED_RESEARCH_WINDOWS_EXHAUSTED')
        self.assertEqual(acquired,[entry['sha256'] for entry in expected])
        self.assertTrue(all(path.read_bytes() == original for path, original in retired_profiles.items()))
        self.assertEqual(len(download_attempts),1)
        self.assertEqual(len({job['research_question_sha256'] for job in jobs}),len(expected))
        if append_deviation:
            self.assertTrue(all('research_funding_contract' not in job for job in jobs[:6]+jobs[8:]))
            first, second = jobs[6:8]
            self.assertEqual(second['research_decision']['parent_item'],first['item'])
            self.assertEqual(second['research_decision']['reason'],'RAW_SETTLEMENT_REPLAY_REQUIRED')
            self.assertTrue(second['research_decision']['sdk_baseline_only'])
            for job in (first,second):
                result = S.load(root/'items'/job['item']/'result.json')
                self.assertEqual(result['economic_evidence'],'UNKNOWN')
                self.assertFalse(result['counts_as_effective_research'])
                self.assertFalse(result['economic_candidate_criteria_passed'])
        if append_utc_hour:
            self.assertEqual(original_count, 8)
            self.assertEqual(len(jobs), 10)
            for job in jobs[8:]:
                self.assertEqual(job['execution_pairs'], ['BTC/USDT:USDT', 'ETH/USDT:USDT'])
                record = {'research_status':'LOCAL_UNSIGNED_COMPLETE', 'runs':[
                    {'metrics':{'trades':0, 'Absolute profit':0.}} for _ in range(7)]}
                fields = C.research_result_fields(record, job)
                self.assertTrue(fields['counts_as_trial'])
                self.assertFalse(fields['counts_as_effective_research'])
                self.assertEqual(fields['economic_evidence'], 'INSUFFICIENT')
            self.assertEqual(jobs[8]['research_decision']['parent_item'], jobs[7]['item'])
            self.assertEqual(jobs[9]['research_decision']['parent_item'], jobs[8]['item'])
        if typed_special:
            self.assertEqual(len(jobs), 2)
            self.assertTrue(all(job.get('research_funding_contract') == 'RAW_MS_FUNDING_EXIT_ENTRY_V1'
                                for job in jobs))
            prior = I.current(root)
            typed_sources = prior['manifest']['download_receipt']['funding_completion']
            self.assertTrue(typed_sources)
            self.assertTrue(all(source['raw_replay_required'] and 'Special' in source['rate_types']
                                for source in typed_sources.values()))
            nonraw = json.loads(builder.build(ROOT/'producer/research_profiles'))['profiles'][0]
            C.research_configuration(nonraw['value'])
            slot.write_bytes(S.canonical({'schema':'fixed_development_queue_v1',
                                          'profiles':entries+[nonraw]})+b'\n')
            plan = I.make_native_plan(root, at=base.at)
            self.assertTrue(plan['ready'])
            self.assertEqual(plan['identity']['research_configuration'], nonraw)
            version = CompletedProcess([], 0, '2026.10\n', '')
            with patch.object(I.subprocess, 'run', return_value=version), \
                 patch.object(I.subprocess, 'Popen', side_effect=AssertionError('typed_reuse_must_not_download')) as download, \
                 patch.object(I, 'complete_public_funding', side_effect=AssertionError('typed_reuse_must_not_refetch')) as funding:
                self.assertEqual(I.child(root, plan, sys.executable), 0)
                self.assertFalse(download.called or funding.called)
            receipt = S.load(root/'state/input_download'/(plan['execution_id']+'.receipt.json'))
            self.assertEqual(receipt['seed']['state'], 'REUSED_REVIEWED_CLOSED_SNAPSHOT')
            self.assertEqual(receipt['seed']['source_input_version'], prior['input_version'])
            self.assertEqual(receipt['funding_completion'], typed_sources)
            self.assertEqual(receipt['closed_snapshot'], prior['manifest']['download_receipt']['closed_snapshot'])
            before = S.state_locked(root)['input_version_current']
            with self.assertRaisesRegex(ValueError, '^input_typed_funding_requires_raw_replay$'):
                I.publish(root, plan, receipt)
            self.assertEqual(S.state_locked(root)['input_version_current'], before)
        self.assertEqual(S.jobs(root)[:len(originals)], originals)
        broken = json.loads(raw)
        broken['profiles'][0]['value']['fee_per_side'] = .001
        slot.write_bytes(S.canonical(broken)+b'\n')
        with self.assertRaisesRegex(ValueError,'changed_or_repeated'):
            C.next_node_research(root,None)
