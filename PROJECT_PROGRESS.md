# SmartTuner 项目进度、实施记录与路线图

## 2026-12-27｜摄像头预览与生命周期

- 在 `/practice/piano` 增加可选摄像头预览。仅申请视频，画面留在浏览器内。
- 支持开启、取消、关闭、权限与设备错误提示、断开处理和退出页面释放轨道。迟到的授权结果会被释放。
- 新鲜验证通过前端 27 个测试文件、167 项测试、类型检查、生产构建及资源预算。Chrome 虚拟摄像头预览、关闭、重启与路由退出检查通过。
- 真实摄像头、权限弹窗和 Edge 实机检查仍待完成。人工校准、坐标映射及 Canvas 提示尚未实现。
- 详见[开发记录](docs/records/development/IMPLEMENTATION_LOG_2026-12-27.md)。

## 最新固化快照（2026-11-10 第二轮）：按 P1 计划执行 T2，「边界半音不稳」前提证伪

在 `codex/piano-boundary-decision` 上执行 P1 计划 T2（钢琴低/中音区边界半音稳健判决）。
该分支从 T1 分支顶端建立而非 `main`：P1 计划文档与 T1 证据都只在 T1 分支上，`main` 尚无
`docs/plans/P1_QUALITY_IMPLEMENTATION_PLAN.md`；T1 产品零改动且计划第 4 节本就把 T1/T2
定义为串行。这是第 6.1 节「从 main 切分支」的一处有记录偏离。

1. 新增 `Backend/scripts/prototype_piano_boundary_decision.py`：只在开发诊断集（冻结 33 文件、
   起音对齐重切）上跑一次产品识别拿到 f0，再用纯函数重新判决；不改产品文件、不改吉他路径、
   不改 5e-4 门限与 MIDI 21–108 范围。holdout 证据**只读已发布 `predictions.csv`** 反推 f0，
   不加载音频、不重复预测、不用于选参。
2. **前提证伪**：低/中音区 5 条失败（计划写 4 条）中，距期望键 ±65 cents 内的为 **0/5**。
   反推距离依次 `+110.26` / `-86.85` / `-1226.81` / `-1186.55` cents，另有 1 条 pp 拒识；
   证据表里的 10–13 cents 是相对**预测**音符的偏差，说明 YIN 稳定锁在相邻弦共振、
   低八度/次谐波上，不是「±50 cents 判决边界抖动」。应修正计划 2.1 节的描述为
   「2 个相邻键误锁 + 2 个八度/次谐波锁错 + 1 个 pp 拒识，失败发生在 f0 估计阶段」。
3. 开发诊断集基线 `accuracy 0.7273 / coverage 1.0000`（24 正确、3 个 ±1 半音、
   6 个八度/次谐波类、0 拒识）；正确样本 f0 相对最近键系统偏高 mean `+12.02` cents、
   max `+43.09` cents，且 3 个 ±1 错误方向不一致。
4. 扫描 51 个判决规则（全局音分平移 14 + 边界带平移 36 + 产品基线 1；「音分似然」在均匀
   先验下数学等价于全局 bias，不另立规则）：5 个把 accuracy 抬到 `0.7576` 的规则全部让
   真实 `ff.C8` 录音被推出 21–108 变成拒识（coverage `1.0000→0.9697`），并把
   `+30 cents` 走音 A4 判成 A#4；8 个无新增夹具回归的规则 accuracy 与基线持平、
   coverage 同样下降。`report.json` 的 `verdict.acceptance_candidates = []`。
5. 结论：**产品代码零改动**，按 T2 验收走证伪路径，不做 holdout v2 A/B。证据在
   `docs/experiments/stage4/piano-boundary-decision-prototype/`
   （`diagnosis.csv` / `holdout_distance_diagnosis.csv` / `report.json` /
   `ab_summary.md` / `README.md` 证伪报告）。`Backend/tests/test_piano.py` 新增 2 个护栏测试，
   锁定 ±50 cents 硬边界与「+43 cents 的 C8 仍判 108」。

本轮新鲜验证：后端 `650 passed, 2 warnings`（清小写代理变量 + 根 `.venv` junction 前置）；
前端在锁定依赖 Vitest 4.1.12 / Vite 8.3.5 上 `18` 文件 `146` 项通过、类型检查、生产构建与
12 项资源预算 PASS。证据层级仍只有自动测试 + 开发诊断 + 合成信号，Stage 6 保持 `IN PROGRESS`。
下一枪应为 T3（pYIN 式多帧时序）或按 3.3 节建立全新的未见高音样本集；单窗阈值/谱峰类方向
至此已全部证伪。

## 最新固化快照（2026-11-10）：按 P1 计划执行 T1，钢琴次谐波守卫方向证伪

把 `docs/plans/P1_QUALITY_IMPLEMENTATION_PLAN.md` 纳入版本库（此前是未跟踪文件），
并按其第 6 节单任务协议在 `codex/piano-subharmonic-guard` 上执行 T1：

1. 新增 `Backend/scripts/prototype_subharmonic_guard.py`：不改产品代码，把候选判据临时注入
   `app.pitch.pitch_detector.high_register_f0`，在冻结的 33 文件开发诊断集（起音对齐重切）上
   做基线复现与 A/B，附确定性合成反例与白噪声误触发探针。
