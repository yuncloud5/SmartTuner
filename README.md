# SmartTuner

## 基于公开时序音频特征的智能乐器（吉他/钢琴）调音与和弦练习辅助系统

SmartTuner 是一个面向吉他与钢琴学习者的网页端音频分析系统。钢琴单音与练习、吉他调音、24 类大小三和弦识别及吉他练习均在浏览器本地运行。

## 当前运行方式

在 `Frontend` 目录执行 `npm.cmd run dev`，打开终端显示的地址即可。核心音频功能无需启动 FastAPI，麦克风需要 localhost 或 HTTPS 和浏览器授权。Python 后端保留用于独立评测及兼容接口。

运行 `npm.cmd test` 和 `npm.cmd run build` 验证前端。生产构建后可执行 `npm.cmd run test:browser:guitar` 与 `npm.cmd run test:browser:piano`，使用 Chrome 虚拟麦克风检查页面。真实乐器和跨浏览器声学验收仍需单独进行。AR 视觉引导尚未实现。

吉他实现说明见 [吉他浏览器本地识别开发导读](docs/吉他浏览器本地识别开发导读.md)。下方保留历史阶段记录，其中的 WebSocket 流程属于早期实现。

开发记录和学习记录统一见[项目记录索引](docs/records/README.md)。

第一次阅读代码时，先看 [SmartTuner 从零实现导读](docs/IMPLEMENTATION_GUIDE.md)；新电脑安装见[从零安装说明](docs/INSTALLATION.md)，阶段范围与验收条件见 [PROJECT_PLAN.md](PROJECT_PLAN.md)。

本轮集成实施记录见 [docs/records/development/IMPLEMENTATION_LOG_2026-09-12.md](docs/records/development/IMPLEMENTATION_LOG_2026-09-12.md) 和
[2026-09-16 续推进记录](docs/records/development/IMPLEMENTATION_LOG_2026-09-16.md)，其中记录了功能调用链、协议边界、验证结果和真实设备暂不验收的范围。

## 2026-09-16 续推进快照

当前工作分支为 `codex/integration-stage6`，从 `main @ 1097a9b` 创建，并合入
`codex/stage6-system-acceptance @ 40b93ac` 的和弦、练习、评测和系统门禁能力。

在三类 WebSocket 客户端之间新增共享的 `encodeFloat32LittleEndian()`，使钢琴和弦客户端
也显式遵守 little-endian PCM，而不依赖宿主机字节序；对应视图切片和端序测试已加入。
本轮新鲜自动化结果：后端 `627 passed, 6 warnings`；前端 `18` 个测试文件、`146`
项通过；前端覆盖率 Statements `87.66%`、Branches `82.42%`、Functions `88.44%`、
Lines `89.31%`；类型检查、生产构建和 12 个资源预算检查通过。`npm audit` 当前仍有
3 个 moderate 漏洞且无可用修复。本轮不执行真实乐器检验，真实设备和声学结论保持
`PENDING`。

## 当前基线

本项目用以下五类状态描述进度，避免把“代码存在”“测试通过”和“真实设备验收”混为一谈：

- **已实现**：当前检出中存在对应产品代码。
- **最终门槛自动验证**：在 `2026-07-31` 的当前实现上重新执行的完整后端测试、前端交互测试、覆盖率和生产构建。
- **手工环境诊断**：显式运行的可选依赖与本机音频设备检查；它们不参与 pytest 收集，也不能替代产品实机验收。
- **既往人工证据**：仓库在 `2026-07-30` 记录过真实吉他与浏览器人工验收；phase 0 未重跑该验收，且旧记录没有设备和浏览器明细，因此不能视为当前实机或跨浏览器结论。
- **未完成或未验证**：缺少实现、自动测试、量化结果或当前人工验收中的至少一项。

### 已实现的功能

- 音频预处理、原始信号静音门限、YIN 单音音高检测和滑动缓冲。
- 浏览器使用 `AudioWorkletNode` 聚合固定大小的单声道 Float32 PCM 帧；Worklet 脚本作为
  `audio/microphone-processor.js` 静态资源发布，不再依赖已废弃的 `ScriptProcessorNode`。
- 三类 WebSocket 客户端通过共享 PCM 编码器显式写入 little-endian 字节，并保留
  `Float32Array` 子视图的精确范围，避免把底层 backing buffer 的额外样本发给后端。
