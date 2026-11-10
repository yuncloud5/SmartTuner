# T2 证伪报告：钢琴低/中音区边界半音稳健判决（2026-11-10）

> 对应 `docs/plans/P1_QUALITY_IMPLEMENTATION_PLAN.md` 任务 T2。
> 结论：**不产品化，产品代码零改动**。按 T2 验收条款「开发集上边界错误减少且总体 accuracy 不降；
> 既有夹具全通过」判定，51 个候选规则无一满足，`report.json` 的 `verdict.acceptance_candidates = []`。
> 本目录的开发集数字只来自冻结的 33 个诊断文件与确定性合成信号；holdout 数字只从**已发布的
> predictions.csv 反推**（不读音频、不重复预测、不用于选参），不构成独立测试，也不改 Stage 6 状态。

## 1. 目标与背景

P1 计划把 holdout v2 的 4 个低/中音区失败描述为「历史钢琴走音下的 ±10 cents 类错误，
硬最近键判决在半音边界（±50 cents）不稳」，要求把频率→MIDI 判决做得更稳健，
候选方案是「相邻半音距离比判决、以音分似然替代硬 argmin」。

产品的实际链路：`PianoRecognizer.process` → `RealTimeTuner.get_note_info` →
`frequency_to_note`（`app/music/note_converter.py`）用 `round(69 + 12·log2(f/440))` 取最近键，
再由钢琴路径检查 MIDI 21–108。吉他路径共用这个函数，因此 T2 只能改钢琴侧的判决，
**不能动 `app/realtime/tuner.py` 或吉他门限**。

假设：只要判决规则更稳健，这类边界错误就能在不牺牲覆盖率与既有夹具的前提下减少。

## 2. 复现

```powershell
# 解释器：E:\Program_Language\anaconda3\python.exe
# Python 3.12.3 / numpy 1.26.4 / scipy 1.13.1 / soundfile 0.14.0
python D:/SmartTuner/Backend/scripts/prototype_piano_boundary_decision.py `
  --manifest D:/SmartTuner/experiments/datasets/iowa-piano-2001/manifest.csv `
  --dataset-root D:/SmartTuner/experiments/datasets/iowa-piano-2001 `
  --output-dir D:/SmartTuner/docs/experiments/stage4/piano-boundary-decision-prototype
