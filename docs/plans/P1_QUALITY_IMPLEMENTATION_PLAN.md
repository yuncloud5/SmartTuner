# P1 质量缺口修复实施计划（2026-11-10）

> 本计划用于让其他模型按任务逐项实现 SmartTuner 的剩余代码工作。
> 执行者不需要任何对话上下文：本文件包含项目现状、规则、任务边界、验证命令与汇报模板。
> 阅读顺序建议：第 1 节（怎么用）→ 第 2 节（基线）→ 第 3 节（硬规则）→ 第 4 节（任务总览）→ 第 5 节（认领并执行单个任务）→ 第 8 节（汇报）。

## 1. 目的与使用方式

- SmartTuner 是面向吉他/钢琴学习者的浏览器端实时音频分析系统：浏览器麦克风采音 → 单声道
  Float32 little-endian PCM → WebSocket → FastAPI（YIN 单音 / STFT 色度和弦）→ Vue 3 前端。
  核心算法走可解释 DSP，不引入黑盒模型。
- 完整功能线（吉他调音、钢琴单音、24 类和弦、/chord、/practice、评测框架、Stage 6/7 门禁与交付物）
  已在 `main`。剩余工作不是"补功能"，而是**修复已被公开数据量化的质量缺口**：
  钢琴单音准确率、和弦跨演奏者泛化、实时稳定延迟，以及少量工程收敛项。
- 使用方式：一次认领一个任务（Task）；按第 6 节执行协议建分支、写代码、跑验证、按第 8 节模板汇报。
  T1/T2 串行，T4→T5 有先后依赖，其余可并行（见第 4 节依赖表）。
- 任务状态以第 5 节各任务详述开头的"状态"行与第 2.1 节已证伪清单为准；已证伪方向不要重做。
- 每个任务的"验收"是硬门槛：不满足就不要宣称完成，也不要合并。

## 2. 当前基线（2026-11-10）

| 项 | 状态 |
| --- | --- |
| Git | `main @ b59a498`（钢琴 v2），工作树干净；领先 `origin/main` 约 72 个提交且**从未推送** |
| 功能 | 吉他实时调音（Standard/Drop D/Open G/自定义）、钢琴 MIDI 21–108 单音、24 类大小三和弦、`/chord` 实时稳定、`/practice` 练习闭环、统一评测框架、Stage 6 门禁、Stage 7 论文/答辩材料 |
| 自动化门禁 | Stage 6 完整门禁在 `00fd7a8` 为 [PASS]：后端 627 passed、前端 146 项、audit 0、soak 1877 轮 0 错误；钢琴 v2 追加后套件 645 passed |
| 真实设备 | Chrome/Edge + 真实乐器集中验收 **PENDING**（用户暂无乐器，不得用合成证据替代） |

### 2.1 已知指标缺口（本计划的修复对象）

| 目标 | 当前 | 目标值 | 证据位置 |
| --- | --- | --- | --- |
| 钢琴单音 accuracy | 未见 holdout v2 `0.6970`（coverage `0.9697`，MAE `11.42` cents） | `0.95` / MAE `10` cents | `docs/experiments/stage4/piano-holdout-v2-{v1control,v2}/` |
| 和弦跨演奏者 Macro-F1 | GuitarSet test `0.6102`（minor 更弱） | `0.75` | `docs/experiments/stage4/`（Stage 4 报告） |
| 和弦隔离集 Macro-F1 | Isolated test `0.9650` | 已过最低指标 | 同上 |
| 首次 stable 延迟 P95 | 后端稳态片段 `656.0 ms`（hop 1024） | `500 ms` | 同上 |