- 频率、MIDI 编号、音名、标准频率和音分偏差转换。
- 吉他 Standard、Drop D、Open G 和逐弦自定义目标音；目标调弦只参与检测后的弦匹配。
- 吉他单次分析 REST API、实时 WebSocket、固定 hop 分析、中值滤波、稳定性判定、状态滞回和静音防抖。
- Vue 吉他调音页面、浏览器麦克风采集、单声道 `float32 little-endian` PCM 分帧和 WebSocket 发送。
- 钢琴 MIDI `21-108`（`A0-C8`）单音识别、REST/WebSocket 接口、按 MIDI 音符稳定化和 88 键可视化；前端仅用稳定结果更新琴键高亮。YIN 与 WebSocket 共用采样率感知窗口：钢琴覆盖约七个 A0 周期，吉他覆盖约四个检测下限周期，避免 48 kHz 仍误用 2048 点。后端固定夹具覆盖常见采样率下的 A0/A4/C8、120 ms 衰减短音和强二/三次泛音单音。
- Vitest/jsdom 前端交互测试，覆盖麦克风启动/失败/停止、吉他/钢琴/和弦页面启动/停止/卸载、静音防抖、稳定/不稳定结果、错误/意外断开清理、重复连接守卫、旧会话隔离、断线重连中的活动会话守卫和用户停止后的待执行重连取消。
- 单次读取并严格版本化的统一评估清单、切分泄漏检查、确定性音频准备、同构任务评估器注册、钢琴产品识别器适配、隔离来源指标、支持回滚的结果发布和三类机器可读结果。
- 24 类规范大/小三和弦标签、采样率感知分析窗、STFT 功率谱、12 维色度、等权三和弦模板、余弦相似度候选排序和显式拒识；同一 `ChordRecognizer` 被 REST、WebSocket 与钢琴/吉他和弦评估器复用。
- `POST /api/chord/analyze` 保持逐窗无状态；`WS /ws/chord` 在相同解释字段之外加入 5 窗投票、3 票稳定门限、置信门限、切换滞回、短拒识保留、持续拒识/静音清屏与连接级状态隔离。
- Vue 和弦页面显示最后稳定和弦、根音、大小三和弦性质、置信度、当前候选、稳定票数、信号与连接状态；合法 JSON 仍需通过浏览器端运行时协议守卫才能进入 Pinia。
- `/practice` 懒加载练习页复用 `WS /ws/chord`：三个固定预设、3 秒连接后倒计时、严格目标顺序、稳定命中、逐和弦反馈、可解释评分与确定性建议均在前端完成；连接中的麦克风或 WebSocket 可取消，旧回调受生命周期和对象身份隔离；没有新增 practice REST/WebSocket API。
- 最后目标以 `finishedAtMs !== null` 为结算边界：历史立即按已结算 attempts 落库并释放麦克风/WebSocket，700 ms 反馈仍由独立 100 ms tick 显示且总用时冻结；反馈期间不提供开始或停止破坏性操作。
- 练习历史以版本化的浏览器本地记录保存到 `smarttuner.practice.history.v1`：只保存预设、标签、时间与统计，最多 50 条、按完成时间倒序；不保存音频、PCM、设备信息或身份信息。损坏/未知版本不覆盖原数据，单条坏记录可清洗并给出提示；任何已读取的原始值（包括不可恢复值）都可通过“清空历史”复位，读取异常不会假称存在可清空数据。
- GuitarSet、Isolated Guitar Chords 和 University of Iowa MIS Piano 的固定版本下载/校验、标签映射、不可变清单、公开样本评估、24 类混淆矩阵、失败案例和图表；原始音频不进入 Git。
- 开发集锁定的 36 bins/octave CQT 稳态和弦评估器，以及窗口、确定性白噪声、合成/真实、产品 STFT hop、稳定化抖动和后端稳态片段延迟实验。实验标识明确区分离线 CQT 与产品实时 STFT。

### 尚未完成或尚未验证

- 钢琴真实乐器完整量化验收；2026-08-01 已保存一次外放音源 B5 实时输入截图，
  U01 也明确将基础实机识别子项人工确认为通过。但 27 次规定单音、20 次启停和
  完整环境元数据没有执行，不能据此生成准确率、音分或延迟结论。