2. 基线（开发诊断集）：产品 v2 `accuracy 0.7273 / coverage 1.0000 / 高音区 0.5000`。
   33 个文件里真正触发次谐波守卫的**只有 1 个**（`iowa-Piano.pp.Bb6`），且开发集不含
   A#7/Bb7 家族；holdout v2 的 3 个 Bb7 失败无法在合规开发数据上复现。
3. 三个候选都不满足产品化门槛：保守的谐波支撑豁免（B/B2 及 4 组阈值扫描）改变 0 个预测；
   加权谐波和（C）虽把 pp.Bb6 修对（`0.7273→0.7576`），却在合成反例「真 f0=900 Hz +
   强三次谐波」上返回 `2700.1 Hz`，把谐波误当基频，牺牲拒识能力。
4. 结论：**产品代码零改动**，按 T1 验收走证伪路径，不做 holdout v2 A/B（避免把已查看
   holdout 变成又一次调参）。证据在
   `docs/experiments/stage4/piano-subharmonic-guard-prototype/`
   （`features.csv` / `report.json` / `ab_summary.md` / `README.md` 证伪报告）。
5. `Backend/tests/test_spectral_assist.py` 新增 3 个护栏测试（两个真低 f0 谐波必须拒绝、
   一个记录当前已知缺口），防止未来候选重蹈 C 的错误。

本轮新鲜验证：后端 `648 passed, 2 warnings`（Python 3.11.15，前置需清小写代理变量并恢复
根 `.venv`）；前端按 lock 重新 `npm ci`（Vitest 4.1.12 / Vite 8.3.5 / audit 0）后
`18` 文件 `146` 项通过、类型检查、生产构建与 12 项资源预算通过。证据层级仅为自动测试 +
开发诊断 + 合成信号，Stage 6 仍为 `IN PROGRESS`。本机环境处置（纯本地，不入提交）：
恢复完整 `node_modules` 时发现旧树为升级前版本，已移入 `.worktrees/nm-old-20261110/` 后
按 lock 重装；根 `.venv` 以 junction 指向 phase0 的 Python 3.11 虚拟环境。

## 最新固化快照（2026-11-03 晚间）：钢琴产品改动 v2——门限 + 高音区频谱辅助，新 holdout A/B 获胜

在开发诊断集上完成两项钢琴专用产品改动（吉他路径零改动），并在**第三个未见 holdout** 上与 v1 做 A/B：

1. **钢琴专用静音门限 5e-4**（原与吉他共用 1e-3）。pp 覆盖率 0.636→1.000（开发集）；噪声探针：3e-4 白噪声 0/100 误触发，5e-4–1e-3 噪声带经 YIN 误报 57/100（已量化接受，稳定器兜底）。
2. **高音区频谱辅助**（`app/pitch/spectral_assist.py`）：CMNDF 调试证实高音区 YIN 在真实周期处平坦（C8≈1.11）而频谱峰清晰；辅助在最强峰 ≥1500 Hz 且无显著次谐波时修正 f0，只修正不复活，噪声零新增误触发。

**A/B（holdout v2，33 个全新未见文件，v1 = `8331b50`）**：

| 配置 | accuracy | coverage | MAE | high | pp acc | pp cov |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 对照 | 0.6364 | 0.9091 | 11.61 | 0.2222 | 0.3636 | 0.7273 |
| **v2** | **0.6970** | **0.9697** | 11.42 | **0.4444** | **0.4545** | **0.9091** |

v2 在同一批未见文件上 accuracy +6.1 点、高音区翻倍、ff/mf 均 0.8182 且覆盖率 1.0。剩余失败：4 个低/中音区边界半音（历史钢琴走音）、3 个 A#7/Bb7 家族、2 个次谐波、1 个 pp 拒绝。95% 目标仍未达到。证据在 `docs/experiments/stage4/piano-holdout-v2-{v1control,v2}/`；后端套件 645 passed。

## 最新固化快照（2026-11-03）：钢琴准确率攻关——协议改进 + 未见 holdout 重测

按 P1 计划把 Iowa 33 条降为开发诊断集，做了两件事并各留证据：

1. **评测协议改进：起音对齐切片**。原固定 0.15 s 切片对前导空白不统一的文件
   （如 A0 起音在 4.01 s）全是静音。新协议用预测无关的确定性规则（10 ms 帧、
   峰值相对 −40 dBFS 首帧 + 20 ms 保护）重切。开发集上：accuracy `0.4848 →
   0.6364`，coverage `0.6970 → 0.8485`。
2. **未见 holdout 新测试（唯一一次）**：33 个从未预测过的文件，选择规则在预测前
   固定（每个力度取开发集之外等距 11 音），哈希固定下载字节，证据发布在
   `docs/experiments/stage4/piano-holdout-evaluation/`。

| 证据 | accuracy | coverage | 正确样本 MAE |
| --- | ---: | ---: | ---: |
| 历史基线（2026-08，固定切片） | 0.4848 | 0.6970 | 11.30 |
| 开发诊断（起音对齐，已见文件） | 0.6364 | 0.8485 | 10.33 |
| **新测试（起音对齐，未见文件）** | **0.6970** | 0.8485 | **9.70** |

