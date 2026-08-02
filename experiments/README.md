# SmartTuner 可复现评估

本目录跟踪评估契约、公开数据元信息和固定清单，不跟踪生成音频、私有录音、下载数据或临时运行结果。`generated/`、`results/` 与各数据集的音频/缓存目录已由根目录 `.gitignore` 排除；Stage 4 可审查的 raw 副本、汇总表和图表位于 `docs/experiments/stage4/`。

> **证据边界：合成音频只验证“生成清单 → 加载音频 → 产品识别器 → 指标与文件输出”整条链路。它不是钢琴音色、真实乐器、公开数据或产品准确率证据，不能作为对外准确率数字。**

## 清单契约

清单是 UTF-8 CSV。当前严格模式为 `smarttuner-evaluation-manifest-v1`：表头必须按以下顺序完整出现，不能缺列、增列或重排；CSV 使用 strict 模式解析，加载器不会猜测、裁剪或修复错误。除自由文本 `notes` 会原样保留外，所有受 schema 控制的字段若含首尾空白都会被拒绝。

| 字段 | 规则 |
| --- | --- |
| `sample_id` | 唯一、稳定、非空 |
| `task` | `single_note` 或 `chord`；一次所选 split 只能包含一种任务 |
| `instrument` | `piano` 或 `guitar` |
| `split` | `development`、`test` 或 `acceptance` |
| `source_kind` | `synthetic`、`public` 或 `real` |
| `group_id` | 源录音、演奏者或采集会话分组；同一值只能属于一个 split |
| `audio_path` | 相对清单文件的 WAV/FLAC 路径，不能逃逸清单目录 |
| `label` | 钢琴单音为规范升号音名 `A0`–`C8`；和弦为 `C_major`、`C_minor` 至 `B_major`、`B_minor` 的 24 类规范标签 |
| `offset_seconds` | 可选，非负；按源采样率四舍五入到最近采样点 |
| `duration_seconds` | 可选，必须大于 0；越过音频末尾会拒绝 |
| `source_url`、`license` | `public` 行必填 |
| `performer_id`、`instrument_id`、`notes` | 可选来源信息；不得放入密钥或不必要的个人信息 |

完整表头为：

```text
sample_id,task,instrument,split,source_kind,group_id,audio_path,label,offset_seconds,duration_seconds,source_url,license,performer_id,instrument_id,notes
```

加载器只读取清单字节一次，并对同一份不可变字节同时做 UTF-8 解码、严格 CSV 解析和 SHA-256；运行期间原路径被修改不会改变本次摘要的清单身份。加载器拒绝错误引号、非法 UTF-8、重复 `sample_id`、不存在/绝对/越界的音频路径、非法枚举、非规范钢琴标签、非规范和弦标签、非有限或负 clip 边界、非正时长、公共样本缺 URL/许可证，以及任何跨 split 的 `group_id`。清单全量通过后才选择 CLI 请求的 split，因此未选中的 split 泄漏也不会被忽略。

一次 CLI 所选 split 必须只对应一个 `(task, instrument)` 评估器对；混合单音/和弦或混合乐器会明确失败，防止算法标识与混淆矩阵空间含糊。默认注册表支持 `single_note+piano`、`chord+piano` 和 `chord+guitar`；和弦评估器复用产品 `ChordRecognizer`，不复制一套离线分类逻辑。

## 可复现命令

从仓库根目录执行：

```powershell
cd Backend
$env:PYTHONPATH='.'
python scripts/generate_synthetic_piano_fixture.py --output ..\experiments\generated\synthetic-piano-v1
python scripts/evaluate_manifest.py --manifest ..\experiments\generated\synthetic-piano-v1\manifest.csv --split test --output ..\experiments\results\synthetic-piano-v1 --sample-rate 16000
```

生成器固定使用 16 kHz、1.5 秒、确定性加法合成与淡入淡出，覆盖 A0、A4、C8 和多个八度；全部行标记 `source_kind=synthetic`。输出目录必须是新目录。评估器同样拒绝已有结果目录；只有显式加入 `--overwrite` 才会以支持回滚的流程替换 `predictions.csv`、`summary.json` 和 `confusion_matrix.csv` 三个已知文件，其他调用者文件保持不动。它会先完成全部样本评估和内存序列化，再写同目录临时文件；旧结果先复制并 fsync 到唯一备份，原目标仍在位，随后才逐文件原子替换。评估、序列化、临时写入、替换或 `KeyboardInterrupt`/`SystemExit` 等进程内中断会尝试回滚为原来的完整三文件集合，且不递归删除调用者内容；若恢复本身失败，会保留仍可恢复的备份并在错误中给出精确路径。该流程是**可回滚发布**，不是跨进程崩溃或断电情形下“三文件整体原子”的承诺。`.`、`..`、当前目录、工作区根目录、用户主目录和卷根目录不能作为结果目标。计划时不存在的目标通过一次排他 `mkdir` 认领；若发布前被其他进程创建，无论是否给出 `--overwrite` 都会拒绝，因为该目录从未在计划阶段获授权。对计划时已经存在的同一目录尚未实现跨进程互斥锁；多个发布者必须由调用方串行执行或使用不同输出目录。