- 公开钢琴指标已产生但失败：Iowa 33 条首次固定切片 accuracy `0.4848`，正确样本平均绝对音分误差 `11.30 cents`，未达到 `95% / 10 cents`。后验诊断不能覆盖该分数。
- 和弦 Isolated 单演奏者测试 Macro-F1 `0.9650` 通过，但 GuitarSet 跨演奏者测试只有 `0.6102`；不能把前者外推为跨演奏者泛化。
- 产品 STFT + 稳定器的后端稳态片段首次 stable P95 最低为 `656.0 ms`，未达到 500 ms；浏览器麦克风、网络和绘制尚未计入。
- 真实吉他/钢琴和弦、转位/泛音/延音、Chrome/Edge、真实设备 10 分钟运行和完整端到端稳定显示延迟仍未验收；合成 PCM + 真实 HTTP/WebSocket 的 600 秒单进程运行已单独通过。
- Stage 5 的真实浏览器流程、麦克风权限、真实吉他/外放 C→G→Am→F、刷新后的实际恢复，以及 Chrome/Edge 验收；当前仅自动化模拟通过。
- Stage 6 的 Chrome/Edge 跨浏览器与真实设备集中验收，以及基于该验收镜头剪辑的最终真实设备演示视频。论文内容稿、需求/架构/算法/API/测试文档、答辩 PPT、讲稿、分镜和录制清单已经生成，见[毕业设计交付物索引](docs/DELIVERABLES_INDEX.md)。
- `experiments/README.md` 记录统一评估契约与 Stage 4 复现命令；公开音频和临时结果目录不跟踪，固定元信息、清单、原始结果副本和图表已纳入仓库。

## Phase 0 验证快照（2026-07-31）

### 最终文档 diff 自动验证

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 后端完整测试 | `$env:PYTHONPATH='.'; python -m pytest -q` | `305 passed, 4 warnings` |
| 前端类型检查与生产构建 | `npm run build` | 通过；生成 JavaScript chunk 约 `1,053.87 kB`，Vite 给出 `>500 kB` 警告 |

### 手工环境诊断

以下诊断已移至 `Backend/scripts/`，只在显式执行时加载 PyTorch 或查询 PortAudio 设备：

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| ML 环境检查 | `python scripts/check_environment.py` | 退出码 `1`；PyTorch 加载 `nvfuser_codegen.dll` 仍报 Windows `WinError 126`，脚本输出可操作诊断且无 traceback |
| 音频设备列表 | `python scripts/list_audio_devices.py` | 退出码 `0`；列出 36 个设备，默认输入设备为 `1` |
| 前端依赖审计 | `npm ci` | 7 个漏洞（2 moderate、5 high）；phase 0 未修复 |

Phase 0 当时使用 Python `3.12.3`、Node `22.16.0` 和 npm `10.9.2`；当时的单体依赖清单与活动环境不一致，因此该历史快照本身不代表从空环境安装成功。Stage 6 已另用 Python 3.11 干净环境和拆分后的精确锁完成复装验证，见[从零安装说明](docs/INSTALLATION.md)；这里保留旧描述是为了让阶段证据可追溯。

**Stage 0 状态：通过。** 完整后端测试与前端生产构建均已在最终实现上通过。PyTorch DLL、依赖漂移、前端审计警告以及真实乐器/浏览器验收仍是后续工作，不能因本阶段通过而视为解决。

## Stage 1 自动化与运行中链路快照（2026-08-01 至 2026-08-02）

本轮增加固定版本的 Vitest `0.34.6`、V8 coverage `0.34.6`、Vue Test Utils `2.4.6` 与 jsdom `22.1.0`。组件测试只窄化替代 Element Plus、路由展示及外部音频/WebSocket 边界，Pinia 状态转换仍由真实 store 执行。

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| 前端完整测试 | `npm test` | `6 passed` 测试文件，`47 passed` 测试 |
| 前端 V8 覆盖率 | `npm run test:coverage` | 全量生产源码 `src/**/*.{ts,vue}`（仅排除 `src/**/*.test.ts`）：Statements `90.33%`、Branches `86.17%`、Functions `83.33%`、Lines `90.33%` |
| 前端类型检查与生产构建 | `npm run build` | 通过；JavaScript chunk `1,057.02 kB`（gzip `350.19 kB`），仍有 Vite `>500 kB` 警告 |
| 前端依赖审计 | `npm audit` | 退出码 `1`；`16 vulnerabilities`（2 low、2 moderate、10 high、2 critical），当前依赖链中部分问题无可用修复 |
| 后端完整回归 | `$env:PYTHONPATH='.'; python -m pytest -q` | `439 passed, 4 warnings` |
| 真实 Uvicorn/WebSocket 合成网络 smoke | 2026-08-02 分别以 `--sample-rate 16000`、`48000`、`96000` 运行 `python -m scripts.check_live_websockets --host 127.0.0.1 --port 18001` | 三次退出码均为 `0`；健康检查及标准调弦 D2、Drop D 的 D2、钢琴 A0、钢琴 A4 四条探针均返回 `silence:false`、`stable` 和预期音名/目标；`18001` 是本轮隔离验证使用的临时端口 |
| 统一评估合成链路 smoke | 生成 8 个合成钢琴音后运行清单 CLI | 8/8 识别且分类正确；accuracy、coverage、macro-F1 均为 `1.0`，正确样本平均绝对音分误差 `4.33` |