钢琴 holdout v2 剩余失败清单（10 条，A/B 已量化；2026-11-10 T2 复核修正描述）：
低/中音区 4 个识别错误 = 2 个相邻键误锁（`ff.B0→C1`、`pp.C1→B0`，反推 f0 距期望键
`+110.26` / `-86.85` cents）+ 2 个低八度/次谐波锁错（`pp.C3`、`pp.Bb5`，约 `-1200` cents），
另有 1 个 pp 拒识（`pp.E4`）；高音区 3 个 A#7/Bb7 家族（次谐波守卫拒触发）与
2 个次谐波（`pp.F6`、`mf.Gb6`）。
原表述「4 个低/中音区边界半音（历史钢琴走音下的 ±10 cents 类错误）」**不成立**：证据表里的
10–13 cents 是相对**预测**音符的偏差，5 条低/中音失败中 0 条落在期望键 ±65 cents 的
判决边界内（见 `docs/experiments/stage4/piano-boundary-decision-prototype/README.md` 第 3 节）；
失败发生在 f0 估计阶段，不是频率→MIDI 判决。
**已证伪、禁止重做**：单窗频谱八度校正（`Backend/scripts/prototype_spectral_f0.py`）、
`trough_threshold` 调整（`prototype_trough_threshold.py`）、逐帧选帧（`prototype_frame_selection.py`）；
2026-11-10 T1 新增的三个方向（见 `docs/experiments/stage4/piano-subharmonic-guard-prototype/README.md`）：
单窗谐波支撑豁免（开发集改变 0 个预测）、加权谐波和竞争（在「真 f0=900 Hz + 强三次谐波」
合成反例上把 2700 Hz 谐波误判为基频）、单窗谱峰网格归属（Nyquist 截断下 f0=P 与 f0=P/3
网格重叠，无法只凭单窗频谱区分）；
2026-11-10 T2 新增的三个方向（见 `docs/experiments/stage4/piano-boundary-decision-prototype/README.md`）：
全局音分平移（与其数学等价的「平移均值音分似然」）、边界带平移 / 相邻半音距离比判决、
用开发集系统 +12 cents 偏差做产品级校正（会把真实 C8 推出 21–108 拒识，并把
+30 cents 走音 A4 判成 A#4）。

### 2.2 关键文件地图

```text
Backend/app/pitch/pitch_detector.py     # YIN 单音检测
Backend/app/pitch/spectral_assist.py    # 高音区频谱辅助（v2 新增）
Backend/app/piano/recognizer.py         # 钢琴识别（门限 5e-4 + 高音区辅助）
Backend/app/chord/*.py                  # STFT/色度/24 类模板/拒识
Backend/app/realtime/chord_stabilizer.py# 5 窗 3 票稳定器（延迟任务对象）
Backend/app/realtime/tuner.py           # 吉他调音编排（本计划不改）
Backend/app/evaluation/*.py             # manifest/指标/评估器注册/结果发布
Backend/scripts/prepare_*.py            # 数据集 manifest 生成（命名约定）
Backend/scripts/prototype_*.py          # 算法原型（先原型后产品化）
Frontend/src/api/chord_websocket.ts     # 和弦 WS 客户端（延迟打点对象）
Frontend/src/views/Chord.vue            # 和弦页
experiments/datasets/                   # 数据集三件套元信息；音频被 gitignore
docs/experiments/stage4/                # 原始评测证据（raw/汇总/图表）
docs/plans/                             # 阶段实施计划（本文件所在）
```

### 2.3 环境与验证命令（本机实测）

- 后端测试解释器：`D:/SmartTuner/.worktrees/phase0-baseline-audit/.venv/python.exe`（Python 3.11.15，
  含 fastapi/uvicorn/numpy/scipy/librosa）。备选：`E:\Program_Language\anaconda3\python.exe`。
- 后端全量测试：

  ```powershell
  cd D:/SmartTuner/Backend
  $env:PYTHONPATH='.'
  D:/SmartTuner/.worktrees/phase0-baseline-audit/.venv/python.exe -m pytest -q
  ```

- 前端测试与构建：

  ```powershell
  cd D:/SmartTuner/Frontend
  npm test
  npm run build
  ```

- 合成网络 smoke（需先另起终端跑 uvicorn，不含 `--reload`）：

  ```powershell
  cd D:/SmartTuner/Backend
  $env:PYTHONPATH='.'
  python -m scripts.check_live_websockets --host 127.0.0.1 --port 18001
  ```

- 合并回 main 前才跑 Stage 6 完整门禁 `scripts/run_stage6_gate.ps1`（重，约 10 分钟以上；
  本机需先处理第 3.4 节环境陷阱）。

## 3. 全局硬规则（违反即返工）

