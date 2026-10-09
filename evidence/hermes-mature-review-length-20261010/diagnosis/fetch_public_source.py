"""Bounded GET of two public pinned upstream files. Never imports downloaded code."""
import hashlib
import json
from pathlib import Path
import urllib.request

HERE=Path(__file__).resolve().parent
COMMIT='f97608f178d1ffeca59860195ab7da295f7c8e5f'
FILES={
 'agent/chat_completion_helpers.py':'5231a0e674806db6ad7be60e2d40a19a4157f7d2baa238aaa9af66f61e0eea4c',
 'plugins/model-providers/deepseek/__init__.py':None,
}


def main():
    records=[]
    for path,pin in FILES.items():
        url=f'https://raw.githubusercontent.com/NousResearch/hermes-agent/{COMMIT}/{path}'
        try:
            with urllib.request.urlopen(url,timeout=12) as response:
                raw=response.read(300001)
            assert len(raw)<=300000
            sha=hashlib.sha256(raw).hexdigest()
            assert pin is None or pin==sha
            name=path.replace('/','__')
            with (HERE/name).open('xb') as out:out.write(raw)
            records.append(dict(url=url,file=name,sha256=sha,bytes=len(raw),
                                existing_runtime_pin_match=pin is not None))
        except Exception as error:
            records.append(dict(url=url,error_class=type(error).__name__,received=False))
    with (HERE/'PUBLIC_SOURCE_RECEIPT.json').open('x') as out:
        json.dump(records,out,indent=2);out.write('\n')
    print(json.dumps(records))


if __name__=='__main__':main()
