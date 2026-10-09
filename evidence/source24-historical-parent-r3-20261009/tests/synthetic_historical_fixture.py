"""Fixture extracted unchanged from fixed r1 tests; synthetic only."""
import copy
from pathlib import Path
import types
import research_development_supply as supply
import research_material_projection as projection


class Fixture:
    def __init__(self,root):
        self.root=root
        self.params={'semantic_lineage_sha256':'c'*64,'parent_lineage':'d'*64,
            'strategy_class':'SyntheticParent','strategy_file_sha256':'e'*64,
            'candidate_id':'synthetic-parent','cost_model':{'fee_per_side':0.0005,
                'slippage_per_side':0.0005,'funding':'native_actual_settlements_signed'}}
        self.task={'task_id':'SYNTHETIC-task','params':self.params}
        self.taskref=self.put('11_packages/research_programs/history/task.json',self.task)
        self.contract={'economic_mechanism':'SYNTHETIC fixture prior only',
                       'fresh_reason':'explicitly synthetic fixture; never a grant'}
        self.contractref=self.put('11_packages/research_programs/history/contract.json',self.contract)
        self.parent={'program_id':'SYNTHETIC-history','trials':[{'trial_id':'SYNTHETIC-trial',
            'task_payload_path':self.taskref['path'],'task_payload_sha256':self.taskref['sha256'],
            'strategy_contract_path':self.contractref['path'],
            'strategy_contract_sha256':self.contractref['sha256']}]}
        self.parentref=self.put('11_packages/research_programs/history/program.json',self.parent)
        self.latest={'program_id':'SYNTHETIC-latest-reviewed','trials':[]}
        self.latestref=self.put('11_packages/research_programs/latest/program.json',self.latest)
        self.evref=self.put('03_evidence/inbox/SYNTHETIC-evidence.json',{'synthetic':True})
        self.evidence={'SYNTHETIC-trial':{**self.evref,'path':str(root/self.evref['path']),
            'kernel_commit_seq':12,'evidence_id':'SYNTHETIC-evidence',
            'development_interpretation':{'classification':'DEVELOPMENT_ONLY_SYNTHETIC',
                'cashflow':{'count':242,'totals':{'fees':10.0,'funding_pnl':-2.0,'stress_net':-4.0}}}}}
        self.selection={'status':next(iter(supply.QUIESCENT))}
        self.registry={'programs':[{**self.latestref,'enabled':True},{**self.parentref,'enabled':False}]}
        self.put(str(supply.REGISTRY),self.registry)
        self.descriptor={'schema_version':supply.HISTORICAL_PARENT,'policy_id':'SYNTHETIC-policy',
            'target_sequence':2,'latest_predecessor':self.latestref,'parent_program':self.parentref,
            'parent_trial':'SYNTHETIC-trial','parent_task':self.taskref,'parent_evidence':self.evref,
            'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim','claim_commit_seq':11,
            'evidence_id':'SYNTHETIC-evidence','evidence_commit_seq':12,
            'semantic_lineage_sha256':'c'*64,'sample_class':supply.SAMPLE,
            'experiment_kind':'MECHANISM_IMPROVEMENT','cashflow_count':242}
        self.policy={'policy_id':'SYNTHETIC-policy','sample_class':supply.SAMPLE,
            'budget':{'max_economic_executions':0,'max_proposals':2,'max_model_seconds':240},
            'worker_version':'1.1.23.132','worker_identity':{'version':'1.1.23.132'},
            'research_profile':{'policy':{'max_requests':1,'max_tokens':8192,'timeout_seconds':240,
                                        'tools':[],'retries':0}},
            'asset':'BTC/USDT:USDT','not_before':'2026-10-09T00:00:00Z'}
        self.refresh()
        self.rounds=[{'decision':{'status':'EXECUTION_FAILURE','reason':'SYNTHETIC retained failure'}}]
        self.controller=types.ModuleType('research_program_controller')
        self.controller.program_runtime=self.runtime
        self.controller.canonical_program_rows=self.rows
        self.review=types.ModuleType('research_program_review')
        self.review.reviewed_context=lambda *args:({'covered_trials':[]},{'sha256':'f'*64})

    def put(self,path,value):
        raw=supply.encoded(value);p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        return {'path':path,'sha256':supply.sha(raw)}

    def refresh(self):
        self.policy['historical_parent_selection']=self.put('11_packages/research_supply/new/historical-parent.json',self.descriptor)

    def runtime(self,program,root):
        return self.selection,copy.deepcopy(self.evidence if program['program_id']==self.parent['program_id'] else {})

    def rows(self,program,root):
        return ([{'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim','_v8_commit_seq':11}],
            [{'task_id':'SYNTHETIC-task','evidence_id':'SYNTHETIC-evidence','kernel_commit_seq':12,
              'producer_attestation':{'attestation_status':'VERIFIED','runtime_identity_match':True,
                 'authenticated_scope':'node_bound','conflicts':False,
                 'lineage':{'task_id':'SYNTHETIC-task','claim_id':'SYNTHETIC-claim'}}}])

    def context(self):
        return supply.selected_compact_context(self.latest,self.selection,{},self.rounds,
            self.root,self.policy,self.registry,2)

    def material(self,context):
        context=copy.deepcopy(context)
        authority={'path':'synthetic-owner-only.json','sha256':'0'*64}
        self.policy['mission_source']=authority
        rows=[[1700000000000+i*3600000,100,102,99,101,1] for i in range(48)]
        parent={'strategy_class':self.params['strategy_class'],'source_sha256':self.params['strategy_file_sha256'],
            'template_candidate_id':self.params['candidate_id'],'lineage':self.params['parent_lineage'],
            'cost_model':self.params['cost_model'],'informative_pairs':[],
            'excerpts':[{'semantic_ast':'SYNTHETIC AST only','code':'return dataframe','method':'populate_indicators'}]}
        p={'contract':projection.FEATURE_CONTRACT,'authority_reference':authority,'sample_class':supply.SAMPLE,
            'market':{'pair':self.policy['asset'],'timeframe':'1h','research_timerange':'20260901-20261001',
                      'market_type':'futures','exchange':'binance'},
            'time_semantics':{'fill':'forbidden'},'selector':{'bars':48},
            'ohlcv':{'columns':['timestamp_ms','open','high','low','close','volume'],'rows':rows},
            'parent':parent,'feature_scope':{'candle':['open','high','low','close','volume'],
                'informative':['mark_close'],'sidecars':[],'informative_pairs':[],
                'native_mark_and_funding':'mark_explicitly_declared_closed_bar_features_funding_retained_cost_events_only'},
            'feature_materials':[{'binding':{'kind':'informative','component':'mark','pair':self.policy['asset'],
                'timeframe':'1h','candle_type':'mark','columns':['close']},
                'columns':['timestamp_ms','mark_close'],'rows':[[r[0],r[4]] for r in rows],
                'time_semantics':{'fill':'forbidden'},'sample_class':supply.SAMPLE}]}
        p['material_fingerprint']=projection.material_fingerprint(p)
        pref={'path':'synthetic-projection.json','sha256':projection.sha(projection.encoded(p))}
        context['material_projection']=p
        context['material_initial']={'schema_version':'research_supply_initial_material_v1',
            'descriptor_reference':{'path':'synthetic-initial.json','sha256':'1'*64},
            'projection_reference':pref,'authority_reference':authority,
            'material_fingerprint':p['material_fingerprint'],'material_role':'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
        return context
