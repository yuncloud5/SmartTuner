# SmartTuner 项目规划

## 1. 项目目标

设计并实现一个面向吉他和钢琴学习者的智能音频辅助系统。系统使用实时麦克风音频与公开样本，覆盖吉他调音、钢琴单音识别、24 类大/小三和弦识别、和弦练习反馈以及可复现的量化评估。

## 2. 状态口径

本规划严格区分以下证据层次：

1. **已实现代码**：当前检出中存在可定位的算法、API 或前端实现。
2. **最终门槛自动验证**：在 `2026-07-31` 当前实现上实际重跑的完整后端测试、前端交互测试、覆盖率和生产构建。
3. **手工环境诊断**：显式执行的可选 ML 依赖或本机音频设备检查；它们不参与 pytest 收集，也不能替代产品实机验收。
4. **既往人工证据**：仓库在 `2026-07-30` 记录过真实吉他与浏览器人工验收，但 phase 0 未重跑，旧记录也没有设备和浏览器明细。
5. **未验证或未实现**：不能由当前代码、自动测试或当前人工验收支持的目标。

既往人工证据不能替代本轮实机验收，也不能外推为 Chrome/Edge 跨浏览器结论。

从零理解当前代码的推荐阅读顺序、逐功能调用链、设计理由、调试方法和后续扩展接缝见 [SmartTuner 从零实现导读](docs/IMPLEMENTATION_GUIDE.md)。

## 3. Phase 0 基线（2026-07-31）

### 3.1 当前实现

#### 吉他调音

- 后端具备预处理、静音门限、YIN 音高检测、音符转换、调弦判定、固定 hop 实时分析和结果稳定化。
- 调弦支持 Standard、Drop D、Open G 和逐弦自定义目标；目标配置只影响检测后的弦匹配。
- 已实现 `POST /api/tuning/analyze` 和 `WS /ws/tuner`。
- 前端已实现麦克风采集、PCM 分帧发送、连接生命周期、调弦选择、音名与音分反馈。

#### 钢琴单音

- 后端识别范围为 MIDI `21-108`（`A0-C8`），并实现按 MIDI 音符的时序稳定化。
- 已实现 `POST /api/piano/analyze` 和 `WS /ws/piano`。
- 前端已实现 88 键虚拟键盘，仅以 `stable` 结果更新琴键高亮。
- 后端算法和 API 自动测试覆盖范围边界、静音、稳定化、REST 与 WebSocket。

### 3.2 最终文档 diff 自动验证

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 后端完整测试 | `$env:PYTHONPATH='.'; python -m pytest -q` | `305 passed, 4 warnings` |
| 前端类型检查与生产构建 | `npm run build` | 通过；JavaScript chunk 约 `1,053.87 kB`，并有 Vite `>500 kB` 警告 |

### 3.3 手工环境诊断

环境和设备诊断现在位于 `Backend/scripts/`，只会在显式执行时加载重型依赖或访问设备：

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| ML 环境检查 | `python scripts/check_environment.py` | 退出码 `1`；PyTorch 加载 `nvfuser_codegen.dll` 仍报 Windows `WinError 126`，输出为可操作诊断且无 traceback |
| 音频设备列表 | `python scripts/list_audio_devices.py` | 退出码 `0`；列出 36 个设备，默认输入设备为 `1` |
| 前端依赖审计 | `npm ci` | 7 个漏洞（2 moderate、5 high），phase 0 未修复 |

当前检出使用 Python `3.12.3`、Node `22.16.0`、npm `10.9.2`；仓库推荐 Python 3.11。活动环境为 `librosa 0.11.0`，与 `Backend/requirements.txt` 的 `<0.11` 约束不一致，且 `music21` 不可导入。本阶段没有验证从空环境安装。

### 3.4 尚未完成或尚未验证

- 钢琴真实乐器完整人工验收；[验收协议](docs/acceptance/PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)
  已进入 `IN PROGRESS`，保存一次外放音源 B5 实时链路观察，且 U01 明确把基础实机
  识别子项人工确认为通过；27 次规定单音、20 次启停和环境元数据仍未执行。