## 音频准备

`soundfile` 读取 WAV/FLAC 为二维 `float32`，所有声道以 `float64` 算术平均确定性下混。clip 边界按源采样率舍入到最近采样点。采样率不同时，以约分后的整数比例调用 `scipy.signal.resample_poly` 确定性多相 FIR 重采样。产品 `PianoRecognizer` 或 `ChordRecognizer` 接收最终连续、单声道 `float32`；评估层不复制 YIN、音名映射、STFT/色度或模板分类逻辑。

## 指标与空分母

每个指标只在同一 `source_kind` 内计算，绝不把 synthetic 与 public/real 合并。若所选行只有一种来源，`summary.json` 顶层指标同时指向该来源并由 `aggregate_metrics_source_kind` 标明；若有多种来源，顶层指标为 `null` 并写明抑制原因，实际数字只在 `metrics_by_source_kind` 中出现。`metrics_by_split` 和 `metrics_by_register` 继续在各组内嵌套 `source_kind`。钢琴音区是 low MIDI `21–47`、middle `48–83`、high MIDI `84–108`。

- `note_accuracy = correct / all`。这是 v1 共享输出形状保留的历史字段名；在 chord-only 运行中它表示和弦分类准确率，不表示单音准确率。
- `recognition_coverage = recognized / all`。
- `recognized_only_accuracy = correct / recognized`。
- `mean_absolute_cents_error` 只取分类正确样本的绝对音分误差均值。
- `macro_f1` 对所选期望行中实际出现的规范标签排序后逐类计算再取非加权平均；拒识产生假阴性，但 `<reject>` 不是评分类别。
- chord-only 运行额外按**期望标签**分组输出 `metrics_by_chord_quality.major/minor`；不能按预测标签分组，否则跨大小调的错误会迁移分母并虚增两边准确率。
- `p95_processing_time_ms` 是实际调用评估器的线性插值 95 百分位，不包含文件读取；音频加载失败的 `processing_time_ms` 为 `null`，不会以伪造的 0 ms 拉低 P95。若没有任何评估器调用，P95 为 `null`。
- 任何空分母都写 JSON `null`，不写 0。

逐样本 `error_stage` 区分声明为可恢复的 `audio_load` / `prediction` 错误；普通拒识只有 `error_reason=unrecognized`，不计为框架错误。未知的 `TypeError`、`AttributeError` 等程序错误不会被吞掉，而是中止运行并保留既有结果。若运行完成但含声明的样本错误，三类结果仍会写出供检查，CLI 返回码为 `1`；无样本错误时返回 `0`。

## 结果布局

```text
results/<run-name>/
├── predictions.csv       # 样本/来源、期望/预测、状态、音分、可空耗时、原因与错误阶段
├── summary.json          # 版本、算法、清单 SHA-256、配置、计数和隔离分组指标
└── confusion_matrix.csv  # source_kind + 期望标签行，规范标签列 + <reject>
```

混淆矩阵为避免丢失“预测成清单中未出现的另一个类别”，钢琴单音列使用产品完整 A0–C8 标签空间，和弦列使用完整 24 类规范标签空间；无法识别、处理错误或标签空间外输出进入 `<reject>`。

## Stage 2 和弦评估边界

和弦评估器标识为 `chord-major-minor-stft-template-v1`。它按产品路径执行原始 RMS 静音门限、采样率感知窗口、Hann STFT 功率谱、12 维色度中值、24 类模板余弦排序和拒识。当前参数是工程基线，不是用独立公开开发集完成的最优参数；固定 A440 `tuning=0.0` 是为了让基线可重复，调音偏移补偿需要在 Stage 4 用隔离数据比较。

仓库内合成三和弦只用于标签旋转、转位、协议和工具链 smoke。Stage 4 必须用与参数调优隔离的公开/真实测试集生成 24 类混淆矩阵、Macro-F1、大/小三和弦分项准确率和失败案例，才能判断是否达到 `0.75` 的最低 Macro-F1 门槛。

## Stage 4 公开数据复现

三个数据源的许可、版本、样本数、清单 SHA、完整参数、命令、raw、图表、结果和局限性集中记录在 [Stage 4 实验报告](../docs/experiments/stage4/STAGE4_REPORT.md)。下面只说明脚本职责与最短复现顺序。

