"""Exercise the package renderer and native resolver against the reviewed original paper source."""
from datetime import datetime, timedelta, timezone
import base64
import json
import os
import selectors
import subprocess
import sys
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest

try:
    from freqtrade import __version__ as ft_version
except ImportError:
    ft_version = None
from executor.account_native_client import paper_run_id, MINI_TEST_FT11_ENGINE
from executor.position_policy import dynamic_policy, RULE_PROBE
from producer import generated_return_probe as G, nr_paper_process as P, native_paper_host as H
from producer.cost_quote_window_v2 import registered_probe_engine
from producer.freqai_research import digest as trial_digest
from tests import test_generated_return_paper as parents


@unittest.skipUnless(ft_version == '2026.11', 'official 2026.11')
class RegisteredPaper(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name).resolve()
        clock = datetime.now(timezone.utc).replace(microsecond=0)
        stamp = lambda dt: dt.isoformat().replace('+00:00','Z')
        start, end = stamp(clock-timedelta(hours=1)), stamp(clock+timedelta(hours=8))
        experiment, producer = 'test-registered-paper', 'research-01'
        self.pairs = [symbol+'/USDT:USDT' for symbol in ('BNB','BTC','ETH','SOL')]
        checkpoint = 'f'*64
        leaf = 'freeze/forward/return-'+checkpoint
        directory = root/leaf
        directory.mkdir(parents=True)
        sha, encode = P.core.digest, P.core.canonical
        def json_bytes(v): return json.dumps(v,sort_keys=True).encode()
        def write(name, data):
            (directory/name).write_bytes(data)
            return dict(path=leaf+'/'+name,bytes=len(data),sha256=sha(data))
        plans, candidates, members = {}, {}, {}
        for pair in self.pairs:
            case = parents.GeneratedReturnPaper()
            self.addCleanup(case.doCleanups)
            case.base_currency = pair.split('/')[0]
            case.setUp()
            plan = case.plan
            case.campaign['families'][0]['parameter_grid']['lookback']=['12h']
            candidate, = parents.generator.generate_page(case.campaign,case.universe,[],limit=1)['candidates']
            candidate_raw=json_bytes(candidate)
            settings=parents.original.from_candidate(candidate)
            plan['recipe_identity'].update(generator_mechanism=candidate['candidate_id'],return_settings=settings)
            plan['generated_candidate'].update(bytes=len(candidate_raw),sha256=sha(candidate_raw))
            plan_raw=json_bytes(plan)
            candidates[pair],plans[pair]=candidate_raw.decode(),plan_raw.decode()
            members[pair] = dict(parent_trial_id=candidate['trial_id'],candidate_id=plan['recipe_identity']['generator_mechanism'],
                parent_plan=dict(bytes=len(plan_raw),sha256=sha(plan_raw)),parent_candidate=plan['generated_candidate'])
        paper = (Path(__file__).parent/'source_fixtures/registered_return_paper_source.py').read_bytes()
        self.assertEqual(sha(paper),G._REVIEWED_PAPER_SHA)
        execution = dict(dry_run=True, timeframe='1h',stoploss=-.99,startup_candle_count=settings['lookback_hours']+2,
            unfilledtimeout={'entry':10,'exit':10,'exit_timeout_count':0,'unit':'minutes'},
            force_entry_enable=False,exchange=dict(name='binance',pair_whitelist=self.pairs,pair_blacklist=[],skip_pair_validation=False,enable_ws=False))
        freeze = dict(schema='generated_return_forward/v2',frozen_at=stamp(clock-timedelta(hours=3)),forward_start=start,
            observation_end=stamp(clock+timedelta(days=9)),parent_plans=members,strategy_sha256=sha(paper),settings=settings,
            execution=execution,economic_qualification='NOT_GRANTED',counts_as_new_hypothesis=False,
            engine_transition=dict(engine='2026.11',image=MINI_TEST_FT11_ENGINE['image'],scope='NEW_INDEPENDENT_NATIVE_BOOK',
                                   predecessor_freeze='b'*64))
        frozen = json_bytes(freeze)
        paper_config=dict(execution,strategy='QFFrozenReturnPaper',qf_return_paper={'freeze_sha256':sha(frozen)})
        original={'strategies/strategy.py':paper,'SOURCE_PLAN.json':json_bytes(plans),'CANDIDATE.json':json_bytes(candidates),
                  'strategies/FORWARD.json':frozen,'config.json':json_bytes(paper_config)}
        scope=dict(purpose='OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC',authorization_source='SYNTHETIC-OWNER',
                   entry_sizing='VENUE_MINIMUM',start=start,end=end)
        trial=dict(classification='FORWARD_PREREGISTRATION',family='GENERATED_PAST_RETURN_1H',purpose=scope['purpose'],
                   execution_cost_sampling=scope,economic_qualification='NOT_GRANTED',at=stamp(clock-timedelta(hours=2)),
                   promotion={'kind':'TEST_VALIDATION_NOT_ECONOMIC_QUALIFICATION'},
                   experiment_id=experiment,pairs=self.pairs,rule=dict(timeframe='1h',direction='long',decision_delay_hours=1,
                       lookback_hours=settings['lookback_hours'],hold_hours=settings['hold_hours'],threshold_strict_gt=str(settings['threshold'])),
                   parent_paper=dict(schema='generated_return_forward/v2',engine='2026.11',parent_plans=members,
                                     **{key:sha(original[name]) for name,key in G.ORIGINAL_PINS.items()}))
        row=dict(classification='FREQAI_EXPERIMENT',experiment_id=experiment,result=trial)
        row['record_id']=trial_digest(row)
        prereg=json_bytes(row)
        prereg_ref=write('prereg.json',prereg)
        prereg_ref['record_digest_algorithm']='FREQAI_DEFAULT_JSON_V1'
        source=G.render(prereg,original,expected_prereg_sha256=sha(prereg),authorization_source=scope['authorization_source']).encode()
        cfg=dict(timeframe='1h',trading_mode='futures',margin_mode='isolated',leverage_max='EXCHANGE',pairs=self.pairs)
        payload={'strategy.py':source,'params.json':b'{}\n','config_fragment.json':encode(cfg)}
        pins={k:sha(raw) for k,raw in payload.items()}
        plan=dict(schema='qf.live.cost-probe-plan.v2',engine=registered_probe_engine(trial),candidate_sha256=sha(encode(pins)),
                  prereg_sha256=sha(prereg),experiment_id=experiment,origin_trial_record_id=row['record_id'],pairs=self.pairs,**scope)
        plan_raw=encode(plan)
        fees=G.registered_fee_policy(plan_raw,sha(plan_raw),prereg,pins,dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='a'*40),producer)
        self.account=dynamic_policy(algorithm=RULE_PROBE,rule_probe=dict(strategy_sha256=sha(source),plan_sha256=sha(plan_raw)))
        replay=encode(dict(registration=prereg.decode(),originals={k:v.decode() for k,v in original.items()}))
        self.replay=root/'freeze/forward/generated_return_inputs'/(sha(replay)+'.json')
        self.replay.parent.mkdir()
        self.replay.write_bytes(replay)
        ref=dict(path=self.replay.relative_to(root).as_posix(),bytes=len(replay),sha256=sha(replay))
        identity=dict(origin_trial_record_id=row['record_id'],experiment_id=experiment)
        evidence=dict(identity, timeframe='1h', qualification=scope['purpose'],formal_qualification='NOT_GRANTED',freqtrade_version='2026.11',
                      execution_commission_read=fees,generated_return_replay_ref=ref)
        sources={name:write(name,raw) for name,raw in payload.items()}
        deployment=dict(identity,checkpoint_id=checkpoint,not_after=end,producer_id=producer,strategy_class=G.STRATEGY_CLASS,
            timeframe='1h',source_refs=dict(sources),
            freqtrade_version='2026.11',execution_commission_read=fees,registered_probe_plan_ref=write('probe-plan.json',plan_raw),
            prereg_ref=prereg_ref,generated_return_replay_ref=ref)
        deploy_ref=write('deployment.json',encode(deployment))
        evidence['forward_refs']=dict(source_refs=dict(sources),deployment_ref=deploy_ref)
        payload['evidence.json']=encode(evidence)
        sources['evidence.json']=write('evidence.json',payload['evidence.json'])
        meta=dict(identity,checkpoint_id=checkpoint,deployment_ref=deploy_ref,timeframe='1h',
                  prereg_ref=prereg_ref,source_refs=sources)
        package=producer+'-forward-'+checkpoint[:32]
        kw=dict(package_id=package,producer_id=producer,strategy_class=G.STRATEGY_CLASS,package_version='test',
                not_after=end,outbox_metadata=meta)
        body=dict(schema_version=1,publish_kwargs=kw)
        self.prepared=directory/'PREPARED.json'
        self.prepared.write_bytes(encode(dict(body,body_sha256=sha(body))))
        unsigned=dict(schema_version=1,producer_id=producer,package_version='test',strategy_class=G.STRATEGY_CLASS,
                      test=True,generated_at=stamp(clock-timedelta(minutes=1)),expires_at=end,
                      files={k:dict(bytes=len(v),sha256=sha(v)) for k,v in payload.items()})
        request=root/'freeze/forward_signing'/(package+'.json')
        request.parent.mkdir()
        request.write_bytes(encode(dict(unsigned_manifest=unsigned,shadow_arm=None)))
        self.unsigned=encode(unsigned)
        self.digest=sha(self.unsigned)
        self.run=paper_run_id(self.digest,'2026.11')
        self.state=root/'book'
        self.state.mkdir(mode=0o700)
        settings=dict(paper_engine='2026.11',generated_return_selection=dict(family=trial['family'],prereg_sha256=sha(prereg)))
        config=root/'config/forward_prepare.json'
        config.parent.mkdir()
        config.write_bytes(encode(settings))
        self.config_pin=sha(config.read_bytes())
        selection=root/'state/native_paper_selections'/(sha(prereg)+'.json')
        selection.parent.mkdir(parents=True)
        selection.write_bytes(encode(dict(selection_id=sha(prereg),origin_trial_record_id=row['record_id'],checkpoint_id=checkpoint,
                                          package_id=package,prepared_sha256=sha(self.prepared.read_bytes()))))

    def stage(self):
        return P.stage(self.prepared,P.core.file_hash(self.prepared),self.unsigned,self.digest,pairs=self.pairs,
                       state_root=self.state,run_id=self.run,account_policy=self.account,entry_sizing='VENUE_MINIMUM',
                       simulation_wallet='500',paper_engine='2026.11',generated_return_replay=self.replay)

    def test_host_reads_active_predecessor_from_pinned_deployment(self):
        original=H.selection_view(self.root,self.config_pin)
        self.assertNotIn('active_handoff_predecessor',original)
        predecessor=dict(handoff='ACTIVE_CONFIRMED_V1',checkpoint_id='1'*64,
            prepared_sha256='2'*64,manifest_sha256='3'*64,receipt_sha256='4'*64,
            expires_at=original['expires_at'],not_before='2026-12-01T22:52:05Z')
        marker=json.loads(self.prepared.read_bytes())
        meta=marker['publish_kwargs']['outbox_metadata']
        deployment=self.root/meta['deployment_ref']['path']
        raw=P.core.canonical(dict(json.loads(deployment.read_bytes()),registered_predecessor=predecessor))
        deployment.write_bytes(raw)
        with self.assertRaisesRegex(ValueError,'paper_return_deployment'):
            H.selection_view(self.root,self.config_pin)
        meta['deployment_ref'].update(bytes=len(raw),sha256=P.core.digest(raw))
        marker['body_sha256']=P.core.digest({k:v for k,v in marker.items() if k!='body_sha256'})
        self.prepared.write_bytes(P.core.canonical(marker))
        selection=self.root/'state/native_paper_selections'/(original['selection_id']+'.json')
        saved=json.loads(selection.read_bytes())
        saved['prepared_sha256']=P.core.file_hash(self.prepared)
        selection.write_bytes(P.core.canonical(saved))
        view=H.selection_view(self.root,self.config_pin)
        self.assertEqual(view['active_handoff_predecessor'],predecessor)
        self.assertEqual(view['package_sha256'],original['package_sha256'])

    def test_active_successor_actual_prepare_selects_only_candidate_quote_and_preserves_predecessor(self):
        """Real registration, renderer and quote reader; no risk authorization or signing."""
        import forward_paper_prepare as prepare
        import supply_core as S
        from tests.test_current_commission_provider import CurrentCommission
        saved=json.loads(self.replay.read_bytes())
        registration=saved['registration'].encode();row=json.loads(registration)
        registration_path=self.root/'registered.json';registration_path.write_bytes(registration)
        paper=self.root/'paper-originals'
        for name,value in saved['originals'].items():
            target=paper/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(value.encode())
        ledger=self.root/'records/qfthin_research.jsonl'
        S.append_once(ledger,row,'record_id',row['record_id'])
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'research-01'})
        fees=CurrentCommission();fees.setUp();self.addCleanup(fees.doCleanups)
        fees.now=datetime.now(timezone.utc)-timedelta(seconds=2)
        fees.provider.policy['coverage']['pairs']=self.pairs
        capture=fees.provider.capture(fees.record)
        scope={k:fees.provider.policy[k] for k in ('account_scope','reader_source_commit')}
        candidate=self.root/'state/candidate_execution_commission/CURRENT.json'
        candidate.parent.mkdir(parents=True);candidate.write_bytes(capture['raw'])
        predecessor=dict(checkpoint_id='1'*64,prepared_sha256='2'*64,manifest_sha256='3'*64,
            receipt_sha256='4'*64,expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
            handoff='ACTIVE_CONFIRMED_V1',not_before=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat())
        choice=dict(family='GENERATED_PAST_RETURN_1H',prereg_path=str(registration_path),
                    prereg_sha256=S.digest(registration),paper_root=str(paper))
        probe=dict(purpose='OWNER_EXECUTION_COST_PROBE_NOT_ECONOMIC',experiment_id=row['experiment_id'],
                   origin_trial_record_id=row['record_id'],source='SYNTHETIC-OWNER')
        args=dict(ledger_path=str(ledger),execution_probe=probe,strategy_class=G.STRATEGY_CLASS,
                  package_version='test',commission_scope=scope,paper_engine='2026.11',predecessor=predecessor)
        legacy=prepare.prepare_generated_return_inputs(self.root,choice,**args)
        self.assertEqual(legacy['missing'],['generated_return_current_commission_original_missing'])
        result=prepare.prepare_generated_return_inputs(self.root,choice,**args,candidate_fee_stage=True)
        self.assertEqual(result['state'],'REPLAY_INPUTS_FROZEN')
        self.assertEqual(result['rule_inputs']['registered_predecessor'],predecessor)
        self.assertEqual(result['rule_inputs']['execution_fee_quote']['sha256'],S.digest(capture['raw']))
        wrong_scope=dict(scope,reader_source_commit='f'*40)
        with self.assertRaisesRegex(ValueError,'generated_return_current_commission_reader_source'):
            prepare.prepare_generated_return_inputs(self.root,choice,**dict(args,commission_scope=wrong_scope),
                                                     candidate_fee_stage=True)
        self.assertFalse((self.root/'packages').exists())
        self.assertFalse((self.root/'outbox').exists())

    def test_coordinator_verifies_signed_engine_registration_and_exact_receipt_selector(self):
        import copy, runpy
        from hashlib import sha256
        root=self.root
        def pin(raw):return sha256(raw).hexdigest()
        self.maxDiff=None
        ops=Path(__file__).resolve().parents[1]/'deploy/owner_r187'
        repair=runpy.run_path(str(ops/'R187_MINI_SOURCE_REPAIR.py'))
        receipt=runpy.run_path(str(ops/'R187_ORIGINAL_FORWARD_RECEIPT_READ.py'))
        guest={'__name__':'isolated_receipt_reader'}
        exec(receipt['READ'],guest)
        bundle=json.loads(self.replay.read_bytes())
        prereg=bundle['registration'].encode();row=json.loads(prereg);directory=self.prepared.parent
        for name, body in bundle['originals'].items():
            file=root/'paper'/name;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(body.encode())
        path=root/'prereg.json';path.write_bytes(prereg)
        plan_path=directory/'probe-plan.json'
        plan=json.loads(plan_path.read_bytes())
        query=dict(account_scope=['LIVE','binance','fixture'],reader_source_commit='a'*40)
        config=dict(paper_engine='2026.11',strategy_class=G.STRATEGY_CLASS,
                    generated_return_selection=dict(family=row['result']['family'],paper_root=str(root/'paper'),
                        prereg_path=str(path),prereg_sha256=pin(prereg)),execution_commission_read=query,
                    execution_probe=dict(experiment_id=row['experiment_id'],origin_trial_record_id=row['record_id'],
                        purpose=plan['purpose'],source=plan['authorization_source']),
                    eligibility_inputs=dict(registered_probe_plan_ref={'path':str(plan_path),'sha256':pin(plan_path.read_bytes())}))
        policy=dict(paper_engine='2026.11',entry_sizing='VENUE_MINIMUM',account_policy=self.account)
        def check(c=config,p=policy):
            return repair['registered_refresh_inputs'](c,p,'research-01')
        verified=check();self.assertEqual(verified['policy'],self.account)
        self.assertEqual((verified['start'],verified['end'],verified['pairs']), (plan['start'],plan['end'],self.pairs))
        bad=copy.deepcopy(config);bad['eligibility_inputs']['registered_probe_plan_ref']['sha256']='b'*64
        with self.assertRaisesRegex(ValueError,'fee_plan_original'):check(bad)
        with self.assertRaisesRegex(ValueError,'REGISTERED_RULE_REQUIRED'):check(p=dict(policy,entry_sizing='DEFAULT'))
        bad=copy.deepcopy(policy);bad['account_policy']['rule_probe']['strategy_sha256']='b'*64
        with self.assertRaisesRegex(ValueError,'REGISTERED_RULE_BINDING'):check(p=bad)
        cfg=root/'config/forward_prepare.json';cfg.write_bytes(json.dumps(config).encode())
        selected=guest['paper_selection'](root,pin(cfg.read_bytes()))
        self.assertEqual(selected['registered_plan_sha256'],self.account['rule_probe']['plan_sha256'])
        # Use an SDK-shaped, isolated paper receipt. The independent replay
        # calculator is exercised separately; its rejection must propagate here.
        import zipfile
        import generated_return_replay as replay
        from unittest.mock import patch
        signed=json.loads(self.unsigned);name=selected['package_id']
        package=root/'packages'/name;package.mkdir(parents=True)
        archive=package.with_suffix('.zip')
        manifest=P.core.canonical(dict(signed,signature={'fixture':'TEST_ONLY'}))
        with zipfile.ZipFile(archive,'w')as z:
            z.writestr('manifest.json',manifest)
            for member in signed['files']:
                z.writestr(member,(directory/member).read_bytes())
        reply=dict(status='VERIFIED',manifest_sha256=self.digest,receipt_id='package-'+self.digest)
        inbox=root/'inbox'/'test-receipt.json';inbox.parent.mkdir(exist_ok=True);inbox.write_bytes(P.core.canonical(reply))
        outbox=root/'outbox';outbox.mkdir(exist_ok=True)
        row=dict(manifest_sha256=self.digest,zip=str(archive),receipt=reply,receipt_ref='inbox/test-receipt.json',
                 receipt_sha256=pin(inbox.read_bytes()),archive_sha256=pin(archive.read_bytes()),package_id=name,
                 not_after=signed['expires_at'],received_at=signed['generated_at'],checkpoint_id=selected['checkpoint_id'],status='VERIFIED')
        (outbox/(name+'.queued')).write_bytes(P.core.canonical(row))
        (outbox/'research-01-forward-unrelated.queued').write_text('invalid unrelated entry')
        arm=dict(run_id=self.run, public_config_sha256='f'*64)
        pending=root/'freeze/forward_signing'/(name+'.json')
        pending.write_bytes(P.core.canonical(dict(unsigned_manifest=signed,shadow_arm=arm)))
        financial=dict(engine='2026.11',registration_scope='NEW_PACKAGE_PRIOR_UPLOAD')
        record=dict(financial,rule=replay.KIND,package_sha256=self.digest,manifest_file_sha256=pin(manifest),
                    prepared_ref={'sha256':selected['prepared_sha256'],'path':self.prepared.relative_to(root).as_posix()},
                    producer_id='research-01',strategy_class=signed['strategy_class'],strategy_sha256=signed['files']['strategy.py']['sha256'],
                    package_directory=package.relative_to(root).as_posix(),generated_return_replay_ref={
                        'path':self.replay.relative_to(root).as_posix(),'bytes':self.replay.stat().st_size,
                        'sha256':P.core.file_hash(self.replay)},
                    declared_at=signed['generated_at'],after_cursor=0,shadow_arm=arm)
        rr_path=root/'freeze/feedback_replay_rules'/(self.digest+'.json');rr_path.parent.mkdir(exist_ok=True)
        rr_path.write_bytes(P.core.canonical(dict(record,registration_sha256=P.core.digest(record))))
        # A fresh -I interpreter must reconstruct the original strategy before
        # checking PREPARED. A parent process with Freqtrade imported hides this gap.
        isolated = '''
import runpy, sys
from pathlib import Path
reader, root, config_sha = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
repo = reader.parents[2]
sys.path[:0] = [str(repo), str(repo/'core/producer')]
guest = {'__name__':'isolated_receipt_reader'}
exec(runpy.run_path(str(reader))['READ'],guest)
guest['read_rows'](root, [], config_sha)
'''
        prepared_bytes=self.prepared.read_bytes()
        self.prepared.write_bytes(prepared_bytes+b'\n')
        try:
            probe=subprocess.run([sys.executable,'-I','-B','-c',isolated,
                                  str(ops/'R187_ORIGINAL_FORWARD_RECEIPT_READ.py'),str(root),pin(cfg.read_bytes())],
                                 capture_output=True,text=True,timeout=30)
            self.assertNotEqual(probe.returncode,0)
            self.assertEqual(probe.stderr.strip().splitlines()[-1],
                             'ValueError: return_replay_prepared_changed',probe.stderr)
        finally:
            self.prepared.write_bytes(prepared_bytes)
        with patch.object(replay,'fields',return_value=financial)as recalc:
            read=guest['read_rows'](root,[],pin(cfg.read_bytes()))
            self.assertEqual([x['digest']for x in read['rows']],[self.digest]);recalc.assert_called_once()
            wrong_origin=dict(selected,origin_trial_record_id='3'*64);wrong_origin.pop('registered_plan_sha256')
            side=root/'state/native_paper_selections'/(selected['selection_id']+'.json')
            side.write_bytes(P.core.canonical(wrong_origin))
            with self.assertRaisesRegex(ValueError,'SELECTED_REGISTERED_REPLAY_BINDING_CHANGED'):
                guest['read_rows'](root,[],pin(cfg.read_bytes()))
        with patch.object(replay,'fields',side_effect=ValueError('upstream_original_changed')), self.assertRaisesRegex(ValueError,'upstream_original_changed'):
            guest['read_rows'](root,[],pin(cfg.read_bytes()))
        cfg.write_bytes(json.dumps(dict(config,paper_shadow={'selection_id':pin(prereg)})).encode())
        with self.assertRaisesRegex(ValueError,'SELECTED_REGISTERED_PAPER_CONFIG_REQUIRED'):
            guest['paper_selection'](root,pin(cfg.read_bytes()))

    def test_host_selection_stage_resolver_and_tampering(self):
        view=H.selection_view(self.root,self.config_pin)
        self.assertEqual((view['package_sha256'],view['generated_return_replay_sha256']),
                         (self.digest,P.core.file_hash(self.replay)))
        receipt=self.stage()
        strategy=P.load_staged(receipt)
        self.assertEqual((strategy.timeframe, sorted(strategy._pairs)),('1h',self.pairs))
        self.assertFalse((self.state/self.digest/'control/shadow_ready.json').exists())
        self.assertEqual(P.read_loaded(self.state,run_id=self.run,package_sha256=self.digest,
            prepared_sha256=receipt['prepared_sha256'],public_config_sha256=receipt['public_config_sha256'])['paper_rule']['registered_rule']['pairs'],self.pairs)
        self.replay.write_bytes(self.replay.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'paper_return_replay'):
            H.selection_view(self.root,self.config_pin)
        with self.assertRaisesRegex(ValueError,'return_replay_changed'):
            self.stage()

    @unittest.skipUnless(os.environ.get('QF_TEST_FEE_PUBLISH') and os.environ.get('QF_TEST_FEE_READONLY')
                         and os.geteuid() == 0, 'requires root and separate writable/read-only fee mounts')
    def test_same_package_worker_root_gate_and_missing_tariff(self):
        from executor.account_native_root import NativeAccountRoot
        from executor.freqtrade_supervisor import collect_native
        from producer.nr_paper_custody import custody_tick
        from producer.nr_paper_runtime import prepare_native, confirm_native_load

        receipt = self.stage()
        self.root.chmod(0o755)
        writer = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['QF_TEST_FEE_PUBLISH'])))
        writer.chmod(0o755)
        spec = dict(directory=str(Path(os.environ['QF_TEST_FEE_READONLY'])/writer.name),owner_uid=os.getuid())
        params = dict(account_policy=self.account, simulation_wallet='500', source_commit='9'*40, worker_uid=1000,
                      worker_gid=1000, entry_sizing='VENUE_MINIMUM', paper_commission=spec)
        consumer, binding = prepare_native(receipt, **params)
        self.assertEqual(prepare_native(receipt, **params)[1], binding)
        policy = binding['paper_rule_commission']
        packet = dict(schema_version=1, original_sources=[], valid_until=policy['plan_valid_until'],
                      **{k:policy[k] for k in ('producer_id','account_scope','reader_source_commit')})
        now = datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
        for pair in self.pairs:
            raw = P.core.canonical(dict(symbol=pair.split('/')[0]+'USDT',makerCommissionRate='.0002',
                                        takerCommissionRate='.0004'))
            packet['original_sources'].append(dict(endpoint='/fapi/v1/commissionRate',received_at=now,
                 bytes=len(raw),sha256=P.core.digest(raw),body_base64=base64.b64encode(raw).decode()))

        base = self.state/self.digest
        log = self.enterContext((self.root/'worker.log').open('w+'))
        worker = subprocess.Popen([sys.executable,'-B','-m','tests.test_registered_return_paper_custody',
                                   'child'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True,
                                  user=1000,group=1000,extra_groups=[])
        def stop():
            worker.stdin.close()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)
            worker.stdout.close()
        self.addCleanup(stop)
        worker.stdin.write(json.dumps(receipt)+'\n')
        worker.stdin.flush()
        sel = self.enterContext(selectors.DefaultSelector())
        sel.register(worker.stdout,selectors.EVENT_READ)
        self.assertTrue(sel.select(30),'isolated TEST worker initialization timed out')
        line = worker.stdout.readline()
        if not line:
            log.seek(0)
            self.fail(log.read()[-4500:])
        self.assertEqual(json.loads(line),dict(pairs=self.pairs,timeframe='1h',uid=1000))
        loaded = confirm_native_load(consumer,binding,pid=worker.pid)
        self.assertEqual(loaded['paper_rule_sha256'],P.core.digest(binding['paper_rule']))
        self.assertEqual(loaded['paper_rule_commission_sha256'],P.core.digest(policy))
        root = NativeAccountRoot(consumer,binding,worker_uid=1000)
        def public_quotes(pairs):
            stamp = datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
            return {p:dict(mark='100',observed_at=stamp) for p in pairs}
        def poll():
            return custody_tick(consumer,binding,root,pid=worker.pid,exported=set(),quote_source=public_quotes)[0]

        ready = base/'control/shadow_ready.json'
        current = writer/'CURRENT.json'
        current.write_bytes(P.core.canonical(dict(packet,original_sources=packet['original_sources'][:-1])))
        poll()
        self.assertFalse(ready.exists())
        current.write_bytes(P.core.canonical(packet))
        report = poll()
        marker = json.loads(ready.read_bytes())
        self.assertEqual(marker['package_sha256'],self.digest)
        self.assertEqual(marker['prepared_sha256'],receipt['prepared_sha256'])
        self.assertEqual(marker['public_config_sha256'],receipt['public_config_sha256'])
        self.assertEqual(marker['control_sha256'],P.core.file_hash(base/'control/entry_gate.json'))
        self.assertEqual((ready.stat().st_uid, ready.stat().st_mode & 0o777),(0,0o444))
        self.assertEqual((report['reconciliation'],report['paper_process']['pid']),('PASS',worker.pid))
        original = collect_native(base/'state',binding)
        self.assertEqual((original['snapshot_sha256'],original['trades'],original['orders']),
                         (report['snapshot_sha256'],[],[]))
        print('REGISTERED_PAPER_CUSTODY', json.dumps(dict(
            root_uid=os.geteuid(), worker_uid=1000, pid=worker.pid, run_id=binding['run_id'],
            package=self.digest, prepared=receipt['prepared_sha256'], policy=P.core.digest(self.account),
            strategy=loaded['strategy_sha256'], rule=loaded['paper_rule_sha256'],
            tariff=loaded['paper_rule_commission_sha256'], control=marker['control_sha256'],
            snapshot=original['snapshot_sha256'], pairs=loaded['pairs'], trades=0, orders=0,
            missing_fee_blocked=True, engine=marker['engine'], reconciliation=report['reconciliation'])))


def child():
    from producer.nr_paper_runtime import native_worker
    from tests.test_nr_paper_process import PaperProcess

    receipt = json.loads(sys.stdin.readline())
    directory = Path(receipt['input_dir'])
    case = PaperProcess()
    case.now = datetime.now(timezone.utc)
    case.pairs, case.digest = receipt['pairs'], receipt['package_sha256']
    case.files = {'strategy.py':(directory/'strategies/strategy.py').read_bytes()}
    case.state_root = directory.parent.parent
    try:
        with native_worker(receipt) as binding, patch('socket.socket.connect',side_effect=AssertionError('network')):
            case.position_policy = lambda:binding['account_gate_scope']['account_policy']
            bot = case.make_bot(receipt)
            print(json.dumps(dict(pairs=sorted(bot.strategy._pairs),timeframe=bot.strategy.timeframe,
                                  uid=os.geteuid())),flush=True)
            sys.stdin.readline()
    finally:
        case.doCleanups()


if __name__ == '__main__' and sys.argv[1:] == ['child']:
    child()
