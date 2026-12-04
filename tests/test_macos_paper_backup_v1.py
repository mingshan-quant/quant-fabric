"""Existing helper/restore path plus live WAL and opaque paper artifacts; no Docker."""
from pathlib import Path
import contextlib, gzip, io, json, os, sqlite3, stat, subprocess, sys, tarfile, tempfile, unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import test_macos_backup_v1 as existing
B = existing.B
VOLUME = "qf-r160-forward-data-20261112"


class Papers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data, self.papers = self.root / "data", self.root / "paper-data"
        self.data.mkdir(); self.papers.mkdir()
        existing.data_fixture(self.data, count=2, sharded=True, pending=True)
        models = self.papers / "freqai/user_data/models/native-id/subtrain-pair"
        models.mkdir(parents=True)
        self.model, self.prediction = models / "model.bin", models.parent / "historic_predictions.pkl"
        self.model.write_bytes(b"opaque native model\x00\xff")
        self.prediction.write_bytes(b"opaque prediction pickle; never deserialize")
        (models.parent / "scorecard.json").write_bytes(b'{"synthetic":true}')
        (self.papers / "freqai/config.json").write_bytes(b'{"synthetic_full_config":true}')
        (self.papers / "freqai/config.r160.json").write_bytes(b'{"synthetic_old_config":true}')
        self.database = self.papers / "freqai/trades.dryrun.sqlite"
        self.writer = sqlite3.connect(self.database)
        self.addCleanup(self.writer.close)
        self.writer.execute("PRAGMA journal_mode=WAL")
        self.writer.execute("PRAGMA wal_autocheckpoint=0")
        self.writer.execute("CREATE TABLE trades(id INTEGER PRIMARY KEY, outcome TEXT)")
        self.writer.execute("INSERT INTO trades VALUES(1,'original')"); self.writer.commit()
        self.writer.execute("INSERT INTO trades VALUES(2,'committed-in-WAL')"); self.writer.commit()
        self.assertTrue(Path(str(self.database) + "-wal").exists())

    def capture(self, **kwargs):
        out = io.BytesIO()
        with patch.object(B, "core_modules", return_value=(existing.S, existing.F)):
            meta = B.capture_consistent(self.data, out, paper_root=self.papers, paper_volume=VOLUME, **kwargs)
        return out.getvalue(), meta

    def generated_bundle(self, *, start=None, end=None):
        from tests.test_generated_return_paper import GeneratedReturnPaper, START, END, NOW
        from producer.generated_return_paper import prepare
        fixture = GeneratedReturnPaper()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        result = prepare(fixture.plan_path, fixture.trial, start or START, end or END, self.papers, now=NOW)
        return Path(result['config_path']).parent, result

    def test_generated_return_archive_reads_each_original_once_and_rejects_changed_originals(self):
        record = self.data/'runtime/records/ordinary.json'
        record.write_bytes(b'{"ordinary":"'+b'x'*(8*1024*1024)+b'"}\n')
        baseline, _ = self.capture()
        groups = [self.generated_bundle()[0],
                  self.generated_bundle(start='2027-01-02T00:00:00Z', end='2027-01-05T00:00:00Z')[0]]
        raw, meta = self.capture()
        validate, rewind = B.validate_archive, gzip._GzipReader._rewind
        extract = tarfile.TarFile.extractfile
        observations = []

        def observed(*args, **kwargs):
            calls, offsets = [], []
            def extracting(archive, member):
                calls.append(member if isinstance(member, str) else member.name)
                return extract(archive, member)
            def measured(reader):
                offsets.append((reader._pos, calls[-1] if calls else None))
                return rewind(reader)
            with patch.object(tarfile.TarFile, 'extractfile', extracting), \
                    patch.object(gzip._GzipReader, '_rewind', measured):
                result = validate(*args, **kwargs)
            observations.append(dict(calls=calls, rewinds=offsets))
            return result

        observed(baseline)
        self.assertEqual(observed(raw)['files'], meta['files'])
        # The existing META/first-member seeks can cause one or two rewinds as
        # tar layout changes. The four-original check must never re-extract any
        # member or cause a later rewind, including with multiple groups.
        for group in groups:
            for member in B.RETURN_PAPER_ORIGINALS:
                name = 'papers/'+group.name+'/'+member
                self.assertEqual(meta['files'][name]['sha256'], B.sha((group/member).read_bytes()))
                self.assertEqual(observations[-1]['calls'].count(name), 1)
        restored = self.root/'sequential-restore'; restored.mkdir()
        with patch.object(B, 'validate_archive', side_effect=observed):
            B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        for observation in observations:
            calls = observation['calls']
            self.assertEqual(len(calls), len(set(calls)))
            first_member = next(name for name in calls if name != B.MANIFEST)
            self.assertTrue(all(name in (B.MANIFEST, first_member) for _, name in observation['rewinds']))
        for group in groups:
            for member in B.RETURN_PAPER_ORIGINALS:
                self.assertEqual(observations[-1]['calls'].count('papers/'+group.name+'/'+member), 1)

        target = 'papers/'+groups[0].name+'/CANDIDATE.json'
        for rebind, code in ((False, 'ARCHIVE_HASH'), (True, 'PAPER_RETURN_PIN')):
            def mutate(rows):
                changed = None
                for index, (member, data) in enumerate(rows):
                    if member.name == target:
                        changed = data[:-1]+b' '
                        rows[index] = member, changed
                self.assertIsNotNone(changed)
                if rebind:
                    member, data = rows[-1]
                    manifest = B.decode(data)
                    manifest['files'][target]['sha256'] = B.sha(changed)
                    data = B.wire(manifest); member.size = len(data)
                    rows[-1] = member, data
                return rows
            broken = existing.Backups().rewrite_tar(raw, mutate)
            with self.subTest(rebind_manifest=rebind), self.assertRaisesRegex(B.Refusal, code):
                B.validate_archive(broken)

    def test_generated_return_originals_and_WAL_restore_without_config_or_process_files(self):
        from freqtrade.persistence import init_db
        from freqtrade.persistence.key_value_store import KeyValueStore
        from freqtrade.configuration import Configuration
        from freqtrade.configuration.config_validation import validate_config_consistency
        from freqtrade.enums import RunMode
        from freqtrade.resolvers import StrategyResolver
        group, result = self.generated_bundle()
        config = json.loads((group/'config.json').read_bytes())
        init_db(config['db_url'])
        KeyValueStore.store_value('qf_generated_return_owner', result['freeze_sha256'])
        (group/'single_bot.lock').write_bytes(b'process state')
        (group/'credentials.json').write_bytes(b'{"secret":"not-for-backup"}')
        (group/'user_data/cache').write_bytes(b'PRIVATE KEY----- not an original')
        originals = {n:(group/n).read_bytes() for n in B.RETURN_PAPER_ORIGINALS}
        raw, meta = self.capture()
        prefix = 'papers/'+group.name+'/'
        self.assertEqual({n.removeprefix(prefix) for n in meta['files'] if n.startswith(prefix)},
                         set(B.RETURN_PAPER_ORIGINALS)|{'trades.dryrun.sqlite'})
        restored = self.root/'return-restored'; restored.mkdir()
        proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        self.assertIn(prefix+'trades.dryrun.sqlite', proof['paper_databases'])
        target = restored/'papers'/group.name
        for name, content in originals.items():
            self.assertEqual((target/name).read_bytes(), content)
        frozen = json.loads(originals['strategies/FORWARD.json'])
        # Config is derivable from retained public execution and the recovery
        # location. It has no independent registration clock or secret to save.
        recovered = dict(frozen['execution'], strategy='QFFrozenReturnPaper',
            strategy_path=str(target/'strategies'), user_data_dir=str(target/'user_data'),
            datadir=str(target/'user_data/data'), db_url='sqlite:///'+str(target/'trades.dryrun.sqlite'),
            qf_return_paper=dict(freeze_sha256=B.sha(originals['strategies/FORWARD.json'])),
            initial_state='running', force_entry_enable=False, internals=dict(process_throttle_secs=5))
        (target/'user_data').mkdir()
        (target/'config.json').write_bytes(B.wire(recovered))
        loaded = Configuration({'config':[str(target/'config.json')], 'verbosity':-1}, RunMode.DRY_RUN).get_config()
        strategy = StrategyResolver.load_strategy(loaded)
        validate_config_consistency(loaded)
        init_db(loaded['db_url']); strategy.ft_bot_start()
        self.assertEqual(KeyValueStore.get_string_value('qf_generated_return_owner'), result['freeze_sha256'])
        self.assertEqual(json.loads((target/'strategies/FORWARD.json').read_bytes())['frozen_at'], frozen['frozen_at'])

    def test_generated_return_published_freeze_is_saved_before_database_exists(self):
        group, _ = self.generated_bundle()
        self.assertFalse((group/'trades.dryrun.sqlite').exists())
        raw, meta = self.capture()
        prefix = 'papers/'+group.name+'/'
        self.assertTrue(all(prefix+n in meta['files'] for n in B.RETURN_PAPER_ORIGINALS))
        self.assertNotIn(prefix+'trades.dryrun.sqlite', meta['paper_databases'])
        namespace = {}
        definition = B.helper_source('restore').rsplit('\ntry:\n', 1)[0]
        exec(compile(definition, 'return-original-restore-helper', 'exec'), namespace)
        self.assertEqual(namespace['validate_archive'](raw)['files'], meta['files'])

    def test_shared_wallet_return_freeze_survives_the_existing_backup_helper(self):
        from tests.test_generated_return_paper import GeneratedReturnPaper, START, END, NOW
        from producer.generated_return_paper import prepare
        members = []
        for base in ('SOL', 'ETH', 'BTC', 'BNB'):
            fixture = GeneratedReturnPaper()
            fixture.base_currency = base
            fixture.setUp()
            self.addCleanup(fixture.doCleanups)
            if base == 'BNB':
                fixture.plan['base_config']['exchange']['pair_whitelist'] = ['BTC/USDT:USDT']
                fixture.plan_path.write_bytes(B.wire(fixture.plan))
            members.append((fixture.plan_path, fixture.trial))
        result = prepare(*members[0], START, END, self.papers, now=NOW, additional=members[1:])
        self.assertEqual(result, prepare(*members[-1], START, END, self.papers, now=NOW,
                                         additional=members[-2::-1]))
        with self.assertRaisesRegex(ValueError, 'portfolio_parent_mismatch'):
            prepare(*members[0], START, END, self.papers, now=NOW, additional=members[:1])
        group = Path(result['config_path']).parent
        expected_pairs = [f'{base}/USDT:USDT' for base in ('BNB', 'BTC', 'ETH', 'SOL')]
        config, strategy = fixture.load(result)
        self.addCleanup(strategy._book_writer.close)
        self.assertEqual(config['exchange']['pair_whitelist'], expected_pairs)
        self.assertEqual((config['dry_run_wallet'], config['max_open_trades']), (2500, 4))
        self.assertEqual(strategy._pairs, set(expected_pairs))
        raw, meta = self.capture()
        namespace = {}
        definition = B.helper_source('restore').rsplit('\ntry:\n', 1)[0]
        exec(compile(definition, 'shared-wallet-return-restore-helper', 'exec'), namespace)
        self.assertEqual(namespace['validate_archive'](raw)['files'], meta['files'])
        originals = {n: (group/n).read_bytes() for n in B.RETURN_PAPER_ORIGINALS}
        tampered = json.loads(originals['SOURCE_PLAN.json'])
        tampered[expected_pairs[0]] = tampered[expected_pairs[1]]
        with self.assertRaisesRegex(B.Refusal, 'PAPER_RETURN_PIN'):
            B.return_paper_bundle(group.name, dict(originals, **{'SOURCE_PLAN.json': B.wire(tampered)}))
        restored = self.root/'shared-wallet-return-restored'; restored.mkdir()
        B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        for name, expected in originals.items():
            self.assertEqual((restored/'papers'/group.name/name).read_bytes(), expected)

    def test_generated_return_unpublished_partial_does_not_block_other_backups(self):
        group, _ = self.generated_bundle()
        (group/'config.json').unlink()
        (group/'strategies/strategy.py').unlink()
        raw, meta = self.capture()
        self.assertFalse(any(n.startswith('papers/'+group.name+'/') for n in meta['files']))
        self.assertIn('papers/freqai/trades.dryrun.sqlite', B.validate_archive(raw)['files'])

    def test_generated_return_restored_originals_rebackup_without_config_or_bot_start(self):
        group, _ = self.generated_bundle()
        prefix = 'papers/'+group.name+'/'
        for have_db in (False, True):
            with self.subTest(have_db=have_db):
                if have_db:
                    with sqlite3.connect(group/'trades.dryrun.sqlite') as db:
                        db.execute('CREATE TABLE trades(id INTEGER)')
                raw, _ = self.capture()
                restored = self.root/('recapture-'+str(have_db)); restored.mkdir()
                B.restore_tree(raw, restored, modules=(existing.S, existing.F))
                self.assertFalse((restored/prefix/'config.json').exists())
                # Capture uses separate data/paper volumes; restore's verification
                # tree contains both namespaces. Return each to its original role.
                paper_root = self.root/('recapture-papers-'+str(have_db))
                (restored/'papers').rename(paper_root)
                out = io.BytesIO()
                with patch.object(B, 'core_modules', return_value=(existing.S, existing.F)):
                    again = B.capture_consistent(restored, out, paper_root=paper_root, paper_volume=VOLUME)
                for member in B.RETURN_PAPER_ORIGINALS:
                    self.assertEqual(again['files'][prefix+member]['sha256'], B.sha((group/member).read_bytes()))
                self.assertEqual(B.validate_archive(out.getvalue())['files'], again['files'])

    def test_generated_return_published_original_links_and_changed_pin_are_rejected(self):
        group, _ = self.generated_bundle()
        path = group/'CANDIDATE.json'; original = path.read_bytes()
        alias = self.root/'candidate-copy.json'; alias.write_bytes(original)
        for kind in ('symlink', 'hardlink'):
            with self.subTest(kind=kind):
                path.unlink()
                if kind == 'symlink':path.symlink_to(alias)
                else:os.link(alias, path)
                with self.assertRaises(B.Refusal):self.capture()
                path.unlink(); path.write_bytes(original)
        path.write_bytes(original+b'\n')
        with self.assertRaisesRegex(B.Refusal, 'PAPER_RETURN_PIN'):self.capture()

    def test_generated_return_paths_do_not_admit_other_configs_or_lookalike_groups(self):
        for name in ('papers/return1h-'+('a'*64)+'/config.json',
                     'papers/return1h-'+('a'*64)+'/single_bot.lock',
                     'papers/return1h-short/strategies/FORWARD.json',
                     'papers/freqai/strategies/FORWARD.json'):
            with self.subTest(name=name):self.assertFalse(B.paper_path(name))

    def test_wal_backup_and_opaque_models_restore_while_writer_commits(self):
        original = B.sqlite3.connect
        owner = self
        class ReadConnection:
            def __init__(self, conn): self.conn = conn
            def __getattr__(self, name): return getattr(self.conn, name)
            def backup(self, destination, **kwargs):
                progress = kwargs["progress"]
                committed = False
                def while_reader_is_open(*args):
                    nonlocal committed
                    if not committed:
                        owner.writer.execute("INSERT INTO trades VALUES(3,'writer-continues')")
                        owner.writer.commit(); committed = True
                    return progress(*args)
                kwargs["progress"] = while_reader_is_open
                return self.conn.backup(destination, **kwargs)
        def connect(path, *args, **kwargs):
            conn = original(path, *args, **kwargs)
            return ReadConnection(conn) if str(path) == self.database.as_uri() + "?mode=ro" else conn
        with patch.object(B.sqlite3, "connect", side_effect=connect):
            raw, meta = self.capture()
        self.assertEqual(meta["paper_databases"]["papers/freqai/trades.dryrun.sqlite"]["trades"], 2)
        self.assertEqual(self.writer.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 3)
        self.assertFalse(any(n.endswith(("-wal", "-shm")) for n in meta["files"]))
        self.assertFalse(any(n.endswith(("/config.json", "/config.r160.json")) for n in meta["files"]))
        restored = self.root / "restored"; restored.mkdir()
        proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        self.assertEqual(proof["paper_volume"], VOLUME)
        self.assertEqual((restored / "papers/freqai/user_data/models/native-id/subtrain-pair/model.bin").read_bytes(), self.model.read_bytes())
        self.assertEqual((restored / "papers/freqai/user_data/models/native-id/historic_predictions.pkl").read_bytes(), self.prediction.read_bytes())
        with sqlite3.connect(restored / "papers/freqai/trades.dryrun.sqlite") as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 2)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_unchanged_model_members_with_a_directory_timestamp_change_still_restore(self):
        addfile = tarfile.TarFile.addfile
        def change_directory_clock(archive, info, source=None):
            result = addfile(archive, info, source)
            if info.name.endswith("/model.bin"):
                parent = self.model.parent.parent
                previous = parent.stat()
                os.utime(parent, ns=(previous.st_atime_ns, previous.st_mtime_ns+1_000_000))
            return result

        with patch.object(tarfile.TarFile, "addfile", change_directory_clock):
            original, manifest = self.capture()
        restored = self.root / "restored"
        restored.mkdir()
        proof = B.restore_tree(original, restored, modules=(existing.S, existing.F))
        self.assertEqual(proof["state"], "RESTORE_VERIFIED")
        name = "papers/" + str(self.model.relative_to(self.papers))
        self.assertIn(name, manifest["files"])
        self.assertEqual((restored / name).read_bytes(), self.model.read_bytes())

    def test_native_artifact_mutation_refuses_instead_of_publishing_partial_model(self):
        original = tarfile.TarFile.addfile
        def mutate(archive, info, fileobj=None):
            value = original(archive, info, fileobj)
            if info.name.endswith("model.bin"):
                self.model.write_bytes(b"changed during capture")
            return value
        with patch.object(tarfile.TarFile, "addfile", mutate), self.assertRaisesRegex(B.Refusal, "PAPER_CHANGED") as caught:
            self.capture()
        detail=caught.exception.diagnostic
        self.assertEqual(detail['phase'],'inventory_identity')
        self.assertEqual(detail['path'],'papers/freqai/user_data/models/native-id/subtrain-pair/model.bin')
        self.assertNotEqual(detail['before'],detail['after'])

    def test_prospective_observer_refreshes_preserve_captured_bytes_and_funding_originals(self):
        from producer.paper_forward_comparison import _write_analysis_json

        scope = self.prospective_fixture()
        model = scope[0] / scope[2] / "rolling/user_data/models/model-id"
        names = {
            field: model / f"qf_forward_{field}_699945dd0ba1e4fc.json"
            for field in ("start", "comparison", "current", "dd_sources", "qualification")
        }
        for field, path in names.items():
            _write_analysis_json(path, {"generation": 1, "field": field}, once=field == "start")
        addfile = tarfile.TarFile.addfile
        captured = {field: path.read_bytes() for field, path in names.items()}

        def refresh(archive, info, source=None):
            result = addfile(archive, info, source)
            if info.name.endswith(names["comparison"].name):
                _write_analysis_json(names["current"], {"generation": 2, "field": "current"})
                captured["current"] = names["current"].read_bytes()
            if info.name.endswith(names["qualification"].name):
                for field in ("comparison", "current", "dd_sources", "qualification"):
                    _write_analysis_json(names[field], {"generation": 3, "field": field})
                names["current"].with_name(names["current"].name + ".m5n26eq6.tmp").write_bytes(b'{"partial":')
            return result

        with patch.object(tarfile.TarFile, "addfile", refresh):
            raw, meta = self.capture(paper_prospective=scope)
        restored = self.root / "observer-restore"
        restored.mkdir()
        proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        self.assertEqual(proof["state"], "RESTORE_VERIFIED")
        self.assertIs(proof["paper_qualification_originals"], True)
        for field, path in names.items():
            name = f"papers/prospective_cohorts/{path.relative_to(scope[0])}"
            self.assertEqual(meta["files"][name]["sha256"], B.sha(captured[field]))
            self.assertEqual((restored / name).read_bytes(), captured[field])
        self.assertFalse(any(name.endswith(".tmp") for name in meta["files"]))

    def test_observer_replacement_rule_rejects_removal_in_place_edit_and_initial_boundary_swap(self):
        from producer.paper_forward_comparison import _write_analysis_json

        scope = self.prospective_fixture()
        model = scope[0] / scope[2] / "rolling/user_data/models/model-id"
        addfile = tarfile.TarFile.addfile
        for change in ("remove", "in_place", "chmod", "initial_boundary"):
            with self.subTest(change=change):
                field = "start" if change == "initial_boundary" else "current"
                target = model / f"qf_forward_{field}_699945dd0ba1e4fc.json"
                _write_analysis_json(target, {"generation": 1})

                def change_after_read(archive, info, source=None):
                    result = addfile(archive, info, source)
                    if not info.name.endswith(target.name):
                        return result
                    if change == "remove":
                        target.unlink()
                    elif change == "in_place":
                        target.write_bytes(b"changed in place")
                    else:
                        _write_analysis_json(target, {"generation": 2})
                        if change == "chmod":
                            target.chmod(0o640)
                    return result

                try:
                    with patch.object(tarfile.TarFile, "addfile", change_after_read):
                        with self.assertRaisesRegex(B.Refusal, "PAPER_CHANGED") as caught:
                            self.capture(paper_prospective=scope)
                    self.assertTrue(caught.exception.diagnostic["path"].endswith(target.name))
                finally:
                    target.unlink(missing_ok=True)

    def test_completed_prediction_pair_survives_the_next_sdk_save(self):
        backup = self.prediction.with_name("historic_predictions.backup.pkl")
        captured = self.prediction.read_bytes()
        backup.write_bytes(captured)
        addfile = tarfile.TarFile.addfile

        def save_after_pair(archive, info, fileobj=None):
            result = addfile(archive, info, fileobj)
            if info.name.endswith("/subtrain-pair/model.bin"):
                current = b"next complete opaque prediction pickle"
                self.prediction.write_bytes(current)
                backup.write_bytes(current)
            return result

        with patch.object(tarfile.TarFile, "addfile", save_after_pair):
            original, _ = self.capture()
        restored = self.root / "restored"
        restored.mkdir()
        proof = B.restore_tree(original, restored, modules=(existing.S, existing.F))
        self.assertEqual(proof["state"], "RESTORE_VERIFIED")
        for path in (self.prediction, backup):
            name = path.relative_to(self.papers)
            self.assertEqual((restored / "papers" / name).read_bytes(), captured)
            self.assertNotEqual(path.read_bytes(), captured)

    def test_changed_prediction_pair_needs_matching_captured_bytes_and_stable_files(self):
        backup = self.prediction.with_name("historic_predictions.backup.pkl")
        captured = self.prediction.read_bytes()
        addfile = tarfile.TarFile.addfile

        for case in ("different_captured_bytes", "missing_fallback", "replacement_fallback",
                     "primary_changed_before_capture"):
            with self.subTest(case=case):
                self.prediction.write_bytes(captured)
                backup.write_bytes(b"older fallback" if case == "different_captured_bytes" else captured)

                def change(archive, info, fileobj=None):
                    result = addfile(archive, info, fileobj)
                    if case == "primary_changed_before_capture":
                        if info.name.endswith("/historic_predictions.backup.pkl"):
                            self.prediction.write_bytes(b"changed before the primary was captured")
                    elif info.name.endswith("/subtrain-pair/model.bin"):
                        if case == "missing_fallback":
                            backup.unlink()
                        elif case == "replacement_fallback":
                            replacement = backup.with_name("replacement.pkl")
                            replacement.write_bytes(captured)
                            os.replace(replacement, backup)
                        else:
                            backup.write_bytes(b"next fallback")
                    return result

                with patch.object(tarfile.TarFile, "addfile", change), self.assertRaisesRegex(B.Refusal, "PAPER_CHANGED"):
                    self.capture()

    def test_exported_helper_preserves_first_difference_and_terminal_error_code(self):
        definition,body=B.helper_source('capture',paper_volume=VOLUME).rsplit('\ntry:\n',1)
        namespace={};exec(compile(definition,'exported-paper-definitions','exec'),namespace)
        def capture(*args,**kwargs):
            namespace['paper_unchanged']({'papers/freqai/model.bin':(1,2)},
                {'papers/freqai/model.bin':(1,3)},'inventory_identity')
        namespace['capture_consistent']=capture;err=io.StringIO()
        with contextlib.redirect_stderr(err),self.assertRaises(SystemExit)as stopped:
            exec(compile('try:\n'+body,'exported-paper-body','exec'),namespace)
        self.assertEqual(stopped.exception.code,2)
        lines=err.getvalue().splitlines();self.assertEqual(lines[-1],'PAPER_CHANGED')
        self.assertEqual(json.loads(lines[0]),dict(phase='inventory_identity',
            path='papers/freqai/model.bin',before=[1,2],after=[1,3]))

    def test_later_pipeline_db_in_same_volume_has_its_own_namespace(self):
        fade = self.papers / "fade"; fade.mkdir()
        with sqlite3.connect(fade / "trades.dryrun.sqlite") as conn:
            conn.execute("CREATE TABLE trials(id INTEGER)"); conn.execute("INSERT INTO trials VALUES(1)")
        raw, meta = self.capture()
        self.assertEqual(meta["paper_databases"]["papers/fade/trades.dryrun.sqlite"]["trials"], 1)
        self.assertNotIn("papers/fade/user_data/models", meta["directories"])
        self.assertEqual(B.validate_archive(raw)["paper_volume"], VOLUME)

    def test_missing_model_and_existing_file_limit_are_not_silent_omissions(self):
        saved = self.model.read_bytes(); self.model.unlink(); self.prediction.unlink()
        (self.papers / "freqai/user_data/models/native-id/scorecard.json").unlink()
        with self.assertRaisesRegex(B.Refusal, "PAPER_NATIVE_MODELS_REQUIRED"):
            self.capture()
        self.model.write_bytes(saved)
        with patch.dict(B.MINI_LIMITS, file=8), self.assertRaises(B.Refusal):
            self.capture()

    def test_large_funding_source_is_streamed_and_an_unrelated_file_stays_bounded(self):
        source = self.model.parent.parent / "qf_forward_dd_sources_107f2cfafb2bf974.json"
        source.write_bytes(b'{"original_funding_pages":"' + b'a' * (1 << 20) + b'"}')
        name = "papers/" + str(source.relative_to(self.papers))
        restored = self.root / "funding-restore"
        restored.mkdir()
        with patch.dict(B.MINI_LIMITS, file=32768):
            raw, meta = self.capture()
            proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
            self.assertEqual(proof["state"], "RESTORE_VERIFIED")
            self.assertEqual(meta["files"][name]["bytes"], source.stat().st_size)
            self.assertEqual((restored / name).read_bytes(), source.read_bytes())
            unrelated = source.with_name("unrelated-large.json")
            source.rename(unrelated)
            with self.assertRaisesRegex(B.Refusal, "REGULAR_BOUND"):
                self.capture()

    def test_funding_publication_temporary_is_not_a_paper_original(self):
        source = self.model.parent.parent / "qf_forward_dd_sources_107f2cfafb2bf974.json"
        source.write_bytes(b'{"funding":"sealed"}')
        temporary = source.with_name(source.name + ".m5n26eq6.tmp")
        original = tarfile.TarFile.addfile
        def publish_temporary(archive, info, fileobj=None):
            result = original(archive, info, fileobj)
            if info.name.endswith("model.bin"):
                temporary.write_bytes(b'{"funding":"incomplete')
            return result
        with patch.object(tarfile.TarFile,"addfile",publish_temporary):
            raw, meta = self.capture()
        original_name = "papers/" + str(source.relative_to(self.papers))
        self.assertIn(original_name, meta["files"])
        self.assertNotIn(original_name + ".m5n26eq6.tmp", meta["files"])
        self.assertTrue(temporary.exists())
        restored = self.root / "funding-temp-restore"
        restored.mkdir()
        self.assertEqual(B.restore_tree(raw, restored, modules=(existing.S,existing.F))["state"],"RESTORE_VERIFIED")
        self.assertEqual((restored/original_name).read_bytes(),source.read_bytes())
        unrelated = source.with_name("unrelated.json.m5n26eq6.tmp")
        unrelated.write_bytes(b"opaque original")
        _, meta = self.capture()
        self.assertIn("papers/" + str(unrelated.relative_to(self.papers)), meta["files"])
        temporary.unlink()
        temporary.symlink_to(source)
        with self.assertRaisesRegex(B.Refusal,"DATA_SYMLINK"):
            self.capture()
        temporary.unlink()
        def publish_final(archive, info, fileobj=None):
            result = publish_temporary(archive, info, fileobj)
            if info.name.endswith("model.bin"):
                temporary.write_bytes(b'{"funding":"new original"}')
                os.replace(temporary,source)
            return result
        with patch.object(tarfile.TarFile,"addfile",publish_final),self.assertRaisesRegex(B.Refusal,"PAPER_CHANGED"):
            self.capture()

    def test_nested_rule_arms_and_top_minute_wal_restore_with_all_parents(self):
        expected = {"papers/freqai/trades.dryrun.sqlite"}
        for scope in ("rules/fade", "rules/follow", "minute-baseline"):
            folder = self.papers / scope; folder.mkdir(parents=True)
            conn = sqlite3.connect(folder / "trades.dryrun.sqlite"); self.addCleanup(conn.close)
            conn.execute("PRAGMA journal_mode=WAL"); conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("CREATE TABLE trials(label TEXT)"); conn.commit()
            conn.execute("INSERT INTO trials VALUES(?)", (scope,)); conn.commit()
            self.assertTrue((folder / "trades.dryrun.sqlite-wal").exists())
            expected.add("papers/" + scope + "/trades.dryrun.sqlite")
        raw, meta = self.capture()
        self.assertEqual(set(meta["paper_databases"]), expected)
        self.assertTrue({"papers/rules", "papers/rules/fade", "papers/rules/follow", "papers/minute-baseline"} <= set(meta["directories"]))
        self.assertFalse(any(n.endswith(("-wal", "-shm")) for n in meta["files"]))
        restored = self.root / "nested-restored"; restored.mkdir()
        proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        self.assertEqual(set(proof["paper_databases"]), expected)
        for scope in ("rules/fade", "rules/follow", "minute-baseline"):
            name = "papers/" + scope + "/trades.dryrun.sqlite"
            self.assertEqual(meta["paper_databases"][name]["trials"], 1)
            with sqlite3.connect(restored / name) as conn:
                self.assertEqual(conn.execute("SELECT label FROM trials").fetchall(), [(scope,)])
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_nested_scope_does_not_include_config_keys_other_arms_or_deeper_databases(self):
        for scope in ("rules/fade", "rules/follow", "rules/other", "rules/fade/deeper", "other/fade"):
            folder = self.papers / scope; folder.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(folder / "trades.dryrun.sqlite") as conn:
                conn.execute("CREATE TABLE trials(id INTEGER)")
        (self.papers / "rules/fade/config.json").write_text("SYNTHETIC_CONFIG_EXCLUDED")
        (self.papers / "rules/follow/private.key").write_text("SYNTHETIC_KEY_EXCLUDED")
        (self.papers / "rules/fade/scorecard.json").write_text("SYNTHETIC_UNSELECTED")
        raw, meta = self.capture()
        nested = {n for n in meta["files"] if n.startswith("papers/rules/")}
        self.assertEqual(nested, {"papers/rules/fade/trades.dryrun.sqlite", "papers/rules/follow/trades.dryrun.sqlite"})
        self.assertFalse(any(n.startswith("papers/other/") for n in meta["files"]))
        for name in ("papers/rules/other/trades.dryrun.sqlite", "papers/rules/fade/deeper/trades.dryrun.sqlite",
                     "papers/rules/fade/config.json", "papers/rules/follow/private.key", "papers/rules/fade/scorecard.json"):
            self.assertFalse(B.paper_path(name), name)
        self.assertEqual(set(B.validate_archive(raw)["paper_databases"]), set(meta["paper_databases"]))

    def prospective_fixture(self):
        volume_root = self.root / "new-paper-volume"
        cohort = volume_root / "r1314"
        for arm in ("rolling", "baseline", "unselected"):
            (cohort / arm).mkdir(parents=True)
            with contextlib.closing(sqlite3.connect(cohort / arm / "trades.dryrun.sqlite")) as conn:
                conn.execute("CREATE TABLE trades(id INTEGER, arm TEXT)")
                conn.execute("INSERT INTO trades VALUES(1,?)", (arm,))
                conn.commit()
            (cohort / arm / "config.json").write_bytes(b"SYNTHETIC_FULL_CONFIG_EXCLUDED")
        models = cohort / "rolling/user_data/models/model-id"
        models.mkdir(parents=True)
        (models / "pair_dictionary.json").write_bytes(b'{"fixture":true}')
        for member in B.PROSPECTIVE_PUBLIC + B.PROSPECTIVE_QUALIFICATION_ORIGINALS:
            (cohort / member).parent.mkdir(parents=True, exist_ok=True)
            (cohort / member).write_bytes(B.wire(dict(member=member)))
        return volume_root, "qf-other-prospective-volume", "r1314"

    def test_explicit_prospective_cohort_restores_with_legacy_scope(self):
        scope = self.prospective_fixture()
        mountpoint = self.papers / scope[2]
        mountpoint.mkdir()
        raw, meta = self.capture(paper_prospective=scope)
        self.assertNotIn("papers/r1314", meta["directories"])
        (mountpoint / "historical").write_text("must never hide original data")
        with self.assertRaisesRegex(B.Refusal, "PAPER_COHORT_MOUNTPOINT_OCCUPIED"):
            self.capture(paper_prospective=scope)
        (mountpoint / "historical").unlink()
        prefix = "papers/prospective_cohorts/r1314/"
        expected = set(B.PROSPECTIVE_PUBLIC + B.PROSPECTIVE_QUALIFICATION_ORIGINALS) | {
            "rolling/trades.dryrun.sqlite", "baseline/trades.dryrun.sqlite",
            "rolling/user_data/models/model-id/pair_dictionary.json",
        }
        self.assertEqual({n[len(prefix):] for n in meta["files"] if n.startswith(prefix)}, expected)
        self.assertIn("papers/freqai/trades.dryrun.sqlite", meta["paper_databases"])
        restored = self.root / "restored"; restored.mkdir()
        proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
        self.assertEqual(proof["paper_prospective"], dict(volume=scope[1], cohort=scope[2]))
        self.assertIs(proof["paper_qualification_originals"], True)
        for arm in ("rolling", "baseline"):
            with contextlib.closing(sqlite3.connect(restored / prefix / arm / "trades.dryrun.sqlite")) as conn:
                self.assertEqual(conn.execute("SELECT arm FROM trades").fetchall(), [(arm,)])
        for name in B.PROSPECTIVE_PUBLIC + B.PROSPECTIVE_QUALIFICATION_ORIGINALS:
            self.assertEqual((restored / prefix / name).read_bytes(), (scope[0] / scope[2] / name).read_bytes())
        # The original cohort qualification reads these three inputs by physical path.
        qualification_inputs = ("frozen-paper-fee-original.json", "frozen-risk-original.json",
                                "records/qfthin_research.jsonl")
        for member in qualification_inputs:
            self.assertIn(prefix + member, meta["files"])
        with patch.object(B, "PROSPECTIVE_QUALIFICATION_ORIGINALS", ()):
            old_raw, _ = self.capture(paper_prospective=scope)
        old_restored = self.root / "old-restored"; old_restored.mkdir()
        old_proof = B.restore_tree(old_raw, old_restored, modules=(existing.S, existing.F))
        self.assertEqual(old_proof["paper_prospective"], proof["paper_prospective"])
        self.assertIs(old_proof["paper_qualification_originals"], False)
        (scope[0] / scope[2] / "baseline/trades.dryrun.sqlite").unlink()
        with self.assertRaisesRegex(B.Refusal, "PAPER_DATABASE_REQUIRED"):
            self.capture(paper_prospective=scope)
        with self.assertRaisesRegex(B.Refusal, "PAPER_PROSPECTIVE_SCOPE"):
            self.capture(paper_prospective=(scope[0], VOLUME, scope[2]))

    def test_prospective_prediction_save_after_pair_capture(self):
        scope = self.prospective_fixture()
        relative = Path("rolling/user_data/models/model-id")
        model = scope[0] / scope[2] / relative
        prefix = Path("papers/prospective_cohorts") / scope[2] / relative
        prediction = model / "historic_predictions.pkl"
        fallback = model / "historic_predictions.backup.pkl"
        captured = b"completed prospective predictions"
        addfile = tarfile.TarFile.addfile

        for drift in ("same_pair", "mismatched_pair", "replacement", "different_model_file"):
            with self.subTest(drift=drift):
                prediction.write_bytes(captured)
                fallback.write_bytes(b"older fallback" if drift == "mismatched_pair" else captured)
                checkpoint = model / "pair_dictionary.json"
                checkpoint.write_bytes(b'{}')

                def save_after_pair(archive, info, fileobj=None):
                    result = addfile(archive, info, fileobj)
                    if info.name == str(prefix / checkpoint.name):
                        prediction.write_bytes(b"next completed predictions")
                        if drift == "replacement":
                            replacement = fallback.with_name("replacement.pkl")
                            replacement.write_bytes(prediction.read_bytes())
                            os.replace(replacement, fallback)
                        else:
                            fallback.write_bytes(prediction.read_bytes())
                        if drift == "different_model_file":
                            checkpoint.write_bytes(b'{"changed":true}')
                    return result

                with patch.object(tarfile.TarFile, "addfile", save_after_pair):
                    if drift != "same_pair":
                        with self.assertRaisesRegex(B.Refusal, "PAPER_CHANGED"):
                            self.capture(paper_prospective=scope)
                        continue
                    original, _ = self.capture(paper_prospective=scope)

                restored = self.root / "prospective-restore"
                restored.mkdir()
                proof = B.restore_tree(original, restored, modules=(existing.S, existing.F))
                self.assertEqual(proof["state"], "RESTORE_VERIFIED")
                for path in (prediction, fallback):
                    self.assertEqual((restored / prefix / path.name).read_bytes(), captured)
                    self.assertNotEqual(path.read_bytes(), captured)

    def test_prospective_prediction_save_before_pair_capture(self):
        scope = self.prospective_fixture()
        relative = Path("rolling/user_data/models/model-id")
        model = scope[0] / scope[2] / relative
        primary = model / "historic_predictions.pkl"
        backup = model / "historic_predictions.backup.pkl"
        original_inventory = B.paper_inventory
        fresh = b"new completed opaque prediction pickle"

        for outcome in ("stable_pair", "partial_save", "replacement"):
            with self.subTest(outcome=outcome):
                for member in (primary, backup):
                    member.write_bytes(b"previous completed prediction")
                changed = False

                def advance_after_inventory(root, cohort=None, empty_mountpoint=None):
                    nonlocal changed
                    view = original_inventory(root, cohort, empty_mountpoint)
                    if cohort == scope[2] and not changed:
                        changed = True
                        primary.write_bytes(fresh)
                        if outcome == "stable_pair":
                            backup.write_bytes(fresh)
                        elif outcome == "replacement":
                            other = backup.with_name("replacement.pkl")
                            other.write_bytes(fresh)
                            os.replace(other, backup)
                    return view

                with patch.object(B, "paper_inventory", side_effect=advance_after_inventory):
                    if outcome != "stable_pair":
                        with self.assertRaisesRegex(B.Refusal, "PAPER_CHANGED"):
                            self.capture(paper_prospective=scope)
                        continue
                    raw, _ = self.capture(paper_prospective=scope)
                self.assertTrue(changed)
                restored = self.root / "prospective-restored-fresh"
                restored.mkdir()
                proof = B.restore_tree(raw, restored, modules=(existing.S, existing.F))
                self.assertEqual(proof["state"], "RESTORE_VERIFIED")
                prefix = restored / "papers/prospective_cohorts" / scope[2] / relative
                self.assertEqual((prefix / primary.name).read_bytes(), fresh)
                self.assertEqual((prefix / backup.name).read_bytes(), fresh)

    @unittest.skipUnless(os.geteuid() == 0, "Linux numeric ownership fixture")
    def test_frozen_paper_readable_owners_and_open_wal_survive_restore(self):
        package, plan, signal = "a" * 64, "b" * 64, "c" * 64
        root = self.papers / "native_frozen_rounds" / package
        state = root / package / "state"
        archive = root / package / "paper_closed_rounds"
        slot = archive / "slots" / signal
        state.mkdir(parents=True)
        slot.mkdir(parents=True)
        filenames = [root / "consumer.sqlite3", state / "trades.dryrun.sqlite",
                     state / "entry_attempts.sqlite3"]
        connections = {}
        for path in filenames:
            conn = sqlite3.connect(path)
            connections[path] = conn
            self.addCleanup(conn.close)
            if path.parent == state:
                conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE evidence(id INTEGER)")
            conn.execute("INSERT INTO evidence VALUES (1)")
            conn.commit()
        (state / "entry_gate.json").write_text("synthetic transient state")
        lock = state / "worker.lock"
        lock.touch(mode=0o600)
        os.chown(lock, 1000, 1000)
        (archive / f"{plan}.json").write_text("sealed original")
        (slot / f"{plan}.json").write_text("protected locator")
        scope = root.parent
        staged = scope / ("d" * 64)
        staged.mkdir(mode=0o700)
        expected = {}
        for path in (scope, *scope.rglob("*")):
            if path == staged:
                continue
            name = "papers/" + str(path.relative_to(self.papers))
            spec = B.frozen_paper_spec(name)
            if spec:
                _, uid, gid, mode = spec
                os.chown(path, uid, gid)
                os.chmod(path, mode)
                expected[name] = (uid, gid, mode)
        raw, meta = self.capture()
        recovered = self.root / "frozen-restored"
        recovered.mkdir()
        proof = B.restore_tree(raw, recovered, modules=(existing.S, existing.F))
        self.assertEqual(B.restore_frozen_paper_owners(recovered), len(expected))
        for name, fields in expected.items():
            info = (recovered / name).stat()
            self.assertEqual((info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)), fields)
        for path in filenames:
            self.assertEqual(proof["paper_databases"]["papers/" + str(path.relative_to(self.papers))], {"evidence": 1})
        self.assertFalse(any(n.endswith(("-wal", "-shm", "/entry_gate.json")) for n in meta["files"]))
        self.assertNotIn("papers/" + str(staged.relative_to(self.papers)), meta["directories"])
        archive.chmod(0o700)
        with self.assertRaisesRegex(B.Refusal, "PAPER_FROZEN_OWNER"):
            self.capture()
        archive.chmod(0o750)
        native = filenames[1]
        with self.assertRaisesRegex(B.Refusal, "PAPER_FROZEN_DATABASE_SIDECAR"):
            B.cold_frozen_paper_database(native, 262144)
        connections[native].close()
        self.assertEqual(B.cold_frozen_paper_database(native, 262144), native.read_bytes())
        (archive / f"{plan}.json").unlink()
        with self.assertRaisesRegex(B.Refusal, "PAPER_FROZEN_OUTCOME_MISSING"):
            self.capture()

    def test_named_rule_scope_refuses_links_and_missing_database(self):
        rules = self.papers / "rules"; outside = self.root / "unselected"; outside.mkdir()
        rules.symlink_to(outside, target_is_directory=True)
        with patch.object(B.sqlite3, "connect", side_effect=AssertionError("link target not readable")), self.assertRaisesRegex(B.Refusal, "PAPER_DIRECTORY"):
            self.capture()
        rules.unlink(); rules.mkdir(); fade = rules / "fade"; fade.symlink_to(outside, target_is_directory=True)
        with patch.object(B.sqlite3, "connect", side_effect=AssertionError("link target not readable")), self.assertRaisesRegex(B.Refusal, "PAPER_DIRECTORY"):
            self.capture()
        fade.unlink(); fade.mkdir()
        with self.assertRaisesRegex(B.Refusal, "PAPER_DATABASE_REQUIRED"):
            self.capture()

    def test_formal_ft11_root_contract_uses_actual_code_layout(self):
        plist, _, inspect = existing.selector_fixture(self.root, forward=True, science=True)
        selector = B.selector(plist)
        inspect['Image'] = next(i for i, version in B.ENGINE_VERSIONS.items() if version == '2026.11')
        selector['research_only'] = False
        for path, volume, sub in (
            ('/paper-trials','empty-trials',''), ('/papers/r1314','older-forward','r1314'),
            (B.PAPER_MODEL_SOURCE,'older-model','runtime'), ('/qf-paper','formal',''),
            ('/qf/model-public','projected','')):
            selector['mounts'][path] = [volume,False]
            selector['subpaths'][path] = sub
            inspect['Mounts'].append(dict(Destination=path,Name=volume,RW=False,Type='volume',Driver='local'))
            options = dict(NoCopy=True, Subpath=sub) if sub else {}
            inspect['HostConfig']['Mounts'].append(dict(Target=path,Source=volume,Type='volume',ReadOnly=True,VolumeOptions=options))
        root = next(m for m in inspect['HostConfig']['Mounts'] if m['Target']=='/qf/runtime')
        root.update(VolumeOptions={},Type='volume',Source='code-a',ReadOnly=True)
        next(m for m in inspect['Mounts'] if m['Destination']=='/qf/runtime').update(Type='volume',Driver='local')
        selector['subpaths']['/qf/runtime']=''
        science=next(m for m in inspect['HostConfig']['Mounts'] if m['Target']=='/deps')
        science['VolumeOptions']={'NoCopy':True}
        instance=B.container_contract(selector,inspect)
        self.assertEqual(B.backup_code_mount(instance),'type=volume,src=code-a,dst=/code,readonly')
        for options in ({'NoCopy':False},{'NoCopy':1},{'NoCopy':True,'Labels':{'extra':'value'}},
                        {'NoCopy':True,'Subpath':'elsewhere'}):
            with self.subTest(options=options),patch.dict(science,VolumeOptions=options),self.assertRaises(B.Refusal):
                B.container_contract(selector,inspect)
        selector['subpaths']['/qf/runtime']='runtime'
        with self.assertRaisesRegex(B.Refusal,'SUBPATHS'):
            B.container_contract(selector, inspect)
        selector['subpaths']['/qf/runtime']=''
        declared=next(m for m in inspect['HostConfig']['Mounts'] if m['Target']=='/qf/model-public')
        with patch.dict(declared,Source='different-original'),self.assertRaises(B.Refusal):
            B.container_contract(selector,inspect)

    def registered_return_fixture(self, formal, registered_volume='qf-r55-mini-ft11-registered-0123456789ab'):
        plist, _, inspect = existing.selector_fixture(Path(tempfile.mkdtemp(dir=self.root)), forward=True, science=True)
        selector = B.selector(plist)
        inspect['Image'] = next(i for i, version in B.ENGINE_VERSIONS.items() if version == '2026.11')
        selector['research_only'] = False
        rows = [('/paper-trials','empty-trials','',{})]
        if formal:
            rows += [('/qf-paper','formal','',{}), ('/qf/model-public','projected','',{})]
        rows.append((B.REGISTERED_TARGET,registered_volume,'',{'NoCopy':True}))
        for path, volume, sub, options in rows:
            selector['mounts'][path] = [volume,False]
            selector['subpaths'][path] = sub
            inspect['Mounts'].append(dict(Destination=path,Name=volume,RW=False,Type='volume',Driver='local'))
            inspect['HostConfig']['Mounts'].append(dict(Target=path,Source=volume,Type='volume',ReadOnly=True,VolumeOptions=dict(options)))
        if formal:
            root = next(m for m in inspect['HostConfig']['Mounts'] if m['Target']=='/qf/runtime')
            root.update(VolumeOptions={},Type='volume',Source='code-a',ReadOnly=True)
            next(m for m in inspect['Mounts'] if m['Destination']=='/qf/runtime').update(Type='volume',Driver='local')
            selector['subpaths']['/qf/runtime']=''
        next(m for m in inspect['HostConfig']['Mounts'] if m['Target']=='/deps')['VolumeOptions']={'NoCopy':True}
        return selector, inspect

    def test_registered_ft11_switch_readonly_public_volume_is_accepted_only_exactly(self):
        # 12/02 06:30 JST Mini backup refused NAMED_MOUNTS after the registered switch added /registered-return.
        for formal in (False, True):
            with self.subTest(formal=formal):
                selector, inspect = self.registered_return_fixture(formal)
                instance = B.container_contract(selector, inspect)
                self.assertEqual(instance['mounts'][B.REGISTERED_TARGET], ['qf-r55-mini-ft11-registered-0123456789ab', False])
                declared = next(m for m in inspect['HostConfig']['Mounts'] if m['Target']==B.REGISTERED_TARGET)
                actual = next(m for m in inspect['Mounts'] if m['Destination']==B.REGISTERED_TARGET)
                for patch_target, change in ((declared, {'VolumeOptions':{}}), (declared, {'VolumeOptions':{'NoCopy':True,'Subpath':'x'}}),
                                             (declared, {'ReadOnly':False}), (actual, {'Type':'bind'}), (actual, {'Driver':'other'})):
                    with self.subTest(change=change), patch.dict(patch_target, change), self.assertRaises(B.Refusal):
                        B.container_contract(selector, inspect)
                for name in ('qf-r55-mini-ft11-registered-XYZ', 'qf-r55-r124-risk-registered-71808bad0552', 'empty-trials'):
                    s2, i2 = self.registered_return_fixture(formal)
                    s2['mounts'][B.REGISTERED_TARGET][0] = name
                    next(m for m in i2['Mounts'] if m['Destination']==B.REGISTERED_TARGET)['Name'] = name
                    next(m for m in i2['HostConfig']['Mounts'] if m['Target']==B.REGISTERED_TARGET)['Source'] = name
                    with self.subTest(name=name), self.assertRaises(B.Refusal):
                        B.container_contract(s2, i2)
        selector, inspect = self.registered_return_fixture(False)
        selector['mounts'][B.REGISTERED_TARGET][1] = True
        next(m for m in inspect['Mounts'] if m['Destination']==B.REGISTERED_TARGET)['RW'] = True
        with self.assertRaises(B.Refusal):
            B.container_contract(selector, inspect)
        selector, inspect = self.registered_return_fixture(False)
        inspect['Image'] = next(i for i, version in B.ENGINE_VERSIONS.items() if version == '2026.10')
        for target in ('/paper-trials',):
            selector['mounts'].pop(target); selector['subpaths'].pop(target)
            inspect['Mounts'] = [m for m in inspect['Mounts'] if m['Destination'] != target]
            inspect['HostConfig']['Mounts'] = [m for m in inspect['HostConfig']['Mounts'] if m['Target'] != target]
        selector['research_only'] = True
        with self.assertRaisesRegex(B.Refusal, 'REGISTERED_RETURN_MOUNT'):
            B.container_contract(selector, inspect)

    def test_registered_ft11_risk_refresh_readonly_mount(self):
        name = 'qf-r55-r124-risk-registered-71808bad05524c1d6b71'
        selector, inspect = self.registered_return_fixture(True, name)
        instance = B.container_contract(selector, inspect)
        self.assertEqual(instance['mounts'][B.REGISTERED_TARGET], [name, False])
        registered = next(row for row in inspect['HostConfig']['Mounts'] if row['Target'] == B.REGISTERED_TARGET)
        with patch.dict(registered, {'VolumeOptions': {'NoCopy': False}}), self.assertRaisesRegex(B.Refusal, 'REGISTERED_RETURN_MOUNT'):
            B.container_contract(selector, inspect)

    def formal_fixture(self):
        formal, projected, trials = (self.root / name for name in ('formal','projection','trial-volume'))
        for folder in (formal, projected, trials): folder.mkdir()
        (trials / 'native_frozen_rounds').mkdir(mode=0o755)
        def save(filename, obj):
            filename.parent.mkdir(parents=True, exist_ok=True)
            raw=B.wire(obj);filename.write_bytes(raw)
            return B.sha(raw)
        trial_identity=dict(Name='trials-volume',Driver='local',CreatedAt='2026-12-01T00:00:00Z')
        sources={role:dict(trial_identity,Name=role+'-volume') for role in ('formal','projection')}
        registry=dict(record_id='a'*64,account_configs={r:'/qf-paper/'+r+'/config.json' for r in ('rolling','baseline')})
        source=dict(state='REGISTERED_EMPTY_BOOKS',comparison_id=registry['record_id'],config_sha256={},registry_sha256={})
        model=dict(freqai=dict(identifier='first-freeze'),freqaimodel='Ridge',qf_freqai={'horizon':60},strategy='Shadow',timeframe='1m')
        exchange=dict(name='binance',enable_ws=False,pair_blacklist=[],pair_whitelist=['ETH/USDT:USDT'])
        for index,role in enumerate(('rolling','baseline'),1):
            scoped=formal/role
            source['registry_sha256'][role]=save(scoped/'COMPARISON_PREREGISTER.json',registry)
            cfg=dict(model,dry_run=True,force_entry_enable=False,exchange=exchange)
            cfg['freqai']=dict(model['freqai'],extra_returns_per_train={'raw':True})
            source['config_sha256'][role]=save(scoped/'config.json',cfg)
            conn=sqlite3.connect(scoped/'trades.dryrun.sqlite')
            self.addCleanup(conn.close)
            conn.execute('PRAGMA journal_mode=WAL');conn.execute('PRAGMA wal_autocheckpoint=0')
            conn.execute('CREATE TABLE trades(id INTEGER,arm TEXT)')
            conn.executemany('INSERT INTO trades VALUES(?,?)',[(n,role) for n in range(index)])
            conn.commit()
            self.assertTrue((scoped/'trades.dryrun.sqlite-wal').exists())
        source['fee_original_sha256']=save(formal/'frozen-paper-fee-original.json',{'kind':'fee'})
        risk=save(formal/'frozen-risk-original.json',{'kind':'risk'})
        save(formal/'rolling/QUALIFICATION_INPUTS.json',{'risk_original_sha256':risk})
        save(formal/'SOURCE_PIN.json',source)
        save(formal/'records/qfthin_research.jsonl',{'decision':'pre-registered'})
        (formal/'state').mkdir();(formal/'state'/'transient.lock').touch()
        (formal/'rolling/user_data/data').mkdir(parents=True)
        (formal/'rolling/user_data/data/reconstructible').write_bytes(b'download')
        public=dict(model,freqai=dict(model['freqai'],continual_learning=False))
        save(projected/'MODEL_PUBLIC_CONFIG.json',public)
        (projected/'out-of-scope.txt').write_text('ignore')
        def digest(obj):return B.sha(json.dumps(obj,sort_keys=True,allow_nan=False).encode())
        export=dict(schema='QF_RIDGE_AFFINE_V1',configuration_sha256=digest(public))
        models=formal/'rolling/user_data/models/first-freeze'
        save(models/'sub-train-ETH/model_qf_affine_export.json',dict(export,export_sha256=digest(export)))
        (models/'historic_predictions.pkl').write_bytes(b'opportunity before outcome')
        (models/'historic_predictions.backup.pkl').write_bytes(b'previous opportunity')
        save(models/'qf_forward_current.json',{'at_first_observation':1})
        return dict(formal_paper=(formal,projected,sources),paper_trials=(trials,trial_identity))

    def test_formal_pair_live_wal_projection_and_older_sources_restore(self):
        scope=self.formal_fixture()
        formal, projected, sources=scope['formal_paper']
        scope['paper_prospective']=self.prospective_fixture()
        spec=B.frozen_paper_spec
        def synthetic_ids(name):
            row=spec(name)
            return (row[0],os.getuid(),os.getgid(),row[3]) if row and os.geteuid() else row
        with patch.object(B,'frozen_paper_spec',synthetic_ids):
            raw,meta=self.capture(**scope)
            restored=self.root/'restored-formal';restored.mkdir()
            proof=B.restore_tree(raw,restored,modules=(existing.S,existing.F))
        self.assertEqual(proof['formal_sources'],sources)
        self.assertEqual(proof['formal_model_projection']['matched_affine_exports'],1)
        self.assertEqual(proof['paper_trials_source'],scope['paper_trials'][1])
        self.assertEqual(proof['paper_prospective']['volume'],scope['paper_prospective'][1])
        self.assertEqual(proof['paper_volume'],VOLUME)
        self.assertEqual(proof['formal_projection_sha256'],B.sha((projected/'MODEL_PUBLIC_CONFIG.json').read_bytes()))
        for rows,arm in enumerate(('rolling','baseline'),1):
            db='qf-paper/'+arm+'/trades.dryrun.sqlite'
            self.assertEqual(proof['paper_databases'][db],{'trades':rows})
            with contextlib.closing(sqlite3.connect(restored/db)) as conn:
                self.assertEqual(conn.execute('SELECT id,arm FROM trades ORDER BY id').fetchall(),[(i,arm) for i in range(rows)])
        self.assertFalse(any(n.startswith(('qf-paper/state','qf-paper/rolling/user_data/data')) for n in meta['files']))
        self.assertNotIn('model-public/out-of-scope.txt',meta['files'])
        for name in B.FORMAL_ORIGINALS+B.PROSPECTIVE_QUALIFICATION_ORIGINALS+('rolling/user_data/models/first-freeze/historic_predictions.pkl',
            'rolling/user_data/models/first-freeze/historic_predictions.backup.pkl','rolling/user_data/models/first-freeze/qf_forward_current.json'):
            self.assertEqual((restored/'qf-paper'/name).read_bytes(),(formal/name).read_bytes())
        self.assertFalse((restored/'qf-paper/rolling/MODEL_PUBLIC_CONFIG.json').exists())
        # A valid projection from another loaded configuration can have the same four strategy fields.
        projection=projected/'MODEL_PUBLIC_CONFIG.json'
        modified=B.decode(projection.read_bytes());modified['freqai']['continual_learning']=True
        projection.write_bytes(B.wire(modified))
        with self.assertRaisesRegex(B.Refusal,'FORMAL_MODEL_EXPORT'):
            B.formal_originals(formal,projected)
        projection.write_bytes((restored/B.PROJECTION_FILE).read_bytes())
        (formal/'baseline/config.json').write_bytes((formal/'baseline/config.json').read_bytes()+b' ')
        with self.assertRaisesRegex(B.Refusal,'FORMAL_CONFIG_BINDING'):
            B.formal_originals(formal,projected)

    def test_signed_ft11_empty_prepared_base_and_original_legacy_volume_restore(self):
        self.signed_ft11_once()

    def test_signed_ft11_once_captures_both_formal_volumes_from_pinned_host(self):
        self.signed_ft11_once(self.formal_fixture())

    def signed_ft11_once(self, formal=None):
        from producer import macos_resident_host as host
        plist, cfg, value = existing.selector_fixture(self.root, forward=True)
        source = dict(Name='separate-trials', Driver='local', CreatedAt='test-created')
        trial_root = self.root/'empty-trials'
        trial_root.mkdir()
        with self.assertRaisesRegex(B.Refusal,'PAPER_TRIALS_BASE_REQUIRED'):
            B.paper_inventory(trial_root,trials=True)
        (trial_root/'native_frozen_rounds').mkdir(mode=0o755)
        cfg['research_only'] = False
        cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'] = 'freqtradeorg/freqtrade@'+host.FT11_IMAGE
        value['Image'] = host.FT11_IMAGE
        value['Config']['Env'].append('QF_NATIVE_ENGINE_IMAGE='+cfg['guest_env']['QF_NATIVE_ENGINE_IMAGE'])
        cfg['mount_contract']['/paper-trials'] = [source['Name'], False]
        cfg['mount_subpaths']['/paper-trials'] = ''
        if formal:
            form, projection, names=formal['formal_paper']
            formal_args=dict(formal_paper=(form,projection,names))
            for role,target in (('formal','/qf-paper'),('projection','/qf/model-public')):
                name=names[role]['Name']
                cfg['mount_contract'][target]=[name,False]
                cfg['mount_subpaths'][target]=''
                value['Mounts'].append(dict(Destination=target,Name=name,RW=False,Type='volume',Driver='local'))
                value['HostConfig']['Mounts'].append(dict(Target=target,Source=name,ReadOnly=True,Type='volume'))
            cfg['mount_subpaths']['/qf/runtime']=''
            next(m for m in value['Mounts'] if m['Destination']=='/qf/runtime').update(Type='volume',Driver='local')
            next(m for m in value['HostConfig']['Mounts'] if m['Target']=='/qf/runtime').update(
                VolumeOptions={},Source='code-a',Type='volume',ReadOnly=True)
        agent = existing.plistlib.loads(plist.read_bytes())
        raw = B.wire(cfg)
        Path(agent['ProgramArguments'][3]).with_name('RESIDENT_FIXED.json').write_bytes(raw)
        agent['ProgramArguments'][-1] = B.sha(raw)
        plist.write_bytes(existing.plistlib.dumps(agent))
        mount = dict(Destination='/paper-trials', Name=source['Name'], Type='volume', Driver='local', RW=False)
        declared = dict(Target='/paper-trials', Type='volume', Source=source['Name'], ReadOnly=True)
        value['Mounts'].append(mount)
        value['HostConfig']['Mounts'].append(declared)
        with patch.object(host, 'IMAGE', host.FT11_IMAGE):
            self.assertEqual(host.ft11_paper_volume(cfg, value), source['Name'])
        selected = B.selector(plist)
        B.container_contract(selected, value)
        for mode in (None, True, 0):
            with patch.dict(selected, research_only=mode), self.assertRaisesRegex(B.Refusal,'PAPER_TRIALS_RESIDENT_MODE'):
                B.container_contract(selected, value)
        for obj, change in ((declared, {'Source':'other'}), (mount, {'RW':True}),
                            (declared, {'VolumeOptions':{'Subpath':'elsewhere'}}),
                            (mount, {'Type':'bind'})):
            with patch.dict(obj, change), self.assertRaises(B.Refusal):
                B.container_contract(selected, value)
        with patch.dict(selected['mounts'], {'/paper-trials':['paper-vol',False]}), \
             patch.dict(mount, Name='paper-vol'), patch.dict(declared, Source='paper-vol'), self.assertRaises(B.Refusal):
            B.container_contract(selected, value)
        paper_root = self.papers
        docker=B.Docker(selected,lambda *a,**k: self.fail('wrong legacy volume was inspected'))
        with self.assertRaisesRegex(B.Refusal,'PAPER_SEPARATE_VOLUME_REQUIRED'):
            docker.paper_source('stale-legacy',B.container_contract(selected,value))
        class Fake(existing.FakeDocker):
            def __call__(fake, argv, **kwargs):
                args = argv[3:]
                if args[:3] == ['volume','inspect','--format']:
                    identities={v['Name']:v for v in names.values()} if formal else {}
                    return subprocess.CompletedProcess(argv,0,B.wire(identities.get(args[-1],dict(source,Name=args[-1]))),b'')
                if formal and args[0]=='run' and any('qf.backup.purpose='+p in args for p in ('capture','restore')):
                    self.assertIn('type=volume,src=code-a,dst=/code,readonly',args)
                    self.assertFalse(any('dst=/code,' in arg and 'volume-subpath=' in arg for arg in args))
                if args[0] == 'run' and 'qf.backup.purpose=capture' in args:
                    if formal:
                        for name,target in (('formal-volume','/qf-paper'),('projection-volume','/model-public')):
                            self.assertIn(f'type=volume,src={name},dst={target},readonly,volume-nocopy',args)
                    self.assertIn('type=volume,src=separate-trials,dst=/paper-trials,readonly,volume-nocopy',args)
                    self.assertIn("paper_trials="+repr(('/paper-trials',B.decode(B.wire(source)))),args[-1])
                    with patch.object(B,'core_modules',return_value=(existing.S,existing.F)):
                        B.capture_consistent(fake.data,kwargs['stdout'],paper_root=paper_root,paper_volume='paper-vol',
                                             paper_trials=(trial_root,source),**(formal_args if formal else {}))
                    return subprocess.CompletedProcess(argv,0,b'',b'')
                if args[0]=='run' and 'qf.backup.purpose=paper-owners' in args:
                    count=B.restore_frozen_paper_owners(Path(fake.temp[-1].name))
                    return subprocess.CompletedProcess(argv,0,B.wire(count),b'')
                return super().__call__(argv,**kwargs)
        fake = Fake(self.data, value)
        self.addCleanup(fake.close)
        backup = self.root/'backup'
        spec=B.frozen_paper_spec
        def numeric_ids(name):
            row=spec(name)
            return ('directory',os.getuid(),os.getgid(),row[3]) if row and os.geteuid() else row
        with patch.object(B.os,'statvfs',side_effect=existing.backup_fixture_statvfs), \
             patch.object(B,'frozen_paper_spec',new=numeric_ids):
            result = B.once(plist, backup, runner=fake)
        self.assertEqual(result['state'],'VERIFIED')
        receipt = B.decode((backup/(result['run_id']+'.verified.json')).read_bytes())
        self.assertEqual(receipt['restore']['paper_trials_source'],source)
        self.assertEqual(receipt['restore']['paper_volume'],'paper-vol')
        if formal:
            self.assertEqual(receipt['restore']['formal_sources'],names)
            self.assertEqual(receipt['restore']['formal_model_projection']['matched_affine_exports'],1)
            self.assertEqual(receipt['restore']['paper_databases']['qf-paper/baseline/trades.dryrun.sqlite'],{'trades':2})

    def test_ft11_and_legacy_equal_package_keep_distinct_sql_and_round_originals(self):
        from contextlib import nullcontext
        package, outcome = 'b'*64, 'a'*64+'.json'
        trials = self.root/'trials'
        identity = dict(Name='isolated-trials', Driver='local', CreatedAt='test-created')
        spec = B.frozen_paper_spec
        def local_spec(name):
            result = spec(name)
            return (result[0], os.geteuid(), os.getegid(), result[3]) if result else None
        # Non-root CI can exercise all data and restore paths using its own
        # numeric identity. Root CI additionally verifies the real Linux IDs.
        authority = nullcontext() if os.geteuid() == 0 else patch.object(B,'frozen_paper_spec',local_spec)
        with authority:
            for generation, volume, namespace in ((10,self.papers,'papers'),(11,trials,'paper-trials')):
                scope = volume/'native_frozen_rounds'
                base = scope/package
                archive = base/package/'paper_closed_rounds'
                archive.mkdir(parents=True)
                with contextlib.closing(sqlite3.connect(base/'consumer.sqlite3')) as db:
                    db.execute('CREATE TABLE originals(generation INTEGER)')
                    db.execute('INSERT INTO originals VALUES(?)',(generation,))
                    db.commit()
                (archive/outcome).write_text(str(generation))
                for path in (scope,*scope.rglob('*')):
                    spec_record=B.frozen_paper_spec(namespace+'/'+str(path.relative_to(volume)))
                    if os.geteuid()==0:os.chown(path,*spec_record[1:3])
                    path.chmod(spec_record[3])
            raw, meta = self.capture(paper_trials=(trials,identity))
            restored = self.root/'side-by-side'
            restored.mkdir()
            proof=B.restore_tree(raw,restored,modules=(existing.S,existing.F))
            count=B.restore_frozen_paper_owners(restored)
            self.assertEqual(count,sum(B.frozen_paper_spec(n) is not None
                                       for keys in (meta['files'],meta['directories']) for n in keys))
            for generation, namespace in ((10,'papers'),(11,'paper-trials')):
                base=restored/namespace/'native_frozen_rounds'/package
                self.assertEqual((base/package/'paper_closed_rounds'/outcome).read_text(),str(generation))
                with contextlib.closing(sqlite3.connect(base/'consumer.sqlite3')) as db:
                    self.assertEqual(db.execute('SELECT generation FROM originals').fetchall(),[(generation,)])
                self.assertEqual(proof['paper_databases'][str((base/'consumer.sqlite3').relative_to(restored))],
                                 {'originals':1})
            self.assertEqual(proof['paper_trials_source'],identity)

    def test_explicit_volume_lookup_and_same_existing_capture_helper(self):
        calls = []
        def runner(argv, **kwargs):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, B.wire(dict(Name=VOLUME, Driver="local", CreatedAt="fixed")), b"")
        docker = B.Docker({"docker": "/inert/docker"}, runner)
        instance = {"mounts": {"/qf/runtime/state": ["node-volume", True]}}
        with self.assertRaisesRegex(B.Refusal, "PAPER_SEPARATE_VOLUME_REQUIRED"):
            docker.paper_source("node-volume", instance)
        self.assertEqual(calls, [])
        self.assertEqual(docker.paper_source(VOLUME, instance)["Name"], VOLUME)
        mounts = ["type=volume,src=node-volume,dst=/backup,readonly",
                  "type=volume,src=" + VOLUME + ",dst=/paper-source,readonly"]
        docker.helper("a" * 32, "capture", B.ENGINE_DIGEST, mounts,
            B.helper_source("capture", paper_volume=VOLUME), stdout=io.BytesIO(), paper=True)
        capture = calls[-1]
        self.assertIn("--read-only", capture)
        self.assertIn("/tmp:rw,nosuid,nodev,noexec,size=" + str(2 * B.LIMITS["file"]), capture)
        self.assertTrue(all(x.endswith(",readonly") for x in mounts))
        self.assertEqual(sum("run" in x for x in calls), 1)
        self.assertNotIn("volume create", " ".join(" ".join(x) for x in calls))
        compile(B.helper_source("capture", paper_volume=VOLUME), "paper-capture", "exec")
        compile(B.helper_source("restore"), "paper-restore", "exec")
        compile(B.helper_source("paper-owners"), "paper-owners", "exec")
        with self.assertRaisesRegex(B.Refusal, "RESTORE_ROOT_SCOPE"):
            docker.helper("a" * 32, "paper-owners", B.ENGINE_DIGEST,
                mounts, B.helper_source("paper-owners"), root=True)
        self.assertEqual(len(calls), 2)

    def test_once_uses_existing_three_helpers_and_restores_both_scopes(self):
        plist, cfg, value = existing.selector_fixture(self.root)
        paper_root = self.papers
        prospective = self.prospective_fixture()
        class Fake(existing.FakeDocker):
            def __call__(fake, argv, **kwargs):
                a = argv[3:]
                if a[:3] == ["volume", "inspect", "--format"]:
                    fake.calls.append((argv, kwargs))
                    return subprocess.CompletedProcess(argv, 0, B.wire(dict(Name=a[-1], Driver="local", CreatedAt="fixed")), b"")
                if a[0] == "run":
                    labels = {a[i + 1].split("=", 1)[0]: a[i + 1].split("=", 1)[1]
                              for i, x in enumerate(a) if x == "--label"}
                    if labels["qf.backup.purpose"] == "capture":
                        fake.calls.append((argv, kwargs))
                        if f"type=volume,src={prospective[1]},dst=/paper-prospective,readonly,volume-nocopy" not in a:
                            raise AssertionError("prospective mount missing from the existing capture helper")
                        with patch.object(B, "core_modules", return_value=(existing.S, existing.F)):
                            B.capture_consistent(fake.data, kwargs["stdout"], paper_root=paper_root, paper_volume=VOLUME,
                                                 paper_prospective=prospective)
                        return subprocess.CompletedProcess(argv, 0, b"", b"")
                return super().__call__(argv, **kwargs)
        fake = Fake(self.data, value); self.addCleanup(fake.close)
        backup = self.root / "backups"
        result = B.once(plist, backup, runner=fake, paper_volume=VOLUME, paper_prospective=prospective[1:])
        self.assertEqual(result["state"], "VERIFIED", result)
        receipt = B.decode((backup / (result["run_id"] + ".verified.json")).read_bytes())
        self.assertEqual(receipt["restore"]["paper_volume"], VOLUME)
        self.assertEqual(receipt["restore"]["paper_prospective"], dict(volume=prospective[1], cohort=prospective[2]))
        self.assertIs(receipt["restore"]["paper_qualification_originals"], True)
        helpers = [a for a, k in fake.calls if a[3] == "run"]
        self.assertEqual(len(helpers), 3)
        self.assertFalse(any(x in ("pause", "stop", "kill") for a, k in fake.calls for x in a))
        self.assertEqual(result["instance"]["data"], "data-vol")


if __name__ == "__main__":
    unittest.main()