- 公开样本与量化链路已经建立，但 Iowa 钢琴首次 33 条固定切片 accuracy `0.4848`、正确样本 MAE `11.30 cents`，未达到最终门槛；修复必须用新的未查看样本复测。
- 和弦隔离外部测试 Macro-F1 `0.9650` 已达最低指标，但 GuitarSet 跨演奏者测试 `0.6102` 失败；真实吉他/钢琴和弦与跨设备泛化仍未验收。
- 产品 STFT 稳定决策的后端稳态片段 P95 最低 `656.0 ms`，未达到 500 ms，且还没有 Chrome/Edge 端到端计时。
- Stage 5 真实浏览器/麦克风/真实和弦验收（功能和自动化已实现）。
- 从零安装、系统级测试和 Chrome/Edge 验收。
- 实验报告、论文、答辩、演示与最终交付材料。

当前仓库跟踪 `experiments/README.md` 中的评估契约、公开数据固定元信息/清单，以及 `docs/experiments/stage4/` 中的原始结果副本、汇总表和图表；下载音频、缓存和临时结果仍由 Git 忽略。

### 3.5 Phase 0 验收口径

**Stage 0 状态：通过。** 文档已按当前代码、测试库存与环境事实完成对齐，完整后端测试和前端生产构建均已在最终实现上通过。PyTorch `nvfuser_codegen.dll` / `WinError 126`、依赖漂移、前端审计警告和真实设备验收缺口仍保留为后续风险。

## 4. 当前架构与目标扩展

```text
当前已实现的单音链
浏览器麦克风
    ↓ Web Audio API：采音、单声道转换、分帧、PCM 编码
吉他或钢琴 WebSocket
    ↓
滑动缓冲 → 预处理 → YIN 音高检测 → 音符转换 → 模式稳定化
    ↓
Vue：吉他调音仪表 / 钢琴 88 键高亮

当前已实现的和弦实时链
PCM 窗口
    ↓
原始 RMS 门限 → STFT 功率谱 → 12 维色度 → 24 类模板排序 → 显式拒识
    ↓
REST / piano+guitar 和弦评估器（逐窗无状态）
    ↓ WebSocket 实时分支
5 窗投票 → 3 票门限 → 切换滞回 → 静音/拒识清屏
    ↓
Vue：稳定和弦 / 当前候选 / 置信度 / 信号与连接状态

Stage 4 已完成的证据支线
固定公开来源 → 校验和/清单 → 产品/离线锁定评估器 → 原始结果/混淆矩阵/失败案例

当前 Stage 5 已实现
练习、评分、历史（前端本地） → 跨浏览器系统验收 → 缺陷的新 holdout 复测 → 论文交付
```

和弦 WebSocket 当前输出逐窗解释与 `stable / unstable / silence` 时间状态。稳定只表示最近窗口一致，不等于分类正确；公开样本已证明隔离和弦可达标，但跨演奏者和后端稳定 P95 仍失败，实机准确率也未完成。

## 5. 阶段路线

### Stage 0：基线对齐

状态：**通过。** 文档对齐已实现，完整后端测试和前端生产构建门槛均已通过；可选 PyTorch 环境诊断的 `WinError 126` 已与 pytest 收集边界隔离。

工作项：

1. 核对 Git、产品代码、测试、依赖清单和文档。
2. 区分实现、自动验证、既往人工证据和未完成目标。
3. 记录可复现命令、当前环境差异和已知阻塞。
4. 移除过期测试数字、已完成钢琴功能仍被列为待办等矛盾。

验收标准：README 与计划无已知事实冲突，并在阶段结束前重新运行完整后端测试和前端生产构建。本阶段已满足该自动化验收；可选环境诊断和实机验收限制仍按本计划继续跟踪。

### Stage 1：钢琴实机验收、前端关键交互测试与统一评估框架

