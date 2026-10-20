# SmartTuner 从零实现导读

这份文档回答两个问题：

1. 当前每个功能是怎样从输入一步步写到输出的。
2. 如果你从空目录重建 SmartTuner，应该先写什么、怎样验证，再接着写什么。

它不是一份只讲类名的 API 手册。阅读时请始终沿着一条真实数据流追踪：乐器发声，浏览器取得 PCM，后端识别频率，业务层解释结果，稳定器决定是否展示，前端更新界面。

本文以当前仓库代码为准。当前已实现吉他单音调音、钢琴单音识别、24 类大/小三和弦逐窗分类、三种原有实时页面、和弦时间稳定化、统一离线评估框架，以及 Stage 5 的和弦练习、评分、历史和 `/practice` 懒加载页面。Stage 5 的功能实现与自动化验收已通过；真实 Chrome/Edge 流程、麦克风和真实和弦音频验收仍未执行。后文会把已实现、自动化证据、前序用户人工结论与待执行实机验收严格分开。

相关文档：

- [README](../README.md)：安装、启动、接口和当前验证快照。
- [从零安装说明](INSTALLATION.md)：Python 3.11 产品/开发锁、可选依赖边界和运行探针。
- [项目计划](../PROJECT_PLAN.md)：Stage 0 到 Stage 7 的范围与验收条件。
- [可复现评估契约](../experiments/README.md)：清单、指标和结果文件的精确定义。
- [钢琴真实乐器验收协议](acceptance/PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)：实机执行步骤与空白记录表。
- [Stage 5 和弦练习验收报告](acceptance/STAGE5_CHORD_PRACTICE_ACCEPTANCE.md)：本轮自动化证据与明确的人工边界。

## 1. 先建立一张完整地图

### 1.1 当前实时产品链

```mermaid
flowchart LR
    A["吉他或钢琴发声"] --> B["浏览器麦克风"]
    B --> C["Web Audio API<br/>单声道 Float32 PCM"]
    C --> D["吉他或钢琴 WebSocket 客户端"]
    D --> E["FastAPI WebSocket"]
    E --> F["AudioBuffer<br/>连接窗口的 2 倍容量"]
    F --> G["采样率感知分析窗口<br/>1024 样本 hop"]
    G --> H["原始 RMS 静音门限"]
    H --> I["去直流与归一化"]
    I --> J["YIN 单音基频检测"]
    J --> K{"产品模式"}
    K --> L["吉他目标弦匹配"]
    K --> M["钢琴 A0-C8 范围约束"]
    L --> N["吉他 ResultStabilizer"]
    M --> O["钢琴 NoteStabilizer"]
    N --> P["JSON 状态协议"]
    O --> P
    P --> Q["Pinia Store"]
    Q --> R["调音仪表或 88 键高亮"]
```

这条链有三个容易混淆的分层：

- YIN 只回答`这段音频的主频大约是多少`。
- 吉他调音引擎或钢琴识别器回答`这个频率在当前产品模式中代表什么`。
- 稳定器回答`这个结果是否连续到足以显示`。

稳定不等于正确。一个错误音高只要连续出现，也可能成为稳定结果。真正的正确性还取决于声源、房间、麦克风、采样率和检测算法。

### 1.2 当前和弦实时链

```mermaid
flowchart LR
    A["单声道 PCM 窗口"] --> B["原始 RMS 静音门限"]
    B --> C["去直流与峰值归一化"]
    C --> D["Hann STFT 功率谱"]
    D --> E["12 维色度帧"]
    E --> F["时间中值与 L2 归一化"]
    F --> G["24 个等权三和弦模板"]
    G --> H["余弦相似度排序"]
    H --> I["相似度、和弦音占比、分差和置信启发值拒识"]
    I --> J{"使用场景"}
    J --> K["REST / 离线评估器<br/>保留逐窗无状态结果"]
    J --> L["ChordStabilizer<br/>5 窗投票、置信门限、切换滞回"]
    L --> M["stable / unstable / silence 协议"]
    M --> N["Chord Pinia Store<br/>稳定结果与当前候选分层"]
    N --> O["实时和弦页面"]
```

这条链和 YIN 平行，不先求一个主频。`ChordRecognizer` 只回答“这个窗口最像哪个基础三和弦，证据有多强”；`ChordStabilizer` 再回答“连续窗口是否足以更新主显示”。REST 和离线评估故意绕过稳定器，便于隔离逐窗算法；只有 WebSocket 持有连接级历史。

### 1.3 离线评估链

```mermaid
flowchart LR
    A["严格版本化 CSV 清单"] --> B["只读取一次并计算 SHA-256"]
    B --> C["加载、切片、下混、重采样"]
    C --> D["评估器注册表"]
    D --> E["产品 PianoRecognizer 或 ChordRecognizer"]
    E --> F["逐样本 Prediction"]
    F --> G["按 source_kind 隔离指标"]
    G --> H["内存序列化"]
    H --> I["可回滚发布"]
    I --> J["predictions.csv"]
    I --> K["summary.json"]
    I --> L["confusion_matrix.csv"]
```

离线评估复用产品识别器，不复制一套`专门为跑分服务`的 YIN 或和弦分类器。这样，评估数字对应的才是产品算法。

### 1.4 依赖边界也是产品架构

浏览器负责采集麦克风 PCM，FastAPI 只接收字节并运行 YIN/STFT，所以服务进程不应该因为本机没有 PortAudio、TensorFlow 或 CUDA 而无法导入。Stage 6 将依赖拆成产品运行、开发测试、本机录音和离线 ML 四层；`app.audio` 也把 `AudioRecorder` 改成属性首次访问时才加载。其编写逻辑是：

1. `import app.main` 只沿产品实时链加载核心包，不触碰设备驱动或大型研究框架。
2. 旧代码仍可写 `from app.audio import AudioRecorder`；Python 的模块级 `__getattr__` 在这次显式访问时才导入 `sounddevice`，保持调用兼容。
3. `requirements-runtime.txt` 固定有意选择的直接依赖，`requirements-py311-runtime-lock.txt` 再固定全部传递闭包，分别服务于升级审查和精确复现。
4. 测试/报告、PortAudio 和 ML 依赖各自独立；它们失败时报告对应能力不可用，不把浏览器产品误判为不能启动。
5. Stage 4 的历史实验锁保持独立，因为更换它会改变已经发布数字的环境身份。

这个拆分还改善调试：如果服务导入失败，先查 runtime 锁；如果设备枚举失败，再查 optional-audio；如果 `nvfuser_codegen.dll` 失败，只处理隔离的 PyTorch 环境。原来把所有依赖混在一个文件里，会让任何一层的原生库问题看起来像整个系统故障。

## 2. 读代码前必须懂的五个概念

### 2.1 PCM、采样率和字节序

麦克风不会直接给出音名。它按固定时间间隔记录空气振动的幅值，形成 PCM 样本数组。浏览器端当前发送：

- 单声道；
- 每个样本为 32 位浮点数；
- 吉他客户端显式编码为 little-endian；
- 采样率使用浏览器实际 `AudioContext.sampleRate`，不能假设一定是 16000 Hz 或 48000 Hz。

采样率决定每秒有多少个样本，也限制可表示的最高频率。按奈奎斯特条件，检测上限必须低于采样率的一半。钢琴识别器虽然支持 `A0-C8`，但这不代表任意低采样率都能覆盖 C8。

当前钢琴识别器把安全上限设为 `sample_rate × 0.49`，只有该上限实际覆盖 C8
（约 4186 Hz）时才允许创建。比如 8 kHz PCM 无法表达 C8，会被明确拒绝：REST
返回 422；钢琴 WebSocket 在接受握手后发送 `采样率无效`，再用策略错误码 1008
关闭。这样调用方看到的是可操作的协议错误，而不是后台未处理异常。

### 2.2 窗口和 hop

音高算法需要一段连续波形，而不是单个样本。

- 分析窗口：吉他至少 4096 点并覆盖约四个检测下限周期；钢琴覆盖约七个 A0 周期；和弦至少覆盖 256 ms 并向上对齐到 1024 点。
- hop 大小 1024：每累计 1024 个新样本，允许产生一次新分析。
- 环形缓冲容量：当前连接分析窗口的两倍，保留足够历史而不让数组无限增长。

窗口越长，低音周期更容易被看清，但响应会变慢。窗口越短，响应更快，但低音和噪声下更容易波动。这是实时调音的基本取舍。

### 2.3 RMS 和归一化的顺序

RMS 用来估计一段信号的能量。当前流程先在原始音频上检查 RMS，再做归一化：

```text
原始 PCM
  → RMS < 1e-3：按静音处理
  → 否则去直流
  → 按峰值归一化
  → YIN，或 STFT/色度
```

顺序不能反过来。极弱噪声经过归一化后也会被放大到接近满幅，如果此时才检查音量，噪声会伪装成有效乐音。

### 2.4 频率、MIDI、音名和音分

系统以十二平均律和 `A4 = 440 Hz` 为产品参考。

频率转 MIDI：

```text
midi = round(69 + 12 × log2(frequency / 440))
```

MIDI 转标准频率：

```text
target_frequency = 440 × 2 ^ ((midi - 69) / 12)
```

实际频率相对目标频率的音分：

```text
cents = 1200 × log2(actual_frequency / target_frequency)
```

- `cents > 0`：实际声音偏高。
- `cents < 0`：实际声音偏低。
- 一个半音是 100 cents。

代码入口是 [note_converter.py](../Backend/app/music/note_converter.py)。这里是最适合初学者先读的文件，因为后端其他模块都依赖这套换算。

### 2.5 单音识别和和弦识别不是同一个问题

YIN 估计一个主频，适合一次只有一个主要基频的输入。和弦包含多个同时存在的音高，不能把`单个 f0`简单映射成和弦。当前和弦基线因此改走 STFT 功率谱和 12 维色度，再和 24 类模板比较；它还输出拒识原因和置信启发值，而不是把所有声音强制归类。

钢琴页面仍只能识别单键。虚拟键盘高亮只是 YIN 单音结果的可视化，不会自动切换到和弦算法，也不是可点击发声的电子琴。和弦页走独立的 STFT/色度 WebSocket；两页共享麦克风采集思想，但算法、协议类型和 Pinia 状态互不混用。

## 3. 推荐阅读顺序

不要从 `main.py` 开始把每个 import 都点一遍。按数据变化顺序读，理解会快很多：

1. [note_converter.py](../Backend/app/music/note_converter.py)：频率怎样变成音乐语义。
2. [preprocess.py](../Backend/app/audio/preprocess.py) 与 [pitch_detector.py](../Backend/app/pitch/pitch_detector.py)：波形怎样变成主频。
3. [tuning_engine.py](../Backend/app/tuning/tuning_engine.py) 与 [tuner.py](../Backend/app/realtime/tuner.py)：主频怎样变成调音结果或钢琴音符信息。
4. [stabilizer.py](../Backend/app/realtime/stabilizer.py) 与 [note_stabilizer.py](../Backend/app/realtime/note_stabilizer.py)：为什么界面不直接显示每一帧。
5. [buffer.py](../Backend/app/realtime/buffer.py) 和吉他/钢琴 API：单音实时状态怎样挂到 REST 与 WebSocket。
6. 按 [models.py](../Backend/app/chord/models.py) → [features.py](../Backend/app/chord/features.py) → [classifier.py](../Backend/app/chord/classifier.py) → [recognizer.py](../Backend/app/chord/recognizer.py) 阅读和弦逐窗链。
7. 阅读 [chord_stabilizer.py](../Backend/app/realtime/chord_stabilizer.py)、[和弦 REST](../Backend/app/api/chord.py)和[和弦 WebSocket](../Backend/app/api/chord_websocket.py)，理解为什么 REST 保持无状态而 WebSocket 才返回 stable。
8. 前端先按 `microphone.ts → types/chord.ts → chord_websocket.ts → stores/chord.ts → Chord.vue` 阅读实时和弦。
9. 再按 `practice/types.ts → presets.ts → session.ts → scoring.ts → history.ts → stores/practice.ts → Practice.vue` 阅读 Stage 5；路由 `/practice` 已用动态 `import()` 懒加载，主入口不会同步载入该页。
10. 最后读 `Backend/app/evaluation/`，再按 `fetch_* → prepare_*_manifest → evaluate_* → summarize_*` 阅读 Stage 4，理解产品结果怎样变成可追溯实验结果，以及为什么失败结果不能被后验调参覆盖。

仓库目录中的职责如下：

| 目录 | 当前职责 | 不要误解为 |
| --- | --- | --- |
| `Backend/app/audio/` | 音频预处理和本机录音辅助 | 浏览器产品链由 `AudioRecorder` 采音 |
| `Backend/app/chord/` | 规范标签、STFT 色度、模板排序、拒识和逐窗编排 | 持有跨窗口时间状态 |
| `Backend/app/pitch/` | YIN 单音主频检测 | 和弦分类器 |
| `Backend/app/music/` | 音乐数学换算 | 时序稳定器 |
| `Backend/app/tuning/` | 吉他目标弦匹配和高低判定 | 从音频直接检测频率 |
| `Backend/app/realtime/` | 缓冲、编排和稳定化 | 网络路由 |
| `Backend/app/piano/` | 钢琴单音范围约束 | 多音钢琴转录 |
| `Backend/app/evaluation/` | 离线清单、指标和产物发布 | 线上实时服务 |
| `Backend/scripts/` | 显式诊断和评估命令 | pytest 自动收集入口 |
| `Frontend/src/audio/` | 浏览器麦克风 | 服务端声卡访问 |
| `Frontend/src/api/` | WebSocket 客户端和遗留 HTTP 包装 | 后端实现 |
| `Frontend/src/stores/` | 可显示状态 | 音高算法 |
| `Frontend/src/views/` | 页面会话生命周期 | 可复用算法库 |

