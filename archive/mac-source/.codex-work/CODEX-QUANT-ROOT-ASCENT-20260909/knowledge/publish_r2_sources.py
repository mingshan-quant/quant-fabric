"""Mirror explicitly received R2 sources into the existing human vault, once."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from publication_contract import bounded_read, scan

HERE=Path(__file__).resolve().parent
SOURCE=HERE/'r2-received'
VAULT=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志')
NAMES=('R2.txt','00_START_HERE.md','OWNER_INTENT_20260909.md','OPERATING_PROFILE.md','ANTI_RECURRENCE.md')


def exclusive(path,raw):
    if path.exists():
        assert not path.is_symlink() and path.read_bytes()==raw, 'archive_identity_collision'
        return
    with path.open('xb') as f:
        f.write(raw);f.flush();os.fsync(f.fileno())


def main():
    assert VAULT.is_dir() and VAULT.resolve()==VAULT
    out=VAULT/'QuantFabric-R2'
    assert not out.is_symlink()
    out.mkdir(exist_ok=True)
    refs=[]
    for name in NAMES:
        raw=bounded_read(SOURCE/name)
        scan(raw)
        digest=hashlib.sha256(raw).hexdigest()
        target=out/(Path(name).stem+'-'+digest[:12]+'.md')
        # Source bytes remain exact even when a .txt/json source is readable
        # as an Obsidian note. File-type provenance stays in this index.
        exclusive(target,raw)
        assert hashlib.sha256(target.read_bytes()).hexdigest()==digest
        refs.append({'source':str(SOURCE/name),'target':str(target),'source_filename':name,
                     'sha256':digest,'bytes':len(raw),'readback_match':True})
    text=('# R2 Sources And Receipt\n\n'
          'This is a human-readable source mirror, not canonical state, a runtime queue, or independent acceptance.\n'
          'GPT source documents are candidates and historical instructions are not automatically executed.\n'
          'The managed Mission note continues to be written only by the existing Hub-to-Mac mirror.\n\n')
    text+=''.join('- ['+r['source_filename']+']('+Path(r['target']).name+') SHA256 `'+r['sha256']+'`\n' for r in refs)
    text+='\n[Machine current handoff](../CODEX-QUANT-ROOT-ASCENT-20260909.md)\n'
    text+='\n[Verified Drive reception receipt](https://drive.google.com/file/d/1D7KW-ixjvxv3Y-5yF90hDGEfzIePa3FA/view)\n'
    text+='Receipt bytes are not copied by this mirror: its generic authorization metadata triggers the existing publication scanner; the guard is unchanged.\n'
    exclusive(out/'INDEX.md',text.encode())
    receipt={'schema':'r2_vault_source_mirror_v1','created_at':datetime.now(timezone.utc).isoformat(),
             'documents':refs,'index':str(out/'INDEX.md'),'canonical':False,'full_chat_export':False,
             'future_source_updates':'same-task Codex native continuation must fetch and bind new source identities; not inferred from this one-time mirror',
             'hub_cloud_auth_granted':False,'native_mission_mirror_changed':False}
    record=SOURCE/'vault-receipt.json'
    if record.exists():
        prior=json.loads(record.read_bytes());assert prior['documents']==refs
        receipt=prior
    else:
        exclusive(record,(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n').encode())
    print(json.dumps({'status':'LOCAL_SOURCE_MIRROR_READBACK_MATCH','files':len(refs),
                      'index':str(out/'INDEX.md'),'receipt_sha256':hashlib.sha256(record.read_bytes()).hexdigest()}))


if __name__=='__main__':
    main()
