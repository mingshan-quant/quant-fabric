"""Same-contract correction; final native output is the artifact, no dispatch."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import socket
import subprocess

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
OLD = HUB / 'material-contract-r9/finite-decision-continuation'
OUT = HUB / 'material-contract-r9/semantic-closure'


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def main():
    assert socket.gethostname() == 'cloud-hub-01' and not OUT.exists()
    policy_path = ROOT / '11_packages/research_supply/economic-loop-c01-governed-successor-07/policy.json'
    policy = json.loads(policy_path.read_bytes())
    parent = policy['operational_allocation']['predecessor_envelope']
    sources = {
        OLD / 'decision.json': 'c6ed5ffe2b34e51579e4fd6a450c5bd4677bf75231bedaee1803e745ed995af0',
        policy_path: '7b50c3dc83e1cb8ff8ac1425a2e27a5696f664e9f0d36cc0ec43a9e3c7f379bc',
        ROOT / parent['path']: parent['sha256'],
        HUB / 'successor06-settlement-governance/decision.json': 'cf07bcb5ad2315d3ef179bc683a043c1d35511f9bf12f6c2366682c834db99f2',
        HUB / 'material-contract-r9/finite-intake-r1/owner-mission.txt': '24313cdf16735d026d874fb694dd4eb1b8116189160d07c6112507a2e32bb236',
    }
    rows = []
    for path, pin in sources.items():
        raw = path.read_bytes()
        assert path.resolve() == path and hashlib.sha256(raw).hexdigest() == pin
        rows.append({'path': str(path), 'sha256': pin, 'bytes': len(raw)})
    old_parent = json.loads((ROOT / parent['path']).read_bytes())
    OUT.mkdir()
    save(OUT / 'intake.json', {'at_utc': datetime.now(timezone.utc).isoformat(), 'sources': rows,
        'parent_identity': old_parent['delegation_id'], 'parent_expires_at': old_parent['expires_at'],
        'claims_to_independently_check': [
            'P1 cannot make one unversioned file equal two hashes. Preserve frozen07 with its old version; qualify new version separately.',
            'P5 binds expired r10 predecessor, but existing successor07 is independently allocated standalone, not a refund/renewal of r10.',
            '6000B was a preference, not an Owner or registration condition. Do not rewrite the old decision merely to shorten it.'],
        'production_r9_deployed': False, 'new_resource_registered': False, 'economic_delta': 0})
    request = f'''Hermes，原Mission同合同返修，只裁定上一原生会话的三个具体前置，不是总审、资源激活或工程接受。旧会话保持停止，原件不改。
请用terminal一次读取 {OUT / 'intake.json'}，按其中5条绝对路径核hash并读取所需原文。07已给出准确predecessor_envelope，不用find/search/遍历child目录。原件仍可按需核查。
核三项：P1同一源码路径不能同时等于冻结07与新R9哈希；P5准确r10原件已过期，独立继任不能误当其剩余额度；Main“尽量6000B”不是Owner硬门，不必为压缩重写原件。你可以据原文反驳以上发现，不能照抄。
你的输出是对 c6ed5ffe2b34e51579e4fd6a450c5bd4677bf75231bedaee1803e745ed995af0 的追加语义纠正，不修改或签署旧decision。确认/修订/拒绝各finding，给替代条件、未证资源与准确下一消费者。旧07已耗2票17828tokens、经济0，不退款。可保留或撤回上一条件性内容，但本轮不创建新数量、不注册08、不发研究、不签工程通过。
特别区分“另一个当前有效资源基础尚未证明”与“现Owner完全没有授权”。如果仍需另一原件，说明哪一个ID/path/hash已知或未定位，不再指向已过期r10或等待被生成的08登记。不凭key余额当额度。
这次不要创建decision/receiving文件，不为排版循环工具。直接用最后一次原生回复输出一个JSON对象（可含中文），字段为 schema, supersedes, findings, corrected_preconditions, allocation_effect, resource_gap, receiver, next_action, economic_delta, not_engineering_acceptance。原生捕获器原样持久化并绑定session/退出码；工具返回0不冒充完成。必要验证做完即给最终JSON，最多10轮/240秒；6000B仅简洁偏好，不是有效性门。禁止改生产/Registry/02、外发或代审批。'''
    (OUT / 'request.txt').write_text(request)
    args = json.loads((OLD / 'invocation.json').read_bytes())['args']
    unit = 'qf-semantic-closure-r9-20260929'
    for i, value in enumerate(args):
        value = value.replace(str(OLD), str(OUT)).replace('qf-finite-decision-r9-20260929', unit)
        if value.startswith('--property=RuntimeMaxSec='):
            value = '--property=RuntimeMaxSec=320'
        args[i] = value
    changes = {'--run-id': 'semantic-closure-r9-20260929', '--attempt-id': 'three-specific-preconditions',
        '--authorization-ref': 'intake-sha256:' + hashlib.sha256((OUT / 'intake.json').read_bytes()).hexdigest(),
        '--timeout': '280', '--max-turns': '10', '--run-budget': '240',
        '--query-file': str(OUT / 'request.txt')}
    for key, value in changes.items():
        args[args.index(key) + 1] = value
    save(OUT / 'invocation.json', {'args': args, 'method': 'native final JSON; no model artifact writes; exact sources'})
    proc = subprocess.run(args, capture_output=True, text=True, timeout=20)
    result = {'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr,
              'meaning': 'submission only, never acceptance or registration'}
    save(OUT / 'submission.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