## 4. 后端基础功能怎样写

### 4.1 音频预处理

实现文件：[preprocess.py](../Backend/app/audio/preprocess.py)

输入是 NumPy 一维浮点数组，输出是适合音高检测的数组。当前有两步：

1. 去直流：减去数组均值，让波形围绕 0 摆动。
2. 峰值归一化：除以最大绝对值，让有效信号落到稳定幅值范围。

概念伪代码：

```python
def preprocess(audio):
    centered = audio - mean(audio)
    peak = max(abs(centered))
    if peak is too small:
        return centered
    return centered / peak
```

静音门限不放在这个函数里，而是在 [tuner.py](../Backend/app/realtime/tuner.py) 的 `RealTimeTuner` 中针对原始信号检查。这样可以保留`归一化前的真实能量`。

测试应回答：

- 常量偏置是否被移除；
- 正常信号是否归一化；
- 全零和极弱数组是否产生 NaN 或除零；
- 输入形状和数值类型是否符合算法预期。

### 4.2 YIN 单音基频检测

实现文件：[pitch_detector.py](../Backend/app/pitch/pitch_detector.py)

当前 `PitchDetector` 使用 `librosa.yin`。YIN 的核心直觉是：如果波形每隔某个样本间隔重复一次，这个间隔就是周期，采样率除以周期就是频率。

当前编写逻辑：

```text
预处理后的窗口
  → 在 fmin 到 fmax 中运行 librosa.yin
  → 过滤无效帧
  → 取所有有效帧频率的中位数
  → 四舍五入到 0.1 Hz
  → 没有有效结果时返回 0.0
```

使用中位数而不是均值，是为了降低个别倍频或半频错误对整窗结果的影响。

`PitchDetector` 的 `frame_length` 不是随便的性能参数：同样的 2048 个样本在
16 kHz 下是 128 ms，在浏览器实测的 48 kHz 下只有 42.7 ms。后者只包含约
1.17 个 A0 周期，`librosa.yin` 会警告并把 27.5 Hz 纯音稳定估成约 29.9 Hz，
最终映射成 A#0。现在检测器允许调用方显式传递帧长与 `center`；产品实时编排器
先收满采样率感知窗口，再用 `center=False`，并对短于一帧的输入返回无结果。
这样不足样本不会被补零后伪装成一次合法低音估计。直接单独构造
`PitchDetector` 时仍保留 2048 点、`center=True` 的兼容默认值；吉他和钢琴产品
路径则分别由上层计算完整窗口。

当前边界：

- 没有输出 voiced probability 或置信度。
- 异常会被转换为 `0.0`，调用方把它当无有效音高。这能保护实时循环，但也可能隐藏新的程序错误，调试时需要结合日志。
- 它是单音基频检测器，不能直接承担 24 类和弦识别。

### 4.3 音乐数学转换

实现文件：[note_converter.py](../Backend/app/music/note_converter.py)

这一层只做确定性数学，不接触 WebSocket，也不关心吉他或钢琴。主要能力包括：

- 频率转最近 MIDI 整数；
- MIDI 转音名；
- MIDI 转十二平均律标准频率；
- 实际频率相对目标频率的 cents；
- 组合成 `NoteInfo`。

把这些运算集中在一个模块有两个好处：

1. 吉他、钢琴和评估框架不会各写一套略有差异的公式。
2. 边界测试可以直接验证 A4、八度关系、半音和非法频率。

音名当前以升号规范形式为主。API 输入可以由更上层解析降号，但评估标签使用规范升号名，避免同一个音出现两种字符串。

### 4.4 吉他目标调弦与判定

实现文件：[tuning_engine.py](../Backend/app/tuning/tuning_engine.py)

吉他引擎接收`已经检测出的频率`，再决定它最接近哪一根目标弦。标准调弦按 1 弦到 6 弦排列：

| 弦 | 目标音 |
| --- | --- |
| 1 | E4 |
| 2 | B3 |
| 3 | G3 |
| 4 | D3 |
| 5 | A2 |
| 6 | E2 |

Drop D 只把 6 弦目标改为 D2，Open G 和自定义调弦同样只是换目标集合。它们不会修改 YIN 的检测过程。

核心逻辑：

```python
for target in target_strings:
    cents = cents_between(detected_frequency, target.frequency)
choose target with minimum abs(cents)

if abs(cents) <= 5:
    status = "in_tune"
elif cents > 0:
    status = "sharp"
else:
    status = "flat"
```

后端配置层支持 1 到 12 个目标音，当前前端自定义界面固定为六弦。API 实际状态值是小写 `in_tune`、`sharp`、`flat`。

这里有一个产品语义：系统寻找`当前声音最接近的目标弦`，并不知道用户手指实际拨了哪根弦。相邻弦串音、泛音或错误八度都可能改变匹配结果。

### 4.5 `RealTimeTuner` 编排器

实现文件：[tuner.py](../Backend/app/realtime/tuner.py)

`RealTimeTuner` 把前几层串起来：

```text
原始窗口
  → 原始 RMS 门限
  → preprocess
  → PitchDetector
  → 吉他：TuningEngine.analyze
  → 或钢琴：get_note_info
```

它不是网络类。REST、WebSocket、钢琴识别器和评估器都可以复用它，这是刻意保留的分层。

当上层没有显式指定 YIN 帧长时，`RealTimeTuner` 按 `fmin` 覆盖约四个最低频率
周期、向上对齐到 1024 点且最少使用 4096 点。它通过
`analysis_window_size` 把这个要求暴露给 WebSocket 缓冲区。这样 16/44.1/48 kHz
通常仍使用 4096 点，96 kHz 扩展为 8192 点；算法和网络不会各自维护一份不同常量。

吉他结果需要目标弦语义，所以走调音引擎。钢琴只需要频率对应的通用 `NoteInfo`，然后由钢琴识别器检查音域。

### 4.6 滑动缓冲和分析节奏

实现文件：[buffer.py](../Backend/app/realtime/buffer.py)

每个 WebSocket 连接有自己的 `AudioBuffer`，不会和另一位用户共享波形或稳定器
状态。吉他窗口按约四个 `fmin` 周期计算且最少 4096 点；钢琴按约七个 A0 周期
计算。两种缓冲区大小都是该连接自适应分析窗口的两倍，不再假设所有浏览器都是
16 kHz。

概念伪代码：

```python
window_size = recognizer.analysis_window_size
on_binary_frame(samples):
    buffer.append(samples)
    if buffer.has_window(window_size) and new_samples_since_last_analysis >= 1024:
        window = buffer.latest(window_size)
        result = analyze(window)
        mark_analysis_position()
```

钢琴窗口覆盖约七个 A0 周期，并向上对齐到 1024 样本。这个“七周期”来自缺陷
复现和回归基线：最低的“两周期”只消除了库警告，仍不足以把 A0 纯音误差压到
10 cents 内；七周期在常见采样率上兼顾准确率与首窗时延。

| 实际采样率 | 钢琴窗口 | 窗口时长 |
| --- | --- | --- |
| 16000 Hz | 4096 | 256.0 ms |
| 44100 Hz | 11264 | 约 255.4 ms |
| 48000 Hz | 12288 | 256.0 ms |
| 96000 Hz | 24576 | 256.0 ms |

在浏览器每包 2048 样本、钢琴稳定器需要 3 次一致结果的假设下，48 kHz 的理论
稳定读数时间约为 `12288 / 48000 + 2 × 2048 / 48000 = 341.3 ms`，尚未包含
声学传播、浏览器调度、网络和 UI 渲染，不能替代 Stage 4 的真实 P95 测量。16 kHz
同一估算为 512 ms，是仍需在仪器化延迟实验中处理的边界；当前真实浏览器连接为
48 kHz。

吉他、钢琴和和弦 WebSocket 都在消息内部按 1024 样本边界分块，可对超大数据包中跨过的每个 hop 分析；三条实时链共享分包节奏，具体稳定器状态仍按端点分别维护。

实时路径不做重采样。前端必须把真实采样率放进查询参数，后端用同一采样率解释 PCM。谎报采样率会按比例改变检测频率。

### 4.7 吉他结果稳定器

实现文件：[stabilizer.py](../Backend/app/realtime/stabilizer.py)

每一窗 YIN 结果都可能抖动。如果 UI 直接更新，音名和指针会不断跳。`ResultStabilizer` 维护最近 5 个候选，默认要求：

- 至少 3 个候选属于同一目标弦；
- 这些候选的 cents 跨度不超过 8；
- 相邻有效结果间隔超过 0.25 秒时重置窗口；
- 进入`调准`使用 4 cents 阈值；
- 已进入后直到超过 7 cents 才退出；
- 连续 3 次静音才要求前端清空旧显示。

4/7 的双阈值叫滞回。它避免结果在单一 5 cents 边界附近来回切换。

输出分三种：

| 状态 | 含义 | 前端处理 |
| --- | --- | --- |
| `stable` | 最近结果足够一致 | 更新主音符和仪表 |
| `unstable` | 有信号，但不够一致 | 保留最近 stable 值，只显示波动提示 |
| `silence` | 当前无有效音高 | 根据 `clear_display` 决定是否清空 |

再次提醒：`stable` 只表示连续一致，不保证乐器调准，也不保证算法识别正确。

### 4.8 钢琴单音识别与稳定器

实现文件：

- [recognizer.py](../Backend/app/piano/recognizer.py)
- [note_stabilizer.py](../Backend/app/realtime/note_stabilizer.py)

`PianoRecognizer` 没有复制 YIN。它调用 `RealTimeTuner.get_note_info()`，然后只接受 MIDI `21-108`，也就是 `A0-C8`。

构造识别器时先用实际采样率计算约七个 A0 周期的 `analysis_window_size`，再把同一
数值同时传给 YIN 和钢琴 WebSocket 缓冲。这里必须“一处计算、两处复用”：如果
算法帧长增大而网络仍只读取 4096 点，检测器会一直返回无结果；如果网络变长但 YIN
仍使用默认 2048 点，48 kHz 下又会复现 A0→A#0。REST 调用方同样必须提供至少一个
完整钢琴窗口，否则返回未检测到有效单音。

钢琴稳定器不按吉他弦聚合，而是按 MIDI 音符聚合。默认规则是最近 5 个候选至少 3 个 MIDI 相同，cents 跨度不超过 12，连续 3 次静音清屏。

它和吉他稳定器目前还有一处语义差异：钢琴稳定器没有 0.25 秒有效结果间隔重置。以后统一实时状态机时，应先决定这是产品差异还是遗漏，不能只为减少重复代码而强行合并。

### 4.9 24 类和弦逐窗识别

核心文件按职责拆成四层：

- [models.py](../Backend/app/chord/models.py)：12 个根音、major/minor 性质、24 个规范标签和响应值对象。
- [features.py](../Backend/app/chord/features.py)：采样率验证、分析窗、STFT 功率谱和色度聚合。
- [classifier.py](../Backend/app/chord/classifier.py)：模板生成、候选排序、置信启发值和拒识。
- [recognizer.py](../Backend/app/chord/recognizer.py)：把原始能量门限、预处理、特征和分类器编排成产品入口。

#### 第一步：固定标签，而不是让各层自由拼字符串

根音顺序固定为 `C, C#, D, D#, E, F, F#, G, G#, A, A#, B`。大三和弦音程为 `(0, 4, 7)`，小三和弦为 `(0, 3, 7)`；规范标签写成 `C_major` 或 `C_minor`。转位只改变各音所在八度和低音位置，不改变这三个 pitch class，所以仍归入同一标签。清单加载器也调用同一个解析函数，`Cm`、降号别名或扩展和弦不会被悄悄改写。

#### 第二步：由时间要求计算分析窗和 FFT

`chord_analysis_window_size()` 要求采样率在 `8000-192000` Hz，并取“至少 4096 点、至少 256 ms、向上对齐 1024 点”中的较大值。常见结果是：

| 采样率 | 和弦窗口 | FFT 点数 | STFT hop |
| --- | --- | --- | --- |
| 16000 Hz | 4096 | 2048 | 512 |
| 44100 Hz | 12288 | 4096 | 1024 |
| 48000 Hz | 12288 | 4096 | 1024 |
| 96000 Hz | 24576 | 8192 | 2048 |

FFT 取不大于半个分析窗的最大 2 的幂，STFT hop 为 FFT 的四分之一。外层 WebSocket 仍以 1024 个新 PCM 样本触发一次候选分析；这两个 hop 含义不同：前者是特征内部频谱帧步长，后者是产品多久重新分析一次。

#### 第三步：把频谱折叠成 12 维色度

最新完整窗口经过通用 `preprocess()` 去直流和峰值归一化后，使用 Hann 窗 STFT。幅度绝对值平方得到功率谱，再由 `librosa.feature.chroma_stft()` 把不同八度的同名音折叠到 12 个 pitch class。各帧取中值是为了降低短促瞬态对整窗的影响，最后做 L2 归一化以便和模板做余弦相似度。

当前固定 `tuning=0.0`，表示按 A4=440 Hz 的十二平均律色度格计算。这样可以避免噪声或 no-chord 输入触发不稳定的自动调音估计，也让基线可重复；真实乐器存在整体偏调时是否需要补偿，必须留到 Stage 4 用隔离数据比较。

#### 第四步：建立 24 个可解释模板

每个模板都是 12 维向量，三个和弦音位置为 1，其余为 0，然后做 L2 归一化。归一化后的色度向量 `x` 和模板 `t` 的余弦相似度就是点积：

```text
similarity = x · t
```

所有 24 个分数降序排列，返回前三名。`chord_tone_ratio` 另外计算最佳模板三个和弦音的色度和占总色度和的比例，它能区分“几乎所有能量都落在三和弦音上”和“最佳模板只是从宽谱噪声中勉强胜出”。