覆盖的关键交互包括：麦克风不支持/拒绝/部分启动失败与幂等清理；真实采样率及 PCM 帧复制；吉他和钢琴启动、停止与卸载；两页在麦克风启动未决、旧会话回调和重复点击下的隔离；稳定、不稳定和防抖静音；后端错误、连接错误及钢琴意外远端关闭；钢琴稳定读数的音名、MIDI、频率、音分和键盘高亮；钢琴页面还明确提示多键输入产生的单音读数不代表和弦识别成功。两种 WebSocket 客户端都有直接测试；吉他侧额外验证 little-endian 编码、意外断线重连、连接中的 Promise 复用、旧 socket 迟到事件隔离，以及重连窗口保持单一活动会话并可由用户停止。

`check_live_websockets` 必须在另一个终端已启动无 `--reload` 的 Uvicorn 后运行。它通过真实本机 HTTP/TCP WebSocket 发送与浏览器相同格式的合成 PCM，并检查完整健康/稳定响应字段、JSON 类型、有限数值、`3–5` 个稳定样本、调音状态语义与频率—音分一致性。它仍只能证明当前运行进程的 L3 网络与产品链路，不能证明浏览器权限、麦克风、声卡或真实乐器。

统一评估框架的清单、指标、产品钢琴识别器 runner、CLI、可回滚覆盖与合成 smoke 说明见 [experiments/README.md](experiments/README.md)。可恢复样本错误会留下可检查结果并令 CLI 返回非零；未知程序错误会中止且保留既有完整结果。发布流程不宣称跨崩溃/断电的三文件整体原子性。合成结果只证明评估链路，不能替代公开数据准确率或真实钢琴验收。

**Stage 1 阶段推进状态：通过（含已记录的用户验收例外）。** 前端关键交互测试与统一评估框架已实现；2026-08-01 的[B5 实时链路观察](docs/acceptance/evidence/2026-08-01-piano-b5-live-observation.md)证明一次外放音源经浏览器麦克风输入后，页面展示 B5、MIDI 83、1005.3 Hz、+30.4 cents 并高亮对应琴键，U01 随后明确要求将本轮基础实机识别直接视为通过并进入下一步。预检发现的 48 kHz A0→A#0 已由采样率感知窗口修复，自动测试覆盖 16/44.1/48/96 kHz 的 A0/A4/C8，16/48/96 kHz 运行中网络 smoke 均通过；它们仍属于合成证据。[完整钢琴验收表](docs/acceptance/PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)继续保留 `IN PROGRESS`，因为该用户决定不会生成缺失的 27 音、20 次启停、音分、延迟或环境数据；这些量化债务转入 Stage 4/6 和最终论文验收，不能据此宣称对应指标达标。

## Stage 2 和弦逐窗基线快照（2026-08-02）

| 检查项 | 命令/范围 | 结果 |
| --- | --- | --- |
| 后端完整回归 | `$env:PYTHONPATH='.'; python -m pytest -q` | `497 passed, 4 warnings` |
| 和弦算法与 API 聚焦测试 | `python -m pytest -q tests/test_chord.py tests/test_chord_api.py` | `42 passed, 4 warnings`；覆盖 24 类、转位、拒识、采样率、REST、文本/非法/非有限 WS、断开与 1024 样本 hop |
| Stage 2 核心行覆盖率 | Python 标准库 `trace --count --missing --summary`，聚焦上述 42 项 | `app.chord.*` 各文件 `84%–97%`；和弦 REST `94%`，和弦 WS `89%`。当前环境没有 `pytest-cov/coverage.py`，因此该口径不与 V8 覆盖率混用 |
| 前端完整测试与覆盖率 | `npm test`；`npm run test:coverage` | `6 passed` 文件、`47 passed` 测试；Statements/Lines `90.33%`、Branches `86.17%`、Functions `83.33%` |
| 前端类型检查与生产构建 | `npm run build` | 通过；JavaScript chunk `1,057.02 kB`（gzip `350.19 kB`），仍有 Vite `>500 kB` 警告 |
| 真实 Uvicorn/WebSocket 合成网络 smoke | 临时端口 `18004`，分别使用 16/48/96 kHz | 三次退出码均为 `0`；健康检查、吉他 Standard/Drop D、钢琴 A0/A4 和 C major 共五条探针通过；进程已关闭且端口已释放 |
| 只读代码审查 | 核心算法/API/评估/测试与修复后复核 | 无 Critical/Important/Minor 遗留；审查指出的默认置信门限死分支、DC-only、文本/NaN WS、消息 hop 与舍入边界均以测试修复 |