状态：**阶段推进通过（含已记录的用户验收例外）。** 前端关键交互测试和统一评估框架已完成；2026-08-01 已保存一条[B5 实时链路观察](docs/acceptance/evidence/2026-08-01-piano-b5-live-observation.md)，U01 明确要求将本轮基础实机识别直接视为通过并进入下一步。预检暴露的 48 kHz A0→A#0 已用采样率感知窗口修复，并通过常见采样率自动回归及 16/48/96 kHz 运行中网络 smoke。合成证据不替代实机指标；[完整钢琴验收表](docs/acceptance/PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)仍保持 `IN PROGRESS`，缺失的 27 音、20 次启停、音分、延迟与环境数据作为 Stage 4/6 和最终论文验收的量化债务，不补造结果。

工作项：

1. **基础子项由用户确认通过、完整量化未完成**：按[钢琴真实乐器验收协议](docs/acceptance/PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)保存 B5 活动截图和用户验收决定；未执行的 27 音、20 次启停和环境字段保持空白，不补造结果。
2. **已完成（2026-07-31）**：为麦克风授权/失败/启动/停止、吉他与钢琴启动/停止/卸载、异常断开、静音清屏、稳定/不稳定结果和琴键高亮增加前端自动测试。
3. **已完成（2026-07-31）**：定义单次读取且严格版本化的统一样本清单、标签、切分泄漏规则、确定性音频准备、隔离来源指标、同构评估器选择、支持回滚的结果发布、运行命令和机器可读结果；Stage 2 可注册和弦评估器并运行 chord-only 清单而不改变清单与输出形状。

验收：实机记录可复核，前端关键交互测试可自动执行，评估框架可在固定样本清单上复现。

前端任务当前证据：

| 检查项 | 结果 |
| --- | --- |
| `npm test` | `6 passed` 测试文件，`47 passed` 测试 |
| `npm run test:coverage` | 全量生产源码 `src/**/*.{ts,vue}`（仅排除 `src/**/*.test.ts`）：Statements `90.33%`、Branches `86.17%`、Functions `83.33%`、Lines `90.33%` |
| `npm run build` | 通过；JavaScript chunk `1,057.02 kB`（gzip `350.19 kB`），保留 `>500 kB` 警告 |
| `npm audit` | 退出码 `1`；16 个漏洞（2 low、2 moderate、10 high、2 critical） |
| 后端完整回归 | `439 passed, 4 warnings` |
| 真实 Uvicorn/WebSocket 合成网络 smoke | 16/48/96 kHz 三次退出码均为 `0`；健康检查及标准调弦 D2、Drop D 的 D2、钢琴 A0、钢琴 A4 四条探针通过 |
| 统一评估合成链路 smoke | 8/8 识别且分类正确；accuracy、coverage、macro-F1 均为 `1.0`；正确样本平均绝对音分误差 `4.33` |

测试覆盖麦克风资源生命周期、实际采样率与帧复制，吉他/钢琴页面的组件级启动、停止、卸载、信号状态、错误与清理，两页启动未决时卸载、旧会话音频/消息隔离和连接中重复点击。两种 WebSocket 客户端均有直接测试；吉他侧验证连接中 Promise 复用、旧 socket 迟到事件隔离、重连窗口的单一活动会话，以及用户停止会取消已排定重连，钢琴侧验证错误回调、安全 JSON、精确 typed-array view 字节、幂等关闭和多键输入边界提示。后端 WebSocket origin 可通过 `VITE_BACKEND_WS_ORIGIN` 切换，并有默认、覆盖及非法配置测试。后端钢琴夹具覆盖 A0/A4/C8、120 ms 衰减短音和强二/三次泛音单音。真实 Uvicorn/WebSocket smoke 只把证据提升到合成 PCM 的 L3 运行中网络链，不替代真实钢琴、麦克风权限和 Chrome/Edge 环境验收，也不提供公开样本量化结果。

统一评估框架位于 `Backend/app/evaluation/`，命令与完整契约见 `experiments/README.md`。它复用产品 `PianoRecognizer`，并将 synthetic、public、real 的指标分开；覆盖既有结果时先评估/序列化，再通过临时文件、fsync 备份和回滚能力发布三文件集合，但不宣称跨崩溃/断电的集合级原子性。确定性合成 fixture 只验证端到端工具链，不是钢琴或公开样本准确率证据。

### Stage 2：24 类大/小三和弦算法、测试、REST 与 WebSocket