#### 第五步：显式拒识，而不是总选一个类别

当前顺序和阈值是：

1. 最佳相似度 `< 0.65`：`low_similarity`；
2. 最佳模板和弦音占比 `< 0.39`：`low_chord_tone_ratio`；
3. 第一名与第二名分差 `< 0.02`：`ambiguous`；
4. 置信启发值 `< 0.55`：`low_confidence`。

置信启发值不是概率。它把最佳相似度乘以一个由前两名分差产生的 `0.75-1.0` 系数：分差达到 0.10 时不再额外加权。原始 RMS `< 1e-3` 会更早返回 `silence`，不足一个完整窗口返回 `insufficient_audio`；合法但只有直流偏置的窗口在去直流后返回 `low_spectral_energy`，不会被误报为接口异常。这些阈值目前来自固定合成和边界夹具的工程基线，不能写成公开数据上最优。

这种分层保留了两个替换接缝：以后可以替换特征提取器或分类器，只要继续输出同一个 `ChordResult`；REST、WebSocket 和评估器不需要知道内部是模板、传统机器学习还是轻量神经网络。

### 4.10 和弦时间稳定器

实现文件：[chord_stabilizer.py](../Backend/app/realtime/chord_stabilizer.py)

稳定器放在 `ChordRecognizer` 之后，而不是让分类器保存历史。这样写有三个原因：

1. 固定 PCM 窗口永远产生固定逐窗结果，离线评估可重复；
2. 时间策略可以用手写 `ChordResult` 序列测试，不必每次合成音频；
3. 标签抖动时可以先判断是频谱分类错，还是投票策略太敏感。

默认历史为最近 5 个窗口，至少 3 个同标签窗口才允许 stable。算法步骤是：

```text
ChordResult
  → 再检查 confidence >= 0.55
  → recognized 结果写入标签票；拒识写入一个显式空票
  → 统计 5 窗内的主导标签；票数相同时偏向最新窗口
  → 主导标签至少 3 票，并且最新窗口也属于主导标签
  → 对同标签窗口的 confidence/similarity/margin/ratio 取中位数
  → 输出 stable；否则输出 unstable 和本窗口原始候选
```

“最新窗口也必须属于主导标签”就是切换滞回。比如 C 已稳定后出现 G：前两个 G 只让协议进入 unstable，前端仍保留 C；第三个 G 到来后，5 窗中形成 `C,C,G,G,G`，G 才成为新的 stable。这样既不会因一个离群帧换标签，也不会让旧 C 的多数票在用户已经开始弹 G 时继续伪装成当前稳定输入。

拒识窗口不是简单忽略，而是作为空票占据历史位置。否则 C 的旧三票会永远留在队列里，静音后只来一个 C 就可能立即恢复 stable。所有未识别窗口共用一个连续计数器，当前窗口的拒识原因只决定本次 `signal_state`：

- 连续 3 个 `silence`：返回 `signal_state=silence, clear_display=true`；
- 连续 3 个非静音拒识：返回 `signal_state=unstable, clear_display=true`；
- 静音和非静音拒识交替时仍会累计；第 3 个未识别窗口按它自己的原因返回 silence 或 unstable，同时清屏；
- 只有 1–2 个静音或拒识：主显示暂时保留；
- 两次分析间隔超过 0.5 秒：先丢弃旧票，再把当前窗口作为第 1 票；
- 每个 WebSocket 连接创建一个稳定器，断开时 reset，连接之间绝不共享票数。

`stability` 不是分类概率，而是“主导票一致性 × 达到 3 票门槛的进度”。分类可信度看 `confidence`，时间一致性看 `stability`，两者不能混写成同一个准确率。

### 4.11 REST 与 WebSocket

入口文件：

- [main.py](../Backend/app/main.py)
- [吉他 REST](../Backend/app/api/routes.py)
- [吉他 WebSocket](../Backend/app/api/websocket.py)
- [钢琴 REST](../Backend/app/api/piano.py)
- [钢琴 WebSocket](../Backend/app/api/piano_websocket.py)
- [和弦 REST](../Backend/app/api/chord.py)
- [和弦 WebSocket](../Backend/app/api/chord_websocket.py)

当前路由：

| 方法 | 路径 | 是否保留时序状态 | 用途 |
| --- | --- | --- | --- |
| GET | `/` | 否 | 服务信息 |
| GET | `/api/tuning/health` | 否 | 固定存活响应，不是算法健康检查 |
| POST | `/api/tuning/analyze` | 否 | 单次吉他窗口分析 |
| WS | `/ws/tuner` | 是 | 吉他实时调音 |
| POST | `/api/piano/analyze` | 否 | 单次钢琴窗口分析 |
| WS | `/ws/piano` | 是 | 钢琴实时单音 |
| POST | `/api/chord/analyze` | 否 | 单次和弦窗口与显式拒识 |
| WS | `/ws/chord` | 是 | 连续输出逐窗解释和时间稳定状态 |

REST 适合调试固定数组，因为一次请求对应一次结果。三种 WebSocket 都持有连接级缓冲和稳定状态；和弦 WebSocket 另外在任意消息内部按 1024 样本边界切分，避免浏览器一次发送 2048 样本时漏掉跨过的 hop。

WebSocket 主协议是单声道 `float32 little-endian` 二进制。吉他连接还接受查询参数：

- `sample_rate`：解释 PCM 的真实采样率；
- `target_notes`：JSON 编码的目标音名数组。

有结果时响应必须明确包含 `silence: false`。静音响应包含 `silence: true` 和 `clear_display`。三条 WebSocket 的每个分析响应都包含只包围服务端识别器的非负 `analysis_time_ms`；它不含网络、稳定器等待或 UI。和弦 WS 还包含 `signal_state`、`stability`、`sample_count` 和 `clear_display`；同一负载继续保留根音、性质、前三候选和拒识原因，因此前端既能展示当前候选，也能决定是否更新稳定主结果。

当前 API 边界并不完全统一：

- 吉他会静默丢弃不足 4 字节的二进制尾部，钢琴会明确拒绝。
- 吉他 WS 有通用内部错误关闭路径，钢琴 WS 的兜底较窄。
- REST 路由在异步端点中直接执行同步 CPU 分析。
- 和弦 REST/WS 已用 `asyncio.to_thread()` 隔离 CPU 分析，但吉他和钢琴 REST 还没有统一到相同策略。
- CORS 允许所有来源，只适合作为开发配置。

这些差异应通过协议测试先固定目标语义，再做统一，不要直接复制某一边的行为。

## 5. 前端功能怎样写

### 5.1 应用骨架和路由

入口：

- [main.ts](../Frontend/src/main.ts)
- [App.vue](../Frontend/src/App.vue)
- [router/index.ts](../Frontend/src/router/index.ts)

`main.ts` 创建 Vue 应用并安装 Pinia、Vue Router；Element Plus 不再整库 `app.use()`，只注册模板实际使用的 `ElButton` 与 `ElAlert`，并只加载 base/button/alert CSS。`App.vue` 只提供路由出口。当前路由有：

- `/`：吉他调音；
- `/piano`：钢琴单音；
- `/chord`：实时和弦识别；
- `/practice`：复用 `/ws/chord` 的和弦练习。

路由使用 history 模式。以后生产部署时，Web 服务器必须把未知前端路径回退到 `index.html`，否则直接刷新 `/piano`、`/chord` 或 `/practice` 会得到 404。

四个页面都使用路由动态 `import()`。访问首页时只取得入口、框架和当前页面所需 chunk，钢琴、和弦与练习代码按导航加载。未使用的 Axios 包装器和 ECharts 依赖已经删除；这比只写 `manualChunks` 更直接，因为它同时缩小安装面和漏洞面。

生产构建最后执行 `scripts/check-bundle-size.mjs`：它递归遍历 `dist/assets` 的每个普通 JavaScript/CSS 文件（不跟随符号链接），以同一份字节计算 raw 与 gzip 大小；单个 JS 的门槛为精确 `500,000 bytes / 180 KiB`，单个 CSS 为 `150/40 KiB`。找不到 JavaScript 或任一资产越界都会让构建失败。Stage 6 当前主入口为 `135.57 kB`（gzip `51.60 kB`），不再依靠调高 Vite 警告阈值。脚本自己的测试覆盖正常资产、`500,000/500,001` 精确边界、嵌套超限、gzip 超限和缺少 JS。

### 5.2 浏览器麦克风采集

实现文件：[microphone.ts](../Frontend/src/audio/microphone.ts)

启动顺序：

```text
navigator.mediaDevices.getUserMedia
  → 请求单声道
  → 关闭 echoCancellation、noiseSuppression、autoGainControl
  → 创建或恢复 AudioContext
  → 读取真实 sampleRate
  → 加载 microphone-processor.js
  → 创建 AudioWorkletNode，Worklet 内聚合 buffer size 2048
  → 主线程复制 Worklet 发来的 Float32Array
  → 调用页面提供的 onAudioData
```

关闭浏览器音频增强，是为了减少浏览器 DSP 对乐器谐波、音头和幅值的改变。

处理节点通过增益为 0 的节点连接到 destination。部分浏览器只有节点接入输出图时才会持续触发回调，零增益又能防止麦克风声音从扬声器回放。

每帧必须复制：

```typescript
const copied = new Float32Array(inputChannelData)
```

Web Audio 的输入缓冲可能被下一次回调复用。直接把原引用异步交给 WebSocket，数据可能在发送前已经改变。

停止时要按资源反向清理：

1. 清空处理回调；
2. 断开处理器、输入源和零增益节点；
3. 停止所有 `MediaStreamTrack`；
4. 关闭 `AudioContext`；
5. 清空字段，让重复 `stop()` 仍然安全。

当前集成实现使用 `AudioWorkletNode`，Worklet 脚本位于 `Frontend/public/audio/microphone-processor.js`。
不能只把脚本复制到静态目录：还要验证 `BASE_URL` 下的同源加载、CSP、分帧大小、线程通信、停止竞态和真实设备延迟。浏览器不支持 AudioWorklet 或资源加载失败时，`start()` 会回滚已经取得的麦克风、节点和 AudioContext。

### 5.3 WebSocket 客户端

实现文件：

- [websocket.ts](../Frontend/src/api/websocket.ts)
- [piano_websocket.ts](../Frontend/src/api/piano_websocket.ts)
- [chord_websocket.ts](../Frontend/src/api/chord_websocket.ts)

三个客户端共用 [pcm.ts](../Frontend/src/audio/pcm.ts) 的 `encodeFloat32LittleEndian()`，按 `DataView` 显式写入 little-endian，确保传入的 typed-array view 不会把 backing buffer 的额外样本带入网络。

吉他客户端负责：

- 建连和回调注册；
  - 复用共享 little-endian 编码器；
- 解析 JSON；
- 最多 5 次线性延迟重连；
- 显式关闭。

钢琴与和弦客户端更简单：

- 不自动重连；
  - 复用共享编码器并精确发送 typed-array view 对应的字节区间；
- JSON 错误交给页面；
- 重复关闭不重复操作底层 socket。

和弦客户端还会对解析后的未知 JSON 执行运行时结构校验。缺字段、错误类型、非法枚举或`recognized / silence / signal_state`互相矛盾时，不把数据交给 store，而是触发可见错误并清理会话。

三者的字节编码和服务端 PCM 解码规则已经统一；响应错误文字、重连策略和稳定器状态仍按页面需求分别建模。

吉他客户端保存待执行的重连计时器。意外断线仍会按线性延迟重试；用户显式 `close()` 时会关闭重连开关、取消计时器并清零次数。计时器回调执行前还会再次检查重连开关，防止`断线已排定重连 → 用户停止 → 计时器触发`序列重新创建 socket。

连接建立期间的重复 `connect()` 会复用同一个 Promise，而不是创建第二个 socket。每一组事件处理器还捕获创建时的局部 socket，并先确认它仍是客户端当前 socket；所以客户端关闭后被复用时，旧 socket 迟到的 `open/message/error/close` 事件不会污染新连接或排定额外重连。

页面层把“会话仍活动但 socket 正在重连”与“会话已停止”分开：意外关闭时保留当前麦克风和停止按钮，显示重连提示；只有显式停止才释放两类资源。开始入口也以麦克风或客户端引用是否存在作为最后一道守卫。因此，`远端关闭 → 用户点击按钮 → 重连计时器触发`不会创建第二个麦克风/客户端。客户端直接测试和页面组件测试分别锁定计时器与会话状态两层契约。

三个页面都通过 [backend.ts](../Frontend/src/config/backend.ts) 构造连接地址。默认 origin
仍是 `ws://localhost:8000`；本机端口被占用或系统保留时，可在启动 Vite 前设置
`VITE_BACKEND_WS_ORIGIN=ws://127.0.0.1:18000`，无需修改产品源码。构造器只接受
`ws://` 或 `wss://` 的纯 origin，不接受相对地址、HTTP 协议、路径、查询或凭据，避免
错误配置悄悄变成永远无法建立的连接。

这项配置解决了本机后端换端口的问题，但仍要区分以下边界：

- 手机通过局域网访问时，必须显式配置手机能访问的主机，且普通非本机 HTTP 不满足
  麦克风安全上下文；
- HTTPS 页面必须配套可信的 `wss://` 后端；
- 当前实现尚未完成生产 HTTPS/WSS 或局域网设备验收。

### 5.4 协议类型

实现文件：

- [tuner.ts](../Frontend/src/types/tuner.ts)
- [piano.ts](../Frontend/src/types/piano.ts)
- [chord.ts](../Frontend/src/types/chord.ts)

类型使用 `silence` 作为判别字段：

