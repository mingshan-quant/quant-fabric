"""Scoped same-mission operational correction, no allocation/dispatch writes."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OLD = HUB / 'successor07-settlement-governance'
OUT = HUB / 'material-contract-r9/governance-correction'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    if OUT.exists():
        raise RuntimeError('existing_receipt_reconcile_do_not_resubmit')
    candidate = HUB/'material-contract-r9/candidate-r1'
    sources = [OLD/'decision.json', OLD/'receiving.json', OLD/'wrapper.stdout',
               candidate/'qualification.stdout',
               candidate/'qualify_material_r9.py', candidate/'research_material_contract.py',
               ROOT/'11_packages/research_supply/economic-loop-c01-governed-successor-07/policy.json',
               ROOT/'11_packages/research_supply/economic-loop-c01-governed-successor-07/initial-material.json']
    result = json.loads((candidate/'qualification.stdout').read_bytes())
    assert result['status'] == 'BUILDER_QUALIFIED_NOT_ACCEPTED'
    assert result['protected_before'] == result['protected_after']
    assert result['coverage']['verified_archive_coverage']['research_bars'] == 9744
    OUT.mkdir()
    save(OUT/'source-index.json', {'at_utc': datetime.now(timezone.utc).isoformat(),
        'sources': [{'path': str(p), 'sha256': sha(p), 'bytes': p.stat().st_size} for p in sources],
        'scope': 'Source-backed correction and operational receiving only; not final engineering acceptance'})
    save(OUT/'delegation.json', {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
        'authority': 'Current Owner same-mission continuation and repair coordination',
        'no_new_research_calls': True, 'no_policy_or_registry_writes': True,
        'scope': 'Consume material clarification and determine exact remaining allocation conditions',
        'source_index_sha256': sha(OUT/'source-index.json')})
    text = '''Hermes，同一07结清的窄范围纠正与真实接收，不是总审，不重跑旧研究，不新签工程通过。Main提供候选事实，你独立复核必要原件并允许反驳。保持原provider/model/native权限。限定8轮、180秒，禁止整库搜索和重复30KB裁决；确定性取数用程序，全文仍在source-index可访问。先一次读取source-index并核hash，再仅处理下面两项，写一份不超过6000字节的correction.json和简短final，不重写旧decision/receiving，不复制大库、不外发、不写02、不修改活policy/Registry。

1. 上次session20260929_004137_ff1955原生退出1，但decision真实落盘：e523138ac5e28acd3a57a41eb34722b1c562115cd04bec52801c398ddeef7fed。原句ER-2用可见48bar去限制执行90窗/240预热是待纠正Claim，不是Owner门。原07冻结bundle与来源完整、并非只有48行；Main已在Hub实际调用未修改的verify_initial_context，通过hash/每行时间网格，验证9744研究bar+240预热，共9984成员行；模型预览仍48行。qualification.stdout含完整source refs、两请求新旧重建、原拒绝保留、源码、传输与资源数据；2.39秒、峰值36380KiB、只暂复制551099B，未改任何07输入。请用现行10_scripts/research_development_material_reopen.py从07 policy和requests/002/request.json.context独立复核必要原件，不用Builder status字串替代。不能把历史归档可用性推成所有as-of修订已证明、独立OOS或经济优势。原两拒绝/17828token/0经济保持；不能删unused节点或把close*mark当ratio。候选research_material_contract.py仅显式原9算子数学及源绑定coverage/传输，尚未接入supply、不构成生产/独验通过，也未补divide或扩大数据曝光。独立代码审查另行进行。

2. 原07不得第三次调用/退款/经济槽折抵，维持。你上次依据无08文件判无后继授权，需分清：无登记对象 vs 原Owner当前G1G2持续委托可办理新有限分配。原r48 parent numeric envelope已过期，不能自动续旧帽；可用key也不是额度。只读07实际authority引用及原successor06结清decision里的W5/single_child_scope，核本次新委托的可适用依据。若有明确合法资源路径，给新有限决定所需的准确条款/数量/期限/起效前置/原消费者，不在本会话登记或激活；若尚无可证明上级数字总帽，列精确缺项及已查原件，不用“没有08文件”代替根因。本次Main没有要求补票、改变模型或制造第三次Research Provider调用。

correction.json须含：本次真实session；被纠正旧decision的path/hash；独立读到的来源path/hash；ER2 KEEP/REVISE/REJECT及理由；verified execution history vs visible preview；07消耗与约束；新分配究竟缺工程、治理决定或外部上级数字的精确区分；实际next_consumer及可机判wake条件；not_acceptance=true、economic_delta=0。不要再称纯模型遵约为已修/最终通过；不要要求证明九算子所有假说都无VOI才允许任何扩展，那不是Owner标准。未能核实的结论留unknown。写完立即返回实际路径/hash和剩余条件，避免把工具轮数都花在重复读原件。
'''
    (OUT/'request.txt').write_text(text, encoding='utf-8')
    args = json.loads((OLD/'invocation.json').read_bytes())['args']
    unit = 'qf-material-correction-r9-20260929'
    for i, arg in enumerate(args):
        arg = arg.replace(str(OLD), str(OUT)).replace('qf-successor07-settlement-20260929', unit)
        if arg.startswith('--property=ReadWritePaths='):
            arg = '--property=ReadWritePaths='+str(OUT)+' '+str(ROOT/'09_configs/hermes')
        if arg.startswith('--property=RuntimeMaxSec='):
            arg = '--property=RuntimeMaxSec=240'
        args[i] = arg
    for key, value in {'--run-id': 'material-correction-r9-20260929',
                       '--attempt-id': 'real-source-coverage-correction',
                       '--authorization-ref': 'delegation-sha256:'+sha(OUT/'delegation.json'),
                       '--timeout': '210', '--max-turns': '8', '--run-budget': '180',
                       '--query-file': str(OUT/'request.txt')}.items():
        args[args.index(key)+1] = value
    save(OUT/'invocation.json', {'args': args, 'request_sha256': sha(OUT/'request.txt'),
                                'native_permission_changed': False})
    process = subprocess.run(args, capture_output=True, text=True, timeout=20)
    submission = {'returncode': process.returncode, 'stdout': process.stdout,
                  'stderr': process.stderr, 'meaning': 'submission only, not correction or acceptance'}
    save(OUT/'submission.json', submission)
    print(json.dumps(submission))


if __name__ == '__main__':
    main()