状态：**通过。** 已实现 24 类规范标签、采样率感知窗口、STFT/色度、等权模板余弦排序、置信启发值与显式拒识，并接入和弦 REST、原始窗口 WebSocket 及统一评估注册表。最终完整后端回归、前端门槛、运行中网络 smoke、实现文档和只读代码审查均已完成。

工作项：

1. **已完成**：规范标签为 `C_major`、`C_minor` 至 `B_major`、`B_minor`；转位归入同一类别；静音、音频不足、低相似度、低和弦音占比、候选歧义与低置信启发值均显式拒识。
2. **已完成**：按采样率选择至少 256 ms 的对齐窗口，以 Hann STFT 功率谱生成 12 维色度中值，和 24 个等权三和弦模板做余弦排序，返回前三候选及可解释中间量。
3. **已完成**：算法测试覆盖 24 类、常见采样率、转位、富泛音、静音、噪声、单音、非目标和弦和非法输入；另有 REST、WebSocket、评估清单与运行中网络 smoke 契约。
4. **已完成**：新增 `POST /api/chord/analyze` 与 `WS /ws/chord`。两者共用产品识别器和序列化；WebSocket 只输出逐窗候选，时间稳定语义留给 Stage 3。

验收证据：后端 `497 passed, 4 warnings`；和弦算法/API 聚焦 `42 passed`；Python 标准库 trace 显示 `app.chord.*` 为 `84%–97%`、和弦 REST `94%`、和弦 WS `89%`；前端 `47 passed`、V8 Statements/Lines `90.33%` 且生产构建通过；16/48/96 kHz 真实 Uvicorn 合成网络 smoke 的五条探针全部通过；修复后只读复核无遗留问题。当前 Python 环境没有 `pytest-cov/coverage.py`，覆盖率口径已在 README 明示。

边界：本阶段不宣称公开样本 Macro-F1、真实乐器准确率、时间稳定性或端到端稳定显示延迟。运行中 C major 只是 L3 合成网络探针；Stage 4 仍需隔离公开/真实测试集和 24 类混淆矩阵。

### Stage 3：实时和弦界面与时间稳定化

状态：**通过（自动化、L3 合成网络与页面渲染范围）。**

工作项：

1. **已完成**：独立 `ChordStabilizer` 使用 5 窗、3 票、0.55 置信门限、最新窗口一致的切换滞回、拒识空票、0.5 秒间隔重置，以及连续 3 次静音/拒识清屏；每个连接独立创建和 reset。
2. **已完成**：`/ws/chord` 保留逐窗候选解释并增加 `signal_state`、`stability`、`sample_count`、`clear_display`；REST 与离线评估继续无状态。
3. **已完成**：新增 `/chord` 页面、运行时 JSON 守卫、WebSocket client 和 Pinia 双层状态，显示最后稳定和弦、当前候选、根音、性质、置信度、票数、信号与连接状态。
4. **已完成**：测试覆盖启动、停止、卸载、拒绝/未决麦克风、后端错误、断线、快速标签切换、弱信号保留/清屏、schema 漂移、精确 PCM 字节与连接隔离。

验收证据：后端 `522 passed, 4 warnings`；和弦稳定器/API/smoke 聚焦 `107 passed`；Python 标准库 trace 的 Stage 3 核心为稳定器 `99%`、和弦 REST `95%`、和弦 WS `89%`；前端 `67 passed`，V8 Statements/Lines `91.73%`、Branches `86.71%`、Functions `87.50%`；类型检查和生产构建通过，保留 `>500 kB` chunk 警告；审查修复后 16/48/96 kHz 临时 Uvicorn 的五条探针全部通过，C major 均在 3 票达到 stable；审查前候选版本的本地浏览器检查确认 `/chord` 初始渲染、三页导航、路由切换、无横向溢出和零控制台错误，修复后未重复申请浏览器检查。独立代码审查发现的交替拒识不清屏、CONNECTING Promise 悬空和旧页面延迟清理三项竞态均以红灯测试修复，复核无 Critical/Important/Minor 遗留。