```typescript
type Result = StableOrUnstableResult | SilenceResult

// 成功分支
{ silence: false, signal_state: "stable" | "unstable", ... }

// 静音分支
{ silence: true, clear_display: boolean, ... }
```

判断静音时必须写成 `value.silence === true`。如果写成`没有 silence 字段就算静音`，成功响应会因为 `silence: false` 或字段解析问题被错误清屏。

TypeScript 只能约束编译时。三类客户端现在都在 JSON 进入 store 前执行运行时守卫：分别检查成功、静音、错误分支和关键字段；和弦守卫额外检查候选结构与跨字段一致性。它们是手写守卫而不是完整 JSON Schema，新增字段必须同步类型、守卫和测试，后续仍可考虑共享 schema 或 Zod。

### 5.5 Pinia 中的双层状态

实现文件：

- [tuner store](../Frontend/src/stores/tuner.ts)
- [piano store](../Frontend/src/stores/piano.ts)
- [chord store](../Frontend/src/stores/chord.ts)

三个 store 都把状态分成两层：

1. 最近一次可信的 stable 结果。
2. 此刻的信号状态，例如 unstable、短静音、长静音。

因此：

- stable 更新主音符；
- unstable 只更新波动提示，保留主音符；
- 短静音保留主音符；
- `clear_display: true` 才清空；
- 用户停止或会话失败会完全 reset。

这比`每个消息覆盖整个页面`更适合乐器输入。拨弦后的自然衰减不会立刻把用户刚看到的结果擦掉。

和弦 store 在此基础上明确保存两组字段：`label/root/quality/confidence` 是最后 stable；`candidateLabel/candidateRoot/candidateQuality/candidateConfidence` 是当前窗口候选。unstable 只更新候选和提示，`clear_display=true` 才清空 stable，因此页面不会把“当前最像 G”错误显示成“G 已稳定”。

### 5.6 吉他页面会话

实现文件：[Tuner.vue](../Frontend/src/views/Tuner.vue)

用户点击开始后：

1. 防止连接中或已连接时重复启动。
2. 增加 `lifecycleVersion`。
3. 新建麦克风并等待权限。
4. 权限返回后检查版本和麦克风对象身份。
5. 用真实采样率及目标调弦建立 WebSocket。
6. 每个回调再次检查版本和 socket 身份。
7. 按 error、silence、unstable、stable 分流。

`lifecycleVersion` 解决的是异步竞态。例如用户打开权限弹窗后立刻离开页面，权限稍后才批准。没有版本检查时，已经卸载的页面仍会建立 socket 和占用麦克风。

对象身份检查解决另一个竞态：第一次会话的旧 `close` 或 `message` 在第二次会话建立后才到达。旧回调不能关闭新资源，也不能污染新 store。

清理时先把全局资源引用摘除，再调用底层 `close()`。否则显式关闭触发的回调可能再次进入同一清理逻辑。

调弦配置位于页面层：

- Standard、Drop D、Open G 为内置数组；
- 自定义模式固定六弦；
- 自定义值写入 `localStorage`；
- 读取到损坏数据时回退 Standard；
- 非 Standard 模式通过 `target_notes` 查询参数传给后端。

### 5.7 吉他显示组件

实现文件：

- [NoteDisplay.vue](../Frontend/src/components/NoteDisplay.vue)
- [PitchMeter.vue](../Frontend/src/components/PitchMeter.vue)

`NoteDisplay` 根据 store 显示当前音名、目标音、频率和弦号。没有可显示结果时使用占位符。

`PitchMeter` 把 cents 钳制到 `-50` 到 `+50`，避免指针跑出仪表。稳定结果按误差区间着色：

- 约 `±5 cents`：绿色；
- 约 `±15 cents`：橙色；
- 更大偏差：红色；
- unstable：橙色提示；
- silence：回中。

当前 `Tuner.vue` 向 `PitchMeter` 传了 `cents-error`，但组件没有声明这个 prop，而是直接读取 Pinia。这是一个小耦合点。要么删掉无效属性并明确 store 驱动，要么让组件成为纯 props 展示组件，不宜同时保留两种接口。

### 5.8 钢琴页面和 88 键

实现文件：

- [Piano.vue](../Frontend/src/views/Piano.vue)
- [PianoKeyboard.vue](../Frontend/src/components/PianoKeyboard.vue)

钢琴页沿用麦克风、真实采样率、生命周期版本和 stable/unstable/silence 分流，但它不自动重连。连接失败或远端关闭后，页面清理资源并要求用户重新开始。

`PianoKeyboard` 生成 MIDI `21-108` 的 88 个键。只有 store 中最近 stable 的 MIDI 会获得 active 样式。键盘没有点击事件，也不合成声音。

钢琴音频帧回调同时校验生命周期版本和麦克风实例，并只捕获本次会话自己的 socket。第一轮会话的迟到帧不能进入第二轮连接。页面测试还固定了麦克风授权未决时卸载、重复启动、拒绝授权和旧 socket 回调隔离；这些规则与吉他页保持一致，但两页尚未抽成共享会话组合函数。

YIN 只估计一个主频，多键输入仍可能稳定显示其中某个分量。页面因此直接提示：这种单音读数不表示和弦识别成功。这个提示防止把能力边界误当成功能，但它不是多音检测器或和弦拒识算法；真实双音和三和弦行为仍要按验收表记录为限制。

### 5.9 和弦实时页面

实现文件：

- [Chord.vue](../Frontend/src/views/Chord.vue)
- [chord_websocket.ts](../Frontend/src/api/chord_websocket.ts)
- [chord.ts 类型](../Frontend/src/types/chord.ts)
- [chord.ts store](../Frontend/src/stores/chord.ts)

启动顺序与钢琴页相同：先验证后端 origin，再申请麦克风，取得实际 `AudioContext.sampleRate`，把它放进 `/ws/chord` 查询参数，最后建连。音频回调同时捕获本次生命周期版本、麦克风实例和 socket；旧会话的迟到帧不能进入新连接。用户停止、后端错误、协议错误、连接错误、远端关闭和组件卸载都会先摘除资源引用，再幂等关闭 socket 与麦克风。

页面展示逻辑故意不把所有字段揉成一个标签：

- 主标题显示最后 stable 的`根音 + 大/小三和弦`；
- 根音、性质和置信度来自同一个 stable 结果；
- unstable 且本窗被分类时，单独显示“候选”，主标题仍保留旧 stable；
- unstable 且被拒识时，按 `rejection_reason` 给出可理解提示；
- 短静音保留旧 stable，持续静音或持续拒识按后端 `clear_display` 清空；
- 当前票数、stable/unstable/silence 和连接状态始终可见；
- 前三候选用于解释本窗口为什么倾向某个和弦，不用于前端自行投票。

稳定规则只在后端存在。前端如果再实现第二套投票，同一音频可能出现“后端认为已稳定、页面仍等待”或相反的双重状态机，调试会变得不可追溯。

## 6. 统一离线评估怎样写

### 6.1 为什么不能只打印一个准确率

一个毕业设计数字至少要回答：

- 用的是哪批音频；
- 音频标签和切分是什么；
- 运行的是哪版算法；
- 合成、公开、真实来源有没有混在一起；
- 拒识算不算错；
- 结果文件是否对应同一次运行；
- 失败样本有没有被悄悄跳过。

`Backend/app/evaluation/` 的职责就是把这些条件变成机器可检查的契约。

### 6.2 严格清单和不可变身份

实现文件：[manifest.py](../Backend/app/evaluation/manifest.py)

清单 schema 是 `smarttuner-evaluation-manifest-v1`，固定 15 列，顺序也固定。核心字段包括样本 ID、任务、乐器、split、来源类型、分组、音频路径、标签、切片边界、来源 URL、许可证和匿名设备信息。

加载器只读文件字节一次。相同的字节同时用于：

1. UTF-8 解码；
2. strict CSV 解析；
3. SHA-256。

这样即使运行期间原路径被其他程序修改，本次解析内容和摘要仍指向同一份快照。

严格拒绝的情况包括：

- 表头缺列、增列或重排；
- 重复 `sample_id`；
- 音频绝对路径、目录逃逸或文件不存在；
- 非法枚举、非规范钢琴标签和非规范 24 类和弦标签；
- 非有限或非法切片边界；
- public 样本缺 URL 或许可证；
- 相同 `group_id` 跨 development、test、acceptance。

默认注册表当前支持 `single_note+piano`、`chord+piano` 和 `chord+guitar`。任务为 chord 时，标签必须通过产品层的同一规范解析器；一次 split 仍不能混合任务或乐器。

### 6.3 确定性音频准备

实现文件：[audio.py](../Backend/app/evaluation/audio.py)

处理顺序：

```text
soundfile 读取 WAV/FLAC 为二维 float32
  → 多声道用 float64 算术平均下混
  → 按源采样率把秒数 round 到样本边界
  → 检查切片没有越过末尾
  → 用最大公约数约分采样率比例
  → scipy.signal.resample_poly
  → 连续单声道 float32
```

离线评估会重采样，实时产品链不会。这是两条路径的重要区别。

### 6.4 评估器协议和注册表

实现文件：

- [protocol.py](../Backend/app/evaluation/protocol.py)
- [registry.py](../Backend/app/evaluation/registry.py)
- [piano.py](../Backend/app/evaluation/piano.py)
- [chord.py](../Backend/app/evaluation/chord.py)

统一 `Prediction` 记录：

- 期望与预测标签；
- 期望与预测 MIDI；
- 是否识别；
- 是否正确；
- cents；
- 处理时间；
- 错误原因；
- 错误阶段。

注册表根据 `(task, instrument)` 选择评估器。一次运行的所选 split 只能对应一个同构组合，不能把钢琴单音、吉他单音、和弦混在一个摘要中。

钢琴适配器直接调用产品 `PianoRecognizer`，算法标识为 `piano-single-note-product-yin-v1`。和弦适配器直接调用产品 `ChordRecognizer`，算法标识为 `chord-major-minor-stft-template-v1`，同时注册为 `(chord, guitar)` 和 `(chord, piano)`；runner 不需要增加 `if task == ...` 分支。

v1 结果 schema 为了保持既有文件形状，仍把 `correct / all` 写在 `note_accuracy` 字段。对 chord-only 运行，它实际表示和弦分类准确率。这个字段名是兼容性债务，读论文数据时必须结合 `task` 和算法标识解释，不能把它误写成单音准确率。

协议目前主要靠结构约定，没有在运行时重新证明自定义评估器的 `recognized`、`correct` 和标签空间彼此一致。新增评估器时，必须给这些不变量写契约测试。

### 6.5 指标

实现文件：[metrics.py](../Backend/app/evaluation/metrics.py)

当前公式：

```text
note_accuracy = correct / all
recognition_coverage = recognized / all
recognized_only_accuracy = correct / recognized
mean_absolute_cents_error = 分类正确样本的 mean(abs(cents_error))
F1(label) = 2TP / (2TP + FP + FN)
macro_f1 = 实际出现的期望标签 F1 的非加权平均
```

`p95_processing_time_ms` 使用真正调用评估器的耗时做线性插值 95 百分位，不包含音频文件读取。音频加载失败的耗时为 null，不用伪造的 0 拉低 P95。

所有空分母都输出 JSON `null`，不会用 0 混淆`没有数据`和`结果为零`。

指标按 `source_kind` 隔离：

- synthetic；
- public；
- real。

只有一种来源时，顶层指标才指向该来源。有多种来源时，顶层数字被抑制为 null，真实数字只放在分来源字段中。这条规则防止大量简单合成音稀释真实录音错误。

钢琴音区分组：

- low：MIDI `21-47`；
- middle：MIDI `48-83`；
- high：MIDI `84-108`。

### 6.6 Runner、错误和三文件发布

实现文件：

- [runner.py](../Backend/app/evaluation/runner.py)
- [errors.py](../Backend/app/evaluation/errors.py)
- [evaluate_manifest.py](../Backend/scripts/evaluate_manifest.py)

运行顺序：

```text
加载完整清单并查泄漏
  → 选择 split
  → 确认 task/instrument 同构
  → 选择评估器
  → 逐样本加载和预测
  → 计算分组指标与混淆矩阵
  → 三个结果在内存中全部序列化
  → 规划输出目录
  → 写同目录临时文件并 fsync
  → 备份既有三个目标文件并 fsync
  → os.replace 逐文件发布
  → 清理备份
```

固定结果：

```text
predictions.csv
summary.json
confusion_matrix.csv
```

声明为可恢复的音频加载或预测错误会变成逐样本拒识记录。结果仍会发布，CLI 返回 1，方便检查错误样本。未知 `TypeError`、`AttributeError` 等程序错误不会被吞掉，而是中止运行并保留既有完整结果。

覆盖模式具备进程内回滚能力。替换或 `KeyboardInterrupt`、`SystemExit` 等 `BaseException` 发生时，runner 尝试恢复旧文件。恢复失败会保留可恢复备份并报告精确路径。

这不是断电或进程崩溃场景下的三文件整体原子事务。对计划时已存在的输出目录也没有跨进程发布锁，多个发布者必须串行或使用不同目录。

### 6.7 合成 fixture 能证明什么

实现文件：[generate_synthetic_piano_fixture.py](../Backend/scripts/generate_synthetic_piano_fixture.py)

生成器使用固定参数产生 8 个钢琴音高的基频与二、三次谐波，并写出 synthetic 清单。它适合证明：

- 清单能加载；
- 音频能准备；
- 产品识别器能调用；
- 指标能计算；
- 三个文件能发布。

它不能证明：

- 真实钢琴音色准确率；
- 麦克风、房间或浏览器链路；
- 公开数据表现；
- 跨浏览器延迟；
- 钢琴实机验收通过。

### 6.8 Stage 4 公开数据与实验功能怎样写