```

- 开发数据：`iowa-piano-2001` 冻结的 33 文件，`manifest_sha256 = b42ce7cc…2675`
  （完整值见 `report.json`）。切窗与 T1 原型及产品评估一致：预测无关的起音规则
  （10 ms 帧、-40 dBFS 峰相对阈值、+20 ms 保护、0.512 s、重采样 16 kHz）。
- holdout 证据：`docs/experiments/stage4/piano-holdout-v2-v2/raw/predictions.csv`
  （`source_sha256 = 75f0c17d…5e85c`）。只用 `predicted_midi` 与 `cents_error`
  反推 `f0 = midi_to_frequency(predicted_midi) × 2^(cents_error/1200)`，
  再算与期望键的音分距离；**脚本不加载任何 holdout 音频**。
- 原型不改产品文件：先跑一次产品 `PianoRecognizer.process` 拿到每条的 `note.frequency`，
  再用纯函数 `DecisionRule.decide(f0)` 重新判决；静音/范围拒识保持，21–108 检查保持。
- 产物：`diagnosis.csv`（逐样本 f0 / 音分距离 / 错误族）、
  `holdout_distance_diagnosis.csv`（holdout 失败距离反推）、
  `report.json`（全部规则、指标、环境与 `verdict`）、`ab_summary.md`（机器生成简表）、本文件。

## 3. 诊断一：holdout 的「边界半音」其实不在判决边界上

`failure_cases.csv` 的低/中音区失败共 **5 条**（不是计划写的 4 条），反推结果：

| sample | expected → predicted | 反推 f0 (Hz) | 距期望键 (cents) | 距 ±65 cents 边界 |
| --- | --- | ---: | ---: | --- |
| `ff.B0` | B0 → C1 | 32.90 | **+110.26** | 否 |
| `pp.C1` | C1 → B0 | 31.10 | **-86.85** | 否 |
| `pp.C3` | C3 → C2 | 64.40 | **-1226.81** | 否 |
| `pp.E4` | E4 → 拒识 | — | — | 不适用 |
| `pp.Bb5` | A#5 → A#4 | 469.80 | **-1186.55** | 否 |

**低/中音区落在 ±65 cents 内的失败：0 / 5。**

关键解释：证据表里的 `cents_error`（10.56、12.85、13.47）是相对**预测**音符的音分偏差
（`PianoEvaluator.predict` 取 `result.cents_error`），说明 YIN 稳定地锁在错误键的标准频率附近，
而不是在期望键的 ±50 cents 判决边界上抖动：

- `ff.B0` / `pp.C1`：f0 分别落在 C1+10.6c 与 B0+12.9c，是**相邻弦 / 共振频率被当成基频**；
- `pp.C3` / `pp.Bb5`：约 -1200 cents，是**低八度 / 次谐波锁错**；
- `pp.E4`：pp 力度下的拒识，与判决无关。

也就是说，失败发生在 **f0 估计阶段**，任何只改「f0 → MIDI」映射的规则都不可能把它们修回来。
计划中「4 个低/中音区边界半音（±10 cents）」这一描述与原始证据不符，已在第 7 节给出修正建议。

## 4. 诊断二：开发诊断集基线（33 文件，起音对齐）

| 项 | 值 |
| --- | ---: |
| 产品基线 accuracy / coverage | `0.7273` / `1.0000` |
| 正确 / ±1 半音 / 八度·次谐波类 / 拒识 | 24 / 3 / 6 / 0 |
| 边界子集（f0 距最近键 ≥ 35 cents） | 12 条，accuracy `0.4167` |
| 正确样本 f0 相对最近键的音分偏差 | mean `+12.02`、median `+9.55`、min `+3.56`、max `+43.09` (n=24) |

两点直接限制了「判决稳健化」的空间：

1. 系统偏差是**单一方向**的 +12 cents 左右，且最大已达 +43.09 cents（真实高音录音）。
   任何把 f0 再往上推的校正都会把 C8 推出 21–108 变成拒识。
2. 3 个 ±1 半音错误方向不一致：`ff.A0 → A#0`（偏高越界），
   `mf.Ab7 → G7`、`mf.C8 → B7`（偏低越界）。单一方向的判决平移无法同时修好两边。

## 5. 候选规则空间（51 个，只改判决）

| 族 | 数量 | 定义 |
| --- | ---: | --- |
| 产品基线 | 1 | `round(midi_float)`，硬 ±50 cents 边界 |
| 全局音分平移 | 14 | `round(midi_float - bias/100)`，bias ∈ ±5…±30 cents |
| 边界带平移 | 36 | 仅当 f0 距最近键 ≥ `50 - band` cents 时应用 bias；band ∈ {10,20,30}，bias ∈ {±12,±20,±30}；且最多移动 1 个半音 |

**「以音分似然替代硬 argmin」不是独立方案**：在均匀先验下，高斯音分似然的 MAP 就是最近键；
把似然均值平移 μ 后，MAP 等价于 `round(midi_float - μ/100)`，即已扫描的全局 bias 族。
「相邻半音距离比判决」同样只是把 ±50 cents 阈值平移或加边界带，已由第三族覆盖。
每个规则都配 11 个确定性合成夹具：A0/A4/C8 标准正弦、120 ms 短音、强泛音、
A4 的 ±30 / ±49 cents 走音。

## 6. 结果：无一满足 T2 验收

