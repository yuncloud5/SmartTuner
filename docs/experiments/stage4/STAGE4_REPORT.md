# Stage 4：公开样本、混淆矩阵与延迟实验报告

日期：2026-08-02
代码范围：`codex/stage4-evaluation-experiments`
结论口径：本报告区分开发集、首次独立测试、后验消融、算法内耗时和真实浏览器端到端验收。

## 1. 结论先行

Stage 4 已建立可复现的数据下载、校验、清单、评估、原始结果、汇总表和绘图链路，但实验同时暴露了三个不能隐藏的失败：

1. 锁定 CQT 在 Isolated Guitar Chords 的 144 条单演奏者/单吉他测试上达到 Macro-F1 `0.9650`，超过 `0.75` 最低门槛；同一配置在 GuitarSet 跨演奏者测试上只有 `0.6102`，因此不能宣称和弦模型已经跨演奏者泛化。
2. 产品 YIN 在首次 33 条 Iowa 真实钢琴固定切片上准确率 `0.4848`，正确样本平均绝对音分误差 `11.30 cents`，没有达到 `95% / 10 cents` 指标。2026-11-03 按约定把这 33 条降为开发诊断集，改用起音对齐切片协议并在未见 holdout 上重测：accuracy `0.6970`、coverage `0.8485`、正确样本 MAE `9.70 cents`——MAE 达标但准确率距 95% 仍远，pp 覆盖率（`1e-3` 门限）和高音区次谐波是主要缺口（详见 E1/E2 续）。
3. 当前产品 STFT + 三票稳定器在已位于后端内存的稳态片段上，最佳 hop 的首次稳定 P95 仍为 `656.0 ms`，已经高于 `500 ms`；加入浏览器采集、网络和绘制后只会更长，不能声称端到端延迟通过。

因此，Stage 4 的“评测设施与实测证据”完成；和弦单一外部数据源通过，钢琴真实样本、和弦跨演奏者泛化和实时 P95 仍是明确缺陷。Stage 5 可以使用已经达到最低指标的隔离和弦基线实现练习闭环，但最终论文必须并列呈现通过与失败数据，Stage 6 仍需 Chrome/Edge、麦克风、10 分钟连续运行和真实乐器端到端验收。

## 2. 数据、许可和切分

