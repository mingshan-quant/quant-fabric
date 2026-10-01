"""Build one readable custody entry from already collected records."""
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent
receipt=json.loads((B/'receipt.json').read_text())
last=json.loads((B.parent/'knowledge/runtime/last-run.json').read_text())
post={'mac_final_pull':last,'google_post_attempt_metadata':{
 'file_id':'1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg','modified_time':'2026-09-11T04:47:08.142Z',
 'size':4682,'status':'UNCHANGED_METADATA_AFTER_TWO_FAILED_UPLOADS'},
 'unattended_publishing':'Hub observer projection active. Hub-to-Google durable authorization not proved; session upload failed.',
 'native_review_restarted':False,'new_economic_attempts':0}
with (B/'final-sync-receipt.json').open('x') as f:json.dump(post,f,ensure_ascii=False,indent=2)
intro='''# 本人操作后的验收结果收取

原任务：CODEX-QUANT-ROOT-ASCENT-20260909。此入口是结果保管与知识同步回证，不是新施工、独立验收或正式入账。

## 结论

已沿桌面启动器唯一对应会话 `20260911_142423_3d852b` 收取原件。
本次北京时间 2026-09-11 14:24:22 启动，14:25:46 停止。
Owner 报告“本人允许、看见命令跑完”；这项陈述原样保留。
对应 Hermes 原始工具记录却是审批超时、output 为空、tool exit_code=-1。
启动器 exit_code=0 仅表示启动器退出，不能证明工具执行、独立裁决或正式入账。
是否存在屏幕显示、焦点或输入送达问题仍为 UNKNOWN，不能把缺失批准记录归因于 Owner 操作错误。

## 验收范围与消费

截至 runtime-capture.json 的现场截止，R2、R3、领取重放修复、监测/晨报及单列离线差异均未找到本次独立裁决和 canonical 接受凭据。
Registry 中 R2/R3 为 NEW_UNREVIEWED；其他工件保留各自附件或历史分类。
这不推翻以前已独立证明的子结论，也不把“尚未验收”判为功能 FAIL。
没有复制旧裁决，没有使用旧经济 commit 代替此次 Acceptance，没有运行被阻断的验收工具。
实际下一验收归口仍为既有 Hub / Hermes 原生入口，但该会话已停止，没有新 claim；不声称正在无人继续验收。

## 本轮实际完成

- 读取本次云盘接续，记录其内容身份与接收回执。
- 读取当前会话、唯一请求匹配、输出、退出状态及精确交付身份对应的 Registry。
- 修正 Hub 知识索引：从旧 PREPARED 与上次超时引用转向本次真实停止事件；原件不覆盖。
- 调用原 observer 的知识投影和现有 Mac 镜像消费者，读取同步结果。
- Google Drive 会话上传两次遭 HTTP 503 并发限流；停止重试。随后元数据仍是 04:47:08Z 旧修改时间，本轮未宣称云盘更新成功。
- 不启动验收、不代答批准、不修改未来授权、不新增经济尝试、不恢复三十分钟循环。

## 经济与剩余义务

本轮新增开发结果 0、独立经济 Evidence 0、实盘收益证据 0。已结算日历对照未重跑。
审批输入与原生记录冲突未解除，独立验收仍未完成；完整工件已留在原 Mission 目录供合格路径消费。
Google 限流不是要求 Owner 重新授权；Hub 长期无人发布的既有授权缺口与本次会话上传失败分开记录。
本轮不要求重复双击、回车或重启。任何后续受保护操作仍需真实、限定范围的原生批准，不能由 Builder 把口头允许写成平台批准。

## 身份与恢复

Hub 主入口：`/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/approval-result-20260911/RESULT.md`
接收回执 SHA-256：`RECEIPT_SHA`
本轮只写结果附件和知识引用，无验收、任务、经济、Root、凭据或冻结实现修改。
知识索引两阶段 preimage 和实际读回 SHA 位于下列索引回执。
若确需退回知识引用，须持原锁并核对后继 SHA 后恢复对应 preimage；不得覆盖后来的合法更新。
恢复程序未执行，因为不应把已纠正的真实状态恢复为 PREPARED；本轮验证仅为写入与读回一致，不冒充行为恢复测试。

## 可复验原始材料

以下各段是现有原件的收取或本轮机器回执，不是 Acceptor 新判决。
'''.replace('RECEIPT_SHA',hashlib.sha256((B/'receipt.json').read_bytes()).hexdigest())
names=('receipt.json','runtime-capture.json','content-index.json','index-update-receipt.json',
       'cloud-reference.json','mac-reference.json','sync-index-receipt.json','final-sync-receipt.json')
text=intro
for name in names:
    raw=(B/name).read_bytes()
    text+='\n### '+name+'\n\nSHA-256 `'+hashlib.sha256(raw).hexdigest()+'`\n\n```json\n'+raw.decode().rstrip()+'\n```\n'
with (B/'RESULT.md').open('x') as f:f.write(text)
print(json.dumps({'entry':str(B/'RESULT.md'),'sha256':hashlib.sha256((B/'RESULT.md').read_bytes()).hexdigest(),
 'final_mirror':last.get('status'),'revision':last.get('remote_revision')}))