结论：MAE 达标（10 音分），accuracy 距 95% 仍远；缺口是 pp 覆盖率（5/11 个 pp 被
`1e-3` 原始 RMS 门限拒绝）和高音区次谐波（`B7→A3`、`D7→D5`、`B7→B6`）。在开发集上
验证并放弃三类修复（单窗频谱八度校正、`trough_threshold` 调整、逐帧选帧），结论：
剩余缺口需要 pYIN 式多帧时序建模或学习模型对比。新增
`Backend/scripts/prepare_iowa_piano_holdout.py`、`prepare_iowa_piano_dev_onset_manifest.py`
与 `Backend/tests/test_iowa_piano_holdout.py`；数据集 `experiments/datasets/iowa-piano-2001-holdout/`
（音频 gitignore，元数据三件套入库）。

## 最新固化快照（2026-11-01）：阶段成果合回主干，合并前三项修复全部验证

`codex/integration-stage6` 已以 fast-forward 方式合入 `main`（`1097a9b..00fd7a8`，
232 个文件、约 +44,056/−1,402 行）。主干自此包含 Stage 0–7 完整功能线：24 类和弦
识别、实时和弦 `/chord`、练习 `/practice`、公开数据评测框架、Stage 6/7 门禁与交付物。
合并前在集成分支上完成三项修复，每项均有新鲜验证：

1. `7287959` docs：清理 11 个文档的 EOF 空行，`git diff --check` 归零。
2. `c7a4be6` fix(deps)：完整门禁的 `npm audit --audit-level=low` 报出 13 个
   advisory（7 high / 6 moderate；均为 2026-08 之后新发布、lockfile 未变）。升级
   vue ^3.5.44、vite ^8.3.5、vitest/@vitest/coverage-v8 4.1.12，新增 source-map-js、
   undici、glob、minimatch 四个 override，重生成 lockfile 后 audit 归零。
3. `00fd7a8` test(tuner)：两个错误路径测试的预期 `console.error` 泄漏到 stderr，
   被门禁脚本 `$ErrorActionPreference='Stop'` 判为失败（测试本身全过）。改为测试内
   spy 后 stderr 归零，生产日志行为不变。

本轮新鲜验证（Python 3.11.15、Node 22.22.2、2026-11-01，集成分支 `00fd7a8`）：

| 范围 | 命令 | 结果 |
| --- | --- | --- |
| Stage 6 完整自动门禁 | `scripts/run_stage6_gate.ps1` | **[PASS]**：Python 3.11 锁一致（61 包）；后端 `627 passed, 2 warnings`；`npm ci` 干净；`npm audit` 0 漏洞；前端 18 文件 146 项通过；构建 12 项资源预算通过；HTTP/WebSocket 合成 smoke 通过；soak `600.172s / 1877 轮 / 0 错误` |
| holdout 数据盘点 | `git status` + 许可核对 | Guitar-TECHS P1（CC BY 4.0）元数据已入库，16 个 wav 被 gitignore 保护，零音频文件入 Git |
| 合并前静态检查 | `git diff --check main...codex/integration-stage6` | 0 提示（原 11 个已清理） |

本机环境处置（纯本地，不影响提交内容）：沙箱 safe-delete 守卫拦截 >50 文件的批量
删除，门禁运行前需把 `node_modules` 与 pytest 临时目录移入
`.worktrees/nm-backup-stage6/` 和 `.worktrees/pytest-temp-backup/`（均被 gitignore），
使 `npm ci` 与 pytest 无删可删；另需清除小写 `http_proxy`/`https_proxy` 并以
`npm_config_loglevel=error` 压制 npm 警告（否则 stderr 触发 Stop 模式失败）。npm
10.9.7/10.9.2 在本机对任何树修改命令触发 arborist `edgesOut` 崩溃，lockfile 以
`--legacy-peer-deps` 重生成，细节见 `c7a4be6` 提交信息。

`main` 现领先 `origin/main` 69 个提交且**从未推送**——异地备份缺失仍是当前最大风险，
推送属外部状态变更，需单独确认。真实麦克风、Chrome/Edge、真实乐器、UI paint 和连续
实机运行仍为 `PENDING`；合成 PCM 与自动化检查不能替代它们。

## 最新固化快照（2026-10-20）

2026-09-12 与 2026-09-16 两轮集成改进此前只存在于工作树，现已固化为提交
`da1de86`（`codex/integration-stage6`，位于合并提交 `fd2ee32` 之上，33 个文件、
+1194/−169 行）。内容包括共享 little-endian PCM 编解码、三类 WebSocket 协议收敛、
AudioWorklet 采集迁移和门禁脚本回退逻辑；详细验证证据见该提交信息与两份实施记录。

本轮新鲜验证（Python 3.11.15、Node 22.22.2）：后端 `627 passed, 2 warnings`；前端
18 个测试文件、146 项通过；生产构建与 12 项资源预算通过；Stage 6 生命周期门禁
7 项通过（pwsh 与 powershell 两种 shell）。为在本机复现该基线，做了两处纯本地
环境准备（均不影响提交内容）：在工作树创建 `.venv` junction 指向 phase0 的
Python 3.11 虚拟环境（门禁脚本优先使用项目 `.venv`，否则回退的系统 Python 缺少
后端依赖）；运行门禁测试时清除小写 `http_proxy`/`https_proxy`（与大写变量构成
大小写重复键，会导致 PowerShell 5.1 的 `Start-Process` 环境块报错）。