边界：浏览器检查未申请麦克风权限，网络探针是合成 PCM；尚未证明真实吉他/钢琴和弦、转位/泛音/延音、公开样本 Macro-F1、P95 稳定显示延迟或 Chrome/Edge 双浏览器。固定参数要在 Stage 4 隔离开发集上校准，不能解释成概率或最优值。

### Stage 4：公开样本评估、混淆矩阵与延迟实验

状态：**评测设施与量化证据通过，质量指标部分失败。** 完整报告见 [Stage 4 实验报告](docs/experiments/stage4/STAGE4_REPORT.md)。

工作项：

1. **已完成**：固定 GuitarSet v1.1.0、Isolated Guitar Chords 固定提交和 University of Iowa MIS Piano 子集；校验归档/文件哈希、许可、标签映射和 Git 隐私边界。
2. **已完成**：GuitarSet 按演奏者隔离 `00-01 development / 02-05 test`；Isolated 只使用 upstream Test 并排除 Train/Noise；Iowa 固定 33 文件与切片，不按预测挑样本。
3. **已完成**：开发集锁定 CQT 稳态评估器，输出 24 类混淆矩阵、逐类 F1、大/小三和弦指标、失败案例和数据集比较。
4. **已完成**：运行钢琴准确率/音分、确定性白噪声、窗口、hop、稳定化抖动、合成/真实与后端稳态片段延迟实验；保存命令、raw、CSV、JSON 和 PNG。
5. **已完成**：精确锁定 34 包实验环境；manifest companion 与 raw 同时绑定所选音频字节；开发 7 候选账本、raw 三文件交叉重算、下载 partial 先校验和事务目录发布均有回归。
6. **未完成，转 Stage 6**：Chrome/Edge、浏览器麦克风、UI paint、10 分钟连续运行和真实乐器端到端时间戳。

验收证据：Iowa N=33，accuracy `0.4848`、正确样本 MAE `11.30 cents`，失败；GuitarSet cross-player N=973，Macro-F1 `0.6102`，失败；Isolated N=144，Macro-F1 `0.9650`，通过最低指标；产品 STFT 首次 stable P95 在三组 hop 均 `>500 ms`，失败。所有数字可追溯到固定 manifest SHA、selected-audio SHA、环境 lock SHA、原始结果和图表；通过与失败均未外推。审查修复后的后端完整回归为 `580 passed, 6 warnings`；前端为 `67 passed`，V8 Statements/Lines `91.73%`、Branches `86.71%`、Functions `87.50%`，生产构建通过并保留大 chunk 警告。

阶段判定：Stage 4 的目标是建立并执行可信实验，而不是保证所有算法天然达标，因此本阶段可以收口并进入 Stage 5；上述失败仍阻塞最终毕业设计“全部指标达标”的定义，不能在 Stage 7 被文案覆盖。

### Stage 5：和弦练习、评分与历史

状态：**功能实现与自动化验收通过；真实浏览器/和弦音频验收待执行。** 详细证据见[Stage 5 验收报告](docs/acceptance/STAGE5_CHORD_PRACTICE_ACCEPTANCE.md)与[实施计划](docs/plans/STAGE5_IMPLEMENTATION_PLAN.md)。本阶段不能因 Vitest/jsdom 通过而宣称 Chrome/Edge、麦克风、外放或吉他和弦已通过。

工作项：

1. **已实现**：三个固定预设：`C_major → G_major → A_minor → F_major`、`G_major → C_major → D_major → G_major`、`A_minor → D_minor → E_major → A_minor`；严格标签顺序匹配，不做转位评分。
2. **已实现**：纯状态机含 `idle`、`countdown`、`recognizing`、`current_chord_completed`、`exercise_completed`；使用 3000 ms 倒计时、3 个稳定命中、500 ms 保持、1500 ms 最大间隔、15000 ms 目标超时和 700 ms 反馈。
3. **已实现**：Pinia 协调评分、确定性建议与版本化 localStorage 历史。键为 `smarttuner.practice.history.v1`，version 为 1，最多 50 条；损坏/未知原始值不覆盖但允许用户明确清空，读取异常不假称可清空；不存音频、PCM、设备或身份信息。
4. **已实现**：`/practice` 懒加载页面复用 `/ws/chord`，在连接成功后才开始倒计时，展示预设、进度、识别、结果、建议和历史；pending 麦克风/WebSocket 可取消。最后目标 `finishedAtMs !== null` 时立即一次落库并释放音频资源，700 ms 反馈 timer 继续且用时冻结；失败、停止、卸载与陈旧回调均有资源所有权隔离。

