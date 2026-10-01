import ast
import copy
import hashlib
import json
from pathlib import Path
import unittest
import candidate_compact_context as candidate

H=Path(__file__).parent
RAW=json.loads((H/'raw-recomputation.json').read_bytes())
SOURCES=json.loads((H/'sources-fresh.json').read_bytes())
FILES=RAW['sources']


def checked(root,ref):
    name=str(root/ref['path']);record=FILES[name]
    if hashlib.sha256(record['text'].encode()).hexdigest()!=ref['sha256']:
        raise ValueError('reference_hash')
    return name


def load(name):return json.loads(FILES[name]['text'])


candidate.load=load;candidate.checked=checked;candidate.FEEDBACK_PROJECTION='development_feedback_projection_v1'
text=SOURCES['files']['/opt/quant-fabric/10_scripts/research_development_supply.py']['text']
tree=ast.parse(text);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='compact_context')
oldspace={'ROOT':Path('/opt/quant-fabric'),'load':load,'checked':checked,'FEEDBACK_PROJECTION':'development_feedback_projection_v1'}
exec(compile(ast.Module(body=[fn],type_ignores=[]),'actual-frozen-old-function','exec'),oldspace)


def inputs(child):
    path=f'/opt/quant-fabric/11_packages/research_programs/economic-loop-c01-governed-r9-child-{child}-run-01/program.json'
    program=load(path);cash=RAW['children'][child]['cashflow']
    ev={'trial':{'path':RAW['children'][child]['capsule_path'],
       'sha256':RAW['children'][child]['capsule_sha256'],
       'development_interpretation':{'classification':'DEVELOPMENT_VALID_CASHFLOW',
           'cashflow':{'status':'VALID','count':cash['count']['emitted'],'totals':cash['totals'],
                       'contract_sha256':cash['contract_sha256']}}}}
    return program,{'status':'BUDGET_COMPLETE'},ev,[],Path('/opt/quant-fabric')


class FeedbackTests(unittest.TestCase):
    def test_all_legacy_scalars_preserved(self):
        for child in ['01','02','03']:
            args=inputs(child);old=oldspace['compact_context'](*args);new=candidate.compact_context(*args)
            reduced=copy.deepcopy(new)
            for row in reduced['development_results']:
                row.pop('metric_semantics');row['cashflow'].pop('native_profit_abs')
            self.assertEqual(old,reduced)
            m=new['development_results'][0]['metric_semantics']
            self.assertEqual(m['currency'],'USDT')
            self.assertEqual(m['sample_class'],'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS')
            self.assertEqual(m['cost_policy']['slippage']['open_rate'],'0.0005')

    def test_replay_identical(self):
        args=inputs('02');self.assertEqual(candidate.compact_context(*args),candidate.compact_context(*args))

    def test_reference_mutation_fails(self):
        args=list(inputs('03'));args[0]=copy.deepcopy(args[0]);args[0]['trials'][0]['task_payload_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'reference_hash'):candidate.compact_context(*args)

    def test_no_economic_parent_stays_rejected(self):
        args=list(inputs('01'));args[2]={}
        with self.assertRaisesRegex(ValueError,'no_consumed'):candidate.compact_context(*args)

    def test_no_write_import_or_io_added(self):
        t=ast.parse((H/'candidate_compact_context.py').read_text())
        names={n.id for n in ast.walk(t) if isinstance(n,ast.Name)}
        self.assertFalse(names & {'open','exec','eval','subprocess','requests','run','stage_files'})


if __name__=='__main__':unittest.main()