### 3.1 Git 与提交

- 从 `main` 切任务分支 `codex/<task-slug>`（如 `codex/piano-subharmonic-guard`），不在 `main` 上直接开发。
- 提交信息用既有风格：`feat(piano): ...` / `fix(chord): ...` / `test: ...` / `docs: ...`。
- **禁止推送远端、禁止 force、禁止改历史**。T0（推送）是唯一例外且必须由用户确认后执行。
- 合并回 `main` 前：后端全量、前端全量、生产构建三项全新通过；涉及评测的任务另需 smoke。
- 提交后立即核验引用存在：`git for-each-ref --format='%(objectname:short) %(refname:short)' refs/heads`
  （本环境对 `refs/heads/codex/*` 的写操作后有目录被静默抹掉的已知问题；如发生，
  用 `printf '<sha>\n' > .git/refs/heads/codex/<name>` 直接写引用文件恢复，**不要**用
  `git update-ref`）。

### 3.2 证据分级（项目铁律）

- 证据层级：**自动测试 < 合成网络 smoke < 公开数据评测 < 应用内浏览器检查 < 外放回放 < 真实乐器**，
  互不替代。任何一层通过不能写成更高层结论。
- 不得用合成 PCM、旧截图、过往人工记录冒充真实设备验收；Stage 6 在用户完成 Chrome/Edge 实机
  验收前保持 `IN PROGRESS`。
- 公开数据评测必须保留失败历史；不允许选择性只报好看的数据集。

### 3.3 数据与 holdout 纪律

- 数据集目录三件套：`dataset_metadata.json` + `manifest.csv` + `manifest_summary.json`；
  来源与许可写 `PROVENANCE.md`。音频文件不入库（根 `.gitignore` 已排除）。
- `manifest.csv` 校验器是严格模式：`label` 必须能通过 `parse_chord_label`，
  `split` 只允许 `development/test/acceptance`。手写清单会被判非法，必须走
  `Backend/scripts/prepare_*.py` 生成。
- **调参只用 development / 已固定的诊断集；每个新 holdout 只做一次最终测试。**
  已查看过的 Iowa 33 条、Iowa holdout v1/v2、GuitarSet test 都是"已查看"，不能再当新测试。
- 评测产物落 `docs/experiments/stage4/<实验名>/`，含 raw 结果、汇总、环境信息，可追溯。

### 3.4 本机环境陷阱（实测，绕开即可）

- 优先用 PowerShell 工具；bash 缺 coreutils。
- PowerShell 5.1：`Start-Process` 环境块大小写重复键报错 → 跑门禁前
  `Remove-Item Env:https_proxy,Env:http_proxy`（小写也要清）。
- npm 10.9.x 本机对树修改命令（install/update/audit fix）会崩；需要改依赖时加
  `--legacy-peer-deps`，并设 `$env:npm_config_loglevel='error'` 防 stderr 触发门禁判失败。
- 沙箱 safe-delete 守卫拦截 >50 文件批量删除；`node_modules` 大量变更前先移到
  `.worktrees/nm-backup-stage6/`（已被 gitignore）。
- 不要 `rm -rf experiments/generated/` 之类的大目录；构建/生成脚本一律设计为覆盖写。

### 3.5 编码约定

- 算法保持可单测的纯函数；实时状态放 `Backend/app/realtime/` 的每连接独立对象。
- 协议改动必须前后端同步：后端响应模型、前端类型/运行时守卫、store、页面、WS 契约测试一起改。
- 吉他路径零改动原则：钢琴任务不得动 `app/realtime/tuner.py` 与吉他门限（1e-3 已与钢琴 5e-4 分离，
  改任一侧先看另一侧测试）。
- 产品锁不引入 PyTorch/TensorFlow/CREPE/music21；对比实验放原型脚本，不进 `requirements`。
- 每完成一个任务：同步更新 `PROJECT_PROGRESS.md`（顶部追加固化快照）与受影响的 README/计划文档。

## 4. 任务总览

