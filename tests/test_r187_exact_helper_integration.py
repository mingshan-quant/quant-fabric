"""Real exact helper -> Consumer inputs -> operator.prepare, on private fixtures.

Fixtures use ephemeral Ed25519 signing and actual signature verification.
Root/official-engine isolation, ext4, systemd, firewall, venue and LIVE loading
remain inert. The helper, support builder and profile/manifest checks run.
"""
from contextlib import closing, contextmanager, ExitStack
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from producer.contract_v1 import ContractError, canonical, identity_hash, sha256
from producer.package_v1 import build as build_signed_package
from executor.intake_v1 import Intake, unpack
from producer.freqai_frozen_strategy import render
from executor import freqtrade_consumer as C, freqtrade_native_supervisor as N
from executor import native_test_rotation as T, native_recovery_v1 as R
from executor import live_ctl, native_prepare_profile as P
from tools.build_input_support import build
from test_freqtrade_consumer import IntakeFixture
from test_live_first_entry_v1 import install_holdout_receipt
from test_native_supervisor import limits
from test_r55_ft10_execution import profile as execution_profile
from tests.test_freqai_frozen_strategy import exports

SOURCE = Path(__file__).resolve().parents[1]


def load(name, folder):
    spec = importlib.util.spec_from_file_location('exact_integration_' + name, folder / (name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class RegisteredIntakeFixture(IntakeFixture):
    key = Intake.key


class ExactHelperIntegration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / 'opt/quant-fabric'
        self.candidates = self.root / 'candidates'
        self.work = self.candidates / 'successor'
        self.work.mkdir(parents=True)
        (self.root / 'systemd').mkdir()
        self.release = self.home / '06_services/research-executor-v1/releases/synthetic'
        self.release.mkdir(parents=True)
        # Freeze real current source bytes; no imports or deployment of the copy.
        bodies = {}
        for folder in ('executor', 'producer', 'core', 'tools'):
            for original in (SOURCE / folder).rglob('*.py'):
                name = original.relative_to(SOURCE)
                target = self.release / name
                target.parent.mkdir(parents=True, exist_ok=True)
                bodies[str(name)] = original.read_bytes()
                target.write_bytes(bodies[str(name)])
                target.chmod(0o444)
        self.commit, self.receiver = 'e' * 40, 'd' * 40
        manifest = dict(schema_version=1, source_commit=self.commit, tag='synthetic',
                        files={name: sha256(raw) for name, raw in bodies.items()})
        (self.release / 'SOURCE_MANIFEST.json').write_bytes(canonical(manifest))
        support = build(self.release, self.release / 'live-input-support', live=True)
        self.assertEqual(set(support), P.LIVE_SUPPORT)
        self.assertEqual(len(support), 11)
        from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy
        self.policy = dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60)
        self.profile = dict(schema_version=1, environment='LIVE', exchange='binance',
            account_id='SYNTHETIC', source_commit=self.commit, signal_ttl_seconds=60,
            daily_diagnostic=False, legacy_run_ids=[], support_directory=str(self.release / 'live-input-support'),
            support_sha256=support, execution_profile=execution_profile(), account_policy=self.policy,
            entry_sizing=MINIMUM_ENTRY_SIZING,
            credentials_file='/opt/quant-fabric/09_configs/SYNTHETIC_NEVER_READ',
            credentials_identity=dict(dev=1, ino=2, size=3, mtime_ns='4', ctime_ns='5'),
            live_switch_file='/opt/quant-fabric/09_configs/SYNTHETIC_SWITCH_NEVER_READ')
        (self.release / 'live-profile.json').write_bytes(canonical(self.profile))
        self.standby = Path(str(self.release) + '-standby')
        shutil.copytree(self.release, self.standby)
        (self.standby / 'live-profile.json').write_bytes(canonical(dict(self.profile,
            support_directory=str(self.standby / 'live-input-support'))))
        self.oldrelease = self.release.with_name('old-synthetic')
        shutil.copytree(self.release, self.oldrelease)
        cfgdir = self.home / '09_configs/research_executor_v1'
        cfgdir.mkdir(parents=True)
        self.cfgpath = cfgdir / 'native_live_runtime.json'
        ledger = self.home / '14_ledgers'
        intake_dir = ledger / 'research_intake_v1'
        intake_dir.mkdir(parents=True)
        self.intake = RegisteredIntakeFixture(intake_dir / 'intake.sqlite3')
        self.signing_key = Ed25519PrivateKey.generate()
        public_key = self.signing_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        with self.intake.connect() as c:
            c.execute('CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT)')
            c.execute('INSERT INTO producers VALUES(?,?)', ('research-01', public_key))
        self.consumer = C.Consumer(self.intake, ledger / 'research_live_consumer_v1')
        self.old, _, _ = self.package('old')
        old_profile = self.release / 'live-profile.json'
        self.predecessor_profile = self.oldrelease / 'live-profile.json'
        self.predecessor_profile.write_bytes(old_profile.read_bytes())
        self.install_receipt(self.old, self.predecessor_profile)
        oldrec = self.consumer.prepare(self.old, native_profile=self.predecessor_profile, execution_mode='LIVE')
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='UNVERIFIED' WHERE digest=?", (self.old,))
            self.oldraw = c.execute('SELECT record FROM runs WHERE digest=?', (self.old,)).fetchone()[0]
        self.oldrec = oldrec
        self.native_limits = limits(uid=os.getuid(), release_root=str(self.oldrelease),
            python_entry=self.profile['execution_profile']['engine']['python_entry'],
            readonly_runtime_mounts=tuple(tuple(x) for x in self.profile['execution_profile']['readonly_runtime_mounts']),
            execution_profile=self.profile['execution_profile'])
        self.cfgpath.write_bytes(C._json(dict(selected_package_sha256=self.old, limits=asdict(self.native_limits), preflight={})))
        self.digest, self.signed, self.archive = self.package('new')
        self.install_receipt(self.digest, self.release / 'live-profile.json')
        with self.intake.connect() as c:
            c.execute('ALTER TABLE packages ADD COLUMN receipt TEXT')
            c.execute("UPDATE packages SET receipt='package-'||digest")
        self.fee = dict(producer_id='research-01', account_scope=['LIVE', 'binance', 'SYNTHETIC'],
            reader_source_commit=self.commit, max_age_seconds=14400,
            coverage=dict(pairs=['ETH/USDT:USDT', 'SOL/USDT:USDT'], source_refs=[
                dict(path='SYNTHETIC-node_research.json', bytes=99, sha256='b' * 64)]))
        for name in ('R187_PREPARE_EXACT_CANDIDATE', 'OWNER_R187_R166_SPLIT_DRAFT'):
            shutil.copyfile(SOURCE / 'deploy/owner_r187' / (name + '.py'), self.work / (name + '.py'))
        self.helper = load('R187_PREPARE_EXACT_CANDIDATE', self.work)
        self.operator = load('OWNER_R187_R166_SPLIT_DRAFT', self.work)

    def signed_archive(self, manifest, files):
        with tempfile.TemporaryDirectory(dir=self.root) as temporary:
            payload = Path(temporary)
            for name, raw in files.items():
                (payload/name).write_bytes(raw)
            archive = build_signed_package(payload, manifest, self.signing_key)
        signed, _ = unpack(archive)
        return signed, archive

    def package(self, version):
        strategy_class = 'QFThinNRFrozenRidge'
        strategy = render(exports(), strategy_class=strategy_class).encode()
        strategy += b"\nraise RuntimeError('MUST_NOT_IMPORT_IN_PREPARER')\n"
        digest, manifest, files = self.intake.add(strategy=strategy)
        now = datetime.now(timezone.utc)
        stamp = lambda value: value.isoformat().replace('+00:00', 'Z')
        fragment = json.loads(files['config_fragment.json'])
        fragment.update(pairs=['ETH/USDT:USDT', 'SOL/USDT:USDT'], leverage_max='EXCHANGE')
        files['config_fragment.json'] = canonical(fragment)
        evidence = json.loads(files['evidence.json'])
        evidence.update(freqtrade_version='2026.10', lookahead='PASS', recursive='PASS')
        files['evidence.json'] = json.dumps(evidence).encode()
        manifest.update(producer_id='research-01', package_version=version, strategy_class=strategy_class,
            generated_at=stamp(now - timedelta(minutes=1)), expires_at=stamp(now + timedelta(days=2)))
        signed, archive = self.signed_archive(manifest, files)
        new = identity_hash(signed)
        with self.intake.connect() as c:
            c.execute('DELETE FROM packages WHERE digest=?', (digest,))
            c.execute('INSERT INTO packages VALUES(?,?,?,?)',
                (new, 'VERIFIED', canonical(signed), archive))
        return new, signed, archive

    def install_receipt(self, digest, profile, *, engine=None):
        with self.intake.connect() as c:
            archive = c.execute('SELECT archive FROM packages WHERE digest=?', (digest,)).fetchone()[0]
        manifest, files = unpack(archive)
        evaluated = datetime.now(timezone.utc) - timedelta(seconds=2)
        install_holdout_receipt(self.consumer, digest, profile, files, evaluated, manifest['expires_at'], engine=engine)

    def mapped_path(self, *args):
        path = Path(*args)
        for original, replacement in ((Path('/opt/quant-fabric'), self.home),
                (Path('/var/lib/quant-fabric-r51-engineering/candidates'), self.candidates),
                (Path('/etc/systemd/system'), self.root / 'systemd')):
            if path.is_relative_to(original): return replacement / path.relative_to(original)
        return path

    @contextmanager
    def isolated_host(self):
        with ExitStack() as stack:
            stack.enter_context(patch.object(sys, 'dont_write_bytecode', True))
            stack.enter_context(patch.object(self.helper, 'Path', side_effect=self.mapped_path))
            stack.enter_context(patch.object(T, 'Path', side_effect=self.mapped_path))
            stack.enter_context(patch.object(T, 'command'))  # mkfs/systemctl never run
            stack.enter_context(patch.object(T.os.path, 'ismount', side_effect=lambda p: Path(p).is_relative_to(self.root)))
            stack.enter_context(patch.object(T.os, 'chown'))  # fixture UID, no privilege assertion
            stack.enter_context(patch.object(N.NativeLimits, 'validate'))  # official rootfs/host facts
            stack.enter_context(patch.object(N, '_physical', side_effect=lambda p, **_: Path(p)))
            for method in ('_network_files', '_quota', '_firewall'):
                stack.enter_context(patch.object(N.NativeSupervisor, method))
            stack.enter_context(patch.object(N.NativeSupervisor, '_inspect', return_value=None))
            # Detect accidental subprocess/network use beyond the named boundaries.
            stack.enter_context(patch('subprocess.run', side_effect=AssertionError('NO_EXTERNAL_COMMAND')))
            stack.enter_context(patch('socket.socket.connect', side_effect=AssertionError('NO_NETWORK')))
            before_path = list(sys.path)
            stack.callback(lambda: sys.path.__setitem__(slice(None), before_path))
            stack.enter_context(patch.dict(os.environ, QF_EXECUTION_ENVIRONMENT='LIVE'))
            yield

    def reviewed_worker_profile(self, *, change_scope=None, component='executor/position_policy.py'):
        alternate = self.standby / 'live-profile.json'
        approved = self.release / 'live-profile.json'
        doc = dict(json.loads(approved.read_bytes()), support_directory=str(self.standby / 'live-input-support'))
        source = (self.standby / component).read_bytes() + b'\n# candidate worker source\n'
        for path in (self.standby / component, self.standby / 'live-input-support' / component):
            path.chmod(0o644)
            path.write_bytes(source)
            path.chmod(0o444)
        doc['support_sha256'][component] = sha256(source)
        if change_scope:
            doc.update(change_scope)
        raw = canonical(doc)
        alternate.write_bytes(raw)
        m = self.standby / 'SOURCE_MANIFEST.json'
        manifest = json.loads(m.read_bytes())
        manifest['files'][component] = sha256(source)
        manifest['live_prepare_profile_sha256'] = sha256(raw)
        m.write_bytes(canonical(manifest))
        return alternate, doc

    def test_rotation_reuses_old_prepared_pin_and_only_uses_new_support_for_fresh_run(self):
        approved = self.release / 'live-profile.json'
        self.assertEqual(P.rotation_worker_profile(approved, self.standby, owner=os.getuid()), (approved, None))
        alternate, profile = self.reviewed_worker_profile()
        policy = 'executor/position_policy.py'
        transition = self.profile['support_sha256'][policy], profile['support_sha256'][policy]
        raw = alternate.read_bytes()
        pin = sha256(raw)
        with (patch.object(live_ctl.Controller, 'deployment', return_value={'release_root': str(self.release)}),
              patch.object(P, 'REVIEWED_WORKER_POLICY_TRANSITION', transition)):
            self.assertEqual(T._live_profiles(self.home, self.standby), (alternate, approved, pin))
        before_configuration = self.cfgpath.read_bytes()
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='PREPARED' WHERE digest=?", (self.old,))
        with patch.object(T, '_market_possible'), patch.object(T, 'ranked_packages', return_value=[self.old]):
            resumed = T._candidate(self.consumer, alternate, datetime.now(timezone.utc), {},
                                   execution_mode='LIVE', previous_profile=self.predecessor_profile, profile_sha256=pin)
        self.assertTrue(resumed['resumed'])
        self.assertEqual(resumed['native_profile_sha256'], self.oldrec['native_profile_sha256'])
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT record FROM runs WHERE digest=?', (self.old,)).fetchone()[0], self.oldraw)
        with patch.object(T, '_market_possible'), patch.object(T, 'ranked_packages', return_value=[self.digest]):
            self.install_receipt(self.digest, alternate)
            alternate.write_bytes(raw + b' ')
            rejected = {}
            self.assertIsNone(T._candidate(self.consumer, alternate, datetime.now(timezone.utc), rejected,
                                          execution_mode='LIVE', previous_profile=self.predecessor_profile, profile_sha256=pin))
            self.assertEqual(rejected, {self.digest: 'ContractError:native_profile_preparation_pin'})
            self.assertFalse((self.consumer.directory / self.digest).exists())
            with self.consumer.connect() as c:
                self.assertIsNone(c.execute('SELECT record FROM runs WHERE digest=?', (self.digest,)).fetchone())
            alternate.write_bytes(raw)
            prepared = T._candidate(self.consumer, alternate, datetime.now(timezone.utc), {},
                                    execution_mode='LIVE', previous_profile=self.predecessor_profile, profile_sha256=pin)
        self.assertEqual(prepared['native_profile_sha256'], pin)
        self.assertEqual(prepared['daily_support_sha256'], profile['support_sha256'])
        self.assertEqual(prepared['account_gate_scope'],
                         dict(self.oldrec['account_gate_scope'], source_commit=profile['source_commit'],
                              run_id=prepared['run_id'], package_sha256=self.digest))
        self.assertEqual(self.cfgpath.read_bytes(), before_configuration)
        self.consumer._authoritative(prepared)

    @unittest.skipUnless(os.geteuid() == 0, 'requires real protected deployment ownership')
    def test_rotation_uses_configured_release_profile_for_its_protected_receipt(self):
        candidate = self.standby / 'live-profile.json'
        pin = sha256(candidate.read_bytes())
        manifest_path = self.standby / 'SOURCE_MANIFEST.json'
        manifest = json.loads(manifest_path.read_bytes())
        manifest['files']['live-profile.json'] = pin
        manifest['live_prepare_profile_sha256'] = pin
        manifest_path.write_bytes(canonical(manifest))
        deployment = self.cfgpath.with_name('live_deployment.json')
        deployment.write_bytes(canonical(dict(schema_version=1, source_commit=self.commit,
            release_root=str(self.standby), credentials_file='SYNTHETIC_NEVER_READ',
            credentials_identity={}, limits={})))
        self.install_receipt(self.digest, candidate)

        profile, previous, expected_pin = T._live_profiles(self.home, self.standby)
        self.assertEqual((profile, previous, expected_pin), (candidate, None, pin))
        with patch.object(T, '_market_possible'), patch.object(T, 'ranked_packages', return_value=[self.digest]):
            prepared = T._candidate(self.consumer, profile, datetime.now(timezone.utc), {},
                execution_mode='LIVE', previous_profile=previous, profile_sha256=expected_pin)
        self.assertEqual(prepared['native_profile_sha256'], pin)
        self.consumer._authoritative(prepared)

        manifest['files'].pop('live-profile.json')
        manifest_path.write_bytes(canonical(manifest))
        with self.assertRaisesRegex(ValueError, 'worker_profile_manifest_pin'):
            T._live_profiles(self.home, self.standby)

        manifest['files']['live-profile.json'] = pin
        manifest['live_prepare_profile_sha256'] = '0' * 64
        manifest_path.write_bytes(canonical(manifest))
        with self.assertRaisesRegex(ValueError, 'worker_profile_pin'):
            T._live_profiles(self.home, self.standby)

    def test_rotation_prepares_new_receipt_under_its_configured_profile(self):
        configured = self.release / 'live-profile.json'
        alternate, _ = self.reviewed_worker_profile(component='executor/account_native_ordinary.py')
        configured_pin = sha256(configured.read_bytes())
        alternate_pin = sha256(alternate.read_bytes())
        self.assertNotEqual(configured_pin, alternate_pin)
        receipt = self.consumer.live_entry_receipt_path(self.digest)
        original = receipt.read_bytes()
        rejected = {}
        with self.consumer.connect() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM runs WHERE digest=?', (self.digest,)).fetchone())
        with patch.object(T, '_market_possible'), patch.object(T, 'ranked_packages', return_value=[self.digest]):
            receipt.unlink()
            self.assertIsNone(T._candidate(self.consumer, alternate, datetime.now(timezone.utc), rejected,
                execution_mode='LIVE', previous_profile=configured, profile_sha256=alternate_pin))
            self.assertEqual(rejected, {self.digest: T.PENDING_LIVE_RECEIPT})
            receipt.write_bytes(canonical(dict(json.loads(original), package_sha256=self.old)))
            mismatched = {}
            self.assertIsNone(T._candidate(self.consumer, alternate, datetime.now(timezone.utc), mismatched,
                execution_mode='LIVE', previous_profile=configured, profile_sha256=alternate_pin))
            self.assertEqual(mismatched, {self.digest: 'ContractError:live_first_entry_receipt_binding'})
            self.assertFalse((self.consumer.directory / self.digest).exists())
            receipt.write_bytes(original)
            prepared = T._candidate(self.consumer, alternate, datetime.now(timezone.utc), rejected,
                execution_mode='LIVE', previous_profile=configured, profile_sha256=alternate_pin)
        self.assertIsNotNone(prepared, rejected)
        self.assertEqual(prepared['native_profile_sha256'], configured_pin)
        self.assertEqual(receipt.read_bytes(), original)
        self.assertFalse(rejected)
        self.consumer._authoritative(prepared)

    def test_new_signed_rule_reaches_original_writer_after_its_first_rule_expires(self):
        from executor.account_gate_v1 import digest
        from executor.account_native_client import atomic
        from executor.account_native_ordinary import OrdinaryAccount
        from executor.daily_probe_ctl import stamp
        from executor.execution_environment import entry_deadline
        from executor.freqtrade_bootstrap import EntryGuard, observe_live_rule_inputs
        from executor.freqtrade_supervisor import risk_control
        from executor.live_account_v1 import LiveAccountRoot
        from executor.live_net_targets import apply_rule_decision

        manifest, files = unpack(self.archive)
        expiration = entry_deadline(self.oldrec)
        manifest.update(package_version='later-ending-rule', expires_at=stamp(expiration + timedelta(days=2)))
        signed, archive = self.signed_archive(manifest, files)
        package = identity_hash(signed)
        with self.intake.connect() as db:
            db.execute('INSERT INTO packages VALUES(?,?,?,?,?)',
                       (package, 'VERIFIED', canonical(signed), archive, 'package-' + package))
        profile = self.release / 'live-profile.json'
        self.install_receipt(package, profile)
        self.consumer.prepare(package, native_profile=profile, execution_mode='LIVE')
        with self.consumer.connect() as db:
            db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
        now = expiration - timedelta(seconds=1)
        owner = os.geteuid()
        root = LiveAccountRoot(self.consumer, self.oldrec, worker_uid=owner, clock=lambda: now)
        controls = root.base / 'control'
        controls.mkdir()
        guard = EntryGuard(self.oldrec, controls / 'entry_gate.json', root.base / 'state')
        original = root.stage_rule_revision([self.old],expected_previous=None)
        old_pin = original['revision_sha256']
        original_body = {key:val for key,val in original.items() if key!='revision_sha256'}
        previous_control = risk_control({'snapshot_sha256':'9'*64},{},self.oldrec,now=now)
        root.publish_rule_inputs(previous_control,original)
        member, = original_body['rules']
        pair = member['pairs'][0]
        signals = {symbol:dict(entry='long' if symbol==pair else None,exit_long=False,exit_short=False)
                   for symbol in member['pairs']}
        decision = dict(schema_version=1,run_id=self.oldrec['run_id'],writer_package_sha256=self.old,
                         revision=original_body['revision'],revision_sha256=old_pin,boundary=stamp(now),
                         valid_until=stamp(expiration),rules=[dict(package_sha256=self.old,
                         source_sha256=member['strategy_sha256'],params_sha256=member['params_sha256'],
                         config_sha256=member['config_fragment_sha256'],signals=signals)])
        decision['decision_sha256'] = digest(decision)
        previous = apply_rule_decision(original_body,decision,None,None,now=now,
                                       validation_envelopes={pair:'0.003'})
        with self.consumer.connect() as db:
            db.execute('''CREATE TABLE live_rule_net_targets (scope TEXT,run_id TEXT,boundary TEXT,
                       revision INTEGER,targets_sha256 TEXT,body TEXT)''')
            db.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?,?)',
                       (root.gate.scope,previous['run_id'],previous['boundary'],previous['revision'],
                        previous['targets_sha256'],C._json(previous).decode()))
        now = expiration + timedelta(seconds=1)
        self.assertFalse(self.consumer.live_entry_authorized(self.oldrec,now))
        gate = risk_control({'snapshot_sha256': '9' * 64}, {}, self.oldrec, now=now)
        self.assertFalse(gate['live_candidate_entry_eligible'])
        gate.update(reconciliation='PASS', live_rule_execution='SIGNED_NET_TARGET_V1',
                    live_rule_revision_sha256=old_pin)
        atomic(guard.control, gate)
        atomic(controls/'live_rule_net_activation.json', dict(schema_version=1, run_id=self.oldrec['run_id'],
               package_sha256=self.old, source_commit=self.commit))
        with (root.base / 'state/worker.lock').open('a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            worker = OrdinaryAccount(self.oldrec, guard, lock, control_owner=owner, clock=lambda: now)
            with worker.tx() as db:
                db.execute("INSERT INTO account_native_requests VALUES(?,?,'UNKNOWN',NULL,'LOOKUP_ORIGINAL')",
                           ('qf-existing-order', '{}'))
            with patch.object(root, 'enabled', return_value=True):
                replenished = root.replenish_rule_inputs(gate, [package])
            self.assertEqual(replenished['added'], [package])
            with self.consumer.connect() as db:
                revision = json.loads(db.execute('SELECT body FROM live_rule_revisions WHERE revision_sha256=?',
                                                 (replenished['revision_sha256'],)).fetchone()[0])
            held_rule = next(row for row in revision['rules'] if row['package_sha256']==self.old)
            self.assertEqual(held_rule,dict(member,exit_only_carry=True))
            self.assertEqual(set(revision['validation_weights']['shares'][pair]), {package})
            projected = root.published_rule_control(gate)
            self.assertEqual(projected['live_rule_exit_only_packages'],[self.old])
            guard.control.write_bytes(canonical(projected))
            self.assertEqual(guard.allow(now=now), (False, 'entry_control_closed'))
            self.assertEqual(observe_live_rule_inputs(worker)['eligible_count'], 1)
            with worker.tx() as db:
                stored, members = worker.account.live_rule_payloads(db)
                self.assertEqual(stored['writer_run_id'], self.oldrec['run_id'])
                self.assertEqual([source['package_sha256'] for source, _ in members], [package])
                self.assertEqual(db.execute('SELECT client_id,phase FROM account_native_requests').fetchall(),
                                 [('qf-existing-order', 'UNKNOWN')])
        with self.consumer.connect() as db:
            self.assertEqual(dict(db.execute('SELECT digest,status FROM runs WHERE digest IN (?,?)',
                                             (self.old, package))), {self.old: 'RUNNING', package: 'PREPARED'})

    def test_net_plan_is_reused_after_root_restart_without_rotating_or_claiming_existing_trade(self):
        self._check_restarted_net_plan()

    def test_netted_minimum_keeps_the_original_trade_and_reuses_the_first_order_identity(self):
        from executor.live_net_targets import NET_VALIDATION_ENVELOPE

        self._check_restarted_net_plan(validation_method=NET_VALIDATION_ENVELOPE)

    def test_netted_minimum_after_empty_expiry(self):
        from executor.live_net_targets import NET_VALIDATION_ENVELOPE

        self._check_restarted_net_plan(validation_method=NET_VALIDATION_ENVELOPE, empty_expiry=True)

    def test_undelivered_expired_offer_is_priced_again_under_the_same_client_id(self):
        self._check_restarted_net_plan(undelivered_retry=True)

    def test_worker_restart_endorses_the_same_lot_under_its_new_generation(self):
        self._check_restarted_net_plan(worker_restart=True)

    def _check_restarted_net_plan(self, *, validation_method=None, empty_expiry=False, undelivered_retry=False,
                                  worker_restart=False):
        from base64 import b64encode
        from executor.account_gate_v1 import LiveTargetAccountFeeUnavailable, digest, encoded, stamp
        from producer.contract_v1 import utc
        from executor.account_native_ordinary import OrdinaryAccount
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.live_account_v1 import LiveAccountRoot
        from executor.live_venue_v1 import BinanceReads

        profile = self.release / 'live-profile.json'
        self.consumer.prepare(self.digest, native_profile=profile, execution_mode='LIVE')
        with self.consumer.connect() as db:
            db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
        now = datetime.now(timezone.utc)
        owner = os.geteuid()
        root = LiveAccountRoot(self.consumer, self.oldrec, worker_uid=owner, clock=lambda: now)
        controls = root.base / 'control'
        controls.mkdir()
        state = root.base / 'state'
        guard = EntryGuard(self.oldrec, controls / 'entry_gate.json', state)
        run = self.oldrec['run_id']
        original, other = self.oldrec['pairs']
        snapshot = {
            'trades': [dict(id=7, is_open=True, is_short=False, pair=original)],
            'orders': [dict(id=1, ft_trade_id=7, ft_pair=original, order_id='12', ft_order_side='buy',
                            ft_is_open=False, filled='0.004'),
                       dict(id=2, ft_trade_id=7, ft_pair=original, order_id='13', ft_order_side='buy',
                            ft_is_open=False, filled=None, status='canceled')],
        }
        snapshot['snapshot_sha256'] = sha256(C._json(snapshot))
        observed_at = stamp(now)
        venue = dict(modes_ok=True, quantities={original: '0.004'}, open_orders=[], observed_at=observed_at)
        account_original = canonical({'venue':venue,'reconciliation':{'reconciled':True}})
        account_pin = sha256(account_original)
        account_dir = root.consumer.directory/'live_sources'
        account_dir.mkdir(mode=0o700)
        (account_dir/'LATEST.json').write_bytes(account_original)
        control = dict(run_id=run, package_sha256=self.old, observed_at=observed_at,
                       valid_until=stamp(now+timedelta(seconds=15)), reconciliation='PASS',
                       new_entries_allowed=True,
                       snapshot_sha256=snapshot['snapshot_sha256'],
                       live_venue=dict(source_sha256=account_pin, observed_at=observed_at,
                                       reconciliation=dict(reconciled=True)))
        revision = root.stage_rule_revision([self.digest], expected_previous=None,
                                            validation_method=validation_method)
        projection = root.publish_rule_inputs(control, revision)
        guard.control.write_bytes(canonical(projection))
        loaded = dict(run_id=run, process_start_ticks=20, live_rule_native_validation_v1=True)
        member, = revision['rules']
        decision = dict(schema_version=1, run_id=run, writer_package_sha256=self.old,
                        revision=revision['revision'], revision_sha256=revision['revision_sha256'],
                        boundary=observed_at, valid_until=control['valid_until'], market_sha256='1' * 64,
                        rules=[dict(package_sha256=member['package_sha256'],
                                    source_sha256=member['strategy_sha256'], params_sha256=member['params_sha256'],
                                    config_sha256=member['config_fragment_sha256'],
                                    signals={original: dict(entry='short', exit_long=True, exit_short=False),
                                             other: dict(entry='long', exit_long=False, exit_short=True)})])
        decision['decision_sha256'] = digest(decision)
        (state / 'live_rule_decision.json').write_bytes(canonical(decision))
        receipt = dict(state='SIGNALS_EVALUATED', decision_sha256=decision['decision_sha256'], boundary=observed_at)
        evidence = {key: decision[key] for key in ('run_id','writer_package_sha256','revision_sha256',
                                                   'decision_sha256','boundary','valid_until','market_sha256')}
        evidence.update(schema_version=1, process_start_ticks=20, writer_source_commit=root.cfg['source_commit'],
                        pairs={pair:dict(state='READY', reference_price='1000', native_minimum_stake=stake, step='.001',
                                    venue_minimum_quantity='.001', venue_minimum_notional='0', amount=amount, stoploss='-.2')
                               for pair, stake, amount in ((original,'6','0.006'),(other,'3','0.003'))})
        if validation_method:
            for row in evidence['pairs'].values():
                row['sdk_minimum'] = {'cost': '0', 'quantity': row['amount'], 'reserve': '0'}
        metadata = dict(raw=b'{"symbols":[]}', source='fixture exchange metadata')
        book = dict(raw=b'{"bidPrice":"2000","askPrice":"2001"}', source='fixture book')
        for source in (metadata, book):
            source['raw_sha256'] = sha256(source['raw'])
        limits = dict(symbol=other, amount_step='0.001', minimum_quantity='0.001',
                      maximum_quantity='10', minimum_notional='0' if validation_method else '5',
                      maximum_notional=None, price_tick='0.1')
        market = dict(bid='2000', ask='2001', book_source=book, market=limits,
                      metadata_sha256=metadata['raw_sha256'], observed_at=observed_at,
                      valid_until=stamp(now+timedelta(seconds=3)))
        evidence['validation_sha256'] = digest(evidence)
        proof_bytes = canonical(evidence)
        receipt['native_validation'] = dict(state='NATIVE_VALIDATION_RETAINED', validation_sha256=evidence['validation_sha256'])
        (state / 'live_rule_validation.json').write_bytes(proof_bytes)
        heartbeat = dict(loaded, at=observed_at, live_rule_inputs=dict(
            revision_sha256=revision['revision_sha256'], decision=receipt))
        (state / 'guardian_heartbeat.json').write_bytes(canonical(heartbeat))
        envelopes = {original: '0.006', other: '0.003'}
        sizes = {self.digest: dict(envelopes)}
        with (state / 'worker.lock').open('a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            worker = OrdinaryAccount(self.oldrec, guard, lock, control_owner=owner, clock=lambda: now)
            with worker.tx() as db:
                worker.account.live_rule_payloads(db)
                db.execute('CREATE TABLE live_wire_v1 (client_id TEXT PRIMARY KEY, body TEXT, state TEXT, seed TEXT)')
            root.venue, root.venue_source_sha256 = venue, account_pin
            root.reconciled = True
            self.assertIn(self.digest,revision['validation_weights']['shares'][other])
            if empty_expiry:
                from executor.account_gate_v1 import encoded

                # The previous exit-only rule withdrew without any fill. The
                # historical expiry input and its exact projection remain.
                old_boundary = stamp(now - timedelta(hours=1))
                empty = dict(initial_active={}, initial_expired={self.old: '0.001'},
                             active={}, expired={}, fresh={}, expired_packages=[self.old])
                previous = dict(run_id=run, writer_package_sha256=self.old, boundary=old_boundary,
                                revision=revision['revision'], revision_sha256=revision['revision_sha256'],
                                decision_sha256='9'*64, contributions={}, entry_boundaries={},
                                targets={other: '0'}, expiry_inputs={other: empty}, initial_order_quotes={})
                previous['targets_sha256'] = digest(previous)
                stock = dict(targets_sha256=previous['targets_sha256'], pair=other, trade_id=None,
                             latest_trade_id=None, holding='0', entry_filled='0', exit_filled='0',
                             target_quantity='0', active={}, carried={}, released_stock_pending='0',
                             expired_packages=[self.old])
                binding = (root.gate.scope, run)
                with self.consumer.connect() as db:
                    db.execute('CREATE TABLE IF NOT EXISTS live_rule_net_targets (scope,run_id,boundary,revision,targets_sha256,body)')
                    db.execute('INSERT INTO live_rule_net_targets VALUES (?,?,?,?,?,?)',
                               (*binding, old_boundary, previous['revision'], previous['targets_sha256'], encoded(previous)))
                    db.execute('CREATE TABLE IF NOT EXISTS live_rule_expiry_projections (scope,run_id,pair,revision,boundary,body,body_sha256)')
                    db.execute('INSERT INTO live_rule_expiry_projections VALUES (?,?,?,?,?,?,?)',
                               (*binding, other, previous['revision'], old_boundary, encoded(stock), digest(stock)))
                # Probe the account filter before the downstream idle test can
                # mask a missing guard. The normal positive path below still
                # runs through sizing, restart and original order attribution.
                def check_history(trades=(), orders=()):
                    sample = dict(trades=snapshot['trades'] + list(trades),
                                  orders=snapshot['orders'] + list(orders))
                    sample['snapshot_sha256'] = sha256(C._json(sample))
                    gate = dict(projection, snapshot_sha256=sample['snapshot_sha256'])
                    class ObservedDecision(Exception):
                        pass

                    guard.control.write_bytes(canonical(gate))
                    try:
                        with (patch('executor.freqtrade_supervisor.live_limit_market_metadata', return_value=metadata),
                              patch('executor.freqtrade_supervisor.live_limit_market', return_value=market) as price,
                              patch('executor.live_net_targets.apply_rule_decision', side_effect=ObservedDecision) as apply):
                            with self.assertRaises(ObservedDecision):
                                root.prepare_rule_net_targets(sample, gate, loaded, target_trade_ids=set(),
                                                              price_initial=True, batch_book=book)
                    finally:
                        guard.control.write_bytes(canonical(projection))
                    price.assert_called_once()
                    apply.assert_called_once()
                    self.assertNotIn(other, apply.call_args.kwargs['idle_validation_pairs'])
                    self.assertNotIn(other, apply.call_args.kwargs['witnessed_projections'])

                with self.subTest(history='closed trade'):
                    check_history(trades=[dict(id=8, is_short=False, is_open=False, pair=other)])
                with self.subTest(history='canceled order'):
                    check_history(orders=[dict(id=3, ft_trade_id=8, ft_pair=other, order_id='14',
                                               ft_order_side='buy', ft_is_open=False, filled=None, status='canceled')])

                def set_prior(row):
                    pin = row['targets_sha256']
                    bound = dict(stock, targets_sha256=pin)
                    with self.consumer.connect() as db:
                        db.execute('UPDATE live_rule_net_targets SET targets_sha256=?,body=? WHERE boundary=?',
                                   (pin, encoded(row), old_boundary))
                        db.execute('UPDATE live_rule_expiry_projections SET body=?,body_sha256=? WHERE boundary=?',
                                   (encoded(bound), digest(bound), old_boundary))

                with self.subTest(history='existing quote'):
                    quote = dict(pair=other, side='buy', observed_at=stamp(now-timedelta(seconds=1)),
                                 valid_until=stamp(now+timedelta(seconds=1)))
                    quoted = dict(previous, initial_order_quotes={other: quote})
                    del quoted['targets_sha256']
                    quoted['targets_sha256'] = digest(quoted)
                    set_prior(quoted)
                    try:
                        check_history()
                    finally:
                        set_prior(previous)
            if validation_method:
                # The final offer read can race a new Worker decision. It
                # must leave that decision for the pricing path to freeze.
                with self.assertRaisesRegex(ContractError, 'live_net_initial_quote_required'):
                    root.prepare_rule_net_targets(snapshot, projection, loaded, target_trade_ids=set())
            with (patch('executor.freqtrade_supervisor.live_limit_market_metadata', return_value=metadata),
                  patch('executor.freqtrade_supervisor.live_limit_market', return_value=market) as initial):
                plan = root.prepare_rule_net_targets(snapshot, projection, loaded, target_trade_ids=set(),
                                                     price_initial=bool(validation_method), batch_book=book)
                self.assertEqual(initial.call_count, int(bool(validation_method)))
            self.assertEqual(plan['validation_basis_sha256'], evidence['validation_sha256'])
            with self.consumer.connect() as db:
                self.assertEqual(db.execute('SELECT body FROM live_rule_validation_inputs').fetchone(),(proof_bytes,))
            with self.assertRaisesRegex(ContractError,'worker_validation_changed'):
                root.prepare_rule_net_targets(snapshot, projection, loaded, target_trade_ids=set(),
                                              validation_envelopes=dict(envelopes, **{other:'1.000'}))
            self.assertEqual(plan['pairs'][original]['state'], 'ORIGINAL_TRADE')
            if validation_method:
                with self.consumer.connect() as db:
                    stored = json.loads(db.execute('SELECT body FROM live_rule_net_targets WHERE boundary=?',
                                                   (observed_at,)).fetchone()[0])
                self.assertEqual(stored['idle_validation_pairs'], [other])
                self.assertEqual(stored['contributions'][self.digest][original], '-0.006')
            self.assertEqual(plan['pairs'][other]['state'], 'OPEN')
            lot = dict(state='READY', pair=other, side='buy', reduce_only=False, order_type='limit',
                       limit_price='2000', amount='0.003', notional='6', requested_amount='0.003',
                       rounded_amount='0.003', lot_step='0.001', minimum_amount='0.003',
                       notional_reference_price='2000', native_minimum_stake='6' if validation_method else '5.6')
            quote = dict(pair=other, side='buy', order_type='limit', rate='2000', source_sha256='8' * 64,
                         observed_at=observed_at, valid_until=control['valid_until'])
            signed = dict(projection, live_rule_execution='SIGNED_NET_TARGET_V1')
            guard.control.write_bytes(C._json(signed))
            def advance_publication(*args, **kwargs):
                with self.consumer.connect() as db:
                    db.execute("UPDATE live_rule_publications SET revision_sha256=?", ('a'*64,))
                return market
            if not validation_method:
                try:
                    with (patch('executor.freqtrade_supervisor.live_limit_market_metadata', return_value=metadata),
                          patch('executor.freqtrade_supervisor.live_limit_market', side_effect=advance_publication),
                          self.assertRaisesRegex(ContractError,'pricing_original_changed')):
                        root.stage_rule_net_pricing(snapshot,signed,loaded)
                    with self.consumer.connect() as db:
                        self.assertEqual(db.execute('SELECT COUNT(*) FROM live_rule_pricing_requests').fetchone(),(0,))
                finally:
                    with self.consumer.connect() as db:
                        db.execute("UPDATE live_rule_publications SET revision_sha256=?", (revision['revision_sha256'],))
            with (patch('executor.freqtrade_supervisor.live_limit_market_metadata', return_value=metadata),
                  patch('executor.freqtrade_supervisor.live_limit_market', return_value=market) as price):
                challenge = root.stage_rule_net_pricing(snapshot, signed, loaded, batch_book=book)
                self.assertEqual((challenge['pair'],challenge['leverage']), (other,'1'))
                self.assertEqual(challenge['delta'],plan['pairs'][other])
                self.assertEqual(root.stage_rule_net_pricing(snapshot,signed,loaded), challenge)
                if validation_method:
                    price.assert_not_called()
                    self.assertIs(challenge['initial_minimum'], True)
                    self.assertEqual(challenge['quote'], plan['initial_order_quotes'][other])
                    quote = challenge['quote']
                else:
                    price.assert_called_once_with(other, metadata, clock=root.clock, batch_book=book)
            priced = {key:challenge[key] for key in ('run_id','revision_sha256','decision_sha256','pricing_sha256')}
            priced.update(process_start_ticks=loaded['process_start_ticks'],quantity=lot)
            if validation_method:
                priced['initial_stoploss'] = '-.2'
            priced['quantity_sha256'] = digest(priced)
            price_path = state/'live_rule_priced_target.json'
            price_path.write_bytes(canonical(priced))
            receipt['native_target_pricing'] = dict(state='READY',quantity_sha256=priced['quantity_sha256'])
            heartbeat_path = state/'guardian_heartbeat.json'
            heartbeat_path.write_bytes(canonical(heartbeat))
            from executor.freqtrade_supervisor import _atomic
            if not (undelivered_retry or worker_restart):
                # #1331 (Codex #1167 round 10/11): the same-generation Worker re-prices this request to
                # ABOVE_MAXIMUM while Root is still reading; the older READY must not be stored.
                from executor import position_policy
                replay = position_policy.replay_live_limit_lot

                def repriced_mid_read(*args, **kwargs):
                    receipt['native_target_pricing'] = dict(state='ABOVE_MAXIMUM',quantity_sha256='e'*64)
                    heartbeat_path.write_bytes(canonical(heartbeat))
                    return replay(*args, **kwargs)

                with (patch('executor.position_policy.replay_live_limit_lot', side_effect=repriced_mid_read),
                      self.assertRaisesRegex(ContractError,'live_net_worker_quantity_changed')):
                    root.verify_rule_net_pricing(signed,loaded,challenge)
                with self.consumer.connect() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM live_rule_pricing_results').fetchone(),(0,))
                receipt['native_target_pricing'] = dict(state='READY',quantity_sha256=priced['quantity_sha256'])
                heartbeat_path.write_bytes(canonical(heartbeat))
            confirmed = root.verify_rule_net_pricing(signed,loaded,challenge)
            self.assertEqual((confirmed['state'],confirmed['quantity_sha256']),('SDK_QUANTITY_VERIFIED',priced['quantity_sha256']))
            self.assertEqual(confirmed.get('endorsed_quantity_sha256',priced['quantity_sha256']),priced['quantity_sha256'])
            rejected = dict(priced,quantity=dict(lot,amount='0.999'))
            del rejected['quantity_sha256']
            rejected['quantity_sha256'] = digest(rejected)
            price_path.write_bytes(canonical(rejected))
            receipt['native_target_pricing']['quantity_sha256'] = rejected['quantity_sha256']
            heartbeat_path.write_bytes(canonical(heartbeat))
            with self.assertRaisesRegex(ContractError,'pricing_quantity_changed'):
                root.verify_rule_net_pricing(signed,loaded,challenge)
            del receipt['native_target_pricing']
            heartbeat_path.write_bytes(canonical(heartbeat))
            asset = other.split('/')[0]+'USDT'
            def signed_source(endpoint,body):
                raw = json.dumps(body,separators=(',',':'),allow_nan=False).encode()
                return dict(endpoint=endpoint,received_at=observed_at,bytes=len(raw),sha256=sha256(raw),
                            body_base64=b64encode(raw).decode())
            fee_source = signed_source('/fapi/v1/commissionRate',dict(symbol=asset,makerCommissionRate='0.0002',
                                        takerCommissionRate='0.0005'))
            bracket = dict(symbol=asset,brackets=[dict(bracket=1,notionalFloor=0,notionalCap=1000,
                          initialLeverage=10,maintMarginRatio=0.01,cum=0)])
            bracket_source = signed_source('/fapi/v1/leverageBracket',[bracket])
            reader = Mock(sources=[bracket_source])
            reader.commission.return_value = {'sources':[fee_source]}
            gate_file = state/'gate-publication.json'
            with (patch.object(root,'enabled',return_value=True),
                  patch.object(root,'reader_factory',return_value=reader)):
                if worker_restart:
                    # #1331 / Codex r1 F-3: the Worker restarts after the READY result is stored and
                    # re-proves the same validation and lot; the new generation's receipt endorses the
                    # offer and the first publication, while the archived original stays the result.
                    loaded2 = dict(loaded, process_start_ticks=21)
                    renewed_evidence = {k: v for k, v in evidence.items() if k != 'validation_sha256'}
                    renewed_evidence['process_start_ticks'] = 21
                    renewed_evidence['validation_sha256'] = digest(renewed_evidence)
                    (state / 'live_rule_validation.json').write_bytes(canonical(renewed_evidence))
                    receipt['native_validation'] = dict(state='NATIVE_VALIDATION_RETAINED',
                                                        validation_sha256=renewed_evidence['validation_sha256'])
                    heartbeat['process_start_ticks'] = 21
                    priced21 = {k: v for k, v in priced.items() if k != 'quantity_sha256'}
                    priced21['process_start_ticks'] = 21
                    priced21['quantity_sha256'] = digest(priced21)
                    price_path.write_bytes(canonical(priced21))
                    receipt['native_target_pricing'] = dict(state='READY',quantity_sha256=priced21['quantity_sha256'])
                    heartbeat_path.write_bytes(canonical(heartbeat))
                    result21 = root.verify_rule_net_pricing(signed,loaded2,challenge)
                    self.assertEqual((result21['state'],result21['quantity_sha256']),
                                     ('SDK_QUANTITY_VERIFIED',priced['quantity_sha256']))   # the archived original
                    restarted = root.offer_priced_rule_net_order(snapshot,signed,loaded2,challenge,result21)
                    self.assertEqual(restarted['state'], 'READY')
                    self.assertEqual(result21['endorsed_quantity_sha256'], priced21['quantity_sha256'])
                    _atomic(gate_file, signed, before_replace=root.first_net_order_publication(
                        loaded2, challenge, restarted['order'], result21['endorsed_quantity_sha256']))
                    self.assertTrue(gate_file.exists())
                    with self.consumer.connect() as db:
                        self.assertEqual(db.execute('SELECT COUNT(*) FROM live_rule_net_order_publish_refusals').fetchone(), (0,))
                    with self.assertRaisesRegex(ContractError,'live_net_worker_quantity_changed'):  # the archived pin
                        root.require_decision_endorsed(loaded2, challenge, priced=('READY', priced['quantity_sha256']))
                    return
                if not undelivered_retry:
                    # The Worker re-prices the published request every round (#1331); without its
                    # latest receipt for this exact lot no offer is retained.
                    with self.assertRaisesRegex(ContractError,'live_net_worker_quantity_changed'):
                        root.offer_priced_rule_net_order(snapshot,signed,loaded,challenge,confirmed)
                    receipt['native_target_pricing'] = dict(state='ABOVE_MAXIMUM',quantity_sha256='e'*64)
                    heartbeat_path.write_bytes(canonical(heartbeat))
                    with self.assertRaisesRegex(ContractError,'live_net_worker_quantity_changed'):
                        root.offer_priced_rule_net_order(snapshot,signed,loaded,challenge,confirmed)
                    with self.consumer.connect() as db:
                        self.assertFalse(db.execute("SELECT 1 FROM sqlite_schema WHERE name='live_rule_net_order_offers'"
                                                    ).fetchone() and db.execute(
                            'SELECT 1 FROM live_rule_net_order_offers').fetchone())
                receipt['native_target_pricing'] = dict(state='READY',quantity_sha256=priced['quantity_sha256'])
                heartbeat_path.write_bytes(canonical(heartbeat))
                proposal = root.offer_priced_rule_net_order(snapshot,signed,loaded,challenge,confirmed)
            self.assertEqual(proposal['state'], 'READY')
            self.assertEqual(proposal['order']['amount'], '0.003')
            self.assertEqual(Decimal(proposal['entry']['position_plan']['stop_price']),1600)
            self.assertEqual(proposal['entry']['order_plan']['fee_rate'],'0.0005')
            later = now+timedelta(seconds=4)
            client = proposal['order']['client_order_id']
            if undelivered_retry:
                # #1331 / Codex r1 F-1: the first publication is refused before the file replace (the Worker
                # re-priced to ABOVE_MAXIMUM): the attempt carries its refusal and the gate is untouched.
                receipt['native_target_pricing'] = dict(state='ABOVE_MAXIMUM',quantity_sha256='e'*64)
                heartbeat_path.write_bytes(canonical(heartbeat))
                with self.assertRaisesRegex(ContractError,'live_net_worker_quantity_changed'):
                    _atomic(gate_file, signed, before_replace=root.first_net_order_publication(
                        loaded, challenge, proposal['order'], confirmed['endorsed_quantity_sha256']))
                self.assertFalse(gate_file.exists())
                with self.consumer.connect() as db:
                    (first, *_), = attempts = db.execute('''SELECT attempt,client_id,order_sha256
                        FROM live_rule_net_order_publish_attempts''').fetchall()
                    self.assertEqual(attempts, [(first, client, digest(proposal['order']))])
                    self.assertEqual(db.execute('SELECT attempt,client_id,reason FROM live_rule_net_order_publish_refusals'
                                                ).fetchall(), [(first, client, 'live_net_worker_quantity_changed')])
                    stored_source, = db.execute('SELECT source FROM live_rule_net_order_offers').fetchone()
                # After expiry the same window prices it again at the new limit and retires it under the same ID.
                self.assertLessEqual(utc(proposal['order']['valid_until']), later)
                quote2 = dict(challenge['quote'], rate='2001', observed_at=stamp(later),
                              valid_until=stamp(later+timedelta(seconds=3)))
                lot2 = dict(lot, limit_price='2001', notional_reference_price='2001', notional='6.003')
                with (patch.object(root, 'clock', return_value=later),
                      patch.object(root, '_rule_limit_quote', return_value=(quote2, (metadata, book))) as late_quote):
                    retry = root.stage_rule_net_pricing(snapshot, signed, loaded)
                    late_quote.assert_called_once()
                    self.assertEqual((retry['pair'], retry['delta'], retry['quote']), (other, challenge['delta'], quote2))
                    priced2 = {key:retry[key] for key in ('run_id','revision_sha256','decision_sha256','pricing_sha256')}
                    priced2.update(process_start_ticks=loaded['process_start_ticks'],quantity=lot2)
                    priced2['quantity_sha256'] = digest(priced2)
                    price_path.write_bytes(canonical(priced2))
                    receipt['native_target_pricing'] = dict(state='READY',quantity_sha256=priced2['quantity_sha256'])
                    heartbeat_path.write_bytes(canonical(heartbeat))
                    confirmed2 = root.verify_rule_net_pricing(signed,loaded,retry)
                    self.assertEqual(confirmed2['state'], 'SDK_QUANTITY_VERIFIED')
                    with (patch.object(root,'enabled',return_value=True),
                          patch.object(root,'reader_factory',return_value=reader)):
                        renewed = root.offer_priced_rule_net_order(snapshot,signed,loaded,retry,confirmed2)
                    self.assertEqual(renewed['state'], 'READY')
                    self.assertEqual((renewed['order']['client_order_id'], renewed['order']['rate'], proposal['order']['rate']),
                                     (client, '2001', '2000'))
                    with self.consumer.connect() as db:
                        self.assertEqual(db.execute('SELECT order_sha256,body FROM live_rule_net_order_offers').fetchall(),
                                         [(digest(renewed['order']), encoded(renewed['order']))])
                        self.assertEqual(db.execute('''SELECT client_id,order_sha256,body,source
                            FROM live_rule_net_order_offers_retired''').fetchall(),
                            [(client, digest(proposal['order']), encoded(proposal['order']), stored_source)])
                    # A publication that reaches the replace leaves an attempt without a refusal.
                    _atomic(gate_file, signed, before_replace=root.first_net_order_publication(
                        loaded, retry, renewed['order'], confirmed2['endorsed_quantity_sha256']))
                self.assertTrue(gate_file.exists())
                with (patch.object(root, 'clock', return_value=later+timedelta(seconds=4)),
                      patch.object(root, '_rule_limit_quote') as late_quote):
                    self.assertIsNone(root.stage_rule_net_pricing(snapshot, signed, loaded))
                late_quote.assert_not_called()
                return
            # A possibly delivered offer keeps holding its client ID after expiry (#1331 leaves this as before).
            receipt['native_target_pricing'] = dict(state='READY',quantity_sha256=priced['quantity_sha256'])
            heartbeat_path.write_bytes(canonical(heartbeat))
            root.first_net_order_publication(loaded, challenge, proposal['order'], confirmed['endorsed_quantity_sha256'])()
            del receipt['native_target_pricing']
            heartbeat_path.write_bytes(canonical(heartbeat))
            with patch.object(root, '_rule_limit_quote') as late_quote:
                self.assertEqual(root.stage_rule_net_pricing(snapshot, signed, loaded), challenge)
                with patch.object(root, 'clock', return_value=later):
                    self.assertIsNone(root.stage_rule_net_pricing(snapshot, signed, loaded))
                late_quote.assert_not_called()
            with self.consumer.connect() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM live_rule_pricing_requests').fetchone(), (1,))
                raw, = db.execute('SELECT source FROM live_rule_net_order_offers WHERE client_id=?',
                                  (proposal['order']['client_order_id'],)).fetchone()
            basis = json.loads(raw)['entry_attribution_basis']
            self.assertEqual(basis['order_sha256'], digest(proposal['order']))
            self.assertEqual(basis['targets_sha256'], plan['targets_sha256'])
            self.assertEqual(basis['prior_targets_sha256'], previous['targets_sha256'] if empty_expiry else None)
            entry = proposal['entry']
            guard.control.write_bytes(C._json(projection))
            self.assertEqual((account_dir/(account_pin+'.json')).read_bytes(), account_original)
            for source in (metadata, book):
                self.assertEqual((root.consumer.directory/'live_sources'/(source['raw_sha256']+'.limit-market.json')).read_bytes(),
                                 source['raw'])
            edited = dict(plan, pairs=dict(plan['pairs'], **{other: dict(plan['pairs'][other],
                target_quantity='0.010', effective_target_quantity='0.010', residual_quantity='0.010')}))
            edited['net_plan_sha256'] = digest({k:v for k,v in edited.items() if k != 'net_plan_sha256'})
            with patch('executor.position_policy.live_net_order_quantity', return_value=dict(lot, requested_amount='0.010')):
                with self.assertRaisesRegex(ContractError, 'reconciled_delta_changed'):
                    root.retain_rule_net_order(snapshot, projection, edited, other, exchange=None,
                                               quote=quote, leverage='1', stoploss='-.2', entry=entry)
            issued = root.project_rule_net_order(snapshot, projection, {'live_target_order': proposal['order'],
                                                                       'live_target_entry': proposal['entry']})
            self.assertEqual(issued['live_target_order'], proposal['order'])
            self.assertEqual(issued['live_target_entry']['position_plan']['live_target_order'], proposal['order'])
            self.assertEqual(root.project_rule_net_order(snapshot, projection, issued), issued)
            self.assertNotIn('live_target_order', root.project_rule_net_order(
                snapshot, dict(projection, live_rule_revision_sha256='1' * 64), issued))
            guard.control.write_bytes(C._json(issued))
            order = proposal['order']
            intent = dict(proposal['entry'], client_order_id=order['client_order_id'], pair=other, fee_rate='0.0005')
            with patch('executor.live_venue_v1.BinanceReads.commission', autospec=True) as commission:
                commission.return_value = {'sources': [fee_source]}
                self.assertIsNone(root._current_target_request({'intent': dict(intent, pair=original)}))
                self.assertEqual(root._current_target_request({'intent': intent}), order)
                self.assertIsNone(root._target_account_fee(None, None))
                reader = object.__new__(BinanceReads)
                root._target_fee = root._target_account_fee(reader, order)
                commission.assert_called_once_with(reader, other.split('/')[0]+'USDT', timeout=3)
            root._current_entry_control, root._target_snapshot = issued, snapshot
            root._target_bracket = (order['client_order_id'],bracket,bracket_source)
            order_plan = entry['order_plan']
            ordinary_intent = worker.account.expected(order['client_order_id'],observed_at,other,
                    notional=order_plan['notional'],fee_rate=order_plan['fee_rate'],
                    order_plan=order_plan,position_plan=entry['position_plan'])
            root.gate.set_live_enabled(True)
            root.gate.observe_account(dict(environment='LIVE',exchange=root.cfg['exchange'],account_id=root.cfg['account_id'],
                source_kind='OWNER_ACCOUNT_ALL_WRITERS',source_sha256=account_pin,observed_at=observed_at,
                equity='100',position_margin='4',pair_notionals={original:'4'},
                available_balance='96',reflected_client_order_ids=[],unknown_orders=0,reconciled=True,
                execution_version=root.cfg['source_commit']))
            with root.gate.tx() as connection:
                connection.execute('SAVEPOINT first_open')
                self.assertEqual(root.gate._reserve_intent_in(connection,ordinary_intent)['state'],'RESERVED')
                self.assertTrue(root.gate._begin_submit_in(connection,ordinary_intent['intent_id'])['submit_once'])
                self.assertFalse(root.gate._begin_submit_in(connection,ordinary_intent['intent_id'])['submit_once'])
                frozen_intent = root.gate._row(connection,ordinary_intent['intent_id'])['body']
                connection.execute('ROLLBACK TO first_open')
                connection.execute('RELEASE first_open')
                connection.execute('SAVEPOINT after_initial_expiry')
                expired = dict(self.oldrec,expires_at=stamp(now-timedelta(seconds=1)))
                connection.execute('UPDATE runs SET record=? WHERE digest=?',(C._json(expired),self.old))
                self.assertEqual(root.gate._entry_reason(connection,frozen_intent,
                    Decimal(order_plan['notional']),Decimal(order['leverage'])),'LIVE_TARGET_OPEN_UNVERIFIED')
                marker = controls/'live_rule_net_activation.json'
                marker.write_bytes(C._json(dict(schema_version=1,run_id=run,
                    package_sha256=self.old,source_commit=root.cfg['source_commit'])))
                signed_issued = root.published_rule_control(issued)
                self.assertEqual(signed_issued['live_rule_entry_until'],member['expires_at'])
                guard.control.write_bytes(C._json(signed_issued))
                root._current_entry_control = signed_issued
                plain = {key:value for key,value in frozen_intent.items() if key != 'position_plan'}
                self.assertEqual(root.gate._entry_reason(connection,plain,
                    Decimal(order_plan['notional']),Decimal(order['leverage'])),'RUN_BINDING_OR_EXPIRY_CHANGED')
                self.assertEqual(root.gate._reserve_intent_in(connection,ordinary_intent)['state'],'RESERVED')
                self.assertTrue(root.gate._begin_submit_in(connection,ordinary_intent['intent_id'])['submit_once'])
                self.assertFalse(root.gate._begin_submit_in(connection,ordinary_intent['intent_id'])['submit_once'])
                connection.execute('ROLLBACK TO after_initial_expiry')
                connection.execute('RELEASE after_initial_expiry')
                marker.unlink()
                root._current_entry_control = issued
                guard.control.write_bytes(C._json(issued))
                observation = {'source_sha256': root.venue_source_sha256}
                check = root._target_order_check
                proof = check(connection, self.oldrec, intent, observation, now)
                self.assertEqual(proof['account_commission_sha256'], fee_source['sha256'])
                self.assertEqual(proof['open_bracket_sha256'],bracket_source['sha256'])
                different = dict(bracket,brackets=[dict(bracket['brackets'][0],maintMarginRatio=0.02)])
                root._target_bracket = (order['client_order_id'],different,
                                        signed_source('/fapi/v1/leverageBracket',[different]))
                with self.assertRaisesRegex(ContractError,'live_net_open_risk_changed'):
                    check(connection,self.oldrec,intent,observation,now)
                root._target_bracket = (order['client_order_id'],bracket,bracket_source)
                archived, = connection.execute('SELECT body FROM account_gate_commission_originals WHERE source_sha256=?',
                                                (proof['account_commission_original_sha256'],)).fetchone()
                self.assertEqual(sha256(archived), proof['account_commission_original_sha256'])
                self.assertEqual(json.loads(archived)['commission']['source'], fee_source)
                with self.assertRaisesRegex(ContractError, 'live_net_account_fee_changed'):
                    check(connection, self.oldrec, dict(intent, fee_rate='0.0002'), observation, now)
                root._target_fee = None
                with self.assertRaisesRegex(LiveTargetAccountFeeUnavailable, 'live_net_account_fee_unavailable'):
                    check(connection, self.oldrec, intent, observation, now)
            stale_fee = dict(fee_source, received_at=stamp(now-timedelta(seconds=21)))
            for bad_fee in (stale_fee, dict(fee_source, sha256='c'*64)):
                with self.assertRaisesRegex(ContractError, 'live_net_account_fee_source'):
                    root._check_target_account_fee(order, bad_fee, now=now)
            guard.control.write_bytes(C._json(projection))
            new_root = LiveAccountRoot(self.consumer, self.oldrec, worker_uid=owner, clock=lambda: now)
            new_root.venue, new_root.venue_source_sha256 = venue, root.venue_source_sha256
            self.assertEqual(new_root.prepare_rule_net_targets(snapshot, projection, loaded,
                                                               target_trade_ids=set()), plan)
            with patch('executor.position_policy.live_net_order_quantity', return_value=lot):
                if validation_method:
                    with self.assertRaisesRegex(ContractError, 'live_net_offer_initial_quote_changed'):
                        new_root.retain_rule_net_order(snapshot, projection, plan, other, exchange=None,
                            quote=dict(quote, source_sha256='9' * 64), leverage='1', stoploss='-.2', entry=entry)
                retained = new_root.retain_rule_net_order(snapshot, projection, plan, other, exchange=None,
                    quote=quote if validation_method else dict(quote, source_sha256='9' * 64),
                    leverage='1', stoploss='-.2', entry=entry)
            self.assertEqual(retained, proposal)
            client = proposal['order']['client_order_id']
            guard.control.write_bytes(C._json(issued))
            with worker.tx() as db:
                db.execute('INSERT INTO account_native_requests VALUES (?,?,?,?,?)', (client,
                    json.dumps({'pair': other, 'position_plan': issued['live_target_entry']['position_plan']}),
                    'REQUESTED', None, 'fixture'))
            self.assertEqual(new_root.prepare_rule_net_targets(snapshot, issued, loaded, sizes=sizes,
                                                               target_trade_ids=set()), plan)
            with worker.tx() as db:
                db.execute("UPDATE account_native_requests SET phase='CREATE_ATTEMPTED' WHERE client_id=?", (client,))
            self.assertEqual(new_root.prepare_rule_net_targets(snapshot, issued, loaded, sizes=sizes,
                                   target_trade_ids=set())['pairs'][other]['state'], 'UNKNOWN')
            with worker.tx() as db:
                db.execute('DELETE FROM account_native_requests WHERE client_id=?', (client,))
            guard.control.write_bytes(canonical(projection))
            with worker.tx() as db:
                db.execute('INSERT INTO live_wire_v1 (client_id,body,state) VALUES (?,?,?)',
                           ('qf-unreturned', json.dumps({'symbol': other}), 'UNKNOWN'))
            uncertain = new_root.prepare_rule_net_targets(snapshot, projection, loaded, sizes=sizes,
                                                          target_trade_ids=set())
            self.assertEqual(uncertain['pairs'][other]['state'], 'UNKNOWN')
            self.assertEqual(uncertain['targets_sha256'], plan['targets_sha256'])
            self.assertNotEqual(uncertain['net_plan_sha256'], plan['net_plan_sha256'])

            with worker.tx() as db:
                db.execute("UPDATE live_wire_v1 SET state='ADOPTED_NO_ORDER' WHERE client_id='qf-unreturned'")
            with self.consumer.connect() as db:
                db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (root.gate.scope, 'existing', json.dumps({'pair': other}), 'UNKNOWN',
                            'WAIT_ROOT_INDEPENDENT_NO_ORDER_RECONCILIATION', None, None,
                            'qf-unreturned', 'original', 'previous-signal'))
            root_unknown = new_root.prepare_rule_net_targets(snapshot, projection, loaded, sizes=sizes,
                                                             target_trade_ids=set())
            self.assertEqual(root_unknown, uncertain)
            with self.consumer.connect() as db:
                db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (root.gate.scope, 'known-fill', json.dumps({'pair': original}), 'ORDER_KNOWN',
                            'AWAITING_RECONCILIATION', root.scoped_order_id('12', original), None,
                            'qf-filled', 'original', 'filled-signal'))
            managed = new_root.prepare_rule_net_targets(snapshot, projection, loaded, sizes=sizes,
                                                        target_trade_ids={7})
            self.assertEqual(managed['pairs'][original]['state'], 'CLOSE')
            self.assertEqual(managed['pairs'][other]['state'], 'UNKNOWN')

            held_control = dict(control, live_retirement_hold=True)
            guard.control.write_bytes(canonical(held_control))
            with self.assertRaisesRegex(ContractError, 'rule_revision_unavailable'):
                new_root.prepare_rule_net_targets(snapshot, held_control, loaded, sizes=sizes,
                                                  target_trade_ids=set())

            source_at = stamp(now - timedelta(seconds=19))
            new_root.venue = dict(venue, observed_at=source_at)
            expiring_control = dict(projection, live_venue=dict(projection['live_venue'], observed_at=source_at))
            guard.control.write_bytes(canonical(expiring_control))
            original_tx = new_root.gate.tx

            @contextmanager
            def delayed_tx():
                nonlocal now
                now += timedelta(seconds=2)
                with original_tx() as db:
                    yield db

            with (patch.object(new_root.gate, 'tx', delayed_tx),
                  self.assertRaisesRegex(ContractError, 'original_account_basis_changed')):
                new_root.prepare_rule_net_targets(snapshot, expiring_control, loaded, sizes=sizes,
                                                  target_trade_ids=set())
        with self.consumer.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM live_rule_net_targets').fetchone(), (2 if empty_expiry else 1,))
            if empty_expiry:
                self.assertEqual(db.execute('SELECT body FROM live_rule_net_targets WHERE boundary=?',
                                            (old_boundary,)).fetchone(), (encoded(previous),))
                self.assertEqual(db.execute('SELECT body FROM live_rule_expiry_projections WHERE boundary=?',
                                            (old_boundary,)).fetchone(), (encoded(stock),))
                self.assertEqual(stored['expiry_inputs'][other]['initial_expired'], empty['initial_expired'])
            self.assertEqual(db.execute('SELECT status FROM runs WHERE digest=?', (self.old,)).fetchone(), ('RUNNING',))

    def test_worker_rollback_and_old_control_against_newer_root_publication(self):
        from executor.account_native_client import WorkerPermit
        from executor.daily_probe_ctl import Blocked
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.live_account_v1 import LiveAccountRoot

        self.consumer.prepare(self.digest, native_profile=self.release/'live-profile.json', execution_mode='LIVE')
        with self.consumer.connect() as db:
            db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
        now = datetime.now(timezone.utc)
        root = LiveAccountRoot(self.consumer, self.oldrec, clock=lambda:now)
        controls = root.base/'control'; controls.mkdir()
        first = root.stage_rule_revision([self.old], expected_previous=None)
        gate = lambda:dict(run_id=self.oldrec['run_id'],package_sha256=self.old,
                           observed_at=now.isoformat().replace('+00:00','Z'),
                           valid_until=(now+timedelta(seconds=15)).isoformat().replace('+00:00','Z'))
        control1 = root.publish_rule_inputs(gate(), first)
        guard = EntryGuard(self.oldrec, controls/'entry_gate.json', root.base/'state')
        guard.control.write_bytes(canonical(control1))
        worker = WorkerPermit(self.oldrec, guard, control_owner=os.geteuid(), clock=lambda:now)
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE');body,_=worker.live_rule_inputs(db)
            self.assertEqual(body['revision'],1)
        backup=guard.db.with_name('fixture-revision1-backup.sqlite3')
        with closing(sqlite3.connect(guard.db)) as src, closing(sqlite3.connect(backup)) as dst:src.backup(dst)
        second=root.stage_rule_revision([self.digest,self.old],expected_previous=first['revision_sha256'])
        control2=root.publish_rule_inputs(gate(), second)
        guard.control.write_bytes(canonical(control2))
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE');body,_=worker.live_rule_inputs(db)
            self.assertEqual(body['revision'],2)
        guard.control.write_bytes(canonical(control1))
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(Blocked,'worker_revision_regressed'):worker.live_rule_inputs(db)
        with closing(sqlite3.connect(backup)) as src, closing(sqlite3.connect(guard.db)) as dst:src.backup(dst)
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE');body,_=worker.live_rule_inputs(db)
            self.assertEqual(body['revision'],1)
        self.assertEqual(root.published_rule_control(gate())['live_rule_revision_sha256'],second['revision_sha256'])
        print('R362 current=2 old_control_with_cursor2=BLOCKED restored_cursor1_old_control=ACCEPTED root_publication=2')

    def test_live_rule_revision_uses_original_book_and_signed_admission(self):
        from executor.account_native_client import WorkerPermit, h
        from executor.account_native_ordinary import OrdinaryAccount
        from executor.daily_probe_ctl import Blocked
        from executor.freqtrade_bootstrap import EntryGuard, observe_live_rule_inputs
        from executor.live_account_v1 import LiveAccountRoot

        configured = self.release / 'live-profile.json'
        self.consumer.prepare(self.digest, native_profile=configured, execution_mode='LIVE')
        with self.consumer.connect() as db:
            db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
            initial_runs = db.execute('SELECT * FROM runs ORDER BY digest').fetchall()
        now = datetime.now(timezone.utc)
        root = LiveAccountRoot(self.consumer, self.oldrec, clock=lambda: now)
        expected_admission = self.consumer.check_live_selection(self.digest, now=now, predecessor=self.old)
        controls = root.base / 'control'
        controls.mkdir()
        first = root.stage_rule_revision([self.old], expected_previous=None)
        guard = EntryGuard(self.oldrec, controls / 'entry_gate.json', root.base / 'state')
        worker = WorkerPermit(self.oldrec, guard, control_owner=os.geteuid(), clock=lambda: now)

        def fresh_gate():
            return dict(run_id=self.oldrec['run_id'], package_sha256=self.old,
                observed_at=now.isoformat().replace('+00:00', 'Z'),
                valid_until=(now + timedelta(seconds=15)).isoformat().replace('+00:00', 'Z'))

        def protected_control(revision):
            return root.publish_rule_inputs(fresh_gate(), revision)

        self.assertEqual(root.published_rule_control(fresh_gate()), fresh_gate())
        first_control = protected_control(first)
        guard.control.write_bytes(canonical(first_control))
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            body, eligible = worker.live_rule_inputs(db)
            self.assertEqual((body['revision'], len(eligible)), (1, 1))

        second = root.stage_rule_revision([self.digest, self.old], expected_previous=first['revision_sha256'])
        self.assertEqual((first['revision'], second['revision']), (1, 2))
        self.assertEqual(second['writer_package_sha256'], self.old)
        self.assertEqual(second['writer_run_id'], first['writer_run_id'])
        member = next(rule for rule in second['rules'] if rule['package_sha256'] == self.digest)
        self.assertEqual(member['admission_sha256'], expected_admission)
        self.assertEqual(member['strategy_sha256'], self.signed['files']['strategy.py']['sha256'])
        restarted = LiveAccountRoot(self.consumer, self.oldrec, clock=lambda: now)
        self.assertEqual(restarted.published_rule_control(fresh_gate()), first_control)

        second_control = protected_control(second)
        self.assertEqual(restarted.published_rule_control(fresh_gate()), second_control)
        published_file = controls/'rule-revisions'/(second['revision_sha256'] + '.json')
        original_bytes = published_file.read_bytes()
        published_file.write_bytes(original_bytes + b'\n')
        with self.assertRaisesRegex(ContractError, 'published_file_changed'):
            restarted.published_rule_control(fresh_gate())
        published_file.write_bytes(original_bytes)
        with patch.object(restarted, 'owner', os.geteuid() + 1):
            with self.assertRaisesRegex(Blocked, 'protected_file'):
                restarted.published_rule_control(fresh_gate())
        guard.control.write_bytes(canonical(restarted.published_rule_control(fresh_gate())))
        with (root.base / 'state/worker.lock').open('a') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            runtime = OrdinaryAccount(self.oldrec, guard, lock, control_owner=os.geteuid(), clock=lambda: now)
            blob = controls / 'rule-sources' / (member['strategy_sha256'] + '.blob')
            staged = blob.read_bytes()
            blob.write_bytes(staged + b'\n')
            self.assertEqual(observe_live_rule_inputs(runtime)['state'], 'INPUTS_UNAVAILABLE')
            with closing(sqlite3.connect(guard.db)) as db:
                self.assertEqual(db.execute('SELECT revision FROM live_rule_cursor').fetchone(), (1,))
            blob.write_bytes(staged)
            self.assertEqual(observe_live_rule_inputs(runtime), {
                'state':'VERIFIED_INPUTS', 'revision':2, 'revision_sha256':second['revision_sha256'],
                'eligible_count':2, 'eligible_packages_sha256':h(sorted([self.old, self.digest])),
            })
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            body, payloads = worker.live_rule_payloads(db)
            self.assertEqual((body['revision'], len(payloads)), (2, 2))
            payload = next(files for source, files in payloads if source['package_sha256'] == self.digest)
            _, signed_files = unpack(self.archive)
            self.assertEqual(payload, {key: signed_files[key] for key in payload})
            blob = controls / 'rule-sources' / (member['strategy_sha256'] + '.blob')
            blob.write_bytes(payload['strategy.py'] + b'\n')
            with self.assertRaisesRegex(Blocked, 'worker_source_changed'):
                worker.live_rule_payloads(db)
            blob.write_bytes(payload['strategy.py'])
        new_worker = WorkerPermit(self.oldrec, guard, control_owner=os.geteuid(), clock=lambda: now)
        guard.control.write_bytes(canonical(first_control))
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(Blocked, 'worker_revision_regressed'):
                new_worker.live_rule_inputs(db)
        with self.assertRaisesRegex(ContractError, 'publication_revision_changed'):
            protected_control(first)
        self.assertEqual(restarted.stage_rule_revision([self.old, self.digest], expected_previous=first['revision_sha256']), second)
        with self.assertRaisesRegex(ContractError, 'previous_revision_changed'):
            restarted.stage_rule_revision([self.old], expected_previous=first['revision_sha256'])
        third = restarted.stage_rule_revision([self.digest], expected_previous=second['revision_sha256'])
        fourth = restarted.stage_rule_revision([self.old, self.digest], expected_previous=third['revision_sha256'])
        fourth_control = protected_control(fourth)
        guard.control.write_bytes(canonical(fourth_control))
        with closing(sqlite3.connect(':memory:')) as db, db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(Blocked, 'worker_original_db_required'):
                new_worker.live_rule_inputs(db)
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("INSERT INTO account_native_requests VALUES(?,?,'UNKNOWN',NULL,'LOOKUP_ORIGINAL')",
                       ('qf-prior', '{}'))
            body, eligible = new_worker.live_rule_inputs(db)
            self.assertEqual((body['revision'], len(eligible)), (4, 2))

        # A restored Root can stage its branch to a higher number. The original
        # Worker rejects it even when it missed an intermediate publication.
        fork_pin = third['revision_sha256']
        for index in (4, 5, 6):
            fork = dict(writer_run_id=self.oldrec['run_id'], writer_package_sha256=self.old,
                        schema_version=1, revision=index, rules=[], staged_at=first_control['observed_at'],
                        previous_revision_sha256=fork_pin)
            raw = canonical(fork)
            fork_pin = sha256(raw)
            (controls / 'rule-revisions' / (fork_pin + '.json')).write_bytes(raw)
        guard.control.write_bytes(canonical(dict(fourth_control, live_rule_revision_sha256=fork_pin)))
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(Blocked, 'worker_revision_conflict'):
                new_worker.live_rule_inputs(db)
        with self.assertRaisesRegex(ContractError, 'live_first_entry_expired'):
            now += timedelta(days=3)
            restarted.stage_rule_revision([self.digest], expected_previous=fourth['revision_sha256'])
        guard.control.write_bytes(canonical(protected_control(fourth)))
        with closing(sqlite3.connect(guard.db)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            body, eligible = new_worker.live_rule_inputs(db)
            self.assertEqual((body['revision'], eligible), (4, []))
            self.assertEqual(db.execute('SELECT client_id,phase,reason FROM account_native_requests').fetchall(),
                             [('qf-prior', 'UNKNOWN', 'LOOKUP_ORIGINAL')])

        with self.consumer.connect() as db:
            self.assertEqual(db.execute('SELECT * FROM runs ORDER BY digest').fetchall(), initial_runs)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM live_rule_revisions').fetchone()[0], 4)
            self.assertEqual(db.execute('SELECT revision FROM live_rule_publications ORDER BY revision').fetchall(),
                             [(1,), (2,), (4,)])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM order_events').fetchone()[0], 0)


    @unittest.skipUnless(os.geteuid() == 0, 'protected operator files require fixture Root ownership')
    def test_signed_net_replenishes_a_custodied_package_with_a_holding_and_never_rotates(self):
        from functools import partial

        from executor import native_development_custody
        from executor.account_native_client import atomic, WorkerPermit
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.live_account_v1 import LiveAccountRoot

        duplicate = self.digest
        manifest, files = unpack(self.archive)
        files['strategy.py'] += b"\nclass AlternateRule(QFThinNRFrozenRidge):\n    trade_horizon = 60\n    can_short = False\n"
        signed, archive = self.signed_archive(dict(manifest, package_version='distinct'), files)
        distinct = identity_hash(signed)
        with self.intake.connect() as db:
            db.execute('INSERT INTO packages VALUES(?,?,?,?,?)',
                       (distinct, 'VERIFIED', canonical(signed), archive, 'package-' + distinct))
        profile = self.release/'live-profile.json'
        self.install_receipt(distinct, profile)
        C.Consumer(self.intake,self.home/'14_ledgers/research_consumer_v1')
        with self.consumer.connect() as db:
            db.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(self.old,))
        (self.consumer.directory/'single_bot.lock').touch(mode=0o600)
        now = datetime.now(timezone.utc)
        root = LiveAccountRoot(self.consumer,self.oldrec,worker_uid=os.geteuid(),clock=lambda:now)
        controller = live_ctl.Controller(self.home)
        run = self.oldrec['run_id']
        stamp = lambda at:at.isoformat().replace('+00:00','Z')
        base = root.base
        base.joinpath('control').mkdir()
        gate = base/'control/entry_gate.json'
        atomic(controller.switch,dict(schema_version=1,phase='ON',enabled=True,manage_existing=True,
               run_id=run,package_sha256=self.old,source_commit=self.commit))
        initial = root.stage_rule_revision([self.old],expected_previous=None)
        control = root.publish_rule_inputs(dict(run_id=run,package_sha256=self.old,reconciliation='PASS',
            observed_at=stamp(now),valid_until=stamp(now+timedelta(seconds=15)),
            live_rule_execution='SIGNED_NET_TARGET_V1',new_entries_allowed=True),initial)
        atomic(gate,control)
        atomic(gate.with_name('live_rule_net_activation.json'),dict(schema_version=1,run_id=run,
               package_sha256=self.old,source_commit=self.commit))
        atomic(base/'state/loaded_runtime.json',dict(live_rule_input_reader_v1=True,
               live_rule_native_validation_v1=True,live_target_native_permit_v1=True))
        guard = EntryGuard(self.oldrec,gate,base/'state')
        worker = WorkerPermit(self.oldrec,guard,control_owner=os.geteuid())
        held = dict(control=control,native_snapshot=dict(trades=[{'is_open':True}],orders=[]))
        supervisor = N.NativeSupervisor(self.consumer,self.native_limits)
        with (patch.object(N,'ROOT',self.home),patch.object(supervisor,'check_loaded_process') as checked,
              patch.object(T,'_live_profiles',return_value=(self.release/'live-profile.json',None,None)),
              patch.object(T,'_market_possible'),
              patch.object(T,'command',side_effect=AssertionError('must keep the original writer')),
              patch('executor.live_account_v1.LiveAccountRoot', partial(LiveAccountRoot, clock=lambda: now)),
              patch.object(LiveAccountRoot,'enabled',return_value=True)):
            self.consumer.prepare(duplicate,native_profile=profile,execution_mode='LIVE')
            self.assertIsNone(root.replenish_rule_inputs(control,[duplicate]))

            waiting = [duplicate]

            def waiting_and_deferred(*args, prepare_custodied, **kwargs):
                prepare_custodied(distinct, profile)
                return iter({'package_sha256': package} for package in waiting)

            with (patch.object(T, '_candidates', side_effect=waiting_and_deferred),
                  patch.object(native_development_custody, 'schedule_development', return_value=True) as dispatch):
                T._replenish_signed_net(supervisor, self.oldrec, base, now)
                dispatch.assert_called_once()
                self.assertEqual(dispatch.call_args.args[3:], (distinct, profile))
                with root.consumer.connect() as db:
                    self.assertEqual(db.execute('SELECT max(revision) FROM live_rule_revisions').fetchone(), (1,))
                dispatch.reset_mock()
                supervisor._rule_replenish_at = 0
                atomic(gate, dict(control, new_entries_allowed=False))
                T._replenish_signed_net(supervisor, self.oldrec, base, now)
                dispatch.assert_not_called()
                supervisor._rule_replenish_at = 0
                atomic(gate, control)
                waiting.append('f' * 64)
                T._replenish_signed_net(supervisor, self.oldrec, base, now)
                dispatch.assert_not_called()
            checked.reset_mock()
            supervisor._rule_replenish_at = 0
            atomic(gate, control)

            self.consumer.prepare(distinct,native_profile=profile,execution_mode='LIVE')
            pending = dict(control,live_target_order={'valid_until':control['valid_until']})
            atomic(gate,pending)
            self.assertIsNone(root.replenish_rule_inputs(pending,[distinct]))
            atomic(gate,control)
            with (patch.object(root,'_publish_rule_inputs',side_effect=OSError('fixture publication interrupted')),
                  self.assertRaisesRegex(OSError,'publication interrupted')):
                root.replenish_rule_inputs(control,[distinct])
            with root.consumer.connect() as db:
                self.assertEqual(db.execute('SELECT max(revision) FROM live_rule_revisions').fetchone(),(1,))
            self.assertIsNone(T.consider(supervisor,self.oldrec,held,now=now))
            checked.assert_called_once()
            self.assertIsNone(T.consider(supervisor,self.oldrec,held,now=now))
            with root.consumer.connect() as db:
                self.assertEqual(db.execute('SELECT status FROM runs WHERE digest=?',(self.old,)).fetchone(),('RUNNING',))
                self.assertEqual(db.execute('SELECT status FROM runs WHERE digest=?',(distinct,)).fetchone(),('PREPARED',))
                self.assertEqual(db.execute('SELECT revision FROM live_rule_publications ORDER BY revision').fetchall(),[(1,),(2,)])
                self.assertEqual(db.execute('SELECT count(*) FROM order_events').fetchone(),(0,))
            self.assertEqual(json.loads(gate.read_bytes()),control)
            current = root.published_rule_control(control)
            atomic(gate,current)
            with closing(sqlite3.connect(guard.db)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                revision, sources = worker.live_rule_inputs(db)
            self.assertEqual(revision['revision'],2)
            self.assertEqual({source['package_sha256'] for source in sources},{self.old,distinct})
            alternate_signed, alternate_archive = self.signed_archive(
                dict(manifest, package_version='alternate', strategy_class='AlternateRule'), files)
            alternate = identity_hash(alternate_signed)
            with self.intake.connect() as db:
                db.execute('INSERT INTO packages VALUES(?,?,?,?,?)',
                           (alternate, 'VERIFIED', canonical(alternate_signed), alternate_archive, 'package-' + alternate))
            self.install_receipt(alternate, profile)
            self.consumer.prepare(alternate,native_profile=profile,execution_mode='LIVE')
            replenished = root.replenish_rule_inputs(current,[alternate],report_waiting=True)
            self.assertEqual(replenished.get('added'),[alternate])
            current = root.published_rule_control(current)
            removed = root.stage_rule_revision([self.old],expected_previous=current['live_rule_revision_sha256'])
            current = root.publish_rule_inputs(current,removed)
            atomic(gate,current)
            self.assertIsNone(root.replenish_rule_inputs(current,[distinct]))
            with root.consumer.connect() as db:
                self.assertEqual(db.execute('SELECT max(revision) FROM live_rule_publications').fetchone(),(4,))

    @unittest.skipUnless(os.geteuid() == 0, 'protected operator files require fixture Root ownership')
    def test_protected_rule_publisher_requires_verified_reader_and_keeps_same_writer(self):
        from executor.live_account_v1 import LiveAccountRoot

        self.consumer.prepare(self.digest, native_profile=self.release/'live-profile.json', execution_mode='LIVE')
        C.Consumer(self.intake, self.home/'14_ledgers/research_consumer_v1')
        with self.consumer.connect() as connection:
            connection.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
            before = connection.execute('SELECT * FROM runs ORDER BY digest').fetchall()
        (self.consumer.directory/'single_bot.lock').touch(mode=0o600)
        run = self.oldrec['run_id']
        now = datetime.now(timezone.utc)
        timestamp = lambda value: value.isoformat().replace('+00:00', 'Z')
        control = dict(run_id=run, package_sha256=self.old, reconciliation='PASS',
                       observed_at=timestamp(now), valid_until=timestamp(now+timedelta(seconds=15)))
        cfg = json.loads(self.cfgpath.read_bytes())
        cfg['preflight'] = dict(schema='native_current_LIVE_runtime_v1', run_id=run, package_sha256=self.old)
        self.cfgpath.write_bytes(canonical(cfg))
        controller = live_ctl.Controller(self.home, clock=lambda: now)
        controller.switch.write_bytes(canonical(dict(schema_version=1, phase='ON', enabled=True,
            manage_existing=True, run_id=run, package_sha256=self.old, source_commit=self.commit)))
        base = self.consumer.directory/self.old
        (base/'control').mkdir()
        gate = base/'control/entry_gate.json'
        gate.write_bytes(canonical(control))
        loaded = base/'state/loaded_runtime.json'
        loaded.write_bytes(canonical({'live_rule_input_reader_v1':False}))
        with (patch.object(live_ctl, 'Intake', return_value=self.intake),
              patch.object(N.NativeSupervisor, 'plan', return_value={'unit':'qf-native-'+run+'.service'}),
              patch.object(N.NativeSupervisor, '_inspect'), patch.object(N.NativeSupervisor, '_verify_unit'),
              patch.object(N.NativeSupervisor, 'check_loaded_process') as verify):
            with self.assertRaisesRegex(ValueError, 'live_writer_required'):
                controller.publish_rules('live-'+'a'*32, None, [self.old, self.digest])
            with self.assertRaisesRegex(ValueError, 'worker_reader_unavailable'):
                controller.publish_rules(run, None, [self.old, self.digest])
            loaded.write_bytes(canonical({'live_rule_input_reader_v1':True}))
            gate.write_bytes(canonical(dict(control, live_retirement_hold=True)))
            with self.assertRaisesRegex(ValueError, 'signed_retirement'):
                controller.publish_rules(run, None, [self.old, self.digest])
            gate.write_bytes(canonical(control))
            original = controller.publish_rules(run, None, [self.old, self.digest])
            self.assertEqual(controller.publish_rules(run, None, [self.digest, self.old]), original)
            self.assertEqual(verify.call_count, 6)
            with self.assertRaisesRegex(ValueError,'worker_net_consumer_unavailable'):
                controller.publish_rules(run, None, [self.old,self.digest],activate_net=True)
            self.assertFalse((base/'control/live_rule_net_activation.json').exists())
        self.assertEqual(original['writer_run_id'], run)
        self.assertEqual(original['writer_package_sha256'], self.old)
        self.assertEqual(original['revision'], 1)
        self.assertEqual(gate.read_bytes(), canonical(control))
        root = LiveAccountRoot(self.consumer, self.oldrec, clock=lambda: now)
        projected = root.published_rule_control(control)
        self.assertEqual(projected['live_rule_revision_sha256'], original['revision_sha256'])
        with self.consumer.connect() as connection:
            self.assertEqual(connection.execute('SELECT * FROM runs ORDER BY digest').fetchall(), before)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM live_rule_publications').fetchone()[0], 1)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM order_events').fetchone()[0], 0)
        loaded.write_bytes(canonical(dict(live_rule_input_reader_v1=True,live_rule_native_validation_v1=True,
                                          live_target_native_permit_v1=True)))
        with (patch.object(live_ctl,'Intake',return_value=self.intake),
              patch.object(N.NativeSupervisor,'plan',return_value={'unit':'qf-native-'+run+'.service'}),
              patch.object(N.NativeSupervisor,'_inspect'),patch.object(N.NativeSupervisor,'_verify_unit'),
              patch.object(N.NativeSupervisor,'check_loaded_process')):
            controller.publish_rules(run,None,[self.old,self.digest],activate_net=True)
        from executor.account_native_client import net_activation_enabled
        self.assertTrue(net_activation_enabled(gate,os.geteuid(),self.oldrec))
        self.assertIs(json.loads(gate.read_bytes())['new_entries_allowed'],False)

    def test_signed_retirement_retains_the_exact_successor_and_respects_schedule(self):
        from executor.account_native_client import atomic
        from executor.live_retirement_v1 import (RETIREMENT_SCHEMA, live_scope_sha256,
                                                 retirement_control, verify_retirement)
        from producer.contract_v1 import sign

        configured = self.release / 'live-profile.json'
        self.consumer.prepare(self.digest, native_profile=configured, execution_mode='LIVE')
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
            before = c.execute('SELECT * FROM runs ORDER BY digest').fetchall()
        now = datetime.now(timezone.utc)
        start = now + timedelta(minutes=1)
        stamp = lambda time: time.isoformat().replace('+00:00', 'Z')
        signed = sign(dict(schema=RETIREMENT_SCHEMA, revision=1, previous_retirement_sha256='', order_type='market',
                           producer_id=self.oldrec['producer_id'], writer_run_id=self.oldrec['run_id'],
                           writer_package_sha256=self.old, live_scope_sha256=live_scope_sha256(self.oldrec),
                           successor_package_sha256=self.digest,
                           successor_admission_sha256=self.consumer.check_live_selection(self.digest, now=now,
                                                                                       predecessor=self.old),
                           issued_at=stamp(now), execute_at=stamp(start), expires_at=stamp(start + timedelta(hours=1))),
                      self.signing_key)
        with self.assertRaisesRegex(ContractError, 'signature_invalid'):
            verify_retirement(self.consumer, self.oldrec, dict(signed, execute_at=stamp(now)), now=now)
        with self.assertRaisesRegex(ContractError, 'successor_admission_changed'):
            wrong = sign(dict(signed, successor_admission_sha256='b' * 64), self.signing_key)
            verify_retirement(self.consumer, self.oldrec, wrong, now=now)
        folder = self.consumer.directory / self.old / 'control'
        folder.mkdir()
        path = folder / 'signed_retirement.json'
        atomic(path, signed)
        baseline = dict(new_entries_allowed=True, reconciliation='PASS')
        early = retirement_control(self.consumer, self.oldrec, baseline, now=now)
        self.assertTrue(early['new_entries_allowed'])
        self.assertEqual(early['live_retirement']['successor_package_sha256'], self.digest)
        with patch.object(self.consumer, 'check_live_selection', side_effect=ContractError('fixture_changed_admission')):
            waiting = retirement_control(self.consumer, self.oldrec, baseline, now=now)
            self.assertTrue(waiting['live_retirement_hold'])
            self.assertNotIn('live_retirement', waiting)
        path.unlink()
        due = retirement_control(self.consumer, self.oldrec, baseline, now=start)
        self.assertFalse(due['new_entries_allowed'])
        self.assertEqual(early['live_retirement'], due['live_retirement'])
        newer = sign(dict(signed, revision=2, previous_retirement_sha256='b' * 64), self.signing_key)
        atomic(path, newer)
        fallback = retirement_control(self.consumer, self.oldrec, baseline, now=start)
        self.assertEqual(fallback['live_retirement_error'], 'live_retirement_revision_changed')
        self.assertEqual(fallback['live_retirement'], due['live_retirement'])
        expired = retirement_control(self.consumer, self.oldrec, baseline, now=start + timedelta(hours=1))
        self.assertFalse(expired['new_entries_allowed'])
        self.assertNotIn('live_retirement', expired)
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT * FROM runs ORDER BY digest').fetchall(), before)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM live_retirement_revisions').fetchone()[0], 1)

    def test_observer_upgrade_selects_existing_worker_profile_and_prepared_record(self):
        approved = self.release / 'live-profile.json'
        ordinary = 'executor/account_native_ordinary.py'
        retained, doc = self.reviewed_worker_profile(component=ordinary)
        transition = self.profile['support_sha256'][ordinary], doc['support_sha256'][ordinary]
        worker_manifest_path = self.standby / 'SOURCE_MANIFEST.json'
        worker_manifest = json.loads(worker_manifest_path.read_bytes())
        pin = sha256(retained.read_bytes())
        worker_manifest['files']['live-profile.json'] = pin
        worker_manifest_raw = canonical(worker_manifest)
        worker_manifest_path.write_bytes(worker_manifest_raw)
        observer = self.release.with_name('observer-update')
        shutil.copytree(self.standby, observer)
        observer_manifest_path = observer / 'SOURCE_MANIFEST.json'
        observer_manifest = dict(worker_manifest, live_prepare_profile_source={
            'release': self.standby.name, 'manifest_sha256': sha256(worker_manifest_raw),
        })
        observer_manifest['files'] = dict(observer_manifest['files'])
        observer_manifest['files'].pop('live-profile.json')
        observer_manifest_path.write_bytes(canonical(observer_manifest))
        (observer / 'live-profile.json').unlink()
        self.assertEqual(P.rotation_worker_profile(retained, observer, owner=os.getuid()), (retained, pin))

        self.install_receipt(self.digest, retained)
        self.consumer.prepare(self.digest, native_profile=retained, execution_mode='LIVE')
        with self.consumer.connect() as connection:
            stored = connection.execute('SELECT record FROM runs WHERE digest=?', (self.digest,)).fetchone()

        with (patch.object(live_ctl.Controller, 'deployment', return_value={'release_root': str(self.release)}),
              patch.object(P, 'REVIEWED_WORKER_ORDINARY_CLOSE_TRANSITION', transition)):
            selected, previous, selected_pin = T._live_profiles(self.home, observer)
            self.assertEqual((selected, previous, selected_pin), (retained, approved, pin))
            for digest, expect in ((self.digest, pin), (self.old, self.oldrec['native_profile_sha256'])):
                with (patch.object(T, '_market_possible'),
                      patch.object(T, 'ranked_packages', return_value=[digest])):
                    with self.consumer.connect() as connection:
                        connection.execute("UPDATE runs SET status='PREPARED' WHERE digest=?", (digest,))
                    resumed = T._candidate(self.consumer, selected, datetime.now(timezone.utc), {},
                        execution_mode='LIVE', previous_profile=previous, profile_sha256=selected_pin)
                self.assertTrue(resumed['resumed'])
                self.assertEqual(resumed['native_profile_sha256'], expect)
            with self.consumer.connect() as connection:
                self.assertEqual(connection.execute(
                    'SELECT record FROM runs WHERE digest=?', (self.digest,)).fetchone(), stored)

            cases = (
                (dict(release='../outside', manifest_sha256=sha256(worker_manifest_raw)),
                 'worker_profile_source'),
                (dict(release=self.standby.name, manifest_sha256='0' * 64),
                 'worker_profile_source_changed'),
            )
            for reference, reason in cases:
                observer_manifest_path.write_bytes(canonical(dict(observer_manifest,
                    live_prepare_profile_source=reference)))
                with self.subTest(reference=reference), self.assertRaisesRegex(ValueError, reason):
                    T._live_profiles(self.home, observer)

            observer_manifest_path.write_bytes(canonical(observer_manifest))
            path = observer / ordinary
            path.chmod(0o644)
            path.write_bytes(path.read_bytes() + b'# unexpected observer worker code\n')
            with self.assertRaisesRegex(ValueError, 'worker_ordinary_source_mismatch'):
                T._live_profiles(self.home, observer)

    def test_reviewed_worker_profile_cannot_change_account_or_escape_bound_release(self):
        approved = self.release / 'live-profile.json'
        alternate, _ = self.reviewed_worker_profile(change_scope={'account_id': 'OTHER_ACCOUNT'})
        with self.assertRaisesRegex(ValueError, 'worker_profile_account_scope'):
            P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
        alternate.write_bytes(alternate.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'worker_profile_pin'):
            P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
        self.reviewed_worker_profile(change_scope={'support_directory': str(self.release / 'live-input-support')})
        with self.assertRaisesRegex(ValueError, 'worker_profile_support_path'):
            P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
        _, profile = self.reviewed_worker_profile()
        with self.assertRaisesRegex(ValueError, 'worker_unreviewed_policy'):
            P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
        policy = 'executor/position_policy.py'
        parent = self.standby / policy
        parent.chmod(0o644)
        parent.write_bytes(parent.read_bytes() + b' ')
        parent.chmod(0o444)
        transition = self.profile['support_sha256'][policy], profile['support_sha256'][policy]
        with patch.object(P, 'REVIEWED_WORKER_POLICY_TRANSITION', transition):
            with self.assertRaisesRegex(ValueError, 'parent_worker_policy_mismatch'):
                P.rotation_worker_profile(approved, self.standby, owner=os.getuid())

    def test_ordinary_sqlite_fix_is_pinned_for_fresh_worker_and_preserves_predecessor(self):
        approved = self.release / 'live-profile.json'
        ordinary = 'executor/account_native_ordinary.py'
        alternate, profile = self.reviewed_worker_profile(component=ordinary)
        transition = self.profile['support_sha256'][ordinary], profile['support_sha256'][ordinary]
        with self.assertRaisesRegex(ValueError, 'worker_unreviewed_ordinary'):
            P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
        policy = 'executor/position_policy.py'
        manifest = self.standby / 'SOURCE_MANIFEST.json'
        with patch.object(P, 'REVIEWED_WORKER_ORDINARY_CLOSE_TRANSITION', transition):
            for path, error in (
                (self.standby / 'live-input-support' / ordinary, 'worker_ordinary_source_mismatch'),
                (self.standby / ordinary, 'worker_ordinary_source_mismatch'),
                (self.standby / policy, 'parent_worker_policy_mismatch'),
            ):
                original = path.read_bytes()
                with self.subTest(path=path):
                    path.chmod(0o644)
                    path.write_bytes(original + b'# unapproved copied module\n')
                    with self.assertRaisesRegex(ValueError, error):
                        P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
                    path.write_bytes(original)
                    path.chmod(0o444)
            manifest_raw = manifest.read_bytes()
            for member in (ordinary, policy):
                with self.subTest(manifest_member=member):
                    altered = json.loads(manifest_raw)
                    altered['files'][member] = '0' * 64
                    manifest.write_bytes(canonical(altered))
                    with self.assertRaisesRegex(ValueError, 'worker_profile_support_scope'):
                        P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
            manifest.write_bytes(manifest_raw)
            chosen, pin = P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
            # The policy and ordinary transitions must still be separate.
            profile_raw = alternate.read_bytes()
            changed_policy = self.profile['support_sha256'][policy], '1' * 64
            both = json.loads(profile_raw)
            both['support_sha256'][policy] = changed_policy[1]
            alternate.write_bytes(canonical(both))
            meta = json.loads(manifest_raw)
            meta['files'][policy] = changed_policy[1]
            meta['live_prepare_profile_sha256'] = sha256(alternate.read_bytes())
            manifest.write_bytes(canonical(meta))
            with patch.object(P, 'REVIEWED_WORKER_POLICY_TRANSITION', changed_policy):
                with self.assertRaisesRegex(ValueError, 'worker_profile_support_scope'):
                    P.rotation_worker_profile(approved, self.standby, owner=os.getuid())
            alternate.write_bytes(profile_raw)
            manifest.write_bytes(manifest_raw)
        self.assertEqual((chosen, pin), (alternate, sha256(alternate.read_bytes())))
        before = self.cfgpath.read_bytes()
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='PREPARED' WHERE digest=?", (self.old,))
        with patch.object(T, '_market_possible'), patch.object(T, 'ranked_packages', return_value=[self.old]):
            resumed = T._candidate(self.consumer, alternate, datetime.now(timezone.utc), {},
                                   execution_mode='LIVE', previous_profile=self.predecessor_profile, profile_sha256=pin)
        self.assertTrue(resumed['resumed'])
        self.assertEqual(resumed['native_profile_sha256'], self.oldrec['native_profile_sha256'])
        self.install_receipt(self.digest, alternate)
        with patch.object(T, '_market_possible'), patch.object(T, 'ranked_packages', return_value=[self.digest]):
            prepared = T._candidate(self.consumer, alternate, datetime.now(timezone.utc), {},
                                    execution_mode='LIVE', previous_profile=approved, profile_sha256=pin)
        self.assertEqual(prepared['daily_support_sha256'], profile['support_sha256'])
        self.assertEqual(prepared['account_gate_scope'],
                         dict(self.oldrec['account_gate_scope'], run_id=prepared['run_id'], package_sha256=self.digest))
        self.assertEqual(self.cfgpath.read_bytes(), before)
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT record FROM runs WHERE digest=?', (self.old,)).fetchone()[0], self.oldraw)

    def test_actual_helper_inputs_bootstrap_and_operator_prepare_with_separate_receiver(self):
        target = dict(release=str(self.release), source=self.commit,
            manifest=sha256((self.release / 'SOURCE_MANIFEST.json').read_bytes()),
            profile=sha256((self.release / 'live-profile.json').read_bytes()))
        predecessor = dict(old_package_sha256=self.old, old_run_id=self.oldrec['run_id'], old_record_sha256=sha256(self.oldraw))
        before = self.cfgpath.read_bytes()
        with self.isolated_host():
            prepared = self.helper.prepare_exact_unselected(self.digest, str(self.work),
                target=target, predecessor=predecessor, commission_source=self.fee)
            record = prepared['record']
            inp = self.consumer.directory / self.digest / 'input'
            expected = {'strategies/strategy.py', 'config.json', 'manifest.json', 'binding.json',
                'account_gate_config.json', 'qf_runtime_bootstrap.py'} | {'qf_daily_support/' + name for name in P.LIVE_SUPPORT}
            self.assertEqual({str(p.relative_to(inp)) for p in inp.rglob('*') if p.is_file()}, expected)
            self.assertEqual((inp / 'qf_runtime_bootstrap.py').read_bytes(), (self.release / 'executor/freqtrade_bootstrap.py').read_bytes())
            self.consumer._authoritative(record)
            self.assertEqual(self.cfgpath.read_bytes(), before)
            runtime = json.loads((self.work / 'PREPARED_NATIVE_LIVE_RUNTIME.json').read_bytes())
            self.assertEqual(runtime['commission_source'], self.fee)
            self.check_operator(prepared, target)
            # Actual prepared-file verification detects a changed support member.
            member = inp / 'qf_daily_support/executor/position_policy.py'
            member.chmod(0o600)
            member.write_bytes(member.read_bytes() + b'\n# changed fixture\n')
            with self.assertRaisesRegex(ValueError, 'native_prepared_source_changed'):
                self.consumer._authoritative(record)

    def ft11_signed_successor(self, **evidence_changes):
        manifest, files = unpack(self.archive)
        evidence = json.loads(files['evidence.json'])
        evidence['freqtrade_version'] = '2026.11'
        evidence.update(evidence_changes)
        files['evidence.json'] = json.dumps(evidence).encode()
        manifest, raw_archive = self.signed_archive(manifest, files)
        digest = identity_hash(manifest)
        with self.intake.connect() as connection:
            connection.execute("INSERT INTO packages(digest,status,manifest,archive,receipt) VALUES(?,?,?,?,?)",
                               (digest, 'VERIFIED', canonical(manifest), raw_archive, 'package-' + digest))
        return digest

    def test_unqualified_ft11_test_does_not_enter_live_rotation(self):
        from executor import account_native_client as A
        profile = self.release / 'live-profile.json'
        profile.write_bytes(canonical(dict(self.profile, execution_profile=execution_profile(A.OFFICIAL_FT11_ENGINE))))
        digest = self.ft11_signed_successor(formal_qualification='NOT_GRANTED', double_cost='UNKNOWN',
                                            lookahead='UNKNOWN', recursive='UNKNOWN')
        original = self.cfgpath.read_bytes()
        with self.isolated_host(), patch.object(T, '_market_possible'):
            self.assertIsNone(T._candidate(self.consumer, profile, datetime.now(timezone.utc), {},
                                           execution_mode='LIVE'))
        with self.consumer.connect() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM runs WHERE digest=?', (digest,)).fetchone())
        self.assertFalse((self.consumer.directory / digest).exists())
        self.assertEqual(self.cfgpath.read_bytes(), original)

    def test_successor_plan_uses_prepared_engine_without_rebinding_legacy_slot(self):
        from executor import account_native_client as A
        profile = self.release / 'live-profile.json'
        candidate = execution_profile(A.OFFICIAL_FT11_ENGINE)
        profile.write_bytes(canonical(dict(self.profile, execution_profile=candidate)))
        digest = self.ft11_signed_successor()
        target = dict(release=str(self.release), source=self.commit,
            manifest=sha256((self.release / 'SOURCE_MANIFEST.json').read_bytes()), profile=sha256(profile.read_bytes()))
        predecessor = dict(old_package_sha256=self.old, old_run_id=self.oldrec['run_id'], old_record_sha256=sha256(self.oldraw))
        original = self.cfgpath.read_bytes()
        from executor.live_first_entry_v1 import HOLDOUT, LiveEntryReceiptPending
        with self.isolated_host(), self.assertRaises(LiveEntryReceiptPending):
            self.helper.prepare_exact_unselected(digest, str(self.work), target=target,
                                                predecessor=predecessor, commission_source=self.fee)
        self.assertFalse((self.consumer.directory / digest).exists())
        self.assertEqual(self.cfgpath.read_bytes(), original)
        self.install_receipt(digest, profile, engine='2026.10')
        with self.isolated_host(), self.assertRaisesRegex(ContractError, 'live_holdout_engine_binding'):
            self.helper.prepare_exact_unselected(digest, str(self.work), target=target,
                                                predecessor=predecessor, commission_source=self.fee)
        self.assertFalse((self.consumer.directory / digest).exists())
        self.assertEqual(self.cfgpath.read_bytes(), original)
        self.install_receipt(digest, profile)
        with self.isolated_host():
            result = self.helper.prepare_exact_unselected(digest, str(self.work),
                target=target, predecessor=predecessor, commission_source=self.fee)
        record = result['record']
        self.assertEqual(record['freqtrade_version_required'], '2026.11')
        self.assertEqual(record['mode'], 'LIVE')
        self.assertEqual(record['live_entry_admission']['kind'], HOLDOUT)
        P.check_execution_binding(record)
        self.assertEqual(A.native_hub_engine(record), A.OFFICIAL_FT11_ENGINE)
        runtime = json.loads((self.work / 'PREPARED_NATIVE_LIVE_RUNTIME.json').read_bytes())
        self.assertEqual(runtime['limits']['execution_profile'], candidate)
        self.assertEqual(runtime['limits']['readonly_runtime_mounts'], candidate['readonly_runtime_mounts'])
        self.assertEqual(self.cfgpath.read_bytes(), original)
        self.assertEqual(json.loads(original)['limits']['execution_profile']['engine']['freqtrade_version'], '2026.10')

    def test_loaded_readback_checks_new_binding_instead_of_legacy_engine(self):
        expected = dict(freqtrade_version_required='2026.11', pairs=['ETH/USDT:USDT'],
                        account_gate_config_sha256='gate', daily_support_sha256={})
        live = dict(run_id='new-run', phase='ON', actual_loaded_live=True, engine='2026.11',
                    reconciliation='PASS', new_entries_allowed=True)
        selected = dict(run_id=live['run_id'], package_sha256='package', source_commit='new-source')
        loaded = dict(run_id=live['run_id'], package_sha256=selected['package_sha256'], freqtrade_version='2026.11',
                      dry_run=False, pairs=expected['pairs'], max_open_trades=-1,
                      account_gate_source_commit=selected['source_commit'],
                      account_gate_config_sha256=expected['account_gate_config_sha256'],
                      daily_support_sha256=expected['daily_support_sha256'], stake_amount='1')
        plan = dict(m=selected, newrec=expected, newbase=self.work, limits=self.native_limits,
                    newconfig={'stake_amount': 1})
        with patch.object(self.operator, 'command', return_value=canonical(live)), \
                patch.object(self.operator, 'read', return_value=canonical(loaded)), \
                patch.object(self.operator, 'sql', side_effect=AssertionError('CHECKED_REAL_READBACK_FIELDS')) as sql:
            with self.assertRaisesRegex(AssertionError, 'CHECKED_REAL_READBACK_FIELDS'):
                self.operator.read_loaded(plan)
            sql.assert_called_once()
        for changed, code in ((dict(live, engine='2026.10'), 'NEW_RUNTIME_NOT_READY'),
                              (live, 'NEW_LOADED_BINDING_MISMATCH')):
            with patch.object(self.operator, 'command', return_value=canonical(changed)), \
                    patch.object(self.operator, 'read', return_value=canonical(dict(loaded, freqtrade_version='2026.10'))), \
                    patch.object(self.operator, 'sql', side_effect=AssertionError('MUST_NOT_READ_SQL')):
                with self.subTest(code=code), self.assertRaisesRegex(RuntimeError, code):
                    self.operator.read_loaded(plan)

    def four_pair_package(self, version='four-pairs'):
        from copy import deepcopy
        from producer.freqai_research import digest as model_digest

        manifest, files = unpack(self.archive)
        models = exports()
        for pair in ('BTC/USDT:USDT', 'BNB/USDT:USDT'):
            model = deepcopy(models['ETH/USDT:USDT'])
            model.pop('export_sha256')
            model['pair'] = pair
            model['export_sha256'] = model_digest(model)
            models[pair] = model
        pairs = sorted(models)
        config = json.loads(files['config_fragment.json'])
        files['config_fragment.json'] = canonical(dict(config, pairs=pairs))
        files['strategy.py'] = render(models, strategy_class=manifest['strategy_class']).encode()
        manifest, raw_archive = self.signed_archive(dict(manifest, package_version=version), files)
        digest = identity_hash(manifest)
        with self.intake.connect() as c:
            c.execute('INSERT INTO packages(digest,status,manifest,archive,receipt) VALUES(?,?,?,?,?)',
                      (digest, 'VERIFIED', canonical(manifest), raw_archive, 'package-'+digest))
        self.install_receipt(digest, self.release/'live-profile.json')
        packet = dict(digest=digest, receipt_id='package-'+digest,
                      archive_sha256=sha256(raw_archive), expires_at=manifest['expires_at'])
        return pairs, packet

    def prepare_via_coordinator(self, packet, declared, *, running, development=None):
        import builtins

        coordinator = load('R187_OWNER_HUB_COORDINATE', SOURCE/'deploy/owner_r187')
        helper = self.work/'R187_PREPARE_EXACT_CANDIDATE.py'
        # Mirror the operator's out-of-repo rendering without bypassing helper_source.
        coordinator.HELPER_PINS = {helper.name: sha256(helper.read_bytes())}
        m = dict(source_commit=self.commit, receiver_source_commit=self.receiver, tag='synthetic',
            release=str(self.release), standby=str(self.standby),
            manifest_sha256=sha256((self.release/'SOURCE_MANIFEST.json').read_bytes()),
            profile_sha256=sha256((self.release/'live-profile.json').read_bytes()),
            standby_profile_sha256=sha256((self.standby/'live-profile.json').read_bytes()),
            old_package_sha256=self.old, old_run_id=self.oldrec['run_id'], old_record_sha256=sha256(self.oldraw),
            commission_source=self.fee)
        if declared is not None:
            m['required_execution_commission_pairs'] = declared
        if development is not None:
            m['development_sample'] = dict(packet=packet, evaluation_sha256=development)
        if running:
            with self.consumer.connect() as c:
                c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
        else:
            m['uninitialized_predecessor'] = {'kind':'SYNTHETIC_FAILED_SELECTED'}

        def fixture_exec(code, namespace):
            builtins.exec(code, namespace)
            namespace['Path'] = self.mapped_path

        with self.isolated_host(), patch.object(coordinator,'WORK',self.work), \
                patch.object(coordinator,'exec',side_effect=fixture_exec,create=True):
            return coordinator.prepare_exact({'read':lambda p, **_:p.read_bytes()}, packet, p0={'m':m})

    def assert_no_new_exact_preparation(self, packet, original_config):
        self.assertEqual(self.cfgpath.read_bytes(), original_config)
        self.assertFalse((self.consumer.directory/packet['digest']).exists())
        self.assertFalse((self.work/'PREPARED_NATIVE_LIVE_RUNTIME.json').exists())
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),
                             ('RUNNING',self.oldraw))
            self.assertIsNone(c.execute('SELECT status FROM runs WHERE digest=?',(packet['digest'],)).fetchone())

    def test_running_exact_prepare_honors_four_declared_pairs(self):
        pairs, packet = self.four_pair_package()
        self.fee['coverage']['pairs'] = pairs
        original_config = self.cfgpath.read_bytes()
        result = self.prepare_via_coordinator(packet, list(reversed(pairs)), running=True)
        self.assertEqual(result['record']['pairs'], pairs)
        self.assertEqual(result['archive_sha256'], packet['archive_sha256'])
        self.assertEqual(self.cfgpath.read_bytes(), original_config)
        with self.consumer.connect() as c:
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(packet['digest'],)).fetchone(),
                             ('PREPARED',))
            self.assertEqual(c.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),
                             ('RUNNING',self.oldraw))
        with self.assertRaisesRegex(AssertionError,'UNKNOWN_PREPARATION_INSPECT'):
            self.prepare_via_coordinator(packet, pairs, running=True)

    def test_development_exact_preparation_custodies_admission_without_holding_old_writer(self):
        from executor.account_native_client import OFFICIAL_FT11_ENGINE
        from executor.live_ctl import Controller
        from executor.live_first_entry_v1 import DEVELOPMENT
        from executor.position_policy import dynamic_policy
        from tests.test_live_first_entry_v1 import install_development_originals

        # Two signed pairs exercise the real protected receipt/prepare readers.
        profile = self.release / 'live-profile.json'
        profile.write_bytes(canonical(dict(self.profile, account_policy=dynamic_policy(),
            execution_profile=execution_profile(OFFICIAL_FT11_ENGINE))))
        C.Consumer(self.intake, self.home / '14_ledgers/research_consumer_v1')
        manifest, files = unpack(self.archive)
        pairs = json.loads(files['config_fragment.json'])['pairs']
        files['strategy.py'] = b'class DiagnosticStrategy: pass\n'
        evidence = json.loads(files['evidence.json'])
        evidence.update(freqtrade_version='2026.11', qualification=DEVELOPMENT,
                        formal_qualification='NOT_GRANTED')
        files['evidence.json'] = json.dumps(evidence, allow_nan=False).encode()
        original_time = datetime.now(timezone.utc)

        def signed_development(payload):
            # Use the same nomination envelope as the Mini packer. Both the
            # positive and the single-pair control must reach their own gates.
            declared_pairs = json.loads(payload['config_fragment.json'])['pairs']
            freeze, pin = install_development_originals(
                self.consumer, payload, original_time, recursive_pairs=declared_pairs)
            registration = self.consumer.register_live_holdout(
                freeze, source=self.commit, clock=lambda: original_time.replace(microsecond=0),
                kind=DEVELOPMENT)
            request = dict(schema='qf.native.development-package.v1', strategy_class='DiagnosticStrategy',
                           files={name: sha256(raw) for name, raw in payload.items()},
                           freeze_sha256=freeze, registration_sha256=registration,
                           evaluation_sha256=pin, not_after=manifest['expires_at'])
            signed, blob = self.signed_archive(dict(manifest, strategy_class=request['strategy_class'],
                package_version='development-' + sha256(canonical(request))), payload)
            return signed, blob, pin

        signed, archive, evaluation = signed_development(files)
        digest = identity_hash(signed)
        result_packet = dict(digest=digest, receipt_id='package-'+digest,
                             archive_sha256=sha256(archive), expires_at=signed['expires_at'])
        with self.intake.connect() as conn:
            conn.execute('INSERT INTO packages(digest,status,manifest,archive,receipt) VALUES(?,?,?,?,?)',
                         (digest, 'VERIFIED', canonical(signed), archive, result_packet['receipt_id']))
        original = self.cfgpath.read_bytes()
        fragment = json.loads(files['config_fragment.json'])
        one_pair_files = dict(files)
        one_pair_files['config_fragment.json'] = canonical(dict(fragment,pairs=pairs[:1]))
        one_manifest, one_archive, one_evaluation = signed_development(one_pair_files)
        one_digest = identity_hash(one_manifest)
        one_packet = dict(digest=one_digest,receipt_id='package-'+one_digest,
                          archive_sha256=sha256(one_archive),expires_at=one_manifest['expires_at'])
        with self.intake.connect() as conn:
            conn.execute('INSERT INTO packages(digest,status,manifest,archive,receipt) VALUES(?,?,?,?,?)',
                         (one_digest,'VERIFIED',canonical(one_manifest),one_archive,one_packet['receipt_id']))
        with self.assertRaisesRegex(AssertionError,'MULTICOIN_SUCCESSOR_REQUIRED'):
            self.prepare_via_coordinator(one_packet,None,running=True,development=one_evaluation)
        self.assert_no_new_exact_preparation(one_packet,original)
        saved_coverage = self.fee['coverage']['pairs']
        self.fee['coverage']['pairs'] = pairs[:1]
        with self.assertRaisesRegex(AssertionError, 'EXACT_DEVELOPMENT_COMMISSION_SCOPE'):
            self.prepare_via_coordinator(result_packet,None,running=True,development=evaluation)
        self.assert_no_new_exact_preparation(result_packet, original)
        self.fee['coverage']['pairs'] = sorted(set(saved_coverage) | set(pairs))
        with patch.object(Controller,'holdout_custody_ready',side_effect=RuntimeError('no masked custody')):
            with self.assertRaisesRegex(RuntimeError, 'no masked custody'):
                self.prepare_via_coordinator(result_packet,None,running=True,development=evaluation)
        self.assert_no_new_exact_preparation(result_packet, original)
        self.assertFalse(self.consumer.live_entry_receipt_path(digest).exists())
        with patch.object(Controller,'holdout_custody_ready') as custody:
            result = self.prepare_via_coordinator(result_packet,None,running=True,development=evaluation)
        custody.assert_called_once_with(self.consumer.directory/'live_entry_receipts')
        self.assertEqual(result['record']['live_entry_admission']['kind'], DEVELOPMENT)
        self.assertEqual(result['development_receipt_sha256'],result['record']['live_entry_admission']['receipt_sha256'])
        self.assertEqual(result['record']['pairs'],pairs)
        self.assertEqual(self.cfgpath.read_bytes(),original)
        with self.consumer.connect() as conn:
            self.assertEqual(conn.execute('SELECT status,record FROM runs WHERE digest=?',(self.old,)).fetchone(),
                             ('RUNNING', self.oldraw))
            self.assertEqual(conn.execute('SELECT status FROM runs WHERE digest=?',(digest,)).fetchone(),
                             ('PREPARED',))

    def test_running_exact_prepare_mismatched_or_undeclared_pairs_writes_nothing(self):
        original_config = self.cfgpath.read_bytes()
        for index, declaration in enumerate((None, ['ETH/USDT:USDT','SOL/USDT:USDT'])):
            with self.subTest(declaration=declaration):
                pairs, packet = self.four_pair_package(f'four-pairs-{index}')
                self.fee['coverage']['pairs'] = pairs
                with self.assertRaises(AssertionError) as caught:
                    self.prepare_via_coordinator(packet, declaration, running=True)
                self.assert_no_new_exact_preparation(packet, original_config)
                self.assertEqual(str(caught.exception),'EXACT_PREPARE_PAIRS_CHANGED')

    def test_running_exact_prepare_wrong_archive_hash_writes_nothing(self):
        pairs, packet = self.four_pair_package()
        self.fee['coverage']['pairs'] = pairs
        original_config = self.cfgpath.read_bytes()
        wrong = dict(packet, archive_sha256='0'*64)
        with self.assertRaises(AssertionError) as caught:
            self.prepare_via_coordinator(wrong, pairs, running=True)
        self.assert_no_new_exact_preparation(packet, original_config)
        self.assertEqual(str(caught.exception),'EXACT_PREPARE_ARCHIVE_CHANGED')

    def test_running_exact_prepare_untrusted_signature_writes_nothing(self):
        pairs, packet = self.four_pair_package()
        self.fee['coverage']['pairs'] = pairs
        original_config = self.cfgpath.read_bytes()
        unrelated_public_key = Ed25519PrivateKey.generate().public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        with self.intake.connect() as c:
            c.execute('UPDATE producers SET pubkey=? WHERE producer=?',
                      (unrelated_public_key, 'research-01'))
        with patch.object(C.Consumer,'prepare',side_effect=AssertionError('PREPARE_MUST_NOT_RUN')) as prepare:
            with self.assertRaisesRegex(ContractError,'signature_invalid'):
                self.prepare_via_coordinator(packet, pairs, running=True)
        prepare.assert_not_called()
        self.assert_no_new_exact_preparation(packet, original_config)

    def test_uninitialized_exact_prepare_still_allows_four_pairs_without_new_scope(self):
        pairs, packet = self.four_pair_package()
        self.fee['coverage']['pairs'] = pairs
        result = self.prepare_via_coordinator(packet, None, running=False)
        self.assertEqual(result['record']['pairs'], pairs)

    def test_exact_renewal_does_not_fall_back_to_an_existing_holdout_receipt(self):
        from executor import live_selection_v1

        target = dict(release=str(self.release), source=self.commit,
                      manifest=sha256((self.release / 'SOURCE_MANIFEST.json').read_bytes()),
                      profile=sha256((self.release / 'live-profile.json').read_bytes()))
        current = dict(old_package_sha256=self.old, old_run_id=self.oldrec['run_id'],
                       old_record_sha256=sha256(self.oldraw))
        with self.consumer.connect() as c:
            c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?", (self.old,))
        receipt = self.consumer.directory / 'live_entry_receipts' / (self.digest + '.json')
        original = receipt.read_bytes()
        with self.isolated_host(), patch.object(live_selection_v1, 'selection_lock') as lock:
            with self.assertRaisesRegex(ContractError, 'live_renewal_training_binding'):
                self.helper.prepare_exact_unselected(self.digest, str(self.work), target=target,
                    current=current, expected_renewal_original_sha256='a' * 64)
            lock.assert_called_once_with(self.home)
            lock.return_value.__enter__.assert_called_once()
        self.assertEqual(receipt.read_bytes(), original)
        self.assertFalse((self.consumer.directory / self.digest).exists())

    def check_operator(self, result, target):
        o = self.operator
        for name in ('HOME', 'ROOT', 'CFGDIR', 'CONFIG', 'DEPLOY', 'SWITCH', 'DROP', 'WRAPPER', 'SELECTION', 'CANDIDATES'):
            setattr(o, name, self.mapped_path(getattr(o, name)))
        o.DROP, o.WRAPPER = self.root / 'parent.conf', self.root / 'qf-live'
        m = dict(result)
        m.update(ready=True, tag='synthetic', release=str(self.release), standby=str(self.standby),
            manifest_sha256=target['manifest'], profile_sha256=target['profile'],
            standby_profile_sha256=sha256((self.standby / 'live-profile.json').read_bytes()),
            old_release=str(self.oldrelease), old_manifest_sha256=target['manifest'],
            old_package_sha256=self.old, old_run_id=self.oldrec['run_id'], old_record_sha256=sha256(self.oldraw),
            receiver_source_commit=self.receiver, commission_source=self.fee, operator_sha256=sha256(Path(o.__file__).read_bytes()),
            uninitialized_predecessor=dict(kind='R185_EXECUTOR_IMPORT_FAILED', work=str(self.work),
                selection_sha256='a' * 64, failure_sha256='b' * 64))
        from executor.account_gate_v1 import digest, encoded
        m.update(account_scope=encoded(['LIVE', 'binance', 'SYNTHETIC']),
                 old_policy_hash=digest(self.policy), new_policy_hash=digest(self.policy))
        oldbase = self.consumer.directory / self.old
        (oldbase / 'control').mkdir()
        (oldbase / 'control/native_current_start_attempt.json').write_bytes(b'{}')
        (oldbase / 'input/qf_runtime_bootstrap.py').write_bytes(b'SYNTHETIC failed import')
        deployment = dict(source_commit=self.commit, release_root=str(self.oldrelease), limits=asdict(self.native_limits),
            credentials_file=self.profile['credentials_file'], credentials_identity=self.profile['credentials_identity'])
        switch = dict(schema_version=1, enabled=True, manage_existing=True, phase='ON', source_commit=self.commit,
            run_id=self.oldrec['run_id'], package_sha256=self.old)
        for path, raw in ((o.DEPLOY, C._json(deployment)), (o.SWITCH, canonical(switch)),
                (o.DROP, str(self.oldrelease).encode()), (o.WRAPPER, b'SYNTHETIC wrapper')):
            path.write_bytes(raw)
        names = {o.CONFIG, o.DEPLOY, o.SWITCH, o.DROP, o.WRAPPER, o.SELECTION,
            oldbase / 'input/binding.json', oldbase / 'input/config.json', oldbase / 'input/manifest.json',
            oldbase / 'input/qf_runtime_bootstrap.py', oldbase / 'control/native_current_start_attempt.json',
            oldbase / 'control/native_rotation_clock.json', self.consumer.directory / self.digest / 'input/binding.json',
            self.consumer.directory / self.digest / 'control/owner_live_switch.json'}
        m['preimages'] = {str(p): sha256(p.read_bytes()) if p.exists() else None for p in names}
        with self.consumer.connect() as c:
            c.execute('CREATE TABLE account_gate_scope(scope TEXT,policy_hash TEXT)')
            c.execute('INSERT INTO account_gate_scope VALUES(?,?)', (m['account_scope'], m['old_policy_hash']))
            c.execute('CREATE TABLE account_gate_intents(scope TEXT,state TEXT)')
        raw = C._json(m)
        (self.work / o.META_NAME).write_bytes(raw)
        o._PINNED_META_SHA256 = sha256(raw)
        original_read = o.read
        original_protected = P.protected
        @contextmanager
        def fixture_sql(path, **_):
            with sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True, factory=C._ClosingConnection) as connection:
                connection.execute('PRAGMA query_only=ON')
                yield connection
        # Keep real intake_ready logic; supply only a synthetic /proc environ.
        environ = self.root / 'api_environ'
        environ.write_bytes(b'QF_RESEARCH_READ_SOURCE_COMMIT=' + self.receiver.encode() +
            b'\0QF_RESEARCH_FEEDBACK_V1=1\0QF_RESEARCH_TURNOVER_V1=1\0')
        def proc_path(*args):
            path = Path(*args)
            return environ if str(path) == '/proc/123/environ' else path
        def status(argv):
            self.assertEqual(argv, ['/usr/local/sbin/qf-live', 'status'])
            return canonical(dict(phase='ON', actual_loaded_live=False, run_id=self.oldrec['run_id'], new_entries_allowed=False))
        with patch.object(o.os, 'geteuid', return_value=0), patch.object(o, 'read', side_effect=lambda p, **kw: original_read(p, **dict(kw, owner=os.getuid()))), \
                patch.object(P, 'protected', side_effect=lambda p, **kw: original_protected(p, **dict(kw, owner=os.getuid()))), \
                patch.object(o, 'sql', side_effect=fixture_sql), \
                patch.object(o, 'old_flat', return_value={'fixture_old_execution': 'NOT_OBSERVED'}), \
                patch.object(o, 'venue_flat', return_value={'fixture_venue': 'NOT_OBSERVED'}), \
                patch.object(o, 'command', side_effect=status), patch.object(R, '_verify_state_mount'), \
                patch.object(live_ctl, 'Path', side_effect=proc_path):
            # Controller.__init__ stores subprocess.run as its default; replace
            # only construction's runner, without replacing intake_ready itself.
            original_init = live_ctl.Controller.__init__
            def init(controller, **kwargs):
                original_init(controller, **kwargs)
                controller.run = Mock(return_value=type('Result', (), {'stdout': b'123\n'})())
            with patch.object(live_ctl.Controller, '__init__', init):
                prepared = o.prepare()
            self.assertEqual(prepared['runtime']['commission_source'], self.fee)
            self.assertEqual(o.receiver_source_commit(prepared['m']), self.receiver)
            self.assertNotEqual(prepared['m']['source_commit'], self.receiver)
            self.assertEqual(prepared['public']['state'], 'READ_ONLY_PREPARED_NO_ADOPTION')
            self.assertEqual(o.CONFIG.read_bytes(), prepared['previous'][o.CONFIG])
            # A real receiver probe must not substitute the execution commit.
            environ.write_bytes(environ.read_bytes().replace(self.receiver.encode(), self.commit.encode()))
            with patch.object(live_ctl.Controller, '__init__', init), \
                    self.assertRaisesRegex(ValueError, 'intake_live_release_not_loaded'):
                o.prepare()


if __name__ == '__main__':
    unittest.main()