实现文件分八层：

| 层 | 文件 | 编写逻辑 |
| --- | --- | --- |
| 固定来源 | `fetch_guitarset.py`、`fetch_isolated_guitar_chords.py`、`fetch_iowa_piano.py`、`iowa_piano_samples.py` | 把 URL、版本、长度和校验和写成代码契约；HTTP 200 不是完成条件 |
| 标签与切分 | `prepare_*_manifest.py` | 只做来源标签到产品规范标签的映射，并在看预测前固定 clip 和 split |
| 环境身份 | `requirements-stage4-lock.txt`、`verify_stage4_environment.py`、[environment.py](../Backend/app/evaluation/environment.py) | 精确锁定生成证据的 Python/包，并把 lock SHA、平台和 CPU 写入 summary |
| 音频身份 | [manifest.py](../Backend/app/evaluation/manifest.py) | 对所选 split 的唯一音频文件逐字节 SHA-256，和 companion 声明对照；manifest 不再只是路径身份 |
| 锁定评估器 | [cqt_chord.py](../Backend/app/evaluation/cqt_chord.py) | 把开发集锁定的 CQT 特征接到共享 `ChordRecognizer`，不修改产品实时 STFT |
| 开发选择 | `select_stage4_chord_config.py` | 只评分 development 的 7 个预定义候选，保存逐候选预测、指标、规则和选中配置 |
| 后验实验 | `run_stage4_experiments.py` | 比较窗口、白噪声、合成/真实、hop、稳定化抖动和后端稳态片段延迟 |
| 校验与发布 | [result_validation.py](../Backend/app/evaluation/result_validation.py)、[publication.py](../Backend/app/evaluation/publication.py)、`summarize_*` | 从 predictions 重算 summary/混淆矩阵，先完整写 staging，再整目录替换 |

完整命令与数字见 [Stage 4 实验报告](experiments/stage4/STAGE4_REPORT.md)。理解实现时，先沿下面的数据流阅读：

```mermaid
flowchart LR
    A["固定官方/版本化来源"] --> B["下载到 Git 忽略目录"]
    B --> C["长度 + hash 校验"]
    C --> D["安全解压或 AIFF→FLAC"]
    D --> E["固定标签、clip、group、split"]
    E --> F["manifest SHA + selected-audio SHA"]
    F --> G["验证环境 lock SHA"]
    G --> H["产品 YIN / 锁定 CQT / 产品 STFT"]
    H --> I["predictions + summary + confusion"]
    I --> J["交叉重算 + staging 原子发布"]
```

#### 为什么下载器也是实验代码

公开网页可能仍能打开，但压缩包内容、Git LFS 对象或重定向可能变化。三个下载器采用不同的固定方式：

- GuitarSet 固定 Zenodo record、归档长度和 MD5，在 `.part` 校验完成后才发布，并在解压前拒绝绝对路径、`..` 和符号链接；断点续传还核对 `Content-Range` 起点；
- Isolated 固定 Git commit，只下载 upstream Test 的 144 个 24 类 WAV，逐个在 `.part` 上校验 LFS SHA-256 和长度后再发布；已有坏缓存会安全重取；
- Iowa 固定 33 个 AIFF 的文件名、音名、力度、长度和 SHA-256，再转为 PCM-16 FLAC，因为统一清单只接受 WAV/FLAC。

源音频、压缩包、缓存、`experiments/reproduced/` 和临时 result 被 `.gitignore` 排除。仓库跟踪数据元信息和清单，是为了让审阅者知道`跑的是哪批数据`；companion 还保存 development/test 的实际音频集合 SHA，评估时重新计算并要求一致。跟踪 raw 结果副本和图表，是为了让论文数字可复核；不跟踪公开音频，是为了控制仓库体积并避免把许可证误解为必须再分发。

#### GuitarSet 标签为什么不能直接拿 intended chord

GuitarSet 的谱面目标和实际演奏标注可能不同，实际标注还包含 6/7/9/11/13、转位、sus、power、aug 或省略三度。清单生成器采用以下规则：

1. 只选 comping recording；
2. 谱面目标先限定到 24 类根音 + major/minor；
3. 实际演奏标注必须保留相同根音和大小三度家族；
4. 扩展音和转位可归约，sus/power/aug/缺三度/无法解析/家族冲突排除；
5. 每个合格事件取中点 768 ms；演奏者 `00-01` 只进 development，`02-05` 只进 test。

这样避免把`谱面写 C major、实际弹了别的结构`强行当成模型错误，也避免同一演奏者同时调参和测试。代价是片段来自连续伴奏，中点仍可能包含前后和弦残留；这正是它比隔离单和弦更难、也更有泛化价值的原因。

#### 为什么 CQT 评估器不直接替换产品

Stage 4 开发集表明 768 ms、36 bins/octave 的 CQT 均值特征适合离线稳态准确率，但 768 ms 已超过 500 ms 目标。若直接替换实时 STFT，离线分数会改善，产品延迟却在设计上必然失败。

[recognizer.py](../Backend/app/chord/recognizer.py) 因此定义结构协议 `ChromaExtractor`：提取器只需提供 `sample_rate`、`analysis_window_size` 和返回含 `chroma` 的 `extract()`。产品 `StftChromaExtractor` 与实验 `Stage4CqtChromaExtractor` 都满足协议，二者继续复用同一 RMS 门限、预处理、模板分类器和拒识逻辑。评估摘要写出算法标识与全部参数，防止把 CQT 分数贴到 STFT 页面上。

CQT 的锁参顺序由 `development-selection/{candidate_ledger.csv,predictions.csv,selection.json}` 复现：

```text
GuitarSet development performers 00-01
  → 预计算 384/512/768 ms CQT 特征
  → 比较 3 个窗口 + 4 个 768 ms 门限变体
  → 按 Macro-F1、accuracy、coverage 排序
  → 选中 768 ms 与 0.575/0/0.35/0.45
  → GuitarSet 02-05 和外部 Isolated Test 各执行一次
```

选择脚本只取 development 行并把音频 SHA、manifest SHA、环境 lock SHA、实际 34 包版本和完整候选预测写出。入口在读取音频前强制核对 CPython 3.12.3、Windows 64 位与精确包锁，任何不匹配都会 fail-closed。它能证明代码没有评分 test 行，却不能密码学证明历史上无人查看过 test，因此 `historical_boundary` 明示这一限制。看到 test 汇总后，任何新增窗口或门限比较都属于后验消融；即使更好，也不能回写为`同一独立测试上的新最优`，必须换新的 holdout。

#### 为什么汇总器不能直接相信三个 raw 文件

`summary.json`、`predictions.csv` 和 `confusion_matrix.csv` 可能来自不同运行，即使三者行数恰好相同也会互相矛盾。`result_validation.py` 因此把 CSV 的布尔和浮点字段重新类型化，再完成以下拒绝式校验：

1. 从 predictions 重算样本数、accuracy、coverage、Macro-F1、MAE 与 P95；
2. 按期望标签重算 major/minor，避免错误样本迁移分母；
3. 重建每个 source/expected/predicted 计数，与 confusion 每个格子比较；
4. 先验证 predictions/confusion 的内容 SHA，使二者与包含 manifest、selected-audio、算法和环境身份的 summary 绑定；
5. 检查 split、source kind、SHA 字段形状，并把环境与仓库 lock SHA、CPython/Windows 64 位契约及 34 个包名—版本逐项比较；
6. 任一不一致时不生成派生图表。

通过校验后仍不直接逐文件覆盖目标。`publication.py` 在目标同级创建随机 staging，全部 CSV/JSON/PNG 成功后才把旧目录移到 backup、把 staging 改名成目标，并在失败时回滚。整目录替换还会自然清除已经不属于本次生成集的陈旧图。为了避免错误 `--output` 清空普通目录，每个发布目录都含 generator/schema ownership marker；只有同一生成器拥有的目录才允许 `--overwrite`。发布阶段先原子移动目标，再对移入 backup 的确切目录重验 inode 和 marker；若生成期间被调包，就恢复被移动目录并终止，不进入递归删除。

#### 后端稳态延迟怎样计算

`run_stage4_experiments.py` 对每条 768 ms 真实隔离片段，从产品 STFT 的第一个完整 4096-sample 窗开始，按 hop 512/1024/2048 逐步推进。每一步都调用产品 `ChordRecognizer` 和连接级 `ChordStabilizer`，记录：

- 第一次产生任意 stable 的音频时间；
- 第一次 stable 且标签正确的音频时间；
- 最终 stable 标签；
- 每次 recognizer + stabilizer 的 CPU 时间；
- raw 与 stabilized 的可见标签相邻变化率。

summary 还记录每种条件的 contributor/missing count、P50/P95 和逐窗计时数量；没有 stable、没有正确 stable 或可见标签不足两次的片段不会被偷偷塞入条件统计的分母。计时明确使用 `warmup_policy=none`：每条音频新建识别器后的第一窗归入 cold-start，其余归入 steady-state，二者分别报告数量与 P50/P95，同时保留包含全部窗口的总体统计。

三票最少证据时间是：

```text
(analysis_window_size + 2 × hop) / sample_rate
```

但观测 P95 会更长，因为前几窗可能拒识或投票不一致。当前最低首次 stable P95 是 656 ms，说明 CPU 约 3 ms 不是主要瓶颈，`等待足够有效证据`才是瓶颈。计时起点已经是后端内存里的稳态片段，所以它不包含声卡、浏览器、WebSocket 和 paint，不能叫端到端延迟。

#### Iowa 失败为什么仍然是有价值的实现结果

Iowa 选择器在看预测前固定每个文件 `offset=0.150 s, duration=0.512 s`，目的是防止按结果挑片段。但源文件的前导空白不一致，A0 的起音约到 4 秒才出现，弱力度高音还可能低于产品 RMS 门限。于是首次 33 条只有 `48.48%` accuracy。

正确处理不是删失败样本或移动到最好 offset 后仍叫 test，而是：

1. 保留第一次 raw 和清单 SHA；
2. 把起音对齐、弱音门限和高音次谐波写成失败原因；
3. 将这 33 条降为下一轮开发诊断集；
4. 锁定修复后使用未看过的 Iowa 文件或另一钢琴做新 test。

这体现了评估功能与产品功能的区别：评估代码的任务不是让数字好看，而是阻止错误证据被包装成通过。

## 7. 自动测试怎样对应实现

### 7.1 后端测试分层

| 测试文件 | 证明范围 | 不证明 |
| --- | --- | --- |
| `test_audio.py` | 去直流、归一化、本机录音格式 | 真实麦克风可用 |
| `test_pitch.py` | 合成单音下的 YIN | 真实乐器准确率 |
| `test_music.py` | 频率、MIDI、音名、cents 数学 | 实时稳定性 |
| `test_tuning.py` | 目标弦匹配和高低状态 | 浏览器显示 |
| `test_realtime.py` | 缓冲和编排 | 运行中网络服务 |
| `test_stabilizer.py` | 窗口、滞回、静音防抖 | 识别本身正确 |
| `test_piano.py` | A0-C8、120 ms 短音、强泛音单音与音符稳定器 | 真实钢琴 |
| `test_api.py` | TestClient 内的 REST/WS 契约 | 浏览器和实际端口 |
| `test_chord.py` | 24 类、转位、采样率、特征、模板与拒识 | public/real 和弦准确率 |
| `test_chord_stabilizer.py` | 5 窗投票、置信门限、切换滞回、拒识/静音清屏与间隔重置 | 分类标签本身正确 |
| `test_chord_api.py` | 和弦 REST、稳定 WS、连接隔离、文本/非法/非有限输入和固定 hop | 浏览器与真实乐器 |
| `test_evaluation.py` | 清单、指标、注册、回滚和 CLI | public/real 数据表现 |
| `test_guitarset_dataset.py` | GuitarSet 标签归约、演奏者隔离、归档安全和元信息 | 远端永久可用或模型准确 |
| `test_isolated_guitar_chords_dataset.py` | 固定 Test 文件、24 类均衡和 hash 清单 | 多演奏者/多吉他泛化 |
| `test_iowa_piano_dataset.py` | 33 文件 pin、力度/音区覆盖、转码后清单 | 钢琴指标通过 |
| `test_stage4_chord_evaluation.py` | 锁定 CQT 配置、结构协议与 evaluator 输出 | 实时 500 ms |
| `test_stage4_experiments.py` | 白噪声确定性、合成和弦、抖动分母和输出安全 | 房间噪声或浏览器延迟 |
| `test_stage4_reporting.py` / `test_stage4_piano_reporting.py` | 精确环境锁、从根目录跑 selection→evaluate→summary、raw 三文件交叉校验、路径别名、事务回滚和空失败表 | 真实浏览器或设备性能 |
| `test_diagnostic_scripts.py` | 诊断脚本导入边界和错误输出 | PyTorch、PortAudio 健康 |
| `test_live_websocket_smoke.py` | L3 探针的 PCM 形状和响应契约 | 实际端口、浏览器或乐器 |

### 7.2 前端测试分层

当前 Vitest 环境是 jsdom，麦克风、AudioContext 和 WebSocket 都由 fake 或 mock 提供。