| ID | 任务 | 优先级 | 依赖 | 主要改动 | 类型 |
| --- | --- | --- | --- | --- | --- |
| T0 | 推送 main 到 origin（先本地 bundle 备份） | P0 | 用户确认 | 无代码 | 运维（用户门控） |
| T1 | 钢琴次谐波守卫拒触发（A#7/Bb7 家族）**已证伪 2026-11-10** | P1 | 无 | 原型 + 证伪报告（产品零改动） | 研究原型 |
| T2 | 钢琴低/中音区边界半音稳健判决 **已证伪 2026-11-10** | P1 | 与 T1 串行 | 原型 + 证伪报告（产品零改动） | 研究原型 |
| T3 | pYIN 式多帧时序原型（大方向，允许证伪） | P2 | T1/T2 结论 | 新 prototype 脚本 | 研究原型 |
| T4 | Guitar-TECHS P1 和弦分段策略 + 合法 manifest | P1 | 无 | 新 `prepare_guitar_techs_manifest.py` + 测试 | 数据工程 |
| T5 | 和弦跨演奏者泛化改进（development 实验） | P1 | T4（仅最终新测试） | `app/evaluation/cqt_chord.py`、`app/chord/*` | 算法+产品 |
| T6 | 首次 stable 延迟 656→500 ms + 浏览器→paint 统一指标 | P1 | 无 | `app/realtime/chord_stabilizer.py`、前端打点 | 算法+前端 |
| T7 | 工程收敛（sample_rate 防护 / CORS·WSS / 健康检查 / schema 守卫） | P2 | 无 | `app/main.py`、`app/api/*`、`Frontend/src/config` | 工程 |

并行建议：T1、T2 均已证伪且产品零改动；T3 可开始（单窗阈值/谱峰类方向至此全部证伪，
多帧时序是剩余大方向）；T4 与 T3/T6 可并行；T5 开发集部分可立即开始，最终 holdout
新测试等 T4；T7 任意时间；T0 随时可做但需用户点头。继续攻 A#7/Bb7 前须按 3.3 节
建立全新的未见高音样本集。

## 5. 任务详述

### T0：推送 main 到 origin（用户门控，非编码）

- 背景：`main` 领先 origin 约 72 提交且从未推送，异地备份缺失是当前最大风险。
- 动作（需用户明确确认后执行）：先 `git bundle create .workbuddy/backup/smarttuner-<日期>.bundle --all`
  并 `git bundle verify` 通过，再 `git push origin main`。
- 验收：`git log origin/main..main` 为空；bundle 可 verify；`git status` 干净。
- 禁止：未获确认不得推送；不得跳过 bundle 备份。

### T1：钢琴次谐波守卫拒触发（A#7/Bb7 家族）

> **状态：已证伪（2026-11-10，分支 `codex/piano-subharmonic-guard`）。**
> 开发诊断集只有 1 个守卫拒触发样本且不含 A#7/Bb7 家族；保守判据零收益，
> 唯一有收益的判据在合成反例上牺牲拒识。按验收条款提交证伪报告、产品零改动，
> 不做 holdout v2 A/B。完整证据与复现命令见
> `docs/experiments/stage4/piano-subharmonic-guard-prototype/README.md`。**不要重做本任务。**

- 背景：holdout v2 的 3 个 A#7/Bb7 失败特征是"周期峰在（CMNDF 有明确谷）但次谐波能量也在"，
  当前 subharmonic guard 拒绝触发。需要能同时解释"基频峰"与"次谐波能量"的判据。
- 范围：`Backend/app/pitch/pitch_detector.py`、`Backend/app/pitch/spectral_assist.py`、
  `Backend/app/piano/recognizer.py`、`Backend/scripts/prototype_*.py`（新原型）、
  `Backend/tests/test_spectral_assist.py`、`Backend/tests/test_piano.py`。
- 方法：
  1. 在开发诊断集（`experiments/datasets/iowa-piano-2001/`，起音对齐 manifest）复现失败模式；
  2. 用原型脚本量化判别特征（如次谐波/基频能量比、CMNDF 双谷比、谐波峰间距整除性），
     提出候选和声判据；只修正 f0 选择，不"复活"被静音/范围拒识的样本；
  3. 开发集上 accuracy/coverage 提升且 A0/A4/C8、120 ms 短音、强泛音既有夹具不回归，才产品化；
  4. 产品化后**只在** `iowa-piano-2001-holdout-v2` 上做一次 A/B，输出目录结构与
     `docs/experiments/stage4/piano-holdout-v2-v2/` 一致（raw + summary + 环境）。