自动化验收：前端完整测试（`14` 文件、`131` 项）、覆盖率、类型检查和生产构建通过；Practice 专项覆盖状态机、评分、历史、Pinia、pending 取消、最终结算与页面生命周期。浏览器流程与用户人工音频验收：**PENDING**，需在真实 Chrome/Edge 中完成权限、C→G→Am→F、刷新恢复、取消连接、停止/失败资源释放和实际外放或吉他输入观察。

### Stage 6：系统测试、干净安装与 Chrome/Edge 验收

状态：**进行中（自动安装、构建治理与合成网络持续运行已通过；跨浏览器/真实设备 PENDING）。**

工作项：

1. **已完成**：拆分并精确锁定产品/开发依赖，在 Python 3.11.15 空环境复装并验证；可选 PortAudio/ML/CUDA 与浏览器产品边界已文档化。
2. **已完成但可选故障仍保留**：本机旧 Anaconda 的 PyTorch `nvfuser_codegen.dll / WinError 126` 仍可复现，诊断脚本给出官方修复入口；产品不依赖 PyTorch，未污染已验证环境。
3. **已完成**：前端依赖升级、audit 归零、四路由懒加载、Element Plus 按需引入和 raw/gzip 资源预算；主入口从 `1066.15 kB` 降至 `135.57 kB`。
4. **已完成**：修复后完整后端 `618 passed, 2 warnings`；最近一键 quick 的前端 `136 passed`、四项覆盖率、类型检查、生产构建、12 个资源预算、audit 0、运行中 smoke 和精确 PID 清理通过。
5. **待 v2 正式复跑**：审查前 v1 的 600.062 秒、1911/1911 轮、零错误与约 8.41 MiB 最大采样 RSS 增长有效；v2 已补齐帧/窗口/分层时序和失败半轮隔离，需在干净 revision 上重跑后再锁定最终统计。
6. **已完成（自动静态范围）**：应用内浏览器四路由、导航、console、桌面/手机布局、88 键和练习刷新空态通过；未申请麦克风。
7. **未完成**：Chrome 与 Edge 的麦克风权限、吉他、钢琴、和弦和练习闭环集中人工验收。

验收：从零安装和自动系统门禁当前已有通过证据；Stage 6 仍不得标记完成，直到两个目标浏览器都有带环境明细的人工验收记录。完整数据与边界见 [Stage 6 系统验收报告](docs/acceptance/STAGE6_SYSTEM_ACCEPTANCE.md)。

### Stage 7：实验、论文、答辩与演示材料

状态：未完成。

工作项：

1. 汇总算法设计、实验设置、指标、混淆矩阵、延迟与局限性。
2. 完成论文正文、接口/部署说明、答辩幻灯片和演示脚本。
3. 准备可重复演示的样本、故障降级方案和最终交付清单。

验收：论文数字与实验产物一致，文档可支撑安装、复现、演示和答辩。

## 6. 实施优先级

按 Stage `0 → 1 → 2 → 3 → 4 → 5 → 6 → 7` 顺序推进。当前优先级是 Stage 6：干净安装、Chrome/Edge 和真实设备的练习闭环验收，以及前端依赖和大 chunk 治理。Stage 4 的钢琴、跨演奏者和弦与稳定 P95 失败并未消失：修复时只能用现有失败集作开发，并用新的外部 holdout 复测；不能用合成或单一隔离样本覆盖失败结论。

## 7. 预期成果

最终系统应支持吉他实时调音、钢琴单音识别、24 类基础大/小三和弦识别和可回看的和弦练习；同时提供可复现的公开样本评估、延迟实验、系统测试、安装说明及论文/答辩/演示材料。任何准确率、延迟、覆盖率、设备或浏览器结论都必须由对应阶段的可追溯证据支持。
