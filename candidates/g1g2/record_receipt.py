"""Record this authorized batch without mutating Hub or historic deliveries."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SESSION = Path('/Users/dengmingshan/.codex/sessions/2026/05/20/rollout-2026-05-20T00-09-26-019e40ff-ce83-7791-9a83-5768cfa08586.jsonl')


def preserve(path, body):
    if path.exists():
        if path.read_bytes() != body:
            raise ValueError('immutable record conflict: ' + str(path))
    else:
        path.write_bytes(body)


def main():
    with SESSION.open('rb') as stream:
        stream.seek(0, 2)
        stream.seek(max(0, stream.tell() - 16_000_000))
        lines = stream.read().splitlines()
    mission = context = None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        payload = entry.get('payload', {})
        if context is None and entry.get('type') == 'turn_context':
            context = {k: payload.get(k) for k in ('turn_id', 'model', 'effort')}
        if entry.get('type') == 'response_item' and payload.get('role') == 'user':
            texts = [item.get('text', '') for item in payload.get('content', []) if isinstance(item, dict)]
            for text in texts:
                if text.startswith('分布式量化协作组｜G1/G2合并工程跃迁 Mission'):
                    mission = text
        if mission and context:
            break
    if not mission or not context:
        raise ValueError('exact current user request or observed turn context not found')
    preserve(ROOT/'inputs/owner-mission.txt', mission.encode())
    files = {str(p.relative_to(ROOT)): {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
             for p in sorted((ROOT/'inputs').iterdir()) if p.is_file()}
    assert files['inputs/sop.md']['sha256'] == '0182892f5f7d9c8591ef8716a6d0cc0565c863fdb118dae54f44d64ff82d2246'
    receipt = {
        'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909', 'batch': 'g1g2-ascent-20260926',
        'received_at_utc': datetime.now(timezone.utc).isoformat(), 'business_timezone': 'Asia/Shanghai',
        'source': 'exact user message from current session; not a paraphrase',
        'actual_turn_context': context, 'sop_version': '2.15', 'input_files': files,
        'authorization_adopted': True, 'historical_accumulate_only_superseded_for_this_scope': True,
        'hub_receipt': 'NOT_WRITTEN_SSH_UNREACHABLE', 'production_changes': [],
        'real_money_actions': False, 'new_paid_accounts': False,
        'denied_02_write_target': 'MUST_NOT_RETRY_DELEGATE_OR_RELAY',
        'acceptance': 'NOT_PERFORMED',
    }
    target = ROOT/'receipt.json'
    if target.exists():
        prior = json.loads(target.read_bytes())
        receipt['received_at_utc'] = prior['received_at_utc']
    preserve(target, (json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode())
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
