"""Finite same-mission settlement handoff, no research or allocation writes."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OUT = HUB / 'successor07-settlement-governance'
POLICY = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-07'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, value):
    with p.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    if OUT.exists():
        raise RuntimeError('existing_handoff_reconcile_before_resubmit')
    originals = []
    outcomes = []
    for name in ('001', '002'):
        dpath = POLICY / 'requests' / name / 'decision.json'
        d = json.loads(dpath.read_bytes())
        assert d['status'] == 'PROPOSAL_REJECTED'
        raw = Path(d['source_reference']['path'])
        assert raw.parent == ROOT / '03_evidence/inbox'
        assert sha(raw) == d['source_reference']['sha256']
        value = json.loads(raw.read_bytes())
        outcomes.append(dict(sequence=name, decision=d,
                             model_response=value['model_response'], usage=value['usage']))
        originals.extend((dpath, POLICY / 'requests' / name / 'request.json', raw))
    originals.extend((POLICY/'policy.json', POLICY/'publication.json',
                      HUB/'governance/decision.json', HUB/'governance/receiving.json',
                      HUB/'successor06-settlement-governance/decision.json',
                      HUB/'successor06-settlement-governance/receiving.json',
                      ROOT/'10_scripts/deterministic_hypothesis_dsl.py',
                      ROOT/'10_scripts/research_proposal_interface.py',
                      HUB/'successor-r8/shadow04/frozen-manifest.json'))
    OUT.mkdir()
    save(OUT/'source-snapshot.json', {
        'utc': datetime.now(timezone.utc).isoformat(),
        'scope': '07_two_actual_proposals_only_not_economic_outcomes',
        'raw_sources': [dict(path=str(p), sha256=sha(p)) for p in originals],
        'outcomes': outcomes,
        'economic_runs': 0, 'native_model_requests': 2,
        'reported_tokens': sum(x['usage']['total_tokens'] for x in outcomes)})
    save(OUT/'delegation.json', {
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
        'purpose': 'Original Hermes W5 operational settlement and scoped next-decision consumption',
        'authority': 'Current Owner G1G2 continuation; existing bounded governance terms remain binding',
        'no_automatic_allocation_or_research': True,
        'native_permission_changed': False,
        'source_snapshot_sha256': sha(OUT/'source-snapshot.json')})
    request = OUT/'request.txt'
    request.write_text('''Hermes，原Mission/G1G2的运营结清接棒，不是新的总审，不是让Builder自签，也不是自动发新票。原Owner本轮继续授权工程和研究治理；可用资源仍须按原件证明，不能因为有key或剩余经济槽就自动增加模型调用。沿原注册provider/model和权限。工具最多12轮、运行240秒；把确定性筛选交程序，不整读全库或重复控制图。先留receiving，再读本次有界source-snapshot及必要原件，最后留decision；退出码不能代替消费。

R8四文件已正式独验接受并Registry消费。冻结manifest dbe69d7a1ca35f2bcadba3dc469292579f95201184e87cc2b6fe4661716d3d58；消费event cf6829786b687c9af96d41334dd5787d8b04c0cf974d8bada31ea312829a57d1。不要重审未变化代码。有限07已由原CAS路径登记，原维护锁21:58释放。自然调度完成07两次提案领取、模型返回和处置，当前无在途经济任务，不是结果传输失败。

真实07-001返回67ce8880fa8432c051cc778125c14532d514d9c2d89c00cbed23176cd80293cc，8,988 token；07-002返回191ca11c7b262d544223010496b59dc341e27b6de3064ffa60f579f6dc94c31d，8,840 token。原件通过source-snapshot可定位。两次都PROPOSAL_REJECTED，分别declared_features_not_executed:basis_mean和basis_mean,basis_std；这不是经济亏损、zero-trade或整个机制族证伪。06/07旧票与所有费用必须保持，经济执行0不能换取第三次模型请求。

需要独立判断的问题：R8有界接口已能合法传入资料并严格拒绝，仍未把proposal转成经济执行。两次原叙述称lagged futures/mark basis，第二次原执行图实际为close*mark，文字还称product standing in for ratio；这不能被当成真实价差。unused统计节点又只是同类坏提案的第一项机器诊断。不能仅删unused节点或允许该结果通过。现有DSL当前只支持abs/clip/difference/log/multiply/pct_change/rolling_mean/std/z；没有显式feature subtraction/division。它是否真实妨碍本次选择，还是可以在已有算子中选择有VOI而非basis的研究，需要基于原任务约束判断。不要假定所有研究空间已耗尽。不要改旧输出、重放到赚钱、读protected outcome或降低成本。

请消费本次结清，并给唯一有理由的下一运营决定：区分(1)模型遵约/选题质量，(2)可表达数学边界，(3)初始材料与历史先验锚定，(4)上级资源与接续实现。比较复用当前可表达范围、明确版本化补齐真正缺算子、或带精确条件的局部等待；不要求固定basis/flow或为某提案特设新算子。不在这次治理运行中生成新的研究提案或调用Research Provider，不派发、不写活policy、不直接改生产。若工程前置需要Main处理，给准确差异、正式接收者和验证条件；若已有适用后继资源，按现有有效上级条款作有界决定并绑定数量、时间、消耗、有效期、起效前置与接收者；若授权确实不足，给所查原件/准确数额和期限，不把实现欠账笼统写成Owner未批准。

原注册消费者仍固定07身份，不能把任何新decision.json存在写成已登记。请说明可机读的后继授权与consumer差距；Main将处理本批合格工程，而不是要求Owner搬每一跳。不得自建第二调度器/账本，不复活过期票，不将原一次W5允许解释为无限滚动预算。

写中文receiving.json和decision.json到本目录，绑定你本次session、原件hash、实际结清及作用范围、剩余资源依据、选择/反证、action owner、next_consumer、机器可判的wake条件。不要只写健康无任务。不得输出工程自验或经济晋级。允许精确待工程/待外部状态。无QQ/外发、无秘密、无02写入、无全库复制。Main提供的诊断仅候选，允许反驳；不同结论必须引用原始执行数学。业务时区Asia/Shanghai，原UTC保留。
''', encoding='utf-8')
    old = HUB/'successor06-settlement-governance'
    args = json.loads((old/'invocation.json').read_bytes())['args']
    unit = 'qf-successor07-settlement-20260929'
    for i, value in enumerate(args):
        value = value.replace(str(old), str(OUT)).replace('qf-successor06-settlement-20260928', unit)
        if value.startswith('--property=ReadWritePaths='):
            value = '--property=ReadWritePaths='+str(OUT)+' '+str(ROOT/'09_configs/hermes')
        args[i] = value
    replacements = {'--run-id': 'successor07-settlement-20260929',
                    '--attempt-id': 'natural-two-rejections-handoff',
                    '--authorization-ref': 'delegation-sha256:'+sha(OUT/'delegation.json'),
                    '--timeout': '270', '--max-turns': '12', '--run-budget': '240',
                    '--query-file': str(request)}
    for key, value in replacements.items():
        args[args.index(key)+1] = value
    save(OUT/'invocation.json', dict(args=args, request_sha256=sha(request),
                                    native_permission_changed=False))
    result = subprocess.run(args, capture_output=True, text=True, timeout=20)
    receipt = dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr,
                   meaning='Submission only, not decision, registration or acceptance')
    save(OUT/'submission.json', receipt)
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