先在 64 位 Windows 用 CPython `3.12.3` 创建独立环境，安装 `Backend/requirements-stage4-lock.txt`，再运行 `verify_stage4_environment.py`；Stage 4 的选择、评估和实验入口还会 fail-closed 复查实现、版本、系统、位数和 34 个精确包，summary 记录锁文件 SHA、实际包版本、匹配状态、平台与 CPU。下面输出统一放到 Git 忽略且 fresh checkout 不存在的 `experiments/reproduced/stage4/`，避免直接覆盖已跟踪论文证据。

### GuitarSet

```powershell
python Backend/scripts/fetch_guitarset.py --output experiments/datasets/guitarset-v1.1.0
python Backend/scripts/prepare_guitarset_manifest.py --dataset-root experiments/datasets/guitarset-v1.1.0 --overwrite
python Backend/scripts/select_stage4_chord_config.py --manifest experiments/datasets/guitarset-v1.1.0/manifest.csv --output experiments/reproduced/stage4/development-selection
python Backend/scripts/evaluate_stage4_chords.py --manifest experiments/datasets/guitarset-v1.1.0/manifest.csv --split development --output experiments/reproduced/stage4/raw/guitarset-development
python Backend/scripts/evaluate_stage4_chords.py --manifest experiments/datasets/guitarset-v1.1.0/manifest.csv --split test --output experiments/reproduced/stage4/raw/guitarset-test
```

下载器固定 Zenodo v1.1.0 两个归档的长度与 MD5；清单只选择 comping 中实际标注仍保留目标根音和大小三度家族的事件。演奏者 `00-01` 只进 development，`02-05` 只进 test。test 已被一次汇总查看，后续不能继续在它上面调参后仍称独立测试。

### Isolated Guitar Chords

```powershell
python Backend/scripts/fetch_isolated_guitar_chords.py --output experiments/datasets/isolated-guitar-chords-873968c
python Backend/scripts/prepare_isolated_guitar_chords_manifest.py --dataset-root experiments/datasets/isolated-guitar-chords-873968c --overwrite
python Backend/scripts/evaluate_stage4_chords.py --manifest experiments/datasets/isolated-guitar-chords-873968c/manifest.csv --split test --output experiments/reproduced/stage4/raw/isolated-test
python Backend/scripts/run_stage4_experiments.py --manifest experiments/datasets/isolated-guitar-chords-873968c/manifest.csv --output experiments/reproduced/stage4/isolated-holdout-ablations
```

下载器固定仓库提交和 144 个 Test WAV 的 LFS SHA-256/长度；Train 和 Noise 不下载、不索引。该源只有一个报告的演奏者和一把吉他，不能作为跨演奏者结论。

### University of Iowa MIS Piano

```powershell
python Backend/scripts/fetch_iowa_piano.py --output experiments/datasets/iowa-piano-2001
python Backend/scripts/prepare_iowa_piano_manifest.py --root experiments/datasets/iowa-piano-2001 --overwrite
python Backend/scripts/evaluate_manifest.py --manifest experiments/datasets/iowa-piano-2001/manifest.csv --split test --output experiments/reproduced/stage4/raw/iowa-test --sample-rate 16000 --require-stage4-environment-lock
```

下载器固定 pp/mf/ff 各 11 个 AIFF 的长度和 SHA-256，并转换为 PCM-16 FLAC。清单在查看预测前统一固定 `offset=0.150 s, duration=0.512 s`。该策略暴露了文件前导空白不一致并导致首次测试失败；结果必须保留，不能看完后移动片段再覆盖为独立测试。

### 汇总与覆盖

`summarize_stage4_results.py` 和 `summarize_stage4_piano.py` 只读取现有 raw，复制已知结果文件并生成逐类/分组 CSV、失败表和 PNG，不重新调用分类器。发布前会先校验 predictions/confusion 的内容 SHA，再从 predictions 重算 aggregate/大小调指标与混淆矩阵，并检查 split、source、manifest/音频身份字段；环境则与仓库当前 lock SHA、CPython/Windows 64 位契约及 34 个包名—版本逐项比较，不能靠 summary 自称匹配。任一文件同长度但内容陈旧也会拒绝。输出先写 sibling staging，再整目录替换，因此中断不会留下新旧混合结果。目标目录由隐藏 ownership marker 绑定 generator/schema；`--overwrite` 只接受同一生成器拥有的目录，发布前还会对原子移入 backup 的确切目录复核身份，拒绝生成期间被调包的普通资料或源码目录。

## 公共数据、真实数据与隐私

公共数据必须保存可重新打开的来源 URL 和明确许可证；必要时在 `notes` 记录版本或下载日期。真实采集应使用匿名 `performer_id`/`instrument_id`，按演奏者、乐器或同一录音会话设置 `group_id`，避免切分泄漏。不要提交录音、姓名、联系方式、访问令牌、绝对本机路径或包含个人信息的结果。公开/真实结果只能在相应 `source_kind` 分组内引用，并同时报告样本数、切分、清单 SHA-256、所选音频集合 SHA-256 与环境锁 SHA-256。