运行中 C major 探针在 16/48/96 kHz 分别返回 `C_major`，分析窗口为 4096/12288/24576，单次响应中的 `analysis_time_ms` 分别为 25.43/4.38/10.06 ms。16 kHz 首次值包含库预热，三点都不是统计 P95，也不包含浏览器、麦克风、稳定投票和 UI；不得据此声称满足 500 ms 端到端稳定显示门槛。

**Stage 2 状态：通过。** 24 类大/小三和弦逐窗算法、显式 no-chord、REST、原始窗口 WebSocket、评估适配、测试和实现文档已完成当前阶段门槛。合成夹具和 C major 网络探针不能替代独立公开/真实测试集的 Macro-F1、真实吉他/钢琴和弦、转位/延音或浏览器麦克风验收；时间稳定化与实时前端页面属于 Stage 3。

## Stage 3 实时和弦与时间稳定化快照（2026-08-02）

| 检查项 | 命令/范围 | 结果 |
| --- | --- | --- |
| 后端完整回归 | `$env:PYTHONPATH='.'; python -m pytest -q` | `522 passed, 4 warnings` |
| 和弦稳定器/API/smoke 契约 | `python -m pytest tests/test_chord_stabilizer.py tests/test_chord_api.py tests/test_live_websocket_smoke.py -q` | `107 passed, 4 warnings`；覆盖投票、切换、交替拒识/静音清屏、间隔重置、连接隔离和 stable 网络契约 |
| Stage 3 核心行覆盖率 | Python 标准库 `trace --count --missing --summary`，聚焦稳定器与和弦 API 的 27 项测试 | `chord_stabilizer.py 99%`、和弦 REST `95%`、和弦 WS `89%`；当前环境没有 `coverage.py`，不与 V8 口径混用 |
| 前端完整测试与覆盖率 | `npm run test:coverage` | `8 passed` 文件、`67 passed` 测试；Statements/Lines `91.73%`、Branches `86.71%`、Functions `87.50%` |
| 前端类型检查与生产构建 | `npm run build` | 通过；JavaScript chunk `1,064.45 kB`（gzip `352.53 kB`），仍有 Vite `>500 kB` 警告 |
| 真实 Uvicorn/WebSocket 合成网络 smoke | 临时端口 `18082`，16/48/96 kHz | 三次五探针全部退出码 `0`；C major 均在 3 票后返回 `C_major / stable`；进程已关闭且端口已释放 |
| 本地浏览器页面检查 | 临时 Vite `3001` + 后端 `18083` | 审查前候选版本的 `/chord` 路由、三页导航、初始状态、无横向溢出、`/piano ↔ /chord` 切换和控制台零错误通过；未申请麦克风权限。审查后只改清理竞态和票数文案，并重新通过组件测试/构建，未重复浏览器检查 |

审查修复后的 C major 合成探针在 16/48/96 kHz 的 stable 响应中，`analysis_window_size` 分别为 4096/12288/24576，单次 `analysis_time_ms` 为 2.92/5.51/10.58 ms。这只是三次运行中的单次算法耗时，不是统计 P95，也不含麦克风、网络排队、3 窗等待和页面绘制，不能用来声称满足 500 ms 端到端指标。

**Stage 3 状态：通过（自动化、L3 合成网络与页面渲染范围）。** 时间稳定化、实时协议、页面、生命周期、运行时 JSON 校验和从零实现导读已经落地。真实和弦麦克风/乐器效果、公开数据 Macro-F1、P95 稳定显示延迟与 Chrome/Edge 双浏览器仍属于 Stage 4/6 验收，当前结论不覆盖这些边界。

## Stage 4 公开样本与实验快照（2026-08-02）

公开数据和实验的完整来源、参数、命令、原始结果、图表、结论与局限性见 [Stage 4 实验报告](docs/experiments/stage4/STAGE4_REPORT.md)。

证据链同时绑定 manifest SHA、所选音频集合 SHA 和 `requirements-stage4-lock.txt` SHA；开发集 7 候选账本选回 `locked-768`。汇总器会从 predictions 重算指标/混淆矩阵，并通过 staging 整目录发布，避免同长度陈旧 raw 或中断写入被包装成一致结果。

