# Stage 5 和弦练习验收报告

关联：[实施计划](../plans/STAGE5_IMPLEMENTATION_PLAN.md)｜[从零实现导读](../IMPLEMENTATION_GUIDE.md)。本报告的结论仅覆盖当前提交上的实现和命令输出；不会把 jsdom 模拟提升为真实浏览器或乐器结论。

## 1. 本次目标

完成并验收前端和弦练习闭环的文档同步：复用现有 `/ws/chord`，提供预设、稳定命中、评分、建议和版本化本地历史；不增加后端 practice API、不保存音频、不改变 Stage 4 和弦算法阈值。

## 2. 已实现内容

- `/practice` 是路由懒加载页面；连接成功后才开始 3000 ms 倒计时，实际采样率传给 `/ws/chord`，异步 PCM chunk、pending 启动和旧回调受 lifecycle version/对象身份隔离。
- 纯领域层有五阶段 `idle`、`countdown`、`recognizing`、`current_chord_completed`、`exercise_completed`。参数：倒计时 3000 ms、3 个连续 stable 命中、保持 500 ms、最大命中间隔 1500 ms、目标 deadline 15000 ms、反馈 700 ms；deadline-first/catch-up，最后反馈不计总时长；连续相同错误段只计一次。
- 预设严格为 `C_major → G_major → A_minor → F_major`、`G_major → C_major → D_major → G_major`、`A_minor → D_minor → E_major → A_minor`；首版不做转位/八度评分。
- `completion = success / total × 100`；`accuracy = success / (success + errors + timed_out_or_skipped) × 100`；`score = round(0.60 × completion + 0.40 × accuracy)`，比例限制为 0–100。建议优先遗漏/超时、错误切换、成功平均用时 >8000 ms、提高难度。
- 历史 key 为 `smarttuner.practice.history.v1`，envelope `version: 1`，最多 50 条、按完成时间倒序、可按预设过滤；白名单 canonicalizer 可修复单条坏记录/重复/排序/额外字段，同 ID append 幂等。损坏 JSON、未知版本或不可用存储不覆盖原值；失败保留当前结果和 warning，未完成 stop 不写入。仅保存标签、时间与统计，不存音频、PCM、设备或身份信息。

## 3. 修改文件

| 文件 | 目的 |
| --- | --- |
| `README.md` | 首屏、结构、路由/API 边界、Stage 5 状态与后续工作同步 |
| `PROJECT_PLAN.md` | Stage 5 工作项、自动化/人工验收拆分与 Stage 6 优先级 |
| `docs/IMPLEMENTATION_GUIDE.md` | 从零模块职责、数据流、状态机、存储、调试和测试导读 |
| 本文件 | 阶段验收证据、量化结果和人工边界 |

## 4. 测试命令

```powershell
# Backend
$env:PYTHONPATH='.'
python -m pytest -q

# Frontend
npm run test:coverage
npm run build

# repository root
git diff --check
```

## 5. 测试结果

| 验收层 | 当前结论 | 证据/范围 |
| --- | --- | --- |
| 自动化 | PASS | 后端 `580 passed, 6 warnings`；前端 `14` 文件、`119` 测试通过；Practice 视图 `19/19` |
| 浏览器流程 | PENDING | 未在真实页面执行 `/practice`、权限、刷新恢复、停止/错误释放或 Chrome/Edge 流程 |
| 用户人工音频 | PENDING | 未用真实吉他或外放 C→G→Am→F 执行练习；没有本轮声学通过结论 |

前序钢琴基础实机子项的用户人工决定仍只归属[钢琴验收协议](PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)和[B5 观察](evidence/2026-08-01-piano-b5-live-observation.md)。它不能变成 Stage 5 和弦、27 音、20 次启停、准确率、音分、延迟或浏览器环境数字。

## 6. 量化指标变化

| 项目 | 旧证据 | 本轮权威输出 |
| --- | --- | --- |
| 后端完整回归 | Stage 4：`580 passed, 6 warnings` | `580 passed, 6 warnings` |
| 前端全量 | Stage 5 Task 3：`119/119` | `14` 文件、`119/119` |
| 总覆盖率 | 旧 Statements/Lines `92.52%` | Statements `92.52%`、Branches `87.80%`、Functions `91.07%`、Lines `92.52%` |
| Practice.vue | Task 3 证据 | Statements/Lines `99.66%`、Branches `91.86%`、Functions `92.85%` |
| 生产构建 | Task 3 独立练习 chunk | `Practice-4ee4fc9e.js` `23.36 kB`（gzip `8.45 kB`） |

构建通过，但主 `index-87a477cf.js` 为 `1066.15 kB`（gzip `353.01 kB`），仍触发 Vite `>500 kB` 警告；本轮还显示 npm 有新 major 版本提示。pytest 的 6 个 warning 为 Starlette/httpx 弃用、Paramiko TripleDES/Blowfish 弃用和 librosa `n_fft=1024` 大于 768 样本 fixture。

## 7. 人工验收需求

在真实 Chrome 和 Edge 分别：确认安全上下文和麦克风权限；启动 `/practice` 并确认连接后才倒计时；用外放或吉他依次演奏 C→G→Am→F；观察错误、不稳定和静音不误计；完成后刷新确认历史恢复；验证停止、连接失败和卸载释放设备/连接；记录浏览器版本、设备和实际现象。未完成前维持 PENDING。

## 8. 尚未解决的问题

- Stage 4 质量债务仍在：Iowa accuracy `0.4848`、MAE `11.30 cents` 失败；GuitarSet cross-player Macro-F1 `0.6102` 失败；产品稳定首次 stable P95 最低 `656.0 ms`，超过 500 ms。
- 主入口大 chunk、前端依赖审计、干净 Python 3.11 安装及可选 PyTorch Windows DLL 诊断尚待 Stage 6。
- 本任务未执行真实浏览器/麦克风/和弦流程，因此不产生实机性能、准确率或资源释放结论。

## 9. 风险与边界

Vitest/jsdom 以 mock 麦克风和 WebSocket 验证控制流，不能证明权限、AudioContext 调度、真实采样链、浏览器刷新或乐器识别。`/ws/chord` 的 stable 仅表示后端窗口稳定，不等于目标和弦一定正确；练习层只接受 stable 且标签匹配。历史属于单浏览器 localStorage，没有账号、云同步、后端数据库、练习 REST API、自定义序列、节拍器、速度档位、转位评分或复调谱面。

## 10. 下一步建议

优先进入 Stage 6：先执行两浏览器的练习闭环人工记录，再处理大 chunk/依赖治理和干净安装；算法修复只能在开发集完成并用新的外部 holdout 复测，不能以 Isolated 成绩覆盖 GuitarSet、Iowa 或 P95 失败。