- 验收：原型脚本与开发集对比报告入库；后端全量通过；A/B 证据三件套落盘；
  若证伪，提交证伪报告（含被否定的假设与数据），不得改产品。
- 禁止：重做 2.1 节三个已证伪方向；在 holdout v2 上反复调参；调高 5e-4 门限掩盖问题。

### T2：钢琴低/中音区边界半音稳健判决

> **状态：已证伪（2026-11-10，分支 `codex/piano-boundary-decision`）。**
> 低/中音区 5 条失败中 0 条落在期望键 ±65 cents 判决边界内，失败发生在 f0 估计阶段
> （相邻弦共振、低八度/次谐波锁错、pp 拒识）；51 个判决规则无一满足验收，
> 有收益的规则都破坏 C8 覆盖与既有夹具。按验收条款提交证伪报告、产品零改动，
> 不做 holdout v2 A/B。完整证据与复现命令见
> `docs/experiments/stage4/piano-boundary-decision-prototype/README.md`。**不要重做本任务。**

- 背景（原假设，已被证伪）：4 个低/中音区失败是历史钢琴走音下的 ±10 cents 类错误，
  硬"最近键"判决在半音边界（±50 cents）不稳。目标是把频率→MIDI 的判决做得更稳健，
  而不是把 #/b 混淆合法化。诊断结论见 2.1 节与上述证伪报告。
- 范围：`Backend/app/piano/recognizer.py`、`Backend/tests/test_piano.py`；
  如需时序信息只能复用既有钢琴稳定器语义，不改其状态机定义。
- 方法：先诊断这 4 个样本检测频率与真实 MIDI 的音分距离分布；候选方案如
  相邻半音距离比判决、以音分似然替代硬 argmin；评估必须同时报告总体 accuracy 与边界子集，
  防止总体指标被边界过拟合拖累。
- 验收：开发集上边界错误减少且总体 accuracy 不降；既有夹具（A0/A4/C8/短音/泛音/常见采样率）
  全通过；后端全量通过。
- 禁止：为边界案例放宽 MIDI 21–108 范围判定或静音门限。

### T3：pYIN 式多帧时序建模（大方向，可选）

- 背景：单窗阈值类修复已全部证伪；更大方向是多帧时序（pYIN 式多候选概率）或与 CREPE 做
  离线对比。这是研究型任务，**允许失败**，但必须留下可复现结论。
- 范围：`Backend/scripts/prototype_*.py`（新）；如胜出再按 T1 流程产品化。
- 验收：原型 + 开发集对比报告；若产品化：一次新 holdout A/B + 后端全量 + smoke。
- 禁止：把 CREPE/任何神经模型写进产品运行锁；用 holdout 调参。

### T4：Guitar-TECHS P1 holdout 和弦分段与 manifest

- 背景：`experiments/datasets/guitar-techs-14963133-p1-holdout/` 目前只有
  `PROVENANCE.md` + `dataset_metadata.json`（16 个 wav 音频在库内但被 gitignore）。上游 MIDI 是
  逐弦 note-on 而非齐奏 onset，上游声明 ≤100 ms 失配；没有分段策略就产不出 schema 合法 manifest。
- 数据位置（2026-11-10 核实）：完整二进制（8 个 wav + 8 个 midi，约 116 MB）在
  `.worktrees/phase0-baseline-audit/experiments/datasets/guitar-techs-14963133-p1-holdout/`，
  已抽样校验 `micamp_Set1_maj.wav` 的 SHA256 与元数据一致；主库目录只有元数据两件。
  执行时先把二进制复制进主库数据集目录并逐文件校验 SHA256（**无需**重新下载 982 MB 上游包），
  或让脚本直接读取 phase0 路径但在 manifest 中记录实际音频身份。主库 `dataset_metadata.json`
  为 CRLF 行尾、phase0 为 LF，内容一致，以主库版本为准。
