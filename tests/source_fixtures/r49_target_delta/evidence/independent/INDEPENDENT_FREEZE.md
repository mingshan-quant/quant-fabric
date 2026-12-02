# R49 净目标差额原型独立复核冻结

GPT云端非施工切片；未参与target_delta_prototype原型编写。规则/原源码ref f95c7c9070a2bc4f42f91b2775f2e844a043fb14。
候选target_delta_prototype.py SHA256 e1ad804e52204e385b381f37af117c782a25e4b99e9afc942555553c61f84eca（10185 bytes），与DELIVERY_MANIFEST身份一致。
阅读边界：仅候选代码、DELIVERY_MANIFEST身份、SOURCE_MANIFEST身份、原AGENTS/SOP及position_policy/account_gate/live_orders相关片段。未读作者REPORT、INDEPENDENT_FREEZE、run_probe或PROBE_RESULT。

## 独立判断及推翻条件

1. 纯计划器以已配置分配量求每币合成目标，按实际持仓与未成交余额消净差、对跨零先退出，可提供离线架构判别。不要求具备完整交易客户端/引擎才能承认其离线结果；身份/风控/费用/真实执行仍归现有Hub，本次不冒上线。
2. 主要会改变结论的风险是：已成交数量被再次算入未成交量；目标乱序/冲突/重启使旧目标复活；stop epoch与失效目标组合时优先级反转；过滤器上界或FT stake单位错误。须独立构造少量反例，不能沿作者计数自证。
3. 代码已用original-filled，先cross-zero置stage_target0，并保存scope revision/digest；这些方向合理。是否返回WAIT还是CANCEL由当前未成交是否仍符合目标判定，不要求在原未决单没结清时再补单。
4. 待证假设A：not target_valid先于旧risk epoch分支，可能使已停旧epoch在过期状态下不再归零。若语义是risk_exit才要求立即退出而epoch仅禁止重入，且代码/契约明确如此，则收窄；否则同样的stop状态不应因目标刚过期而取消退出。
5. 待证假设B：plan_delta只按LOT maxQty封顶，未使用NOTIONAL.maxNotional；即便minimum_entry来自原minimum_entry_quantity，合法目标也可能生成超过notional上限的计划。若输入契约明确已在外层按同一当前价格封好最大数量且输出仍由实执行再次校验，则这只是不完整边界；本原型当前过滤器参数承担的职责仍须明示，不冒完整过滤器可用。
6. 已声明单位是signed base-asset/contract，离线数量输入必须统一同单位；FT adjustment接的是base amount对应stake。非1合约乘数或未规范数量输入不能隐含混用。只查具体可复算单元，不泛化为整个交易系统缺陷。

判定：现在不下GO/需修，先执行已填单/残量、持久游标与冲突、跨零、旧epoch+失效组合、最小/最大过滤器和多空stake换算的最少区别案例。能证明具体错误即交作者修原处后复验，不替作者改候选，不扩施工。