- `microphone.test.ts`：权限拒绝、实际采样率、帧复制、启动失败清理、幂等停止。
- `websocket.test.ts`：吉他连接、JSON、little-endian 音频、意外断线重连、显式停止取消待执行重连、连接中 Promise 复用和旧 socket 迟到事件隔离。
- `piano_websocket.test.ts`：连接、JSON、错误、typed-array view 和幂等关闭。
- `chord_websocket.test.ts`：连接、精确字节、幂等关闭，以及合法 JSON 的运行时 schema 和跨字段一致性。
- `Tuner.test.ts`：启动、停止、卸载、旧会话隔离、重复启动、重连窗口的单一活动会话、stable/unstable/silence 和错误清理。
- `Piano.test.ts`：启动、停止、卸载、授权拒绝/未决、旧会话音频与消息隔离、重复启动、状态转换、连接错误、远端关闭和多键输入边界提示。
- `Chord.test.ts`：实际采样率、帧转发、稳定和弦切换、弱信号保留/清屏、后端错误、远端关闭、停止、卸载、授权未决/拒绝和重复启动。
- `practice/*.test.ts`：三个预设、纯状态机的稳定/超时/跳过/错误段、评分建议与 version 1 历史修复。
- `stores/practice.test.ts`：单次完成写入、停止不写、历史恢复、存储 warning。
- `Practice.test.ts`：实际采样率、PCM chunk、连接后倒计时、四和弦闭环、pending/重复启动、资源释放和陈旧回调隔离。

这些测试能证明状态机按伪输入工作，不能证明 Chrome/Edge 真实权限、声卡、Web Audio 调度或网络。

### 7.3 四级证据

写报告时建议给每个功能标注证据级别：

| 级别 | 例子 | 可以声称 |
| --- | --- | --- |
| L1 代码存在 | 找到实现和调用链 | 功能已编码 |
| L2 自动测试 | pytest、Vitest、构建通过 | 固定自动场景通过 |
| L3 运行中链路 | 启动真实服务并走实际 WebSocket | 当前进程的网络链可用 |
| L4 实机验收 | 真实浏览器、权限、乐器、记录表 | 指定设备环境下通过 |

不要用 L2 替代 L4，也不要把一次 L4 外推成所有设备和浏览器。

仓库提供 [check_live_websockets.py](../Backend/scripts/check_live_websockets.py) 来重复 L3 检查。在 `Backend` 的第一个终端启动：

```powershell
$env:PYTHONPATH='.'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在同一目录的第二个终端执行：

```powershell
$env:PYTHONPATH='.'
python -m scripts.check_live_websockets --host 127.0.0.1 --port 8000
```

脚本先检查健康接口，再向真实 TCP WebSocket 发送浏览器同形状的 `2048` 样本、`float32 little-endian` 合成帧。单音部分严格验证标准调弦 D2、Drop D 的 D2、钢琴 A0 和钢琴 A4：除预期音名/目标外，还检查完整稳定响应字段、JSON 类型、有限数值、`3–5` 个稳定样本、首次稳定结果的 ±4 cents 状态语义，以及频率、目标频率和音分之间一致。C major 探针会一直发送到和弦响应达到 stable，再检查根音、性质、规范标签、前三候选、拒识字段、分析窗口、3–5 票、稳定度和不清屏语义。`2026-08-02` Stage 3 当前实现已在 16/48/96 kHz 的临时 Uvicorn 进程上跑过这五条探针。它没有请求麦克风权限或听取真实乐器，所以只能作为 L3 合成链路证据。

仓库记录的 `305 passed` 是 Stage 0 快照，Stage 1 在加入前端生命周期工作后曾为
`348 passed`，加入严格 L3 smoke 契约测试后曾为 `404 passed`，采样率感知窗口回归后为 `439 passed`；Stage 2 最终完整回归为 `497 passed, 4 warnings`。Stage 3 完整回归曾为 `522 passed, 4 warnings`；Stage 4 审查修复后为 `580 passed, 6 warnings`，Stage 5 完整后端回归为 `580 passed, 6 warnings`。Stage 4 的前端 `67 passed`、V8 Statements/Lines `91.73%`、Branches `86.71%`、Functions `87.50%` 与 Stage 5 的 `14` 文件、`131 passed`、Statements/Lines `92.71%` 都是历史快照。Stage 6 升级到 Vitest `4.1.10` 后为 `15` 文件、`136 passed`；新版 AST remapping 口径为 Statements `87.15%`、Branches `81.77%`、Functions `87.38%`、Lines `88.95%`，不能把数值下降误写成少测了功能。生产主入口由 Stage 5 的 `1066.15 kB` 降为 `135.57 kB`，预算门槛通过且 audit 为 0。Stage 3 又用 Python 标准库 trace 聚焦稳定器和和弦 API 的 27 项测试，得到 `chord_stabilizer.py 99%`、和弦 REST `95%`、和弦 WS `89%`；Stage 4 的 85 项聚焦 trace 得到 `ChordRecognizer 84%`、Stage 4 CQT `93%`、`PianoEvaluator 100%`、`PianoRecognizer 90%`、evaluation runner `93%`。这些 Python trace 与前端 V8 覆盖率也不能混写。

## 8. 出问题时按数据流调试

### 8.1 页面一直显示静音

按以下顺序查：

1. 页面是否在 `localhost` 或 HTTPS 安全上下文。
2. 麦克风权限和输入设备是否正确。
3. `AudioContext.state` 是否为 running。
4. 页面读取到的实际 sample rate 是多少。
5. `onaudioprocess` 是否持续触发，每帧是否 2048 样本。
6. 原始 RMS 是否超过 `1e-3`。
7. WebSocket 地址是否真的指向运行中的后端。
8. 查询参数采样率是否和 PCM 一致。
9. 后端缓冲是否已积满当前连接的 `analysis_window_size`。
10. YIN 是返回频率还是 0.0。

不要一开始就调 YIN 参数。很多`算法没识别`其实是权限、地址、静音门限或采样率问题。

### 8.2 后端有结果，页面不更新

检查响应：

- 成功结果是否有 `silence: false`；
- `signal_state` 是 stable 还是 unstable；
- 静音是否带 `clear_display`；
- JSON 字段类型是否符合前端联合类型；
- 回调是否被 lifecycle version 或对象身份过滤；
- store 是保留最近 stable，还是已经 reset。

如果结果持续为 unstable，先看稳定器的`同弦或同 MIDI 数量`与 cents 跨度，不要只盯 UI。

### 8.3 音名对但调音方向不对

用一个已知频率手算：

```text
cents = 1200 × log2(actual / target)
```

实际频率高于目标必须为正并显示 sharp，低于目标必须为负并显示 flat。再检查目标弦是否被最近距离匹配到了另一根弦。

### 8.4 停止后麦克风灯还亮

逐项确认：

- 所有 MediaStream track 已 `stop()`；
- ScriptProcessor 回调已清空；
- 节点已 disconnect；
- AudioContext 已 close；
- socket 的待执行重连计时器是否在显式关闭时被清除；
- 旧会话回调是否能进入新会话。

### 8.5 评估结果不可信

先查 `summary.json`：

- `manifest_sha256`；
- algorithm ID；
- split；
- source_kind；
- 样本数和错误数；
- 音频准备配置；
- 顶层指标是否因混合来源被抑制。

再查 `predictions.csv` 的 `error_stage`、拒识和耗时。最后看混淆矩阵。不要只复制 summary 中最好看的一个数字。

### 8.6 和弦结果错误或总被拒识

按输出字段从前向后定位，不要先随意降低所有阈值：

1. `rejection_reason=silence`：看原始窗口 RMS，确认声源没有在传输或声道转换前变成近零。
2. `insufficient_audio`：比较 `audio.size` 与 `analysis_window_size`，REST 必须一次提供完整窗口，WebSocket 要先完成预热。
3. `low_similarity`：打印 12 维色度和前三候选；检查采样率、整体偏调、录音是否真的是大小三和弦。
4. `low_chord_tone_ratio`：观察能量是否分散到过多 pitch class，常见原因是噪声、打击瞬态或输入包含七音/挂留音。
5. `ambiguous`：比较第一和第二候选；转位本身不应改变类别，但缺音、强低音或延音叠加可能让两个模板过近。
6. 原始标签正确但协议长期 unstable：检查最近 5 窗标签、空票、`sample_count`、最新窗口是否与主导标签一致，以及两窗间隔是否超过 0.5 秒；不要通过让单窗分类器记住历史来修复。
7. 协议已经 stable 但页面不更新：检查浏览器运行时 schema 守卫、`stores/chord.ts` 的 stable 分支和旧 socket 身份保护；不要在页面再加第二套投票。

为了分清特征问题和分类问题，可以直接把手写 12 维 chroma 传给 `ChordTemplateClassifier.classify()`；如果模板排名正确，再回到 `StftChromaExtractor` 检查频谱、色度和采样率。

### 8.7 环境或设备诊断

显式执行：

```powershell
cd Backend
python scripts/check_environment.py
python scripts/list_audio_devices.py
```

诊断脚本故意不参与 pytest 收集。否则测试发现阶段就可能加载 PyTorch DLL 或访问 PortAudio，使业务测试在没有相关硬件时无法运行。

## 9. 从空目录重建的学习路线

每一步都先做一个可观察的小闭环，再进入下一步。

### 里程碑 0：只写音乐数学

实现频率、MIDI、音名、标准频率和 cents。用 A4=440、A3=220、A5=880 和正负 cents 写单元测试。

完成标志：不接音频也能解释一个频率。

### 里程碑 1：用合成正弦跑通 YIN

生成 110、220、440 Hz 正弦，加入少量噪声，验证中位数输出与静音行为。把预处理与检测分成两个模块。

完成标志：固定数组能得到频率，非法和静音输入不会让服务崩溃。

### 里程碑 2：实现吉他业务层

建立六根目标弦，按绝对 cents 匹配最近目标，输出弦号、目标频率、偏高、偏低和调准状态。再加入 Drop D 与自定义目标测试。

完成标志：同一检测频率在不同目标调弦下可以匹配不同弦，但 YIN 输出不变。

### 里程碑 3：实现缓冲与 WebSocket

先给 `AudioBuffer` 写窗口和 hop 测试，再给每个连接创建独立的 tuner、buffer 和 stabilizer。固定二进制格式和错误语义。

完成标志：TestClient 用分块 PCM 能获得连续 JSON，不同连接互不污染。

### 里程碑 4：实现稳定器

先用纯结果序列测试，不接真实音频。覆盖稳定、波动、间隔重置、滞回、短静音和长静音。

完成标志：固定输入序列对应固定 UI 状态。

### 里程碑 5：接浏览器麦克风

实现资源对象，再实现页面会话。先保证权限拒绝和停止能清理，最后才接显示组件。实际采样率必须由麦克风层返回。

完成标志：fake 资源测试通过，运行中浏览器也能停止并熄灭麦克风占用。

### 里程碑 6：复用单音链做钢琴

不要复制 YIN。复用通用 `NoteInfo`，添加 MIDI 21-108 约束、钢琴稳定器和 88 键纯展示组件。

完成标志：A0、A4、C8 边界有自动测试，stable 才更新键盘。

### 里程碑 7：建立评估框架

先定义严格清单和 `Prediction`，再写音频准备、评估器注册、指标与结果发布。合成 fixture 只做工具链 smoke。

完成标志：同一清单产生可追溯 SHA 和三文件，错误、回滚与空分母有测试。

### 里程碑 8：做真实设备验收

自动测试通过后，再按验收协议记录浏览器、设备、采样率、启动停止和低中高音区。实测显示 cents 是声源、调律、房间、采集和检测的端到端偏差，不是隔离后的检测器误差。

完成标志：表格有真实观察值和失败证据，不能先填`通过`再补数据。

### 里程碑 9：建立平行的和弦逐窗链

先固定 24 个规范标签，再实现窗口计算、STFT 色度、模板排名和拒识。用全部 24 类、转位、静音、噪声、单音和非目标和弦写测试；最后才接 REST、WebSocket 和评估注册表。

完成标志：同一个 `ChordRecognizer` 被三条入口复用，响应能解释“为什么接受或拒绝”，且 REST/离线结果没有被错误标成 stable。

### 里程碑 10：把逐窗和弦变成实时功能

先对手写 `ChordResult` 序列实现 5 窗投票、3 票门限、切换滞回、空票、静音/拒识清屏和超时重置，再把稳定器接入连接级 WebSocket。前端按`运行时类型守卫 → WebSocket client → 双层 store → 页面`实现，主显示只能由 stable 更新。

完成标志：后端固定序列、WebSocket 连接隔离、前端快速切换/弱信号/资源清理测试通过；真实端口上的合成 C major 能在 16/48/96 kHz 达到 stable；页面路由和初始渲染在浏览器中无错误。

### 里程碑 11：把公开文件变成可复核实验

先选有明确许可和稳定版本的来源，把 URL、文件长度、hash、标签映射、group 和 split 固化；再让产品评估器生成 raw，最后由只读汇总脚本生成 CSV 和 PNG。参数只在 development 选择，test 第一次汇总后即视为已查看。

完成标志：从空数据目录可按命令重新下载并验证；manifest SHA、raw、混淆矩阵、失败案例和图表一致；报告同时保留达标与失败结果，并明确浏览器/实机未覆盖边界。

### 里程碑 12：实现前端和弦练习闭环

先写预设和不依赖浏览器的 `session.ts`，用单调时间测试 countdown、命中保持、deadline-first/catch-up、错误段与最终反馈；再写可复算评分和版本化历史；最后由 Pinia 协调，页面只接入真实采样率、连接和资源生命周期。完成标志：全量 Vitest、覆盖率、类型检查和构建通过，Practice 是独立懒加载 chunk；Chrome/Edge 和真实乐器验收仍必须另记为 Stage 6，不能由此里程碑替代。

## 10. 已实现的 Stage 5 和弦练习怎样从零写与调试

Stage 5 没有练习后端 API，也没有修改 Stage 4 的识别阈值。页面复用受运行时守卫保护的 `WS /ws/chord` 结果；练习状态、评分、建议和历史均在前端。这个闭环的自动化证据见 [Stage 5 验收报告](acceptance/STAGE5_CHORD_PRACTICE_ACCEPTANCE.md)，但真实浏览器和设备仍是 **PENDING**。

### 10.1 模块职责、预设与数据流

| 模块 | 职责 | 不负责 |
| --- | --- | --- |
| `practice/types.ts` | 所有公开练习类型与五个阶段 | 浏览器 API |
| `presets.ts` | 冻结的三套预设和安全查询 | 用户自定义序列 |
| `session.ts` | 单调时钟状态机、稳定命中、超时、跳过、错误段去重 | Pinia、WebSocket、存储 |
| `scoring.ts` | 指标和确定性建议 | 随机/模型评分 |
| `history.ts` | version 1 envelope、校验、排序、过滤、安全读写 | 音频持久化 |
| `stores/practice.ts` | Pinia 协调、一次完成一次写入、警告状态 | 复制领域规则 |
| `Practice.vue` | 麦克风/连接资源所有权与页面显示 | 判断命中或校验历史 |

预设精确为：`four-chord-loop`：`C_major → G_major → A_minor → F_major`；`g-major-cadence`：`G_major → C_major → D_major → G_major`；`a-minor-cadence`：`A_minor → D_minor → E_major → A_minor`。标签严格匹配；首版不评分转位或八度。

```mermaid
flowchart LR
  A["MicrophoneCapture: 实际 sample rate + Float32 chunk"] --> B["ChordWebSocket /ws/chord?sample_rate=..."]
  B --> C["运行时 Chord 响应守卫"]
  C --> D["Practice.vue 生命周期版本/对象身份"]
  D --> E["Pinia practice store"]
  E --> F["纯 session 状态机"]
  F --> G["metrics + suggestion"]
  G --> H["history v1 localStorage"]
  G --> I["Practice.vue 结果与历史"]