| 实验 | 结果 | 判定边界 |
| --- | --- | --- |
| Iowa 真实钢琴单音 | N=33；accuracy `0.4848`；coverage `0.6970`；正确样本 MAE `11.30 cents` | **失败**；单钢琴/演奏者，固定切片暴露不等长前导空白、弱音门限和高音次谐波问题 |
| GuitarSet development | N=543；Macro-F1 `0.7592` | 只用于锁定 CQT 与门限，不是最终测试 |
| GuitarSet 跨演奏者 test | N=973；Macro-F1 `0.6102`；major/minor accuracy `0.6843/0.5827` | **失败**；证明跨演奏者泛化不足 |
| Isolated Guitar Chords test | N=144；Macro-F1 `0.9650`；accuracy `0.9653`；coverage `1.0` | **通过最低指标**；仅单演奏者、单吉他、768 ms 离线稳态片段 |
| 白噪声 | clean 至 10 dB 保持 Macro-F1 `0.9650`；0 dB 降到 `0.9174` | 只覆盖确定性加性白噪声，不覆盖房间/人声/混响/AGC |
| 产品 STFT 首次 stable | hop 512/1024/2048 的 P95 为 `694.4/656.0/755.2 ms` | **未达 500 ms**；只从后端内存中的稳态片段起算，非浏览器端到端 |
| 抖动 | hop 1024 的 raw/stabilized 可见标签变化率 `0.0441/0.00351` | 稳定器减抖有效，但 stable 不等于 correct |
| 合成/真实 | 锁定 CQT：24 类合成 `1.0`，隔离真实 `0.9650`，跨演奏者真实 `0.6102` | 合成只适合 smoke，不能稀释真实失败 |

**Stage 4 状态：实验设施与量化证据完成，指标并非全部通过。** 和弦存在一个满足最低 Macro-F1 的外部测试，可进入 Stage 5 练习闭环；钢琴公开样本、和弦跨演奏者和 500 ms 实时门槛仍是最终毕业设计的阻塞性质量债务。用户决定此前基础钢琴人工验证直接按通过推进，这不会生成缺失的浏览器、延迟或准确率数字。

Stage 4 代码基线为后端完整回归 `580 passed, 6 warnings`；Python 标准库 trace 的核心行覆盖率为 `ChordRecognizer 84%`、Stage 4 CQT `93%`、`PianoEvaluator 100%`、`PianoRecognizer 90%`、evaluation runner `93%`。这些历史算法质量债务仍有效；Stage 5 的新增前端自动化、全量覆盖率和构建摘要以[本轮验收报告](docs/acceptance/STAGE5_CHORD_PRACTICE_ACCEPTANCE.md)为准。

## 项目结构

```text
SmartTuner/
├── Backend/
│   ├── app/
│   │   ├── api/           # 吉他、钢琴与和弦 REST/WebSocket 接口
│   │   ├── audio/         # 音频采集辅助与预处理
│   │   ├── chord/         # STFT 色度、24 类模板、拒识与逐窗识别
│   │   ├── evaluation/    # 清单、音频准备、指标、评估器注册与结果编排
│   │   ├── music/         # 频率、MIDI、音名转换
│   │   ├── piano/         # 钢琴单音识别
│   │   ├── pitch/         # 音高检测
│   │   ├── realtime/      # 缓冲、稳定化与调音流程编排
│   │   ├── tuning/        # 吉他目标调弦与判定
│   │   └── main.py        # FastAPI 入口
│   ├── tests/             # 后端算法、实时流程与 API 测试
│   └── requirements.txt
├── experiments/
│   └── README.md          # 评估契约；生成音频/结果不跟踪
├── docs/
│   ├── IMPLEMENTATION_GUIDE.md  # 从音频输入到界面输出的逐功能实现导读
│   ├── experiments/stage4/      # 原始评测副本、汇总表、图表与实验报告
│   └── acceptance/              # 真实设备协议与 Stage 5 验收报告
├── Frontend/
│   ├── src/
│   │   ├── api/           # HTTP / WebSocket 客户端
│   │   ├── audio/         # 浏览器麦克风采集
│   │   ├── components/    # 音符、音分仪表与钢琴键盘
│   │   ├── practice/      # 预设、纯状态机、评分与版本化历史
│   │   ├── stores/        # Pinia 状态管理
│   │   └── views/         # 吉他调音、钢琴单音、和弦与练习页面
│   ├── package.json
│   └── package-lock.json
├── README.md
└── PROJECT_PLAN.md
```

## 技术栈