`main` 仍未被修改；集成分支合回主干与推送远端属于 P0-2，需单独确认后执行。
真实麦克风、Chrome/Edge、真实乐器、UI paint 和连续实机运行仍为 `PENDING`。

## 最新续推进快照（2026-09-16）

本轮继续在 `codex/integration-stage6`（`fd2ee32` 之后的未提交集成工作树）中进行，
`main` 未被直接修改。新增共享 `Frontend/src/audio/pcm.ts`，三类 WebSocket 客户端现在
都通过 `encodeFloat32LittleEndian()` 显式编码 little-endian PCM，并精确保留传入
`Float32Array` 子视图；详细编写过程见
[2026-09-16 续推进记录](docs/records/development/IMPLEMENTATION_LOG_2026-09-16.md)。

本轮新鲜验证：后端 `627 passed, 6 warnings`；前端 18 个测试文件、146 项通过；前端
覆盖率 Statements `87.66%`、Branches `82.42%`、Functions `88.44%`、Lines `89.31%`；
类型检查、生产构建和 12 个资源预算通过；生命周期-only 合成门禁 `11/11` 轮、0 错误。
`npm audit` 仍报告 3 个 moderate 且无自动修复。真实麦克风、Chrome/Edge、真实乐器、
UI paint 和连续实机运行仍为 `PENDING`。

## 最新集成快照（2026-09-12）

本轮工作在独立分支 `codex/integration-stage6` 和工作树
`D:\SmartTuner\.worktrees\integration-stage6` 中进行，未直接修改 `main`。

### 本轮已推进

- 从 `main @ 1097a9b` 集成 `codex/stage6-system-acceptance @ 40b93ac`。
- 接入 24 类大/小三和弦识别、和弦实时稳定化、`/chord` 页面。
- 接入 `/practice` 练习状态机、评分、建议和版本化本地历史。
- 接入公开数据 manifest、评估器、指标、混淆矩阵和结果发布工具。
- 修复 `scripts/run_stage6_gate.ps1`：生命周期模式在没有项目 `.venv` 时可以使用系统 Python；正式完整门禁仍要求 Python 3.11 精确开发锁。
- 收敛三条 WebSocket 的 PCM 解码、有限值校验和 1024-sample hop 拆分；增加吉他/钢琴响应的运行时 schema 守卫。
- 将浏览器采集从 `ScriptProcessorNode` 迁移到 `AudioWorkletNode`，Worklet 以独立静态资源发布并保留固定 PCM 帧聚合、失败回滚和清理测试。
- 新增 [本轮集成实施记录](docs/records/development/IMPLEMENTATION_LOG_2026-09-12.md)，记录功能、调用链、协议边界和验证证据。

### 本轮新鲜验证

| 范围 | 结果 | 边界 |
| --- | --- | --- |
| 后端完整测试 | `627 passed, 6 warnings` | 不证明真实乐器效果 |
| Stage 6 生命周期测试 | `7 passed` | 验证进程、端口、失败保留和清理 |
| 前端测试 | 17 个文件、143 项通过 | jsdom/模拟输入 |
| 前端覆盖率 | Statements 87.35%、Branches 82.59%、Functions 88.03%、Lines 89.07% | 不证明声学准确率 |
| 前端构建与资源预算 | 通过 | 不证明真实麦克风通过 |
| npm audit | 3 个 moderate，退出码 1，无可用修复 | 依赖治理待后续处理 |

### 当前明确未覆盖

- 本轮不执行真实吉他、钢琴或真实和弦检验。
- 真实麦克风权限、房间噪声、AGC、混响、乐器泛音和非谐性仍为 `PENDING`。
- Chrome/Edge 实机观察、20 次真实启停和真实设备 10 分钟运行仍为 `PENDING`。
- 合成 PCM、公开录音和自动化页面测试只证明软件链路的对应范围，不能替代声学验收。

> 以下内容是 2026-08-30 的历史进度快照；最新集成状态以本文件顶部的 2026-09-12 记录和 Git 当前提交为准。
> 作用：把“当前检出代码”“已在阶段分支完成的能力”“自动化证据”“真实设备证据”和“下一步”放到同一张项目地图中，防止以后把它们混为一谈。  
> 维护原则：新增能力后先记录代码位置和验证命令；只有实际执行过的测试、实验或人工验收才能写为“已验证”。历史指标不可用后验调参覆盖。

## 1. 当前结论

SmartTuner 是面向吉他与钢琴学习者的浏览器端音频分析系统，目标链路是：实时调音、钢琴单音识别、基础和弦识别，以及带反馈的和弦练习。

2026-11-01 起，主干与阶段分支的两个事实层已经统一：`main` 位于 `00fd7a8`，包含吉他实时调音、钢琴单音识别、24 类大小三和弦识别、`/chord` 实时和弦、`/practice` 练习闭环、公开数据评测框架、Stage 6 自动门禁与 Stage 7 交付物；`codex/integration-stage6` 与 `main` 同点，`codex/stage6-system-acceptance` 等阶段分支保留作历史追溯。