```

### 10.2 状态机、稳定保持和双时钟

五个阶段是 `idle`、`countdown`、`recognizing`、`current_chord_completed`、`exercise_completed`；“正在稳定保持”只是 `recognizing` 的内部字段，不是第六个业务阶段。

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> countdown: WebSocket 成功连接后 start
  countdown --> recognizing: 3000 ms
  recognizing --> current_chord_completed: success / timeout / skip
  current_chord_completed --> recognizing: 700 ms 后下一目标
  current_chord_completed --> exercise_completed: 700 ms 后最后目标
  exercise_completed --> countdown: 再次开始
```

常量为：倒计时 `3000 ms`、至少 `3` 个连续稳定命中、从第一个命中起保持至少 `500 ms`、相邻匹配最大间隔 `1500 ms`、每目标 deadline `15000 ms`、完成反馈 `700 ms`。只有 `recognized === true && signal_state === 'stable'` 且标签等于当前目标才累积命中；不稳定、静音与未识别会中断保持但不算错误。稳定的错误标签才计错，同一连续错误标签只计一次；标签变化或被正确/不稳定/静音中断后才可再计。

状态机使用 `performance.now()` 的单调领域时钟；显示和历史完成时间另用 `Date.now()` 墙钟。墙钟可以回拨，不能决定 deadline；单调时钟不能作为跨刷新身份。每条历史 attempt 存相对 `recognizingStartedAtMs` 的 offset，因此可以验证 `durationMs = completedAtOffsetMs - startedAtOffsetMs`，最后完成 offset 也必须等于 `totalDurationMs`。实现以 deadline-first/catch-up 推进：长时间未 tick 时，先在真实 deadline 结算超时，再跨过 700 ms 反馈，避免把延迟 tick 伪装成更长的目标时间；总时长从首个 `recognizing` 到最后目标结算，包含目标间反馈，不含初始倒计时和最后反馈。

### 10.3 评分与建议

```text
completion = 成功目标数 / 总目标数 × 100
accuracy = 成功目标数 / (成功目标数 + 错误尝试数 + 超时或跳过数) × 100
score = round(0.60 × completion + 0.40 × accuracy)
```

全部比例先限制到 0–100，零分母准确率为 0。例：4 个目标中成功 3 个、总错误 2 次、跳过/超时 1 个，则 completion=`75`，accuracy=`3/(3+2+1)×100=50`，score=`round(0.6×75+0.4×50)=65`。

建议是确定性四级优先级：遗漏/超时最多的目标 → 错误最多的切换 → 所有目标完成且成功目标平均用时 `>8000 ms` 时提示缩短切换间隔 → 否则提示提高难度。并列保持预设中的首次出现顺序，故同一输入一定得到同一建议。

### 10.4 版本化历史与故障降级

localStorage key 精确为 `smarttuner.practice.history.v1`，envelope 为 `{ version: 1, records: [...] }`。读取时使用白名单 canonicalizer：只接纳已知字段、有限非负数、规范 attempt 顺序、可复算 metrics 和合法建议；保存时最多保留最新 `50` 条，并按 `completedAtEpochMs` 倒序，查询可按预设过滤或限条。

损坏 JSON、未知版本或不可用存储只返回警告，绝不覆盖原值。repository 同时返回 `hasStoredValue`：`getItem()` 的 raw `null` 为 false，任何成功读取的 raw string（包括损坏 JSON 或未知版本）为 true；读取异常不是已知原始值。页面以它而非有效 record 数决定是否启用“清空历史”。store 在 load/append 失败时保留已知的 reset 可用性，只有成功 `clear()` 才清空可见 records 和该标记；clear 失败保留二者并给 warning。version 已知时，一条坏记录、重复 ID、额外字段、排序或上限问题会清洗出有效记录并给 warning；同 ID append 是幂等的，若已有记录还需要修复则会写回 canonical 结果。写入失败不丢失页面上的完成结果，未完成时 `stop()` 不写历史。历史只含练习、标签、时间与统计，不含音频、PCM、麦克风设备或身份信息。

### 10.5 Pinia 与 Practice.vue 的资源所有权

store 把 `tick`、识别事件和 `skip` 交给纯函数；`session.finishedAtMs !== null` 是最后目标已结算、总时长冻结的唯一边界，`persistIfSettled()` 按 run ID 立即最多 append 一次，并用 `calculatePracticeMetricsFromAttempts()` 处理此时仍处 `current_chord_completed` 的 attempts。公开结果面板仍等 `exercise_completed` 才显示。页面先校验后端 URL，再申请麦克风，取得实际 sample rate，建立 `/ws/chord?sample_rate=...`，**连接成功后**才 `store.start()` 和启动 100 ms tick；连接期间提供取消，取消仅使 lifecycle 失效并同步摘除资源，不调用尚未 start 的 store，迟到授权会再次 stop。每个异步音频 chunk 都捕获本次 lifecycle version、麦克风对象和 socket 对象，陈旧回调不可污染新会话。

停止、卸载、麦克风失败、连接失败、后端 error 和远端 close 都先摘除 timer/socket/microphone 所有权，再幂等关闭 socket 和麦克风。最后目标结算则先摘除和关闭音频资源、保留独立 tick 到 700 ms，期间以禁用的“正在结算...”替换开始/停止；显式 close 后的 remote close/error 因 source identity 不再匹配而被忽略。卸载会清除 tick/session，但已结算历史仍可重新加载。失败不会伪造完成；若已有完成结果，重试连接失败仍保留该结果与 warning。调试时依次检查：页面是否在安全上下文并有权限 → `VITE_BACKEND_WS_ORIGIN` 是否合规 → WS URL 实际采样率是否等于 `AudioContext` → PCM chunk 是否送出 → 响应是否通过 guard → lifecycle version/对象身份是否过滤 → store phase 和 history warning。

### 10.6 测试、改动规则与人工边界

在 `Backend` 执行 `$env:PYTHONPATH='.'; python -m pytest -q`；在 `Frontend` 执行 `npm test`、`npm run test:coverage` 和 `npm run build`。测试分层为：`practice/*.test.ts` 覆盖预设、session、评分、历史与 raw-value reset 标记；`stores/practice.test.ts` 覆盖协调、最终结算一次写入、失败 clear 和 reset 后新写入；`Practice.test.ts` 覆盖 sample rate、chunk、倒计时、pending 麦克风/WebSocket 取消与 restart 隔离、最终 699/700 ms 冻结/音频释放/远端 close 隔离、卸载恢复、真实 localStorage reset 和非 live 的高频状态容器。修改预设时更新 `presets.ts` 与预设/页面/历史相关测试；修改阈值时只改 `PRACTICE_TIMING` 的来源，并补齐阈值边界、deadline/catch-up 和视图反馈测试，不要在 UI 复制规则。

这些均是 Vitest/jsdom 和模拟 WebSocket/麦克风证据。它们不能证明真实 Chrome/Edge 的权限、刷新恢复、外放或吉他 C→G→Am→F、实际设备释放或声学准确性；这些仍需 Stage 6 人工记录。此前用户“这部分验证直接认为通过”的结论只归属钢琴基础实机子项，见[钢琴协议](acceptance/PIANO_REAL_INSTRUMENT_ACCEPTANCE.md)及其[B5 观察](acceptance/evidence/2026-08-01-piano-b5-live-observation.md)，不产生 27 音、20 次启停、准确率、音分、延迟或任何 Stage 5 和弦人工通过结论。

## 11. Stage 6 系统门禁和持续运行怎样从零写与调试

Stage 6 的目标不是再写一个“能连上端口”的 smoke，而是把环境、测试、构建、运行中协议、持续时间、进程身份、内存增长和清理串成一个可失败的系统门禁。核心入口是 `Backend/scripts/run_system_soak.py`，完整编排入口是 `scripts/run_stage6_gate.ps1`。前者只负责已经运行的服务，后者负责确认 Python 3.11 精确锁、重跑全部自动化、启动单进程 Uvicorn、调用 smoke/soak 并清理自己启动的进程。

### 11.1 为什么先暖机再建立内存基线

YIN、STFT、CQT 相关依赖可能在首次调用时加载模块、创建 FFT 计划或触发 Numba 即时编译。若把进程刚启动时的 RSS 当起点，正常的一次性缓存会被误报为持续泄漏；若直接删除第一次结果，又会掩盖冷启动失败。因此持续运行器先做一整轮五探针暖机，单独保存其通过状态、耗时、探针名和稳定器票数，但不纳入稳态轮次、P95 或 RSS 增长。暖机中的 `LiveSmokeError.probe` 也会被提取为结构化 `errors[].failed_probe`，所以单音或和弦耗尽 PCM 而未稳定时可直接按端点定位。只有暖机通过后才读取 baseline RSS 并开始 600 秒单调时钟。

```mermaid
flowchart LR
  A["health 契约"] --> B["五探针暖机"]
  B --> C["记录 Uvicorn PID 创建时间与暖机后 RSS"]
  C --> D["循环：5 个真实 WebSocket 连接 + 合成 PCM"]
  D --> E["校验探针库存、稳定结果与 sample_count"]
  E --> F["跨过每个 10 秒计划点后采 RSS；累计分层耗时"]
  F --> G{"实际单调计时 >= 600 s?"}
  G -->|否| D
  G -->|是| H["终点/最大采样 RSS 阈值 + JSON/Markdown"]
```

五条探针固定为：标准调弦输入 D2、Drop D 输入 D2、钢琴 A0、钢琴 A4、C 大三和弦。每轮都重新建立并关闭连接；返回顺序、名称、数量、响应结构或稳定结果任何一项不符，该轮立即失败并保留此前证据。`stable_response_count` 必须等于成功轮次乘 5。响应里的 `sample_count` 是稳定器本次投票使用的结果数，报告将其命名为 `reported_stabilizer_sample_count_*`；它不是 PCM 帧数、算法窗口数或服务器吞吐量。

探针另存连接数、发送的 PCM 帧/样本/字节、协议应产生的分析窗口、实际收到的响应数和 PCM 时长。吉他、钢琴和和弦端点都按 1024-sample hop 拆分任意大小的浏览器分包，一个 2048-sample 分包可能排出两个响应，因此探针会按累计样本计算应有窗口并在下一次发送前全部 drain。未 drain 的窗口、`bytes != samples × 4` 或时序数组长度与响应数不一致都会使该轮失败。

### 11.2 计时、内存和通过条件

持续时长使用 `time.monotonic()`，不受系统时间回拨影响；开始时间和结束时间另用 UTC 墙钟，便于审计。只有完整成功轮次进入 nearest-rank P50/P95/最大值；失败半轮单独保存 cycle、失败 probe 和 elapsed，不会污染“完整五探针轮次 P95”。每条探针分别汇总服务端 `analysis_time_ms`、client send-start→response 观察值、连接握手和 connected→stable。第二项仍混合发送、排队、算法和网络，不能冒充纯 RTT；第三项还包含 PCM 窗口累积和三票稳定化。完整轮次指标不包含轮间 delay，也绝不等同于“音频进入到浏览器 UI 稳定显示”的端到端延迟。

内存通过 `psutil.Process(pid)` 读取 Uvicorn 主进程 RSS。初始化时固定 PID 的 `create_time`；每次采样都重新比对，进程退出或 Windows 复用同一 PID 时立即失败。默认门槛为暖机后终点增长不超过 `64 MiB`、观测到的最大采样 RSS 增长不超过 `128 MiB`，两者都必须通过。采样在一个完整轮次结束且跨过计划点时发生；报告记录请求间隔、实际间隔和错过的计划点，因此“最大采样值”不会冒充轮次内部瞬时峰值。它们是 Stage 6 的泄漏预警阈值，不是 Python 内存模型的理论上限；单进程 Uvicorn 的结论也不能直接外推到多 worker 部署。

