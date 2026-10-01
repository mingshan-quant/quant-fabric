"""One bounded native decision continuation with exact source paths, no dispatch."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
HERE = Path(__file__).resolve().parent
OLD = HUB / 'material-contract-r9/governance-correction'
OUT = HUB / 'material-contract-r9/finite-decision-continuation'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert not OUT.exists(), 'reconcile_existing_not_resubmit'
    pins = {
        HERE / 'owner-mission.txt': '24313cdf16735d026d874fb694dd4eb1b8116189160d07c6112507a2e32bb236',
        HUB / 'governance/decision.json': '3c17eb98e2ab8bdab32221a29096816092b7f9a0fa70ebc89dbbe29df68f7132',
        HUB / 'successor06-settlement-governance/decision.json': 'cf07bcb5ad2315d3ef179bc683a043c1d35511f9bf12f6c2366682c834db99f2',
        HUB / 'successor07-settlement-governance/decision.json': 'e523138ac5e28acd3a57a41eb34722b1c562115cd04bec52801c398ddeef7fed',
        OLD / 'correction.json': '7567315244bdc1e44df48d39ed25166c94142d498880dec97a79e253f7211010',
        ROOT / '10_scripts/research_development_operational_allocation.py': '8873e7a591f1bbb2bffcc03d8720057966402e1a0cd5dabb9e7a39a8f3fd8436',
    }
    rows = []
    for path, expected in pins.items():
        assert path.is_file() and path.resolve() == path and sha(path) == expected, str(path)
        lines = path.read_text().splitlines()
        terms = ('single_child_scope', 'S5:', 'W5:', 'registration', 'max_children',
                 'further', 'successor_allocation_proposal', 'produce exactly one',
                 '当前', '资源', '新分配', 'PROVEN MISSING', 'envelope_id',
                 '07 package', 'no successor-08', 'not os.path', 'policy.json')
        selected = [{'line': i+1, 'text': line} for i, line in enumerate(lines)
                    if any(term in line for term in terms)]
        rows.append({'path': str(path), 'sha256': expected, 'bytes': path.stat().st_size,
                     'selected_original_lines_not_whole_source': selected[:35],
                     'full_source_available': True, 'selected_total': len(selected)})
    OUT.mkdir()
    intake = {'schema': 'exact_source_governance_intake_v1',
              'at_utc': datetime.now(timezone.utc).isoformat(), 'source_rows': rows,
              'research_calls_requested': 0, 'research_registration_permitted_here': False,
              'frozen07_consumption': {'proposal_calls': 2, 'wire_tokens': 17828,
                                       'economic_executions': 0, 'refund_allowed': False},
              'implementation_gap': 'R9 source-bound material contract qualified in isolation; consumer candidate not deployed. Same-root overwrite invalidates frozen07 source pin. No new policy exists.',
              'new_allocation_status': 'must be decided by original Hermes governance; not prescribed or auto-approved by this intake'}
    save(OUT / 'intake.json', intake)
    save(OUT / 'delegation.json', {'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
        'scope': 'same-contract operational resource decision, not acceptance, registration or dispatch',
        'owner_source_sha256': pins[HERE / 'owner-mission.txt'],
        'intake_sha256': sha(OUT / 'intake.json'), 'native_permission_changed': False})
    text = f'''Hermes，同一Mission的07结清后资源裁定返修，不是总审、不重跑研究、不签工程通过。你是原治理角色，可反驳Builder。旧会话保持停止。本调用只允许在{OUT}写新的decision.json与receiving.json，禁止修改旧记录、policy、Registry、02或外发。

已定位上次超时：开头全项目search_files耗约108秒。当前工作目录不是报告目录。不要再次发现文件或搜hash；全部绝对路径已给出。第一步用terminal一次读取{OUT / 'intake.json'}，并用Python hashlib逐项核source_rows原件hash。intake含精确原文切片，完整来源仍可按同一绝对path按需读取；不要用ls/find/rg遍历整个项目。当前仅开放terminal工具集以避免重复search_files；这不关闭或绕过原生许可。需要不可得原件就列那一个path，别猜、别全库搜。

只解决本项：[P1候选] 你上一correction要求先有successor08已注册数值对象才允许进一步有限决定。原R8 decision L120要求先固定CONTENT再registration；L165 single_child_scope和L231 S5要求07耗尽后形成一次去重有限决定、no generic Owner reroute。原登记代码L322还要求新intent/policy不存在，再由决定生成注册产物。无08不能同时被当作外部数值缺失的证明。请基于原文独立裁定，不照抄Main。

数值事实：旧r48帽已过期；07的两次proposal已耗尽，17828token、经济0；不可复制07的2/1/2400/144h当作08授权、不可退款或经济槽抵第三票。当前Owner G1G2原文是合法新委托但不是无限预算。未证项目级总帽应写未证，不能仅凭无08注册或可用key推断。

本轮必须给一个可消费的、有根据的有限治理终态：
- 若你据现行授权与实际资源可依法选择新有限内容，形成条件性新决定，自己说明选定数量/期限/计账依据和停止条件；材料一致部署、适用独验、旧07结清、去重仍是registration/activation前置。此会话不得注册激活。
- 若不能作正向分配，给准确的资源/证据缺项及适用上级条款。若要求先有另外的既存上级数值原件，给它的真实ID/绝对path/hash或明确尚未定位；不得重新把待产出的08注册当作它。对旧“PROVEN MISSING BINDING INPUT”是否撤回明确表态。不要强迫Owner重授权本已允许的普通修复。

decision/receiving各尽量不超过6000字节；真session由原生流绑定，不填假session或占位时间。写前用Python datetime一次取UTC/BJT，可同时sha核对。即使无正向分配也要给实际接收者、具体可机判唤醒条件和唯一下一动作。不要重复旧30KB全部裁决、不要变相总审。研究结果和工程接受不在本次范围，economic_delta=0，not_engineering_acceptance=true。文件完成后直接给最终文本，别再为修饰内容消耗余下轮数。停止条件300秒/6轮；原生完整终态与文件落盘分别留证。'''
    (OUT / 'request.txt').write_text(text, encoding='utf-8')
    args = json.loads((OLD / 'invocation.json').read_bytes())['args']
    unit = 'qf-finite-decision-r9-20260929'
    for i, value in enumerate(args):
        value = value.replace(str(OLD), str(OUT)).replace('qf-material-correction-r9-20260929', unit)
        if value.startswith('--property=RuntimeMaxSec='):
            value = '--property=RuntimeMaxSec=370'
        args[i] = value
    changes = {'--run-id': 'finite-decision-r9-20260929', '--attempt-id': 'exact-paths-p1-correction',
        '--authorization-ref': 'delegation-sha256:' + sha(OUT / 'delegation.json'),
        '--timeout': '340', '--max-turns': '6', '--run-budget': '300',
        '--toolsets': 'terminal', '--query-file': str(OUT / 'request.txt')}
    for key, value in changes.items():
        args[args.index(key) + 1] = value
    save(OUT / 'invocation.json', {'args': args, 'request_sha256': sha(OUT / 'request.txt'),
        'changed_method': 'absolute indexed sources; no search_files; one issue; scoped terminal only'})
    proc = subprocess.run(args, capture_output=True, text=True, timeout=20)
    result = {'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr,
              'meaning': 'submission only, not native success or allocation'}
    save(OUT / 'submission.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
