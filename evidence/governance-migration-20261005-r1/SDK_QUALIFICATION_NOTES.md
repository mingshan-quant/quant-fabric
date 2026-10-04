# 现役SDK同根资格反例

测试范围：已暂存2119ecf/efa988f；没有生产部署或财务准入。

06:31:56–06:32:24，现役Hermes244da863…/HTTPX0.28.1在单个隔离systemd进程实际启动。HTTPTransport类保留，网络边界明确替换为SYNTHETIC响应，API key是明确无效测试字符串。请求PrivateNetwork=yes、512MiB、CPU50%、60秒；停止后PID0。没有实际Provider出站、真模型费用、kernel/Registry或经济写入。

SDK_ZERO_NETWORK_STOP.json保留真实SDK返回completed=true、failed=false、独立Provider观察stop，但turn_exit_reason为text_response(finish_reason=stop)。候选白名单不支持该实际0.21.5正常终态，误拒为2。不能修改原记录；Cloud已同原任务实际接收版本化精确兼容返修。

06:35:06–06:35:29，第二个顺序隔离进程验证length：SDK completed=false、finish_reason=length、max_iterations_reached(1/1)、归一退出2。测试外层exit0仅说明预期负例验证成功，不是原生治理完成；stop外层exit2是确实发现反例。

单位成功后可能被systemd回收，事后show显示默认PrivateNetwork=no不作为该次执行命名空间观测；保留实际创建参数、初次stop运行中PrivateNetwork=yes、原journal和模拟网络边界，不宣称事后默认值重证执行属性。没有强行中断健康服务或在生产账本注入测试。

PYTHON_RUNTIME_BINDING.json为下一必要资格：venv调用入口的resolve二进制仍在Root且SHA一致，但base的httpx/openai/dotenv/yaml全缺。强制argv使用resolve后的base不等价于真实venv；已原Cloud合并返修，不能复制或重装生产环境碰运气。

c5e/083657保护版的财务HELD继续有效：候选inventory/签名形状不可代实际资源权威。其固定SDK版本SHA与实际导入文件、实际配置文件的对应仍有静态缺口，也已交同一在途修复。真实Owner上级授权能子分配时应复用；不能由本候选新增每个child都要本人决定的永久门。

两份现场summary、原失败及已耗费用保留；新增经济结果0。三种状态分开：暂存成功、限定SDK行为证据、正式Hermes接受/治理资源生效。后两项中的正式接受仍未发生。