因此，当前项目状态是“**完整功能线已在主干，最终真实设备集中验收尚未完成**”。`main` 领先 `origin/main` 69 个提交且从未推送；任何进度描述都必须区分“自动化/合成证据已通过”与“真实设备证据仍为 PENDING”。

## 2. Git 与工作树快照

| 项目层 | 当前状态 | 含义 |
| --- | --- | --- |
| 本工作区 | `main @ 00fd7a8` | 完整功能线已在主干；写入本文件前工作树无未提交改动。 |
| 远端关系 | `main` 比 `origin/main` 领先 69 个提交 | 主干本地成果**从未推送**；异地备份缺失是当前最大风险，推送需单独确认。 |
| 集成分支 | `codex/integration-stage6 @ 00fd7a8` | 与 `main` 同点；合并后保留作历史追溯，可择期归档。 |
| 阶段分支 | `codex/stage6-system-acceptance @ 40b93ac` 等 6 个分支 | 全部为 `main` 祖先，保留 Stage 0–7 的线性历史。 |
| 工作树 | `.worktrees/integration-stage6`、`.worktrees/phase0-baseline-audit` | 均干净；`experiments/datasets/` 下 4 个数据集的原始音频被 gitignore 保护，仅元数据与清单入库。 |
| 合并后静态检查 | `git diff --check main...codex/integration-stage6` | 0 提示（11 个 EOF 空行已在 `7287959` 清理）。 |

## 3. 产品架构与数据流

```text
浏览器（Vue 3）
  ├─ 吉他调音：/                 ┐
  ├─ 钢琴单音：/piano            ├─ getUserMedia → 单声道 Float32 PCM
  ├─ 实时和弦：/chord            │  实际 AudioContext sampleRate
  └─ 和弦练习：/practice          ┘
                    │ WebSocket（float32 little-endian）
                    ▼
FastAPI
  ├─ 滑动缓冲区 / 固定 hop / 原始 RMS 静音判断
  ├─ 单音：预处理 → YIN → MIDI/音名/音分
  │    ├─ 吉他：目标弦匹配 → 中值滤波/滞回/静音防抖
  │    └─ 钢琴：A0–C8 映射 → MIDI 稳定化 → 88 键显示
  └─ 和弦：STFT/色度 → 24 类大小三和弦模板 → 拒识/时间稳定化
                    │ JSON（stable / unstable / silence）
                    ▼
Pinia 状态与 Vue 组件 → 仪表、琴键、和弦候选、练习评分与本地历史
```

REST 接口承担单次分析，WebSocket 承担实时音频流。评测、数据下载和长时运行脚本仅在阶段分支中存在，不能假定当前 `main` 已具备这些入口。

## 4. 当前 `main` 已实现内容

### 后端

- FastAPI 入口及健康检查：`GET /`、`GET /api/tuning/health`。
- 吉他单次调音：`POST /api/tuning/analyze`；支持标准调弦和 `target_notes` 自定义目标音。
- 吉他实时接口：`WS /ws/tuner`，使用 4096 点分析窗、1024 点 hop、每连接独立缓冲与稳定器。
- 音频预处理、原始 RMS `1e-3` 静音门限、YIN 单音检测、频率/MIDI/音名/音分换算。
- 吉他 Standard、Drop D、Open G 和逐弦自定义目标；目标调弦仅在识别频率之后做目标弦匹配，不改变检测门限。
- 吉他稳定器：同弦中值滤波、连续稳定样本判定、`in_tune` 进出滞回、持续静音后清屏。
- 钢琴单次接口：`POST /api/piano/analyze`；实时接口：`WS /ws/piano`；覆盖 MIDI 21–108（A0–C8）。

### 前端

- Vue 3 + TypeScript + Pinia + Element Plus；路由为 `/`（吉他）和 `/piano`（钢琴）。
- `MicrophoneCapture` 负责权限、单声道采样、实际采样率、PCM 分帧及停止清理。
- 吉他页面显示目标调弦、音名、频率、音分、稳定性和连接/麦克风错误；自定义调弦保存在浏览器 `localStorage`。
- 钢琴页面显示稳定的单音、频率、音分和 88 键高亮；页面明确将“单音识别”与“和弦识别”区分开。
- 协议约束：成功结果必须为 `silence: false`；只有 `silence === true` 才能走静音清理，避免成功检测被错误吞掉。

### 当前 `main` 的新鲜验证（2026-08-30）

| 范围 | 命令 | 本次结果 | 不可外推边界 |
| --- | --- | --- | --- |
| 后端业务回归 | `cd Backend; $env:PYTHONPATH='.'; python -m pytest -q --ignore=tests/test_env.py` | `301 passed, 4 warnings` | 排除了依赖 PyTorch/TensorFlow/Crepe 的环境诊断脚本；不等于完整机器学习环境可用。 |
| 前端类型检查与生产构建 | `cd Frontend; npm --cache D:\SmartTuner\.npm-cache run build` | 通过 | 产物主 JS 为 `1,053.87 kB`（gzip `348.98 kB`），Vite 仍报告超过 500 kB 的代码分包提示。 |