- 范围：新 `Backend/scripts/prepare_guitar_techs_manifest.py`、新 `Backend/tests/test_guitar_techs_dataset.py`；
  如严格模式校验器确需扩展才动 `Backend/app/evaluation/manifest.py`。
- 方法：
  1. 读 `dataset_metadata.json` 与 `PROVENANCE.md`（CC BY 4.0），确认字段与许可边界；
  2. 定义确定性分段规则（例如以最长 note-on 弦的 onset 对齐 + 固定稳态窗，记录与上游 onset 的
     最大失配并在 manifest/元数据中声明）；分段规则必须"预测无关"；
  3. 生成三件套；`label` 过 `parse_chord_label`，`split` 只用允许值；音频哈希固定下载字节；
  4. 测试覆盖：清单可重解析、切分泄漏规则、音频身份绑定、重复生成确定性。
- 验收：`pytest tests/test_guitar_techs_dataset.py` 通过；三件套入库、零音频入 Git；
  `git status` 无音频文件。
- 禁止：用该 holdout 做任何调参；把 ≤100 ms 失配写成"零失配"。

### T5：和弦跨演奏者泛化改进

- 背景：GuitarSet 跨演奏者 Macro-F1 `0.6102`（目标 `0.75`，minor 类更弱）；开发集锁定配置
  `locked-768`（CQT）。既定方向：偏调补偿、音色归一化、时序上下文、传统分类器。
- 范围：`Backend/app/evaluation/cqt_chord.py`、候选实验脚本（`Backend/scripts/` 下新脚本或扩
  `select_stage4_chord_config.py`）；产品化才动 `Backend/app/chord/*.py` 与
  `Backend/app/realtime/chord_stabilizer.py`。
- 方法：
  1. 所有实验只在 development（players 00-01）上跑，维护候选账本（配置、指标、原始预测路径）；
  2. 离线评估器（CQT）与产品实时（STFT）分离：离线好成绩不得写成产品结论；
  3. 胜出配置产品化时，必须保持 REST/WS 字段与拒识语义不变，或以红灯测试证明语义变化；
  4. 最终只在 T4 产出的 Guitar-TECHS holdout 上做一次新测试（此前禁碰）。
- 验收：开发集候选账本 + 原始结果 + 环境信息落 `docs/experiments/stage4/`；
  若产品化：后端全量、前端全量、构建、16/48/96 kHz smoke 通过；失败保留不删除。
- 禁止：在已查看的 GuitarSet test 上反复调参后仍称其为独立测试；只报 minor 改善不报总体。

### T6：首次 stable 延迟 656→500 ms + 统一端到端指标

- 背景：后端稳态片段首次 stable P95 `656.0 ms`（hop 1024，目标 500 ms），且未含浏览器采集、
  网络与 UI paint。既定方向：更短上下文、可变票数、指数平滑、隐状态模型，**不牺牲拒识能力**。
- 范围：`Backend/app/realtime/chord_stabilizer.py`、`Backend/app/chord/features.py`（窗长）、
  `Backend/scripts/`（延迟实验扩参）、`Frontend/src/api/chord_websocket.ts` 与
  `Frontend/src/views/Chord.vue`（采集/paint 打点）。
- 方法：
  1. 先在既有延迟实验框架内做参数扫描（窗长 × 票数 × hop），输出 P95 与拒识率/隔离集
     Macro-F1 的权衡曲线，不单看延迟；
  2. 前端补"浏览器采集时间戳 → WS 发送 → 收到 stable → UI paint"打点（`performance.mark/measure`
     或 message `timeStamp`），沉淀为可复现脚本，真实端到端数字只能来自真实浏览器运行；
  3. 稳定器任何改动配红灯测试（5 窗 3 票、切换滞回、拒识保留/清屏、连接隔离语义）。
- 验收：后端稳态 P95 < 500 ms 且隔离集 Macro-F1 不低于 `0.9650`；打点脚本与扫描结果入库；
  前端测试/构建通过。
- 禁止：以提高拒识（把拒识改识别）换延迟；顺手动吉他/钢琴稳定器；把后端 P95 写成端到端结论。

### T7：工程收敛

- 背景：PROJECT_PROGRESS P1 运行质量项：非法 `sample_rate` 显式防护或重采样策略、生产 CORS
  收紧与 HTTPS/WSS 验证、健康检查覆盖预热状态、三类 WS schema 守卫统一复核。
