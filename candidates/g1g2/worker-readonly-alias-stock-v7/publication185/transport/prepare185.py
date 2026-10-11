"""Local185 two-stage materialization entry; never launches a command or makes a task ID."""
import argparse
import json
from pathlib import Path
import types

HERE=Path(__file__).resolve().parent
def load():
    p=HERE/"prepare_transport185.py"
    m=types.ModuleType("fixed185_transport")
    m.__file__=str(p)
    exec(compile(p.read_bytes(),str(p),"exec"),m.__dict__)
    return m

def reference(path,digest):
    return {"path":str(path.absolute()),"sha256":digest}

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="phase",required=True)
    publication=sub.add_parser("publication")
    publication.add_argument("--package-review",type=Path,required=True)
    publication.add_argument("--package-review-sha256",required=True)
    publication.add_argument("--output",type=Path,required=True)
    caller=sub.add_parser("caller")
    caller.add_argument("--static-directory",type=Path,required=True)
    caller.add_argument("--task-id",required=True)
    caller.add_argument("--source",required=True)
    for n in ("activation","publication-review","publication-receipt"):
        caller.add_argument("--"+n,type=Path,required=True)
        caller.add_argument("--"+n+"-sha256",required=True)
    caller.add_argument("--output",type=Path,required=True)
    return p

def main(argv=None):
    args=parser().parse_args(argv)
    m=load()
    if args.phase=="publication":
        request={"assembly":json.loads(m.read(HERE/"ASSEMBLY_REQUEST.json")),
                 "package_review":reference(args.package_review,args.package_review_sha256)}
        result=m.publication(request,args.output)
    else:
        request={"static_directory":str(args.static_directory.absolute()),
                 "task_id":args.task_id,"source":args.source}
        for name in ("activation","publication_review","publication_receipt"):
            request[name]=reference(getattr(args,name),getattr(args,name+"_sha256"))
        result=m.exact_caller(request,args.output)
    print(json.dumps(result))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