历史上曾记录真实吉他与浏览器能够工作，但该人工证据没有在本次快照或 Stage 6 之后重新执行，不能代替当前跨浏览器或真实乐器验收。

## 5. 阶段分支成果（2026-11-01 已合入 `main`）

下表各阶段分支现均为 `main` 祖先；成果描述保留作历史追溯，验收边界不变。

| 阶段 | 分支节点 | 已实现成果 | 仍需注意的边界 |
| --- | --- | --- | --- |
| Phase 0 / Stage 1 | `30dd31f` 及其后续提交 | 采样率感知分析窗口、前端音频生命周期测试、实时 WebSocket smoke、钢琴评测框架、配置化后端地址与会话清理。 | 合成 PCM 和浏览器静态检查不证明真实麦克风或声卡。 |
| Stage 2 | `6fb312c` | 24 类大/小三和弦的可解释模板基线、REST/WebSocket 接口、拒识与 API 测试。 | 逐窗算法不等于时间稳定的用户体验。 |
| Stage 3 | `93b53bf` | 实时和弦稳定器、`/chord` 页面、浏览器运行时协议守卫、连接隔离与清理。 | 真实和弦、跨浏览器、真实延迟仍未人工验收。 |
| Stage 4 | `09b4073` | 可复现的 GuitarSet、Isolated Guitar Chords、Iowa Piano 数据清单、下载校验、评测器、结果发布和实验报告。 | 公开数据有明确失败指标，见下一节；不能选择性只报告好看的数据集。 |
| Stage 5 | `17bfa47` | `/practice` 练习页、固定和弦进程、稳定命中评分、反馈、浏览器本地历史及生命周期测试。 | 没有新增练习 REST API；真实 C→G→Am→F 流程尚未验收。 |
| Stage 6 / 7 | `ff54b46` | Python 3.11 分层锁、前端测试/覆盖率/资源预算、600 秒合成网络持续运行门禁、安装/API/实现/测试文档，以及论文内容稿、答辩 PPT、演示脚本和清单。 | Stage 6 报告状态仍为 `IN PROGRESS`，原因是 Chrome/Edge 与真实设备集中验收尚未完成。 |

阶段分支文档中记录的历史门禁结果为：后端 `618 passed, 2 warnings`、前端 15 个测试文件共 136 项通过、`npm audit` 为 0、600.094 秒合成网络持续运行 1942/1942 轮成功（正式证据提交 `dd2e6f3`）。**这些是 2026-08 的历史运行证据**；2026-11-01 在最终提交 `00fd7a8` 上重跑的完整门禁结果见本文件顶部快照（后端 `627 passed`、前端 146 项、audit 0 漏洞、soak `600.172s / 1877 轮 / 0 错误`），两者不可互相替代。

## 6. 研究与产品质量的已知证据

下表来自 Stage 4/6 已提交实验报告，是下一轮工作的基线，不是可以被忽略的历史噪声。

| 目标 | 数据与范围 | 结果 | 结论 |
| --- | --- | --- | --- |
| 钢琴单音 | Iowa Piano，33 条固定切片（2026-08 历史基线） | accuracy `0.4848`；正确样本 MAE `11.30 cents` | 未达到 `95% / 10 cents`；前导空白、弱音门限和高音次谐波是已观察问题。 |
| 钢琴单音（重测） | Iowa Piano，未见 holdout 33 条，起音对齐切片（2026-11-03） | accuracy `0.6970`；coverage `0.8485`；正确样本 MAE `9.70 cents` | MAE 达标；准确率距 95% 仍远，缺口为 pp 门限覆盖率与高音区次谐波；证据见 `docs/experiments/stage4/piano-holdout-evaluation/`。 |
| 钢琴单音（v2 A/B） | Iowa Piano，第三个未见 holdout 33 条（2026-11-03） | v1 `0.6364`/cov `0.9091` → v2 `0.6970`/cov `0.9697`；high `0.2222`→`0.4444` | 钢琴专用门限 5e-4 + 高音区频谱辅助；同批文件 +6.1 点；剩余缺口为边界半音与守卫拒触发的次谐波。 |
| 和弦外部隔离集 | Isolated Guitar Chords，144 条 | Macro-F1 `0.9650` | 通过该单演奏者稳态片段范围，不代表跨演奏者。 |
| 和弦跨演奏者 | GuitarSet test，973 条 | Macro-F1 `0.6102` | 未达到 `0.75` 目标，minor 类更弱；该 test 已被查看，后续调参需要新的 holdout。 |
| 实时稳定延迟 | 后端内存中的稳态片段 | 最低首次 stable P95 `656.0 ms` | 未达到 `500 ms`；浏览器采集、网络及 UI 绘制未计入，因此真实端到端只会更严格。 |
| 持续运行 | 真实 FastAPI/TCP/WebSocket + 合成 PCM | 600.172 秒、1877/1877 轮、零错误（2026-11-01 重跑） | L3 合成网络通过；不等于真实设备、浏览器权限或听感通过。 |

## 7. 整体项目规划：从“功能扩展”切换为“集成、验收与质量闭环”

### P0：保护并集成阶段成果（2026-11-01 已完成）