- 后端：Python 3.11、FastAPI、Uvicorn、NumPy、SciPy、librosa；`sounddevice` 只属于可选本机录音诊断。
- 音频算法：YIN 单音检测、STFT 功率谱、12 维色度、三和弦模板余弦排序、窗口投票与切换滞回、短时音频处理、频率—MIDI—音名映射和音分误差计算。
- 前端：Vue 3、TypeScript、Vite、Pinia、Element Plus。
- 通信：WebSocket 传输单声道 `float32 little-endian` PCM 音频流。

## 环境准备

建议使用 Python 3.11，以及 Node.js `20.19+` 或 `22.12+`。Stage 6 已用 Python `3.11.15` 在空环境复装产品锁与开发锁；完整步骤、依赖分层和证据边界见[从零安装说明](docs/INSTALLATION.md)。

### 后端依赖

从仓库根目录执行可复现产品安装：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\Backend\requirements-py311-runtime-lock.txt
.\.venv\Scripts\python.exe -m pip check
```

开发测试改装 `Backend/requirements-py311-dev-lock.txt`。PyTorch/TensorFlow/CREPE、PortAudio 与 Stage 4 历史实验各有独立文件，不能混入产品锁。本机旧 Anaconda 的 PyTorch 仍可复现 `nvfuser_codegen.dll / WinError 126`；请按安装文档在独立环境中依据官方选择器修复，该可选问题不参与浏览器产品测试收集。

### 前端依赖

在 `Frontend` 目录执行：

```powershell
npm ci
```

## 启动方式

### 启动后端

```powershell
cd Backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

服务启动后可访问：

- API 根信息：`http://localhost:8000/`
- 接口文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/api/tuning/health`
- 吉他实时调音：`ws://localhost:8000/ws/tuner`
- 钢琴实时单音：`ws://localhost:8000/ws/piano`
- 和弦单次分析：`http://localhost:8000/api/chord/analyze`
- 和弦实时稳定识别：`ws://localhost:8000/ws/chord`
- 和弦练习页面：`http://localhost:3000/practice`（复用上面的 WebSocket）

### 启动前端

```powershell
cd Frontend
npm run dev
```

Vite 将输出本地访问地址，后端默认监听 `localhost:8000`。浏览器麦克风需要 HTTPS 或 `localhost` 安全上下文及用户授权。

如果本机无法绑定 8000 端口，可将后端改到其他本机端口，并在启动 Vite 前配置同一个
WebSocket origin；例如：

```powershell
# Backend 终端
python -m uvicorn app.main:app --host 127.0.0.1 --port 18000

# Frontend 终端
$env:VITE_BACKEND_WS_ORIGIN='ws://127.0.0.1:18000'
npm run dev
```

`VITE_BACKEND_WS_ORIGIN` 只接受不含路径、查询或凭据的 `ws://` / `wss://` origin。
未设置时仍使用 `ws://localhost:8000`；它不等于已经完成生产 HTTPS/WSS 验收。

## API 概览

### 吉他调音

`GET /api/tuning/health`

返回服务状态与版本号。

`POST /api/tuning/analyze`

请求体示例：

```json
{
  "audio": [0.0, 0.12, -0.08],
  "sample_rate": 16000,
  "target_notes": ["E4", "B3", "G3", "D3", "A2", "D2"]
}
```

`target_notes` 可省略；省略时使用标准吉他调弦。传入时按目标序号排序，支持 `E2`、`C#4`、`Bb3` 等音名。响应包含检测频率、音名、目标弦、目标频率、音分偏差、调音状态和 MIDI 编号。

`WS /ws/tuner?sample_rate=16000&target_notes=["E4","B3","G3","D3","A2","D2"]`

- 客户端发送单声道 `float32 little-endian` PCM 二进制数据。
- 服务端返回调音 JSON；无有效音高时返回含 `"silence": true` 的响应。
- `target_notes` 是 JSON 编码的查询参数。前端提供 Standard、Drop D、Open G 和逐弦自定义目标。

### 钢琴单音识别

`POST /api/piano/analyze`

- 请求体包含 `audio`（单声道 PCM float 列表）与可选 `sample_rate`。
- 返回 `A0-C8` 范围内最近键的音名、MIDI 编号、频率和音分误差；静音、弱信号或范围外结果返回 `422`。

`WS /ws/piano?sample_rate=16000`

- 客户端发送单声道 `float32 little-endian` PCM 二进制数据。
- 服务端返回的 `signal_state` 为 `stable`、`unstable` 或 `silence`；仅稳定结果用于更新琴键高亮。

### 基础和弦识别

`POST /api/chord/analyze`

