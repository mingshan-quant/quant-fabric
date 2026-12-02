"""Offline protocol counterexample. Does not read a live cursor or send a comment."""
import argparse, importlib.util, json, tempfile
from pathlib import Path

def run(candidate):
    spec=importlib.util.spec_from_file_location("entry", candidate/"tools/validate_current_entry.py")
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    source=(candidate/"docs/CLAUDE_AUDIT.md").read_text()
    assert "某页失败" in source and "已读至 <T1的UTC时刻>" in source
    records=[{"id":i+1,"updated_minute":i} for i in range(151)]
    read=records[:100]; unread=records[100:]
    t1=600
    unsafe_after=t1-5
    safe_after=read[-1]["updated_minute"]-5
    result={"kind":"literal_document_protocol_counterexample_not_live_history",
      "first_page_read":len(read),"second_page_failed":True,"unread":len(unread),
      "reported_T1_next_query_unread_found":sum(x["updated_minute"]>unsafe_after for x in unread),
      "safe_prefix_next_query_unread_found":sum(x["updated_minute"]>safe_after for x in unread)}
    assert result["reported_T1_next_query_unread_found"]==0
    assert result["safe_prefix_next_query_unread_found"]==51
    with tempfile.TemporaryDirectory(prefix="r52-docs-") as td:
        root=Path(td)
        for name in module.RULE_DOCS:
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text("# 本文\n")
        p=root/"docs/GPT_REVIEW.md"
        p.write_text("[固定交班](https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-7111109122)\n")
        v=module.validate_volatile(root,allow={})
        result["required_active_locator_rejected"]=v["issues"]
        assert len(v["issues"])==2 and all("volatile_" in x for x in v["issues"])
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--candidate-root",type=Path,required=True)
    print(json.dumps(run(p.parse_args().candidate_root.resolve()),ensure_ascii=False,indent=2))
