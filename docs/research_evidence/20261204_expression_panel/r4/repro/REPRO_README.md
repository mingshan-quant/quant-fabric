# 闭合字段适配复跑（原七项测试）
仅改源码寻址及参数解析，原测试/输出未覆盖；一次试跑7/7 PASS，8.520秒，结果和脚本哈希见REPRO_RESULT.json。
以下从当前PR checkout根目录执行；将本交付目录保留为r4/repro，使用仓库既有Python/NumPy/pandas环境；SDK只读原件AST，依赖桩及资格边界不变。
`git worktree add --detach ../qf-r4-main d4701e2e439a9a8b24881d6cf568c3e8f637477b`
`git worktree add --detach ../qf-r4-baseline 6ab934df39028bfb2ade63330502bc2eac70c5d4`
`git clone --depth 1 --branch 2026.11 https://github.com/freqtrade/freqtrade.git ../qf-r4-freqtrade`
`python r4/repro/test_closed_panel_adapter.py --source-root ../qf-r4-main --candidate-root . --baseline-root ../qf-r4-baseline --official-root ../qf-r4-freqtrade`
四路径也可指向已备好的同版检出；official-root兼容仅含interface.py的冻结原件目录，仍核原Git blob；Main/基线版本由所选checkout固定。