1. ~~先盘点 Stage 6 工作树中未跟踪的 holdout 数据~~（已完成：Guitar-TECHS P1 为 CC BY 4.0，元数据入库、音频被 gitignore 保护、零音频文件入 Git）。
2. ~~重新执行后端、前端、bundle、smoke 和门禁验证并清理空白行提示~~（已完成：`00fd7a8` 上完整门禁 [PASS]；11 个 EOF 空行在 `7287959` 清理）。
3. ~~分层审查~~（已完成：协议/API、数据与许可、练习状态机、依赖锁、交付物均已审查；发现并修复依赖审计缺口 `c7a4be6` 与测试 stderr 泄漏 `00fd7a8`）。
4. ~~以保留历史的方式合并到 `main`~~（已完成：fast-forward `1097a9b..00fd7a8`）。

**完成条件已满足**：`main` 含完整可复现功能线（`00fd7a8`）、工作树干净、最终提交的自动门禁有新鲜证据（见顶部 2026-11-01 快照），且没有把未跟踪原始数据误提交。**唯一遗留动作是推送 `origin`**（69 个提交从未推送），属外部状态变更，需单独确认后执行。

### P0：一次集中式真实设备验收

在 Chrome 与 Edge 分别记录浏览器版本、操作系统、输入设备、采样率、权限状态和测试时间；按同一表单完成：标准/Drop D/Open G、钢琴低中高音区、真实大小三和弦、`C → G → Am → F`、刷新后的练习历史、20 次启停、10 分钟运行、异常提示和麦克风释放。

**完成条件**：人工表完整且可追溯；失败项原样记录，不能由自动化或截图替代。

### P1：修复研究质量缺口

1. 将 Iowa 33 条和已查看的 GuitarSet test 固定为开发诊断/历史对照，不再作为调参后的“新测试”。
2. 为钢琴建立新的未查看文件或新钢琴 holdout；研究起音对齐、voicing confidence、短音与高音次谐波纠错。
3. 为和弦建立新的跨演奏者 holdout；先在 development 上尝试偏调补偿、音色归一化、时序上下文或传统分类器，再只做一次新测试。
4. 将稳定显示延迟改为“浏览器采集时间戳 → UI paint”的统一指标；探索更短上下文、可变票数、指数平滑或隐状态模型，但不牺牲拒识能力。

**完成条件**：新 holdout、算法配置、原始预测、混淆矩阵、失败案例和复现环境一起发布；旧失败分数仍保留在报告中。

### P1：运行质量和协议收敛

- AudioWorklet 迁移已在 2026-09-12 完成；仍需补充真实 Chrome/Edge 的权限、CSP、反向代理基路径和生命周期验收。
- 将吉他、钢琴、和弦 WebSocket 的运行时 schema 守卫、超大分包处理、little-endian 约束和重连语义统一。
- 对错误 `sample_rate` 提供显式防护或重采样策略；生产环境收紧 CORS 并验证 HTTPS/WSS。
- 让健康检查覆盖必要依赖/预热状态；明确 REST 与 WebSocket 的 CPU 隔离策略。

### P2：交付与维护

- 使用 Stage 7 已生成的论文内容稿、答辩 PPT、讲稿、分镜和视频账本，但只在真实验收完成后录制并引用真实设备镜头。
- 保持依赖锁、bundle 预算、自动门禁和公开数据元信息；原始音频、录屏和隐私数据保存在仓库外，仅留可审查的哈希、清单和脱敏产物。
- 练习历史目前是单浏览器 `localStorage`；账号同步、多端迁移和云端数据属于后续产品需求，而非当前范围。

## 8. 已确认的关键设计决策

| 决策 | 原因与边界 |
| --- | --- |
| 实际 `AudioContext.sampleRate` 随 WebSocket 发送 | 不能假设所有浏览器均为 16 kHz；后端必须按真实采样率分析。 |
| 传输单声道 `float32 little-endian` PCM | 保持浏览器与 FastAPI 之间的低开销、可测试协议；并非持久化音频格式。 |
| 原始 RMS 在归一化之前做静音判断 | 避免把很弱的环境噪声峰值归一化为伪有效信号。 |
| `target_notes` 仅用于后检测匹配 | 调弦方案不应改变 YIN 音高检测是否运行。 |
| `silence:false` 是成功响应 | 仅明确的 `silence:true` 才清理 UI，避免字段存在性判断吞掉检测结果。 |
| 单音与和弦路径分离 | YIN 适合单基频；和弦必须使用频谱/色度和分类或模板逻辑。 |
| 自动化、合成网络、公开数据、真实设备分级记录 | 任一等级通过都不能自动替代更高等级证据。 |

## 9. 实施记录与持续维护方式

### 状态定义

- **已实现**：代码和测试入口已在指定提交中存在。
- **自动化通过**：在明确提交和命令下得到通过输出。
- **公开数据已量化**：有固定数据、切分、原始预测与指标；可通过也可失败。
- **真实设备已验收**：有环境、步骤、观察和结论；不能由模拟或截图补齐。
- **待集成**：在可追溯分支中存在，但尚未合入 `main`。

### 每次阶段结束时追加的模板

```markdown
#### YYYY-MM-DD｜阶段或功能名称｜分支/提交

- 目标：
- 修改范围：
- 关键设计决定：
- 自动化验证：命令、通过数、warning 或失败项。
- 数据/实机验证：数据集或设备、环境、结果、未覆盖边界。
- Git 状态：是否已合并、是否有未跟踪数据、是否已推送。
- 下一步：只列出能由以上证据直接推导的工作。
```

