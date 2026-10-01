"""Public npm provenance, no install: add two exact critical extension pins."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile
import urllib.request
from build_candidate import HERE, freeze, sha, enc

NAME='@deepseek-ai/dsh-deepseek-llm-api-extensions'
RUNTIME=HERE.parent/'runtime-pin-review/isolated-runtime'
VERSION='0.1.5-rc.2'
META='https://registry.npmjs.org/@deepseek-ai%2fdsh-deepseek-llm-api-extensions/'+VERSION


if __name__=='__main__':
    lock=json.loads((RUNTIME/'package-lock.json').read_bytes())['packages']['node_modules/'+NAME]
    metadata_raw=urllib.request.urlopen(META,timeout=30).read()
    metadata=json.loads(metadata_raw)
    if metadata['name']!=NAME or metadata['version']!=VERSION:raise ValueError('official_identity')
    if metadata['dist']['tarball']!=lock['resolved'] or metadata['dist']['integrity']!=lock['integrity']:
        raise ValueError('official_dist_drift')
    raw=urllib.request.urlopen(lock['resolved'],timeout=30).read()
    integrity='sha512-'+base64.b64encode(hashlib.sha512(raw).digest()).decode()
    if integrity!=lock['integrity']:raise ValueError('official_tar_integrity')
    freeze(HERE/'official-source/extension-metadata.json',metadata_raw)
    freeze(HERE/'official-source/extension-rc2.tgz',raw)
    files={}
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as archive:
        for rel in ('package.json','lib/index.js'):
            item=archive.getmember('package/'+rel)
            if not item.isfile():raise ValueError('tar_entry')
            content=archive.extractfile(item).read()
            if content!=(RUNTIME/'node_modules'/NAME/rel).read_bytes():raise ValueError('local_official_mismatch')
            files[rel]=sha(content)
            freeze(HERE/'official-source/extension'/rel,content)
    old=HERE.parent/'model-completion-repair/candidate/qf_research_profile_pins.json'
    pins=json.loads(old.read_bytes())
    if any(p['name']==NAME for p in pins['packages']):raise ValueError('already_pinned')
    pins['packages'].append({'name':NAME,'version':VERSION,'files':files})
    # Structured mechanical successor; all sixteen existing package entries stay exact.
    (HERE/'candidate/qf_research_profile_pins.json').write_bytes(enc(pins)+b'\n')
    receipt={'name':NAME,'version':VERSION,'metadata_url':META,'tarball_url':lock['resolved'],
      'integrity':integrity,'tarball_sha256':sha(raw),'files':files,'existing_pin_entries_unchanged':True,
      'new_pins_sha256':sha((HERE/'candidate/qf_research_profile_pins.json').read_bytes()),
      'package_count':len(pins['packages']),'file_count':sum(len(p['files']) for p in pins['packages']),
      'production_install':False,'windows_byte_parity':'MUST_PASS_NATIVE130_SOURCE_PREFLIGHT'}
    freeze(HERE/'official-source/extension-review.json',enc(receipt)+b'\n')
    print(json.dumps(receipt))
