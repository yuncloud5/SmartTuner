# SmartTuner 算法原理与参数说明

## 1. 单音链路

### 1.1 原始信号门限

输入为有限 Float32 PCM。先对原始样本计算 RMS 并判静音，再做归一化；否则弱噪声会被放大。窗口长度随采样率扩展，钢琴覆盖约七个 A0 周期，吉他覆盖约四个检测下限周期。

### 1.2 YIN

YIN 使用延迟差分函数、累积均值归一化和阈值候选寻找周期，并通过局部插值提高频率精度。输出频率后换算 MIDI、十二平均律标准频率、音名和 cents。YIN 当前没有 voiced probability；当信号不足、周期不可信或越出范围时返回无结果。

### 1.3 吉他匹配

目标调弦是按弦顺序排列的音名集合。检测频率先换算到所有目标频率的 cents 距离，选择绝对距离最小者，再由容差生成 IN_TUNE、SHARP 或 FLAT。自定义调弦只替换目标集合。

### 1.4 钢琴约束

钢琴只接受 MIDI 21–108。结果包含检测频率、最近键、标准频率和 cents。它是单基频算法；多键、强泛音或拍频可能产生一个主频候选，因此 UI 明示“单音模式”。

## 2. 产品和弦链路

### 2.1 STFT 与色度

分析窗按采样率约束到可处理范围。对窗函数加权后的信号计算实数 FFT，取功率谱，把有效频率映射为 MIDI 音高类并累加到 12 维色度，随后归一化。DC、非有限样本、静音和有效能量不足会被拒绝。

### 2.2 模板与候选

大三和弦音级集合为 `{0,4,7}`，小三和弦为 `{0,3,7}`，对 12 个根音平移得到 24 个模板。观察色度与模板计算余弦相似度并排序。每个候选返回 label、root、quality、similarity 和 chord_tone_ratio。

### 2.3 拒识与 confidence

识别器组合第一相似度、第一第二候选 margin 与和弦音能量比例。任一关键条件不足时 `recognized=false`，并保留 `rejection_reason`。confidence 是便于 UI 和门限使用的启发式值，未经可靠性校准，不应解释为“正确概率”。

## 3. 稳定化

### 3.1 单音

吉他与钢琴稳定器区分 stable、unstable、silence。短静音不立即清屏，持续静音才返回 `clear_display=true`；频率波动或标签票数不足返回 unstable。吉他状态还有滞回，避免 cents 在边界附近反复切换。

### 3.2 和弦

ChordStabilizer 的主要语义是 5 窗队列、3 票稳定门槛、置信门限、切换滞回、短拒识保留和持续拒识/静音清屏。每个 WebSocket 连接单独实例化并在 finally 中 reset。

## 4. 练习决策

连接成功后倒计时 3000 ms。一个目标必须连续获得至少 3 个 `recognized=true`、`signal_state=stable` 且 label 等于目标的事件；保持跨度至少 500 ms，相邻正确事件最大间隔 1500 ms。每个目标 15000 ms 超时，完成反馈 700 ms。deadline-first/catch-up 确保后台标签页延迟 tick 不会延长真实截止时间。

```text
completion = success / targets × 100
accuracy = success / (success + errors + skipped_or_timeout) × 100
score = round(0.60 × completion + 0.40 × accuracy)
```

## 5. 离线 CQT 评测器

Stage 4 锁定评测器使用 16 kHz、768 ms、C2 起始、5 个八度、36 bins/octave、hop 256 的 CQT 表征，并以模板余弦分类。参数只在 GuitarSet development 上选择，随后固定到跨演奏者 GuitarSet test 与 Isolated test。该链路标注为 `offline-steady-clip-not-realtime`，不得替代产品 STFT。

## 6. 已知算法边界

- 钢琴固定切片中的弱音、前导空白、高音偏调和次谐波仍会失败；
- 固定 A440 色度格未补偿乐器整体偏调；
- 模板未显式建模转位、音色、残响和连续伴奏上下文；
- 稳定器改善抖动而不是分类正确率，并增加首次稳定延迟；
- 下一轮调参必须使用开发集，新 holdout 才能给出新测试结论。