- 请求体包含 `audio`（单声道 PCM float 列表）和 `sample_rate`（`8000-192000`）。
- 音频不足、静音、去直流后无频谱能量、低相似度、低和弦音占比、候选歧义或低置信启发值会返回 HTTP `200` 的显式 no-chord 结果，并通过 `rejection_reason` 解释原因；格式和采样率错误返回 `422`。
- `confidence` 是由最佳模板相似度与前两名分差构成的可解释启发值，不是经过校准的概率。

`WS /ws/chord?sample_rate=16000`

- 客户端发送单声道 `float32 little-endian` PCM 二进制数据；后端会在消息内部按 1024 样本边界分块，因此 2048 或更大的合法消息不会丢失已跨过的分析 hop。
- 响应保留 REST 的逐窗解释字段，并加入 `signal_state`、`stability`、`sample_count` 和 `clear_display`。最近 5 窗至少 3 个同标签且最新窗口同意主导标签时才 stable；短拒识保留旧显示，连续 3 次拒识或静音才清屏。
- 前端页面为 `http://localhost:3000/chord`；主和弦只由 stable 更新，unstable 候选单独展示。

没有独立的和弦练习后端 API：`/practice` 复用 `WS /ws/chord` 的受运行时守卫保护的识别结果；练习状态、评分、建议和历史均在前端完成。

## 测试与构建

后端完整测试：

```powershell
cd Backend
$env:PYTHONPATH='.'
python -m pytest -q
```

手工环境与设备诊断（不属于 pytest）：

```powershell
cd Backend
python scripts/check_environment.py
python scripts/list_audio_devices.py
```

前端生产构建：

```powershell
cd Frontend
npm run build
```

前端完整测试与覆盖率：

```powershell
cd Frontend
npm test
npm run test:coverage
```

本轮 Stage 5 自动化结果：后端 `580 passed, 6 warnings`；前端 `14` 个测试文件、`131` 项测试通过；V8 Statements/Lines `92.71%`、Branches `88.26%`、Functions `91.27%`，其中 `Practice.vue` Statements/Lines `99.70%`、Branches `92.02%`、Functions `94.11%`。构建生成独立 `Practice` JavaScript `24.43 kB`（gzip `8.70 kB`），但主 index `1066.15 kB`（gzip `353.01 kB`）仍触发 `>500 kB` 警告。

Stage 6 当前已完成 Python 3.11 产品/开发精确锁复装、前端构建治理、系统门禁 v2 和应用内浏览器自动静态检查。正式门禁在干净提交 `dd2e6f3` 上得到后端 `618 passed, 2 warnings`；前端 `15` 个文件、`136 passed`，Vitest 4 AST 覆盖率 Statements `87.15%`、Branches `81.77%`、Functions `87.38%`、Lines `88.95%`。四页面均懒加载，Element Plus 按需，主入口 `135.57 kB`（gzip `51.60 kB`），12 个资源预算通过，`npm audit` 为 0。schema 2 的 L3 合成网络持续运行达到 `600.094 s`、`1942/1942` 五探针轮、`9710` 个稳定响应和零错误；整轮 P50/P95/最大为 `62/78/109 ms`，暖机后 RSS 终点与最大采样均增长 `12365824 bytes`（约 `11.79 MiB`），低于门槛。原始结果保存[机器 JSON](docs/acceptance/evidence/2026-08-12-stage6-system-soak-v2.json)和[人读摘要](docs/acceptance/evidence/2026-08-12-stage6-system-soak-v2.md)。应用内浏览器的四路由、桌面/手机布局、88 键和练习空态通过且控制台零 warning/error；这些自动证据仍不替代 Chrome/Edge、麦克风、真实乐器、UI paint 或端到端稳定显示延迟。

Stage 5 验收详情见 [和弦练习验收报告](docs/acceptance/STAGE5_CHORD_PRACTICE_ACCEPTANCE.md)，Stage 6 当前证据见[系统验收报告](docs/acceptance/STAGE6_SYSTEM_ACCEPTANCE.md)，从零实现与排障见[实现导读](docs/IMPLEMENTATION_GUIDE.md)。Stage 7 的自动材料已经收敛到[毕业设计交付物索引](docs/DELIVERABLES_INDEX.md)，包括可编辑论文 DOCX、13 页答辩 PPTX、讲稿、演示分镜和证据账本；最终真实设备视频只能在 Chrome/Edge/设备集中人工协议回填后制作。Stage 4 暴露的钢琴、跨演奏者和弦和实时 P95 缺陷已如实进入论文与幻灯片，只能用新的隔离 holdout 修复复测。