| 数据 | 来源与许可 | 样本与切分 | 固定清单身份 | 事实边界 |
| --- | --- | --- | --- | --- |
| GuitarSet v1.1.0 | [Zenodo DOI](https://doi.org/10.5281/zenodo.3371780)，CC BY 4.0 | 真实木吉他 mono mic；演奏者 `00-01` development `543`，`02-05` test `973`；24 类均出现 | `b87b138df89174a761c67857698c358e79e92b4c141d0a0a223463db9bd9420a` | 按演奏者隔离；从 comp 标注中只保留根音与大小三度家族一致的事件；扩展音归约，sus/power/aug/缺三度和家族冲突排除 |
| Isolated Guitar Chords | [固定提交](https://huggingface.co/datasets/severyn-k/isolated-guitar-chords/tree/873968c2499d528e57e9909001d4329917f3d677)，CC BY 4.0 | upstream Test：24 类 × 6 = `144`；Train 和 Noise 不下载、不索引 | `f49344fa3ffed3055d94a5b4a572f60c923695063f0d244cb22e56aee77a36f7` | 单演奏者、单 Fender FA-15 木吉他，不能代表跨演奏者或跨设备泛化 |
| University of Iowa MIS Piano | [官方钢琴页](https://theremin.music.uiowa.edu/MISPiano.html)，官方声明可下载并无限制用于项目 | Steinway model B，2001 年，立体声、非消声；pp/mf/ff 各 11 条，共 `33`；低/中/高音区为 `9/12/12` | `9b30adfd4a6def66ec011448224413828c6ca4cdd773f2d8c7879cb0f1788783` | 单钢琴、单演奏者、一次历史录音；固定 `0.150-0.662 s`，未按预测挑片段 |

下载器不仅检查 HTTP 成功：GuitarSet 固定 Zenodo 文件大小与 MD5，Isolated 固定提交、LFS SHA-256 和长度，Iowa 固定 33 个 AIFF 的长度与 SHA-256。压缩包解压拒绝绝对路径、目录穿越和符号链接。原始音频与下载缓存由 Git 忽略；仓库只跟踪脚本、数据元信息、清单和可审查结果。

结果还绑定所选 split 的实际音频字节，而不只绑定 manifest：GuitarSet development/test 的音频集合 SHA-256 分别为 `c2f2dfb1...b137f7`（60 个文件）与 `ad645f7d...ddd8c2`（115 个文件），Isolated test 为 `73e43bca...88eb7`（144 个文件），Iowa test 为 `71b68325...afa97`（33 个文件）。完整 64 位值写入 companion、raw summary 与汇总 CSV；评估前若字节与 companion 不同会直接失败。

## 3. 环境与算法配置

本次运行环境为 Windows、CPython `3.12.3`、NumPy `1.26.4`、SciPy `1.13.1`、librosa `0.11.0`、soundfile `0.14.0`、matplotlib `3.9.2`。用于生成 raw 和图表的 34 个包已精确写入 `Backend/requirements-stage4-lock.txt`，锁文件 SHA-256 为 `8b9fcf75c58878ae521a9dbd41978a56c6245193cfc7e20edea12c60e5c8b2b5`；每份 summary 同时记录 Python、平台、CPU 和锁 SHA。它仍不是项目整体 Python 3.11/CUDA/浏览器环境证明。

### 3.1 锁定的稳态和弦评估器

开发只使用 GuitarSet 演奏者 `00-01`：

| 参数 | 值 |
| --- | --- |
| 算法标识 | `chord-cqt36-mean-template-stage4-steady-v1` |
| 采样率 | 16000 Hz |
| 观察窗 | 0.768 s / 12288 samples |
| CQT | C2 起，5 octaves，36 bins/octave，hop 256，`tuning=0.0` |
| 时间聚合 | 12 维 chroma 算术平均并做 L2 归一化 |
| 分类 | 24 个等权大小三和弦模板 + 余弦排名 |
| 门限 | similarity `0.575`，margin `0.0`，chord-tone ratio `0.35`，confidence `0.45` |

它复用产品 `ChordRecognizer` 的原始 RMS 门限、去直流、归一化、模板分类和拒识编排，只替换满足结构协议的特征提取器。768 ms 窗本身已经不适合作为 500 ms 实时方案，因此算法标识和结果摘要明确写为 `offline-steady-clip-not-realtime`。

开发选择由 [candidate_ledger.csv](development-selection/candidate_ledger.csv)、[逐候选预测](development-selection/predictions.csv) 和 [selection.json](development-selection/selection.json) 固化：7 个候选只读取 development，按 Macro-F1、accuracy、coverage 排序，完全相同才优先冻结基线；最终选回 `locked-768`。账本能复现候选与规则，但不能密码学证明历史墙钟顺序，因此首次 test 的“未看”边界仍依赖本报告和提交历史，而不是事后生成的时间证明。

### 3.2 产品实时和弦路径

实时实验没有把 CQT 偷换进产品。它继续使用 4096 samples 的 STFT/功率谱/chroma 中值、产品门限，以及 5 窗 3 票的 `ChordStabilizer`。实验比较 hop `512/1024/2048`，记录首次 stable、首次正确 stable、最终 stable、逐窗算法耗时和可见标签相邻变化率。

### 3.3 产品钢琴路径

Iowa 直接调用 `piano-single-note-product-yin-v1`：16 kHz、4096 samples、A0-C8、`librosa.yin`、`center=False`、有效帧 f0 中位数、原始 RMS 静音门限 `1e-3`。评估器只做固定切片、立体声算术平均、确定性多相重采样和指标统计，没有另写一套离线钢琴算法。

## 4. 可复现命令

从仓库根目录执行。第一次运行会下载约数百 MB 的公开音频；输出目录存在时，生成脚本默认拒绝覆盖。整目录生成器只有在目标含同一 generator/schema 的 ownership marker 时才接受 `--overwrite`，普通目录即使误加该参数也会拒绝。

```powershell
# 仅用于重现实验数字的精确环境；不安装 TensorFlow/CUDA/Web 服务
py -3.12 -m venv .venv-stage4
.\.venv-stage4\Scripts\python -m pip install -r Backend\requirements-stage4-lock.txt
.\.venv-stage4\Scripts\python Backend\scripts\verify_stage4_environment.py
. .\.venv-stage4\Scripts\Activate.ps1

# GuitarSet：下载、按演奏者切分、开发锁参、一次测试
python Backend/scripts/fetch_guitarset.py --output experiments/datasets/guitarset-v1.1.0
python Backend/scripts/prepare_guitarset_manifest.py --dataset-root experiments/datasets/guitarset-v1.1.0 --overwrite
python Backend/scripts/select_stage4_chord_config.py --manifest experiments/datasets/guitarset-v1.1.0/manifest.csv --output experiments/reproduced/stage4/development-selection
python Backend/scripts/evaluate_stage4_chords.py --manifest experiments/datasets/guitarset-v1.1.0/manifest.csv --split development --output experiments/reproduced/stage4/raw/guitarset-development
python Backend/scripts/evaluate_stage4_chords.py --manifest experiments/datasets/guitarset-v1.1.0/manifest.csv --split test --output experiments/reproduced/stage4/raw/guitarset-test

# 外部隔离和弦 Test；Train/Noise 不进入这次评测
python Backend/scripts/fetch_isolated_guitar_chords.py --output experiments/datasets/isolated-guitar-chords-873968c
python Backend/scripts/prepare_isolated_guitar_chords_manifest.py --dataset-root experiments/datasets/isolated-guitar-chords-873968c --overwrite
python Backend/scripts/evaluate_stage4_chords.py --manifest experiments/datasets/isolated-guitar-chords-873968c/manifest.csv --split test --output experiments/reproduced/stage4/raw/isolated-test
python Backend/scripts/run_stage4_experiments.py --manifest experiments/datasets/isolated-guitar-chords-873968c/manifest.csv --output experiments/reproduced/stage4/isolated-holdout-ablations

# 真实钢琴固定子集
python Backend/scripts/fetch_iowa_piano.py --output experiments/datasets/iowa-piano-2001
python Backend/scripts/prepare_iowa_piano_manifest.py --root experiments/datasets/iowa-piano-2001 --overwrite
python Backend/scripts/evaluate_manifest.py --manifest experiments/datasets/iowa-piano-2001/manifest.csv --split test --output experiments/reproduced/stage4/raw/iowa-test --sample-rate 16000 --require-stage4-environment-lock

# 把忽略目录中的原始结果复制为仓库内可审查产物并绘图
python Backend/scripts/summarize_stage4_results.py --result guitarset-development=experiments/reproduced/stage4/raw/guitarset-development --result guitarset-test=experiments/reproduced/stage4/raw/guitarset-test --result isolated-test=experiments/reproduced/stage4/raw/isolated-test --output experiments/reproduced/stage4/evaluation
python Backend/scripts/summarize_stage4_piano.py --result experiments/reproduced/stage4/raw/iowa-test --output experiments/reproduced/stage4/piano-evaluation
```

上述 `experiments/reproduced/stage4/` 在 fresh checkout 中不存在，因此命令不会撞到已跟踪论文产物；重复运行时改用新目录，或在比较旧目录且确认 ownership marker 后显式加 `--overwrite`。选择、汇总和实验生成器都会先在 sibling staging 目录完成全部文件，再整目录发布，失败时保留旧目录。选择、和弦评估和实验入口强制检查 CPython 3.12.3、Windows 64 位与 34 个包；通用评估器在本命令中由显式开关启用同一检查。每份 raw summary 保存实际包版本，并用 SHA-256 绑定 predictions/confusion 内容。

## 5. 实验结果

### E1/E2：真实钢琴单音准确率与音分误差

- 数据：Iowa 固定 33 条；pp/mf/ff 各 11；固定 0.15 s 起、0.512 s 长。
- 原始结果：[predictions.csv](piano-evaluation/raw/predictions.csv)、[summary.json](piano-evaluation/raw/summary.json)、[confusion_matrix.csv](piano-evaluation/raw/confusion_matrix.csv)。
- 汇总：[按音区](piano-evaluation/metrics_by_register.csv)、[按力度](piano-evaluation/metrics_by_dynamic.csv)、[失败样本](piano-evaluation/failure_cases.csv)。
- 图：[音区准确率/覆盖率](piano-evaluation/piano_accuracy_by_register.png)、[正确样本音分误差](piano-evaluation/piano_cents_error.png)。

| 范围 | N | accuracy | coverage | 正确样本 MAE cents |
| --- | ---: | ---: | ---: | ---: |
| 全部 | 33 | 0.4848 | 0.6970 | 11.30 |
| low | 9 | 0.5556 | 0.7778 | 9.19 |
| middle | 12 | 0.5833 | 0.7500 | 8.01 |
| high | 12 | 0.3333 | 0.5833 | 19.71 |

结论：**失败**。固定切片的初衷是避免看预测后挑最容易的片段，但 Iowa 文件的前导空白并不统一；例如 A0 的有效起音约在 4 秒附近，固定 0.15 秒片段被静音门限拒绝。高音区还有弱力度低于 `1e-3` 门限、YIN 半频/次谐波错误，以及历史钢琴高音实际频率跨越十二平均律最近音边界等现象。以上诊断发生在首次测试结果之后，不能用后验移动切片或改门限覆盖原始独立分数。下一轮若修复，应把这 33 条降为开发诊断集，并对未查看过的文件或另一钢琴做一次新测试。

处理耗时 P95 为 `1.65 ms`，但最大值 `1537.71 ms` 出现在 `iowa-Piano.ff.Eb2` 的首次实际 YIN 调用，反映库冷启动。本轮没有预热，首次调用计入统计；33 条的小样本总体 P95 恰好排除了单个冷启动，不能单独用于实时结论。

### E1/E2 续：起音对齐协议与未见 holdout 重测（2026-11-03）

按 2026-08 诊断的约定，原 33 条降级为开发诊断集，协议改为**起音对齐切片**（预测无关的确定性规则：10 ms 帧、峰值相对 −40 dBFS 的首个超阈帧 + 20 ms 保护），并对**从未预测过的 33 个新文件**做了一次新测试。holdout 选择规则在任何预测之前固定：每个力度取“开发集之外、按半音排序后等距的 11 个音”（pp 87 选 11、mf 86 选 11、ff 88 选 11；哈希固定下载字节）。

- 新测试证据：[predictions.csv](piano-holdout-evaluation/raw/predictions.csv)、[summary.json](piano-holdout-evaluation/raw/summary.json)、[失败样本](piano-holdout-evaluation/failure_cases.csv)、[按音区](piano-holdout-evaluation/metrics_by_register.csv)、[按力度](piano-holdout-evaluation/metrics_by_dynamic.csv)、[图](piano-holdout-evaluation/piano_accuracy_by_register.png)。
- 开发诊断证据（同一协议、已见过的 33 条，仅用于衡量协议效应）：[summary.json](piano-onset-diagnostic/raw/summary.json)。
- 数据与脚本：`experiments/datasets/iowa-piano-2001-holdout/`（元数据三件套 + PROVENANCE 级选择边界；音频被 gitignore），`Backend/scripts/prepare_iowa_piano_holdout.py`、`prepare_iowa_piano_dev_onset_manifest.py`，测试 `Backend/tests/test_iowa_piano_holdout.py`。

| 证据 | 协议 | N | accuracy | coverage | 正确样本 MAE cents |
| --- | --- | ---: | ---: | ---: | ---: |
| 历史基线（2026-08，开发集） | 固定 0.15 s 切片 | 33 | 0.4848 | 0.6970 | 11.30 |
| 开发诊断（2026-11-03，开发集） | 起音对齐 | 33 | 0.6364 | 0.8485 | 10.33 |
| **新测试（2026-11-03，未见 holdout）** | 起音对齐 | 33 | **0.6970** | 0.8485 | **9.70** |

新测试分项：ff `0.8182`（coverage 1.0）、mf `0.7273`（coverage 1.0）、pp `0.5455`（coverage 0.5455）；low `0.7273`、middle `0.9231`、high `0.3333`。10 个失败中 5 个是 pp 弱音被 `1e-3` 原始 RMS 门限拒绝，5 个是错判（3 个高音区八度/次谐波：`B7→B6`、`D7→D5`、`B7→A3`；2 个低音区边界半音：`Bb0→C1` +10.56 cents、`G1→D#1` +26.94 cents）。

结论：**较历史基线显著改善但目标仍未达到**。正确样本 MAE 9.70 cents 达到 10 音分目标，但 accuracy 0.6970 距 95% 仍远，主要缺口是 pp 覆盖率（门限）与高音区次谐波。本轮在开发集上验证并**放弃**了三类候选修复，均记录在案：单窗频谱八度校正（把弱基频的低音翻倍，准确率反降）、`librosa.yin` 的 `trough_threshold` 调整（0.1–0.3 无差异，≥0.5 变差）、逐帧频谱打分选帧（修好个别 C8 但打破更多低音）。剩余缺口的下一步方向是 pYIN 式多帧时序建模或与 CREPE 等学习模型对比，而非继续调单窗阈值。

### E1/E2 续二：钢琴专用门限与高音区频谱辅助（2026-11-03）

在开发诊断集上完成两项产品改动，均有确定性证据：

1. **钢琴专用静音门限 5e-4**（吉他路径保持 1e-3）。A/B 扫描显示 5e-4 是覆盖率的甜点：pp 覆盖率 0.636→1.000，且 pp 信号级别（3e-4）白噪声误触发 0/100；3e-4 门限在自己信号级别即漏误触发（27/100），不可用。注意 5e-4–1e-3 噪声带会经 YIN 产生误报（57/100），这是已量化并接受的权衡，实时路径另有稳定器过滤。
2. **高音区频谱辅助**（`app/pitch/spectral_assist.py`，仅钢琴路径启用）。CMNDF 调试证实高音区 YIN 差函数在真实周期处接近平坦（C8 处 ≈1.11），而频谱峰清晰；辅助在最强峰 ≥1500 Hz 且 P/2、P/3 无 ≥30% 能量时将 f0 修正为插值峰。它只修正已有 YIN 估计、从不复活拒绝——白噪声探针证实零新增误触发（assisted=0）。

**新 holdout（v2，33 个全新未见文件，排除开发集与 holdout v1 后等距选择）上的 A/B**，v1 为 `8331b50` 提交的代码：

| 配置 | accuracy | coverage | MAE cents | high | middle | low | pp acc | pp cov |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 对照 | 0.6364 | 0.9091 | 11.61 | 0.2222 | 0.8000 | 0.7778 | 0.3636 | 0.7273 |
| **v2（门限+辅助）** | **0.6970** | **0.9697** | 11.42 | **0.4444** | 0.8000 | 0.7778 | **0.4545** | **0.9091** |

结论：**同一批未见文件上 v2 较 v1 accuracy +6.1 点、高音区翻倍、覆盖率 +6 点**；ff/mf 均 0.8182 且覆盖率 1.0。剩余 10 个失败：4 个低/中音区边界半音错误（如 `B0→C1`、`C3→C2`，与历史钢琴走音和拉伸调音一致）、3 个 `A#7/Bb7` 家族失败（守卫拒触发时的次谐波或 +1 半音）、`pp.F6→A#4` 与 `mf.Gb6→B4` 次谐波、1 个 pp 拒绝。距 95% 目标仍远；下一枪是次谐波守卫拒触发的情形（需要能解释“峰值在但次谐波也在”的和声模型）与边界半音的稳健判决。

证据：[v1 对照](piano-holdout-v2-v1control/raw/summary.json)、[v2](piano-holdout-v2-v2/raw/summary.json)、[v2 失败样本](piano-holdout-v2-v2/failure_cases.csv)；数据集 `experiments/datasets/iowa-piano-2001-holdout-v2/`（音频 gitignore）；产品改动见 `app/pitch/spectral_assist.py`、`app/piano/recognizer.py`，测试 `Backend/tests/test_spectral_assist.py`（12 项）。

### E3/E4：24 类和弦分类与混淆矩阵

- 原始结果：[三组 raw 目录](evaluation/raw/)、[逐类指标](evaluation/per_class_metrics.csv)、[全部失败案例](evaluation/failure_cases.csv)。
- 图：[数据集比较](evaluation/dataset_comparison.png)、[GuitarSet test 混淆矩阵](evaluation/confusion_guitarset-test.png)、[Isolated test 混淆矩阵](evaluation/confusion_isolated-test.png)。

| 数据/split | N | accuracy | Macro-F1 | coverage | major accuracy | minor accuracy | 算法 P95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GuitarSet development | 543 | 0.7937 | 0.7592 | 0.9503 | 0.8080 | 0.7535 | 83.35 |
| GuitarSet cross-player test | 973 | 0.6578 | 0.6102 | 0.9126 | 0.6843 | 0.5827 | 82.50 |
| Isolated external test | 144 | 0.9653 | 0.9650 | 1.0000 | 0.9722 | 0.9583 | 85.93 |

结论：Isolated 测试超过最低与目标 Macro-F1；GuitarSet 按演奏者隔离的测试明显失败，且 minor 比 major 更弱。GuitarSet test 最低的逐类 F1 包括 `C_minor 0.10`、`F#_minor 0.2353`、`D#_minor 0.24`、`B_minor 0.2759`。不能把 Isolated 的六条/类均衡结果推广到连续演奏、更多演奏者或更多吉他。

Isolated 仅有 5 个错误：`C_major→E_minor`、`D#_minor→C#_minor`、`F_major→A#_minor`、`F#_minor→F#_major`、`G#_minor→G#_major`。这说明剩余错误既有关系调/共同音混淆，也有大小三度证据不足。

### E5：白噪声鲁棒性

- 数据：同一 144 条 Isolated Test；确定性、零均值白噪声；不裁剪。
- 原始与汇总：[predictions.csv](isolated-holdout-ablations/predictions.csv)、[summary.json](isolated-holdout-ablations/summary.json)。
- 图：[noise_robustness.png](isolated-holdout-ablations/noise_robustness.png)。

| 条件 | accuracy | Macro-F1 | coverage |
| --- | ---: | ---: | ---: |
| clean / 30 / 20 / 10 dB | 0.9653 | 0.9650 | 1.0000 |
| 0 dB | 0.9028 | 0.9174 | 0.9653 |

结论：该特征在这批稳态片段和加性白噪声下到 10 dB 没有变分，但 0 dB 开始下降。局限：这不是人声、风扇、混响、房间响应、削波或麦克风自动增益实验。

### E6：窗口、hop、准确率与延迟

窗口比较是看到 Isolated 外部测试后的后验消融，不能用于重新宣称主测试仍独立：

| CQT 窗 | Macro-F1 | accuracy | P95 algorithm ms |
| ---: | ---: | ---: | ---: |
| 384 ms | 0.9577 | 0.9583 | 80.59 |
| 512 ms | 0.9650 | 0.9653 | 81.95 |
| 768 ms | 0.9650 | 0.9653 | 79.24 |

384 ms 是后续实时候选，但只允许在新的未查看数据上确认。

| 产品 STFT hop | 首次 stable Macro-F1 | accuracy | coverage | P95 首次 stable ms | P95 首次正确 ms | 三票最少音频证据 ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 512 | 0.7808 | 0.6875 | 0.7153 | 694.4 | 617.6 | 320 |
| 1024 | 0.7505 | 0.6458 | 0.6667 | 656.0 | 601.6 | 384 |
| 2048 | 0.6941 | 0.5694 | 0.5764 | 755.2 | 640.0 | 512 |

本轮 `warmup_policy=none`，每条音频新建识别器后的首窗单列为 cold-start，其余单列为 steady-state；首窗/稳态 P95 分别为 hop 512：`2.94/2.97 ms`、hop 1024：`3.04/2.99 ms`、hop 2048：`3.06/3.09 ms`。包含二者的算法总体 P95 为 `2.97-3.09 ms`，瓶颈是积累窗口、投票和拒识，而非单窗 CPU。三种 hop 的观测 P95 都未达到 500 ms。延迟从“稳态片段已位于后端内存”开始，不含采集、浏览器调度、WebSocket 排队和 UI paint，所以也不是端到端上界。

### E7：稳定化前后抖动

相邻变化率只比较连续可见标签；首次从无到有和拒识掉线不计作标签抖动。

| hop | raw 可见标签平均变化率 | stabilized 平均变化率 |
| ---: | ---: | ---: |
| 512 | 0.0257 | 0.00375 |
| 1024 | 0.0441 | 0.00351 |
| 2048 | 0.0395 | 0.00000 |

结论：稳定器显著减少标签来回切换，但更强的稳定不能弥补拒识覆盖率和延迟；`stable` 仍不等于 `correct`。图见 [stability_latency.png](isolated-holdout-ablations/stability_latency.png)。

### E8：合成与真实和弦差异

同一锁定 CQT 在 24 个确定性十二平均律合成三和弦上 Macro-F1 `1.0`，在 144 个真实隔离吉他片段上为 `0.9650`；产品 STFT 在同一组合成样本上也为 `1.0`。图见 [synthetic_real_comparison.png](isolated-holdout-ablations/synthetic_real_comparison.png)。

结论：合成样本更容易且适合 smoke，但即使隔离真实录音表现接近，也不能覆盖 GuitarSet 跨演奏者 `0.6102` 的 domain gap。

### E9：Chrome 与 Edge

本阶段没有生成新的双浏览器、真实麦克风时间戳。用户已决定此前基础钢琴人工验证直接按通过推进，这只保留为对应子项的人工结论，不能补成 Chrome/Edge 对比、P95 或完整设备表。该实验仍属于 Stage 6。

### E10：典型失败案例

1. Iowa A0 固定切片落在前导空白，说明“固定时间”虽然防止挑容易片段，却不等于跨文件对齐正确。
2. Iowa pp 高音原始 RMS 低于产品 `1e-3`，真实弱音被当静音；若直接降低门限，又会扩大环境噪声误报，需要新的开发/测试隔离。
3. Iowa 高音存在 YIN 次谐波和样本本身偏调，说明 A0-C8 不能只靠同一个宽频 YIN 决策而不做 voiced confidence/频谱校验。
4. GuitarSet minor 类和连续伴奏泛化显著弱于隔离单次和弦，说明模板在时域边界、按法、转位、开放弦和前后和弦残留下不稳定。
5. 512 hop 虽然理论三票证据只有 320 ms，P95 首次 stable 仍达 694.4 ms，说明拒识和投票窗口中的有效票到达时间才是实际瓶颈。

## 6. 工程验证

| 检查 | 命令 | 当前结果 |
| --- | --- | --- |
| 后端完整回归 | `cd Backend; python -m pytest -q` | `580 passed, 6 warnings` |
| Stage 4 聚焦测试 | 数据集、CQT、实验、汇总和统一 runner 测试 | 已包含在完整回归；直接 CLI `--help` 另有子进程回归 |
| Stage 4 核心行覆盖率 | Python 标准库 `trace --count --missing --summary`，85 项聚焦测试 | `ChordRecognizer 84%`、`Stage4 CQT 93%`、`PianoEvaluator 100%`、`PianoRecognizer 90%`、evaluation runner `93%` |
| 前端测试与 V8 覆盖率 | `npm run test:coverage` | `67 passed`；Statements/Lines `91.73%`、Branches `86.71%`、Functions `87.50%` |
| 前端类型检查/生产构建 | `npm run build` | 通过；JS `1,064.45 kB`，gzip `352.53 kB`，保留 `>500 kB` 警告 |
| 定向静态类型检查 | `python -m mypy ... --ignore-missing-imports --follow-imports=skip` | 9 个 Stage 4 核心源码无问题 |

后端 warnings 包括 Starlette/httpx 弃用提示、Paramiko 加密算法弃用提示和 librosa CQT 尾部短帧 `n_fft=1024` 提示；当前未隐藏。标准库 trace 与前端 V8 是不同覆盖率工具，不能求平均。

## 7. 产物索引

```text
docs/experiments/stage4/
├── STAGE4_REPORT.md
├── development-selection/
│   ├── candidate_ledger.csv
│   ├── predictions.csv
│   └── selection.json
├── evaluation/
│   ├── raw/<dataset>/{predictions,summary,confusion_matrix}
│   ├── dataset_comparison.csv/.png
│   ├── per_class_metrics.csv
│   ├── failure_cases.csv
│   └── confusion_*.png
├── isolated-holdout-ablations/
│   ├── predictions.csv
│   ├── summary.json
│   └── *_accuracy/noise/stability/synthetic*.png
└── piano-evaluation/
    ├── raw/{predictions,summary,confusion_matrix}
    ├── metrics_by_dynamic.csv
    ├── metrics_by_register.csv
    ├── failure_cases.csv
    └── piano_*.png
```

机器可读原始结果是论文数字的源；Markdown 表格只是便于阅读的固定快照。若重跑环境、代码、清单 SHA 或结果变化，应先比较 raw，再同步本报告，不能只改表格。

## 8. 下一步与不可外推边界

1. 钢琴修复只能使用现有 Iowa 33 条作开发诊断；锁定起音对齐、弱音门限和高音频谱校验后，必须换未查看文件/钢琴测试。
2. 和弦下一版应把 GuitarSet 测试保留为已污染的历史一次性结果；任何看过该测试后的调参都必须使用新的外部 holdout 重新确认。
3. 练习页首版可以依赖当前 STFT stable 结果，但要把 coverage 和等待时间暴露给用户，不把拒识静默记为正确。
4. Stage 6 需要浏览器端时间戳、Chrome/Edge、真实麦克风、真实吉他/钢琴和弦、10 分钟连续运行与 20 次启停；本报告的后端稳态片段延迟不能替代它们。