| 类别 | accuracy | coverage | ±1 错误 | 新增夹具失败 |
| --- | ---: | ---: | ---: | --- |
| 产品基线 | 0.7273 | 1.0000 | 3 | — |
| 5 个「有收益」规则（bias -20/-25/-30c 及其边界带变体） | **0.7576** | **0.9697** | 1 | `detuned_A4_+30c` |
| 8 个「无新增夹具失败」且改变预测的规则（bias -10/-12/-15c 等） | 0.7273 | 0.9697 | 2 | — |

- 5 个把 accuracy 抬到 `0.7576` 的规则，修好的是 `mf.Ab7`、`mf.C8` 两个偏高音区的偏低误判；
  代价是把**真实 `ff.C8` 录音推出 21–108 变成拒识**（coverage `1.0000 → 0.9697`），
  并把 **+30 cents 走音的 A4 判成 A#4**。这同时违反「既有夹具全通过」与 T2 的禁止项精神
  （不得为边界案例破坏音域判定语义）。
- 8 个没有新增夹具失败、把 ±1 错误从 3 减到 2 的规则，accuracy 全部与基线持平 `0.7273`
  （修一个、坏一个互相抵消），coverage 同样降到 `0.9697`，不满足「边界错误减少且总体不降」
  的净收益要求。
- 因此 `verdict.acceptance_candidates = []`，`verdict.productized = false`。
- 附带记录：产品基线自身在 `detuned_A4_+49c` 合成正弦上输出 A#4（YIN 检测偏差，不是判决函数），
  这是既有边界脆弱性；不拿它当任何产品化理由，也不在本任务里修（属 f0 估计问题）。

## 7. 被否定的假设与处置

1. **「低/中音区失败是半音边界不稳」——证伪**：5 条失败里 0 条落在 ±65 cents 内；
   实际是相邻弦共振误锁、八度/次谐波锁错与 pp 拒识。
2. **「音分似然 / 相邻半音距离比能带来净收益」——证伪**：数学上等价于已扫描的 bias 族；
   51 个规则里没有任何一个同时做到「边界错误减少 + accuracy 不降 + coverage 不降 + 夹具零回归」。
3. **「用开发集的系统 +12 cents 偏差做全局校正」——证伪**：会把 +43 cents 的真实 C8 变成
   MIDI 109 并被钢琴路径拒识，且把 +30 cents 走音 A4 判错。

处置（与 T1 一致）：

- **产品代码零改动**；不做 holdout v2 A/B（已查看的 holdout 不重复使用，也不用于调参）。
- 在 `Backend/tests/test_piano.py` 加 2 个护栏测试：`test_piano_keeps_hard_semitone_boundary_without_global_bias`
  锁定 ±50 cents 硬边界，`test_recognizer_keeps_sharp_c8_inside_declared_range`
  锁定 +43 cents 的 C8 仍识别为 108，防止后续有人悄悄引入全局 bias。
- 建议把 P1 计划 2.1 节与 T2 背景中的「4 个低/中音区边界半音（±10 cents 类错误）」
  修正为「2 个相邻键误锁 + 2 个八度/次谐波锁错 + 1 个 pp 拒识；失败发生在 f0 估计阶段」。

## 8. 遗留风险与下一步

- 结论强度限于**已查看的**开发诊断集与 holdout v2 已发布预测；没有新的独立测试。
- 真正的缺口在 f0 估计：低/中音区的相邻弦共振、八度/次谐波锁错，以及高音区谱峰偏移。
  按 P1 计划优先级，下一枪应是 **T3（pYIN 式多帧时序）**，或按 3.3 节建立
  「预测前固定选择规则的全新未见样本集」后再评估；单窗阈值/单窗谱峰类方向已全部证伪。
- 开发集「正确样本 f0 系统 +12 cents」可作为 T3 的校准线索，但**不能**直接变成产品里的
  全局音分平移（本轮已量化其 C8 代价）。
- 本任务不改吉他路径、不改 5e-4 钢琴门限、不改 21–108 范围与静音判定，Stage 6 仍为
  `IN PROGRESS`（真实设备验收未做）。
