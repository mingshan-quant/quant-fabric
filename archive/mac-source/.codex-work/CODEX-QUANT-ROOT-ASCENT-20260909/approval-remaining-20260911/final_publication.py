import hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent
body=(B/'PUBLISHED_ENTRY.md').read_text()
section='''
## 2026-09-11 18:22 北京时间：本轮实际同步完成点
- Hub：本轮原件、分范围准备与接口证据已保存校验；原知识索引完成CAS更新，无canonical写入。
- 本会话Google：完整入口与revision220全文读回逐字节一致；最终revision221另行发布读回。原证据ZIP与旧回证只引用，未重传全库。
- Hub长期无人Google：DEFAULT_GOOGLE_TOKEN_PATH_ABSENT仍未闭合；不以连接器可用冒充长期授权。
- Mac：原launchd在10:19:35Z自然拉取revision220，实际note与状态hash核对一致；10:22:29Z普通补拉最终revision221并完成对账读回，未调用模型或派发任务。自然与手动观察分别保留。
- 最终Hub摘要revision221 SHA256 f0328f91555e327f824655021f7c5dc35cfcefca83927c5be8b12e01fee3403b。
- 本轮completion.json SHA256 5e072b1de6b15d775aafe1798c524172d21c29a6b7218dbfd2fbbad0be8c7f33，publication-index.json绑定本次新增原件与回执，位于同Hub目录。
- 没有新Hermes审批会话、没有正式独立裁决/canonical入账、没有新增经济执行或经济Evidence。
- 下一个验收接收者是合格Hermes，等待Owner明确可响应后才安排新的精确原生交互，不再点击旧耗用入口，不承诺一次确认覆盖未知操作。

'''
with (B/'FINAL_ENTRY.md').open('x') as f:f.write(section+body)
last=json.loads((B.parent/'knowledge/runtime/last-run.json').read_text())
assert last['remote_sha256']==hashlib.sha256((B/'latest_handoff-final.md').read_bytes()).hexdigest()
with (B/'mac-final-readback.json').open('x') as f:json.dump(last,f,indent=2)
print(hashlib.sha256((B/'FINAL_ENTRY.md').read_bytes()).hexdigest())