### 已有里程碑

| 日期 | 记录 | 结果 |
| --- | --- | --- |
| 2026-07-28 | v0.1 基线、实时吉他调音链路与目标调弦修复 | 建立音频/调音基线，后续确认只用 `silence:true` 清屏。 |
| 2026-07-30 至 07-31 | 实时结果稳定化、钢琴 A0–C8 单音识别 | `main` 达到当前可运行基线。 |
| 2026-07-31 至 08-03 | Phase 0/Stage 1、和弦基线、实时和弦、评测与练习闭环 | 形成未合并的阶段功能线。 |
| 2026-08-11 至 08-12 | Stage 6 自动门禁、持续运行、Stage 7 文档/答辩交付物 | 自动化与交付材料完善；人工集中验收仍待完成。 |
| 2026-08-30 | 本文件建立 | 明确主干、阶段分支、证据层级与集成优先级。 |
| 2026-11-01 | 阶段成果合回主干：fast-forward `1097a9b..00fd7a8`；合并前三项修复（EOF 清理 `7287959`、依赖审计 `c7a4be6`、测试 stderr `00fd7a8`） | `main` 含完整功能线；完整 Stage 6 门禁 [PASS]（后端 627、前端 146、audit 0、soak 1877 轮 0 错误）；推送与真实设备验收仍待办。 |
| 2026-11-03 | 钢琴准确率攻关：起音对齐协议 + 未见 holdout 重测（唯一一次新测试） | 开发诊断 0.4848→0.6364；holdout `0.6970`/coverage `0.8485`/MAE `9.70`；目标仍未达，缺口定位为 pp 门限与高音次谐波。 |
| 2026-11-03 晚间 | 钢琴产品 v2：专用门限 5e-4 + 高音区频谱辅助；第三个未见 holdout 上 A/B | v1 `0.6364`/cov `0.9091` → v2 `0.6970`/cov `0.9697`；高音区 `0.2222`→`0.4444`；+6.1 点；剩余缺口为边界半音与守卫拒触发次谐波。 |
| 2026-11-10 | P1 计划入库并执行 T1（钢琴次谐波守卫） | 原型 + 开发诊断 + 合成反例证伪；产品零改动；后端 648 passed、前端 146 项通过；证据见 `docs/experiments/stage4/piano-subharmonic-guard-prototype/`。 |
| 2026-11-10 第二轮 | 按 P1 计划执行 T2（钢琴边界半音判决） | 51 个候选规则全不满足验收；holdout 5 条低/中音失败 0 条在 ±65 cents 边界内，问题在 f0 估计而非判决；产品零改动 + 2 个护栏测试；后端 650 passed、前端 146 项 + 构建 PASS；证据见 `docs/experiments/stage4/piano-boundary-decision-prototype/`。 |

## 10. 文档同步规则

- 本文件负责跨分支进度、证据等级、风险和下一步；它不取代阶段分支中的实验原始结果与验收表。
- `README.md` 只保留用户可见的当前能力与启动方式；`PROJECT_PLAN.md` 维护阶段目标与验收条件；实验数字应以机器可读的 `summary.json`、`predictions.csv`、manifest 和锁文件为准。
- 合并阶段分支后，应同步更新本文件第 1、2、5、7 节，并将“待集成”改为对应提交与新鲜门禁证据；不要直接删除已知失败指标或人工验收缺口。

## 11. 当前最小下一步

集成与钢琴重测已完成，下一步按优先级为：

1. **推送 `main` 到 `origin`**（70+ 个提交，含全部阶段成果与钢琴重测）。本地从未推送是当前最大风险；这是外部状态变更，需用户确认后执行，建议先 `git bundle create` 做一份本地全量备份再推。
2. **真实设备集中验收**（Stage 6 停留在 `IN PROGRESS` 的唯一原因）：Chrome/Edge + 真实乐器按表单执行；无乐器时只能继续模拟实验，不能把 Stage 6 改判 `PASS`。
3. **P1 研究质量缺口**：
   - 钢琴：pp 门限已落地（5e-4，holdout v2 上 pp 覆盖率 0.727→0.909）。T1「次谐波守卫拒触发」
     与 T2「低/中音区边界半音判决」均已于 2026-11-10 证伪（证据分别在
     `docs/experiments/stage4/piano-subharmonic-guard-prototype/` 与
     `piano-boundary-decision-prototype/`）：前者单窗谐波支撑豁免零收益、加权谐波和牺牲拒识；
     后者证明失败在 f0 估计（相邻弦共振、八度/次谐波）而非频率→MIDI 判决。
     下一枪是 T3（pYIN 式多帧时序）与全新的未见高音样本集；开发集正确样本系统 +12 cents
     只能当 T3 校准线索，不能变成产品里的全局音分平移（会把 C8 推出音域）。
   - 和弦：Guitar-TECHS P1 holdout 元数据已备，需先定义和弦分段策略（MIDI 逐弦 note-on，上游声明 ≤100 ms 失配）才能生成 schema 合法 manifest，再只做一次新测试。