完整 PASS 同时要求：health 通过、暖机通过、实际测量不少于请求时长、至少一轮、尝试轮次等于成功轮次、五条探针每轮齐全、错误数组为空、终点与最大采样内存均在阈值内。异常由 `Exception` 捕获并写入带 phase/cycle/failed_probe 的错误记录；`KeyboardInterrupt` 等控制信号不会被吞掉。JSON 保存 run ID、Git revision/branch/dirty、完整配置、环境、进程身份、RSS 样本、流量与分层时序；Markdown 使用同一 run ID 做人读摘要。两份内容都先写入带 run ID 的临时文件并注册清理目标，再依次原子替换：第二份暂存写入失败也会删除第一份和自身的临时文件，旧发布文件保持原样；跨文件替换仍不是断电场景事务，任何新旧混配都由 run ID 识别，应以 JSON 为机器真值。

### 11.3 一键门禁的顺序和安全清理

从仓库根目录执行：

```powershell
.\scripts\run_stage6_gate.ps1
```

默认持续 `600` 秒。开发接线可传 `-SoakDurationSeconds 3`，脚本会醒目标记 quick run，输出 `stage6-system-soak-quick.*`，不会覆盖或冒充十分钟证据。门禁依次执行：Python 3.11 身份和 `pip check` → 当前环境与开发锁逐项比较 → 完整 pytest → `npm ci`/audit → 前端覆盖率 → 类型检查/生产构建/资源预算 → 启动 Uvicorn → health → 五探针 smoke → duration soak。

启动服务前必须确认端口无人监听，不能借用或停止已有服务。服务使用 `PYTHONUTF8=1` 和无缓冲日志，避免 Windows 重定向后中文调试信息乱码。启动后立即固定并输出 PID 和 UTC 创建时间 tick。最终清理由独立 process guard 同时核对 PID、创建时间、Python 可执行文件和命令行中的完整 `uvicorn` 令牌及完整 `--port 值`（或 `--port=值`）令牌；因此 `180870`、`notuvicorn` 或 PID 复用都不能授权清理。若端口已监听，还必须由该 PID 所有；若端口尚未监听，四项进程身份已证明它是刚由当前门禁启动的进程，仍允许清理启动挂起/health 超时的 Uvicorn，防止泄漏。任一不匹配时拒绝误杀并令门禁失败。清理等待用所有受测 PowerShell 都支持的 .NET `Process.WaitForExit(15000)`；duration 用 invariant culture 传给 Python。主失败和清理失败分别保存，Python 环境变量在最内层 `finally` 无条件恢复，必要时同时报告两类错误。脚本测试自身会在 `pwsh` 与 Windows PowerShell 中执行短生命周期，并覆盖端口占用、提前退出、未监听的启动挂起清理、环境恢复和 process guard 的创建时间/端口/命令身份错配；真正的十分钟结论仍必须来自默认或显式 `>=600` 秒运行。

### 11.4 当前自动证据和测试入口

2026-08-12 的 schema 2 正式运行绑定 Python 3.11.15、单进程 Uvicorn 和干净源码 `dd2e6f3`，达到 `600.094 s`、`1942/1942` 完整五探针轮、`9710` 个稳定响应与零错误。流量恒等式为 `9710` 连接、`36898` PCM 帧、`75567104` float32 样本、`302268416` bytes、`29130` 计划分析窗和同数响应；字节数严格等于样本数乘 4。完整轮 P50/P95/最大为 `62/78/109 ms`。分探针算法 P95（标准吉他、Drop D、A0、A4、C major）依次为 `1.178/1.226/1.189/1.140/2.743 ms`，send-start→response P95 为 `2.502/2.496/2.298/1.776/5.951 ms`，connected→stable P95 为 `7.618/7.632/6.869/5.170/10.891 ms`。暖机后 RSS 从 `202018816` 增至终点/最大采样 `214384640 bytes`，增长 `12365824 bytes`（约 `11.79 MiB`）；61 个样本、无漏采计划点且同时低于 64/128 MiB 门槛。机器真值与同 run ID 摘要见 [JSON](acceptance/evidence/2026-08-12-stage6-system-soak-v2.json) 和 [Markdown](acceptance/evidence/2026-08-12-stage6-system-soak-v2.md)。

`Backend/tests/test_system_soak.py` 用假单调时钟验证暖机排除、暖机/测量失败的 probe 归因、达到请求时长、失败半轮隔离、探针/帧/窗口库存、nearest-rank 百分位、内存越界、NaN/Infinity、PID 复用、第二份暂存写入失败不替换旧报告、CLI 失败落盘和共同 run ID。`test_stage6_gate_lifecycle.py` 在 `pwsh` 与 Windows PowerShell 里真实执行启动、health、smoke、短 soak 和清理，并覆盖端口占用、提前退出、未监听的启动挂起清理及 process guard 身份错配。最近聚焦命令为 `..\\.venv\\python.exe -m pytest -q tests/test_api.py tests/test_live_websocket_smoke.py tests/test_system_soak.py tests/test_stage6_gate_lifecycle.py`，结果为 `143 passed`；正式一键门禁的完整后端为 `618 passed, 2 warnings`，前端为 `136 passed`、四项覆盖率过 80%、audit 0、构建及 12 个资源预算通过。

这些结果仍是 L3 合成网络证据。真实 Chrome/Edge 权限、UI paint、麦克风轨道释放、扬声器回采、真实吉他/钢琴/和弦、20 次启停和人工听感全部保持 PENDING；不能因持续运行 10 分钟而写成“真实设备运行 10 分钟”。

## 12. 当前技术债和事实边界

以下项目容易在演示或扩展时踩坑：

1. 页面支持显式 WebSocket origin，但尚未完成动态同源推导、局域网设备和生产 HTTPS/WSS 验收。
2. 后端 CORS 是允许所有来源的开发配置。
3. 浏览器已迁移到 `AudioWorkletNode`；Worklet 静态资源同源加载、CSP、部署基路径、权限回滚和跨浏览器行为仍需实机验收。
4. 三类 WebSocket 客户端已做运行时响应守卫，服务端共用 PCM 解码器；新增字段仍必须同步类型、守卫和测试。
5. 三类客户端共用显式 little-endian PCM 编码器，服务端共用 4 字节对齐和有限值校验；错误提示和稳定器状态仍按产品端点分别建模。
6. 三类实时 WebSocket 的超大数据包均按固定 hop 处理，但浏览器真实采集、网络排队和 UI paint 时间戳尚未纳入指标。
8. 实时路径不重采样，调用方必须声明真实采样率。
9. YIN 没有置信度或 voiced probability，异常统一变成无音高。
10. 吉他和钢琴 REST 仍在异步端点中执行同步 CPU 分析；和弦接口已用工作线程隔离，但三者尚未统一。
11. `/api/tuning/health` 只证明路由能响应，不证明检测器、依赖或设备健康。
12. `AudioRecorder` 属于本机辅助，现已惰性导入；显式使用它仍需要 PortAudio 与设备驱动。
13. Python 3.11 产品/开发锁已通过复装，但本机旧 Anaconda 的可选 PyTorch 仍有 `nvfuser_codegen.dll / WinError 126`；不要把它外推为产品启动失败。
14. 前端 chunk 预算通过，但当前 `npm audit` 报告 3 个 moderate 的 Vitest 相关问题且无自动修复；升级 Vitest 时要重新跑测试、覆盖率、构建和审计。
15. 现有评估输出目录没有跨进程发布锁。
17. 仓库已有 public 数据元信息、清单和量化结果，但不跟踪下载音频；没有新的私有真实乐器录音集。
18. 钢琴基础实机识别由用户决定按通过推进，但完整 27 音、20 次启停、环境、音分和延迟表仍未完成，不能补造量化值。
19. 和弦逐窗算法、REST、稳定 WebSocket、前端页面、练习、评分和本地历史已经实现；真实浏览器、真实乐器和弦、刷新恢复与跨浏览器验收尚未完成。
20. 产品 STFT 的 `confidence` 是相似度和候选分差构成的启发值，不是校准概率；Stage 4 只在开发集锁定了离线 CQT 门限，没有把产品置信度校准成概率。
21. 和弦固定 A440 色度格，不补偿真实乐器整体偏调；Stage 4 未完成 tuning compensation 对照。
22. Isolated 单演奏者/单吉他 Macro-F1 `0.9650` 通过，但 GuitarSet 跨演奏者 `0.6102` 失败；任何后续调参都需要新的 holdout。
23. Iowa 真实钢琴固定 33 条 accuracy `0.4848`、正确样本 MAE `11.30 cents`，当前单音公开指标失败；后验移动切片不能覆盖首次分数。
24. 产品 STFT + 稳定器的后端稳态片段首次 stable P95 最低 `656.0 ms`，已经失败；浏览器端到端只会增加额外耗时。
25. 合成 PCM + 真实 HTTP/WebSocket 的 600 秒单进程持续运行已通过；Chrome/Edge、真实麦克风、真实和弦、真实设备 10 分钟与 UI paint 时间戳仍未执行。用户决定基础钢琴人工验证按通过推进，不会自动补出这些量化证据。
26. 当前 `npm audit` 为 3 个 moderate 且无自动修复，问题集中在 Vitest 测试依赖；不能把开发依赖审计结果写成生产运行时零风险。

## 13. 初学者可以动手回答的十个问题

读完代码后，不看本文尝试回答：

1. 为什么静音门限必须放在归一化前？
2. 浏览器传错采样率时，检测频率会怎样变化？
3. Drop D 为什么不需要修改 YIN？
4. stable 为什么不能等同于 correct？
5. 为什么短静音保留最近结果，长静音才清屏？
6. REST 和 WebSocket 为什么需要不同的状态管理？
7. `lifecycleVersion` 防住了哪两类异步竞态？
8. 为什么 synthetic 指标不能和 real 指标求一个总平均？
9. 为什么和弦识别不能建立在单个主频上？
10. 为什么三个结果文件的逐文件原子替换仍不是断电场景下的整体事务？

如果这十个问题都能结合具体文件回答，你已经掌握了 SmartTuner 当前实现的骨架。下一步不应是继续背类名，而是挑一条数据流，用测试和日志亲自走一遍。

## 14. 从零阅读每个功能时，应该沿哪条实现链走

下面不是简单的文件清单，而是每个功能的“编写逻辑 → 数据流 → 调试顺序”。第一次读项目时一次只走一行，不要同时打开所有模块。

| 功能 | 为什么这样拆 | 从入口到结果 | 第一处调试点 |
| --- | --- | --- | --- |
| 麦克风采集 | 设备资源必须与页面状态分离，才能处理权限拒绝和幂等停止 | `microphone.ts` → 页面 lifecycle → WS client | AudioContext 实际 sample rate、track 是否 stop |
| 吉他调音 | 检测频率与调弦目标分离，所有调弦复用同一 YIN | `Tuner.vue` → `stores/tuner.ts` → `/ws/tuner` → `RealTimeTuner` → `TuningEngine` | 原始 RMS、YIN frequency、target_notes 顺序、cents 正负 |
| 钢琴单音 | 复用单音骨架，但用更长低频窗、MIDI 21–108 和按键稳定化 | `Piano.vue` → `piano.ts` → `/ws/piano` → `PianoRecognizer` → `NoteStabilizer` → `PianoKeyboard.vue` | 实际采样率、analysis window、MIDI 与键位 |
| 基础和弦 | 多乐音不能靠一个主频，改为功率谱→色度→24 模板→拒识 | `Chord.vue` → `stores/chord.ts` → `/ws/chord` → `features.py` → `classifier.py` → `ChordStabilizer` | chroma 是否集中在和弦音、top1/top2 margin、rejection_reason |
| 和弦练习 | 声学识别与业务规则分离，状态机才能确定性测试 | `Practice.vue` → `/ws/chord` → `stores/practice.ts` → `session.ts` → `scoring.ts`/`history.ts` | stable 正确事件、单调 nowMs、phase、attempts、storage warning |
| 公开评测 | 产品代码之外再加不可变数据契约，避免测试泄漏和结果漂移 | manifest → runner/recognizer → predictions → metrics → publication | sample/group/performer split、结果身份 SHA、raw predictions |
| 系统门禁 | 环境、测试、真实协议、计时、RSS 和进程清理必须形成一个失败链 | `run_stage6_gate.ps1` → Uvicorn → smoke → soak → JSON/Markdown → process guard | 当前 revision、端口所有者、failed_probe、PID create_time |

### 14.1 一个功能的标准实现顺序

SmartTuner 后续加功能时，推荐固定使用七步：先写用户可观察状态和不做什么；再定义纯数据模型；实现无 UI 的核心函数；为边界和失败写测试；接入 REST/WS 并明确有无状态；接入 store 与页面资源生命周期；最后用真实协议、公开数据或实机记录单独验收。这样页面“看起来能用”不会先于错误处理和证据。

### 14.2 为什么不要从页面文字开始改算法

页面一次识别不对，可能发生在五个不同层级：浏览器权限/采样率、PCM 字节、滑动窗口、算法候选、稳定器展示。先在页面把 `signal_state`、候选和错误分清，再查 WebSocket payload，之后才进入识别器。直接调低门限往往只会把拒识变成错误标签，并让合成 smoke 更好看、真实泛化更差。

### 14.3 文档与代码怎样保持一致

功能规则的机器真值应尽量只有一个：练习阈值来自 `PRACTICE_TIMING`，24 类标签来自和弦 model，Stage 4 数字来自 raw summary JSON，Stage 6 数字来自 schema 2 JSON。README、论文、PPT 和本文只引用它们。修改后按顺序同步测试、接口文档、实现导读、论文事实表和答辩材料，不手工创造另一套参数。

完整毕业设计材料的导航见 [交付物索引](DELIVERABLES_INDEX.md)；需求、架构、算法和接口的正式说明分别见 [系统需求](thesis/SYSTEM_REQUIREMENTS.md)、[系统架构](thesis/SYSTEM_ARCHITECTURE.md)、[算法说明](thesis/ALGORITHM_DESIGN.md) 与 [API 文档](API_REFERENCE.md)。
