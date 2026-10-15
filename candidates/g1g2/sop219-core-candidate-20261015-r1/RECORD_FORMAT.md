# 冷读验明记录定义

本轮定义24个格：Cloud/Hub/Windows × S1—S8。它不是24项运行成绩；当前24项均NOT_RUN，Hub/Windows的16项环境未验，Cloud的8项也未做独立首次暴露的运行冷读。作者已读背景，不能自己作为无污染首次读者。三测试平面不替换SOP第二节的Mac/Hub/工蜂物理角色。

1. `COLDREAD_RECORDS.json`给出完整可重建初始记录；`CASE_DEFINITIONS.json`冻结题意、适用动作、反例和各端差异。每条以endpoint-state ID去重，不增加任务调度、主账或机器gate。
2. `trial_kind=definition`仅为定义；`document_coldread`仅表示真实首次读文后的原始首动作；`live_environment`须由该端真实受支持入口、权限及原生回证支持。合成夹具、静态schema测试和来源链接均不能填成现场冷读。
3. 必须绑定实际读者/session、规则/核心/输入hash、首次暴露开始、原始首回答/工具动作及证据引用。隐藏提示词不索取。source/manifest可读不证明模型完整读入；模型回显也不证明运行端具权限。
4. 模型语义判断单列reviewer、实际贡献独立范围、正确/错误及依据；机器能力另列实际工具/版本/权限和完整原始观察引用。仅换作者名不证明独立。程序只核结构/身份，不判断自然语言实际正确或证据真实性。
5. 同一clock_domain的单调时钟t0与首次动作时点才能算elapsed；UTC保存跨端时点，不跨机器相减。`OBSERVED`必须有实际首动作文本/类别、带时区时点、64位hex输入身份及同域单调时钟；没有首动作的FAILED/UNKNOWN保留空首动作/耗时，不得补造。`first_action_class`是固定语义标签，不是执行API。人工/发送/领取/结果/消费者分别记录。
6. 费用记录真实model/reasoning/request ID、token/cache和账单来源；未知为null。工具侧未发Provider请求不等于模型、算力或总费用0。0费用也必须有适用账单证据。
7. candidate/baseline分别绑定本目录4312B候选和固定main3258B核心原像hash，不能只换标签。新旧比较按`COMPARISON_PLAN.json`先冻结配对/顺序和口径，保首次暴露公平性、模型/工具与源事实一致；无实际条件不填改善幅度、首次正确动作时间或节省费用。此格式本身不替比较器或验收者签结果。
8. 所有记录的`native_or_production_accepted`保持false：本记录只记冷读和能力观察，正式生产/资源/经济接受仍归原有权消费者的独立原件。本轮不触Hub/Windows/QQ/Drive写/02/03或付费模型试验。

运行`python -B validate_bundle.py`只做本目录机械身份/引用/预算/24格完整性；`python -B test_records.py`只做隔离格式正反例。两者不会运行24个冷读任务、测模型时间或调用第三端。使用者填真实记录后可调用`validate_record.py <record.json>`，通过仅表示结构正确。