- 范围：`Backend/app/main.py`、`Backend/app/api/*.py`、`Backend/app/audio/pcm.py`、
  `Frontend/src/config/backend.ts` 及对应测试；文档同步 `docs/INSTALLATION.md` 等。
- 验收：新增行为均有测试（含非法采样率拒绝/重采样路径、CORS 配置矩阵、健康检查字段）；
  后端全量 + 前端全量 + 构建通过；文档命令可在干净环境逐条执行。
- 禁止：把开发期宽松 CORS/`ws://localhost` 当成生产结论；引入新依赖。

## 6. 单任务执行协议（每个模型照此执行）

1. **建分支**：`git checkout -b codex/<task-slug> main`；确认 `git status` 干净。
2. **先读证据**：任务背景里引用的 `docs/experiments/stage4/` 目录、既有 prototype 脚本与测试，
   复现一次当前指标再动手；复现命令与输出写进汇报。
3. **原型优先**：算法任务先 `Backend/scripts/prototype_*.py` 在 development/诊断集验证，
   再产品化；禁止直接改产品代码试参数。
4. **小步提交**：原型 / 产品改动 / 测试 / 文档分开提交；提交信息符合 3.1 节风格。
5. **验证**：至少跑第 2.3 节后端全量 + 前端全量 + 构建；涉及 WS 协议或实时链路加 smoke；
   合并前跑 Stage 6 门禁（含第 3.4 节环境处置）。
6. **文档同步**：更新 `PROJECT_PROGRESS.md` 顶部固化快照；指标变化必须与机器可读
   `summary.json`/`predictions.csv` 一致。
7. **汇报**：按第 8 节模板输出，附分支名、提交 SHA、验证输出摘要、指标前后对比、遗留风险。

## 7. 非目标（所有任务通用）

- 不推送远端（T0 除外且需用户确认）；不建 PR；不部署。
- 不执行、不伪造真实设备验收；不用合成证据替代任何更高证据层。
- 不改吉他调音检测链路与吉他门限；不动 `app/realtime/tuner.py`。
- 不重做 2.1 节已证伪的三个钢琴方向；不为指标删除失败历史。
- 不把 PyTorch/TensorFlow/CREPE/music21 变成产品必需；不改 Stage 4 已提交实验的环境锁身份。
- 不做练习历史云端同步、账号体系等产品扩展（属后续产品需求）。

## 8. 汇报模板（任务完成后逐字填写）

```markdown
#### <任务ID>｜<任务名>｜分支/提交

- 目标：
- 改动范围：（文件清单 + 每个文件一句话）
- 关键设计决定：（为什么选这个方案，否定了什么）
- 复现与验证：（命令、通过数、warnings、smoke/门禁结果）
- 指标变化：（开发集/诊断集前后对比；holdout 只写一次测试的结果；未跑就写"未执行"）
- 数据与证据落点：（docs/experiments/stage4/ 下的目录、raw/summary 路径）
- Git 状态：（分支、提交 SHA、是否已合 main、工作树是否干净、是否有未跟踪音频）
- 遗留风险与下一步：
```

## 9. 完成定义（整个计划收口）

- T1、T2 均已于 2026-11-10 证伪并入库证伪报告（产品零改动）；剩余 **T3（pYIN 式多帧时序）**
  是唯一未试的钢琴大方向，或按 3.3 节建立全新的、预测前固定选择规则的未见高音样本集后
  再攻 A#7/Bb7。若 T3 也证伪，提交证伪报告并更新论文「已知问题」，不得把 holdout accuracy
  `0.6970` 写成已达标。
- T4+T5 产出 Guitar-TECHS holdout 上的一次正式 Macro-F1 结果（无论通过与否都保留）。
- T6 后端 P95 < 500 ms 且拒识不降；统一端到端指标脚本可复现。
- T7 项全部有测试与文档。
- `main` 已推送 origin（T0，用户确认后）；`PROJECT_PROGRESS.md` 与本计划状态同步；
  Stage 6 仍为 `IN PROGRESS`，直到用户完成真实设备集中验收。
