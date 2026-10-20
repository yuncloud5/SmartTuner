# SmartTuner 智能乐器辅助系统的设计、实现与实验评估

> 文档性质：毕业论文内容稿，不是学校最终排版稿。学校、学院、专业、作者、学号、导师、日期及格式规范均待按学校模板填写。本文只采用仓库内可追溯的实现和实验事实；标为 `PENDING` 的真实浏览器或真实乐器结论不得在定稿时改写为已完成。

## 摘要

针对初学者在吉他调弦、钢琴单音确认、基础和弦练习中难以及时获得反馈的问题，本文设计并实现了一个运行于普通浏览器的轻量级智能乐器辅助系统 SmartTuner。系统以前端麦克风采集的单声道 Float32 PCM 为输入，经 WebSocket 传输至 FastAPI 后端，分别采用 YIN 基频检测、音名与音分换算、短时傅里叶变换、功率谱色度、大小三和弦模板匹配及时间稳定化，实现吉他实时调音、钢琴 A0–C8 单音识别、24 类大小三和弦识别，以及包含预设、稳定命中、评分、错误统计、建议和本地历史的练习闭环。

本文把“系统实现”“自动化测试”“公开样本评测”“合成网络持续运行”和“真实设备人工验收”分层记录。公开样本实验表明：固定 Isolated Guitar Chords 单演奏者、单吉他外部测试的 144 条稳态片段上，锁定的离线 CQT 分类器 Macro-F1 为 0.9650；但 GuitarSet 按演奏者隔离的 973 条测试上仅为 0.6102，说明跨演奏者泛化仍不足。University of Iowa MIS Piano 的 33 条固定样本上，产品 YIN 单音识别准确率为 0.4848，正确样本平均绝对音分误差为 11.30 cents，未达到设定的 95% 与 10 cents 指标。产品 STFT 加稳定器的后端首次稳定结果 P95 最低为 656.0 ms，也未达到 500 ms 目标。另一方面，Stage 6 在干净源码和锁定环境上完成 600.094 s 的合成 PCM 真实 HTTP/WebSocket 持续运行，1942 个五探针整轮全部成功且零错误，证明工程链路具有可复现性，但该证据不等价于浏览器麦克风或真实乐器验收。

研究结果说明，基于传统音频特征的轻量级方案能够构成可解释、可测试的浏览器乐器辅助闭环，并在受控稳态和弦上取得较好结果；但钢琴切片鲁棒性、跨演奏者和弦泛化、稳定决策延迟与真实设备端到端表现仍是决定实用性的主要瓶颈。本文因此不仅给出系统实现，还保留失败样本、数据隔离、复现命令和证据边界，为后续改进提供可检验基线。

关键词：音高检测；YIN；色度特征；和弦识别；WebSocket；时间稳定化；乐器练习

## Abstract

SmartTuner is a lightweight browser-based instrument assistant for guitar tuning, piano single-note recognition, major/minor triad recognition, and chord practice. The browser captures mono Float32 PCM, streams it to a FastAPI backend through WebSocket, and applies YIN pitch detection, note/cents conversion, STFT power spectra, chroma features, template matching, rejection, and temporal stabilization. The system supports four guitar tunings including custom targets, all 88 piano keys from A0 to C8, 24 major/minor triads, and three local practice presets with scoring and versioned history.

Evidence is reported in separate layers. The locked offline CQT evaluator achieved a Macro-F1 of 0.9650 on 144 steady clips from a single-player isolated guitar dataset, but only 0.6102 on a 973-clip performer-isolated GuitarSet test split. Product YIN achieved 0.4848 accuracy and 11.30-cent mean absolute error on correctly classified notes over 33 fixed Iowa piano clips. The best backend time to the first stable product STFT decision had a P95 of 656.0 ms. A 600.094-second synthetic-PCM network soak completed 1942 out of 1942 five-probe cycles with zero errors, but it does not constitute browser, microphone, or real-instrument evidence. These results show that an interpretable traditional-audio pipeline can form a reproducible learning loop, while cross-domain generalization, piano robustness, and end-to-end latency remain open problems.

Keywords: pitch detection; YIN; chroma; chord recognition; WebSocket; temporal stabilization

## 第 1 章 绪论

### 1.1 研究背景

乐器初学者常见的困难不是缺少理论说明，而是练习当下无法快速判断“音是否准确”“当前弹了什么”“和弦是否稳定”“这一轮练习哪里反复出错”。传统调音器通常只解决单音调弦，复杂音乐识别系统又往往依赖较大模型、专用客户端或云端服务。浏览器具有免安装、跨平台和天然可视化的优势，因此本文选择在普通计算机与消费级麦克风条件下研究一条轻量级、可解释的实时音频分析路线。

### 1.2 研究问题

本文研究问题是：基于 YIN、时频特征、色度特征和时间稳定化的轻量级音频分析方案，能否在普通浏览器、消费级麦克风和常见计算机环境下，为吉他和钢琴学习者提供具有可接受准确率、稳定性和实时性的调音、单音识别及基础和弦练习反馈？

“能否”不能只由页面存在或单元测试通过回答。本文将它拆为四个可检验维度：功能闭环是否完整；公开样本上的准确率与泛化是否达标；稳定化在减少抖动时是否带来可接受延迟；系统是否能在锁定环境和真实网络协议下持续运行。真实浏览器与真实乐器则使用单独的人工验收表，不由自动结果替代。

### 1.3 主要工作

本文完成以下工作：

1. 构建浏览器麦克风、Float32 PCM、WebSocket、音频分析和 Vue/Pinia 反馈组成的实时系统；
2. 实现标准、Drop D、Open G 和自定义调弦下的吉他检测、目标弦匹配与状态滞回；
3. 实现 MIDI 21–108 的钢琴单音识别和 88 键可视化，并明确不把多音输入当作钢琴和弦识别成功；
4. 实现 24 类大小三和弦的 STFT 色度模板分类、候选解释、拒识和 5 窗 3 票稳定化；
5. 实现三组和弦练习、稳定命中、超时/跳过、评分、建议和版本化本地历史；
6. 建立来源隔离、manifest 校验、结果发布、混淆矩阵、失败样本、噪声/窗口/hop/稳定化实验；
7. 建立 Python 3.11 精确锁、前后端测试、覆盖率、资源预算和 600 秒合成网络系统门禁。

### 1.4 论文结构

第 2 章分析需求与证据分层；第 3 章说明系统架构；第 4 章说明核心算法；第 5 章说明四类产品功能的实现；第 6 章介绍实验设计；第 7 章呈现结果与误差；第 8 章说明工程质量；第 9 章总结局限与后续工作。

## 第 2 章 需求分析与验收方法

### 2.1 用户与使用场景

目标用户是使用吉他或钢琴进行基础练习的学习者。主要场景包括：演奏前校准吉他空弦；确认钢琴单键音名、MIDI 和音分；观察基础大小三和弦；按顺序练习常见和弦转换；复盘完成率、错误和用时。系统不以自动扒谱、多乐器分离、任意复杂和弦或用户云账号为最低范围。

### 2.2 功能需求

吉他模式需要给出当前频率、音名、目标弦、目标频率、音分与偏高/偏低/准确/波动/静音状态，并在停止后释放麦克风、音频上下文和连接。钢琴模式需要覆盖 A0–C8，稳定结果才更新主界面和键盘高亮。和弦模式需要输出根音、性质、标签、置信启发值、候选排序、稳定票数和拒识原因。练习模式至少提供三组预设，必须包括 C→G→Am→F，并保存成绩与历史。

### 2.3 非功能需求

系统需可从零安装、依赖可锁定、关键算法和接口可测试、前端类型与构建可验证；后端连续运行不少于 10 分钟时不应出现明显泄漏。音频和设备信息不写入练习历史。错误必须可见，用户主动停止后不能自动重连。公开数据的开发与测试需隔离，同一录音或演奏者不应跨集合泄漏。

### 2.4 证据分层

本文采用五层证据：L1 为静态实现；L2 为单元/组件测试；L3 为合成 PCM 经真实 HTTP/WebSocket 的运行证据；L4 为公开真实录音离线评测；L5 为真实浏览器、麦克风和乐器的人工验收。低层可以定位工程问题，但不能自动替代高层。例如 600 秒 L3 持续运行不能推出 Chrome/Edge 麦克风稳定；一次 B5 外放截图显示“音高波动”，也不能推出钢琴完整准确率达标。

详细需求见 [SYSTEM_REQUIREMENTS.md](SYSTEM_REQUIREMENTS.md)。

## 第 3 章 系统总体设计

### 3.1 架构

SmartTuner 采用前后端分离架构。Vue 3 页面通过浏览器媒体接口取得输入流，AudioContext 产生真实采样率，AudioWorkletProcessor 聚合单声道 Float32 数据；客户端复制缓冲区，使用共享 little-endian 编码器并通过三个独立 WebSocket 客户端传输。FastAPI 为每个连接建立独立缓冲区、识别器和稳定器，CPU 分析放入工作线程，结果以 JSON 返回并由 Pinia 管理。REST 接口用于单次独立窗口诊断，WebSocket 用于带时间状态的实时交互。

```mermaid
flowchart LR
  A[浏览器麦克风] --> B[单声道 Float32 PCM]
  B --> C{模式}
  C -->|吉他| D[YIN + 目标弦匹配]
  C -->|钢琴| E[YIN + A0-C8 约束]
  C -->|和弦| F[STFT 功率谱 + 色度模板]
  D --> G[单音稳定器与滞回]
  E --> H[音符稳定器]
  F --> I[5 窗投票与拒识]
  G --> J[Vue/Pinia 页面]
  H --> J
  I --> J
  I --> K[练习状态机]
  K --> L[评分、建议、localStorage]
```

### 3.2 数据与状态边界

原始音频只在内存中按窗口处理，不写入练习历史。调弦目标只参与基频检测后的目标匹配，避免 Drop D 等配置改变检测本身。每条 WebSocket 连接持有独立稳定器，断开即丢弃状态。练习采用单调时钟决定倒计时、命中、反馈和超时，墙钟只用于历史展示。页面使用生命周期版本与对象身份过滤旧授权、旧 WebSocket 回调和重复启动造成的迟到事件。

### 3.3 可解释性设计

单音结果保留频率、MIDI、标准频率与 cents；和弦结果保留相似度、候选分差、和弦音能量比例、候选列表与拒识原因。稳定器同时返回信号状态、票数、是否清屏，使“原始候选”“稳定展示”“识别正确”三个概念不被混淆。详细架构见 [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md)。

## 第 4 章 核心算法

### 4.1 预处理与静音门限

系统先检查原始 PCM 的 RMS，再执行必要的归一化。静音判定必须发生在归一化前，否则极弱噪声也可能被放大成看似有效的信号。滑动缓冲区按实际采样率选择分析窗口，钢琴低音至少覆盖约七个 A0 周期，吉他覆盖检测下限约四个周期，避免高采样率下固定 2048 点导致低音周期不足。

### 4.2 YIN 音高检测与音分

YIN 通过差分函数和累积均值归一化差分寻找周期候选，频率由采样率除以周期得到。检测到频率后，MIDI 估计为

\[
m = 69 + 12\log_2(f/440)
\]

并取最近整数确定音名与标准频率。相对于目标频率的音分误差为

\[
c = 1200\log_2(f/f_t)
\]

正值表示偏高，负值表示偏低。吉他模式再在当前调弦的有序目标音集合中选择最近目标弦；钢琴模式则拒绝 MIDI 21–108 以外结果。

### 4.3 色度模板和弦识别

产品和弦识别对采样率感知窗口计算 STFT 与功率谱，把频率映射到 12 个音级并归一化为色度向量。每个大三和弦模板在根音、大三度、纯五度位置置权，小三和弦则使用小三度。分类器计算观察色度与 24 个模板的余弦相似度，并结合第一候选相似度、与第二候选分差、和弦音能量比例执行显式拒识。这里的 confidence 是启发式分数，不是校准概率。

离线公开数据评测使用锁定的 36 bins/octave CQT 稳态片段分类器，它与产品 STFT 共享 24 类标签和评测框架，但不是同一个实时特征提取器，因此两类数字必须分开报告。

### 4.4 时间稳定化

吉他与钢琴通过最近结果的中值、票数、滞回和静音防抖抑制抖动。和弦稳定器保留最近 5 窗，至少 3 票且通过置信门限才输出 stable；短拒识可暂时保留已有显示，持续拒识或静音才清屏。稳定化降低可见标签变化率，却不能证明标签正确，并会增加首次稳定结果等待时间。

算法细节、参数和调试入口见 [ALGORITHM_DESIGN.md](ALGORITHM_DESIGN.md)。

## 第 5 章 功能实现

### 5.1 吉他实时调音

前端把 Standard、Drop D、Open G 或自定义的有序目标音作为查询参数发送。后端仍先独立检测当前频率，再匹配最邻近目标，计算 cents 和 IN_TUNE/SHARP/FLAT。WebSocket 使用 1024-sample hop，并返回 stable、unstable 或 silence。页面停止时先使生命周期失效，再关闭 socket、音频节点和媒体轨道，防止主动停止触发自动重连。

### 5.2 钢琴 88 键单音识别

钢琴识别器复用预处理与 YIN，但使用更长的低频窗口并限制 MIDI 范围。NoteStabilizer 只把稳定单音提交给主界面；PianoKeyboard 根据 MIDI 21–108 构造 52 个白键和 36 个黑键，并以 MIDI 而非字符串位置高亮。界面明确提示：同时输入多个键时，单音算法可能返回其中一个主频，这不表示和弦识别成功。

### 5.3 基础和弦识别

REST `/api/chord/analyze` 对每个请求保持无状态，用于检查一个窗口；`/ws/chord` 在相同解释字段上叠加连接级稳定器。和弦端点会把任意消息按 1024 样本 hop 切分，较大浏览器分包不会吞掉跨过的分析窗口。非二进制、非 4 字节对齐或 NaN/Infinity PCM 返回显式错误。前端以运行时守卫验证 JSON 后才写入 store。

### 5.4 和弦练习闭环

三组预设是 C→G→Am→F、G→C→D→G 和 Am→Dm→E→Am。连接成功后开始 3 秒倒计时；每个目标需要至少 3 个 stable 正确事件、持续至少 500 ms，相邻正确事件间隔不得超过 1500 ms。每个目标 15 秒超时，完成后显示 700 ms 反馈。稳定错误标签按连续错误段计一次，不稳定和静音只打断保持，不直接算错。

评分由 60% 完成率与 40% 准确率组成。历史使用 `smarttuner.practice.history.v1` 版本化保存，最多 50 条，不保存音频或设备信息；损坏或未知版本不会覆盖原值。实现逻辑和从零调试顺序见 [../IMPLEMENTATION_GUIDE.md](../IMPLEMENTATION_GUIDE.md)。

## 第 6 章 实验设计

### 6.1 数据与切分

钢琴实验使用 University of Iowa MIS Piano 固定 33 条样本，包含 pp、mf、ff 各 11 条，低/中/高音区为 9/12/12。和弦开发和跨演奏者测试使用 GuitarSet v1.1.0，演奏者 00–01 的 543 条为 development，02–05 的 973 条为 test。Isolated Guitar Chords 只取固定提交中 Test 集的 24×6=144 条，由于来源为单演奏者、单吉他，结果不能外推。

### 6.2 实验项目

实验覆盖钢琴准确率和音分误差、24 类和弦与混淆矩阵、白噪声、CQT 窗长、产品 STFT hop 与首次稳定延迟、稳定化前后抖动、合成与真实片段差异、失败样本分析。所有结果由 manifest、预测 CSV、summary JSON 和图表共同固定，汇总器会从原始预测重新计算指标。

### 6.3 指标

钢琴使用 accuracy、coverage 和只对音名正确样本计算的 cents MAE。和弦使用 Macro-F1、accuracy、coverage、major/minor accuracy、逐类指标和混淆矩阵。实时实验使用后端内存中稳态片段起算到首次 stable 的 P95；它不包含麦克风采集、网络和 UI paint。系统持续运行记录成功轮次、探针、分层时间、PCM 流量与暖机后 RSS 最大采样值。

## 第 7 章 实验结果与分析

### 7.1 钢琴结果

Iowa 33 条样本 accuracy 为 0.4848，coverage 为 0.6970，正确样本 cents MAE 为 11.30。高音区 accuracy 0.3333、MAE 19.71 cents。结果未达到 95% 与 10 cents。失败主要与固定切片中的前导静音不一致、弱音门限、YIN 次谐波和高音偏调有关。对这 33 条做后验移动切片只能用于诊断，不能覆盖首次固定分数；下一轮应把它们降为开发集，并在未查看的新钢琴录音上复测。

### 7.2 和弦结果

GuitarSet development Macro-F1 为 0.7592。锁定参数后，跨演奏者 test Macro-F1 为 0.6102，未达到 0.75；minor 类、连续伴奏、开放弦与不同演奏者域差异是主要问题。Isolated 外部 test Macro-F1 为 0.9650，major/minor accuracy 为 0.9722/0.9583，通过最低指标，但仅说明单演奏者稳态片段条件下表现较好。将 0.9650 单独写成“系统和弦准确率”会掩盖跨域失败。

### 7.3 噪声、窗口与稳定化

Isolated 片段加确定性白噪声时，从 clean 到 10 dB 的 Macro-F1 均为 0.9650，0 dB 降至 0.9174；该结论只适用于稳态片段和加性白噪声。CQT 384/512/768 ms 的 Macro-F1 为 0.9577/0.9650/0.9650。产品 STFT hop 512/1024/2048 的 Macro-F1 为 0.7808/0.7505/0.6941，首次 stable P95 为 694.4/656.0/755.2 ms。hop 1024 的可见标签变化率由 0.0441 降至 0.00351，说明稳定器显著减抖，但延迟目标仍失败。

### 7.4 合成与真实差异

24 条确定性合成三和弦的 CQT/STFT Macro-F1 均为 1.0，Isolated 真实稳态 CQT 为 0.9650，GuitarSet 跨演奏者为 0.6102。合成信号音高、包络和噪声过于规则，只适合验证管线，不适合代表真实准确率。

## 第 8 章 工程验证

锁定环境为 Windows 11 x64、CPython 3.11.15、Node 22.16.0 和 npm 10.9.2。正式 Stage 6 门禁结果为：后端 618 passed、2 个既有短夹具警告；前端 136 passed；Statements/Branches/Functions/Lines 覆盖率为 87.15%/81.77%/87.38%/88.95%；npm audit 为 0；类型、生产构建和 12 个资源预算通过。

正式持续运行在干净 revision `dd2e6f3` 上执行 600.094 s，1942/1942 个五探针整轮成功、9710 个稳定响应、零错误。完整整轮 P50/P95/max 为 62/78/109 ms；暖机后单 Uvicorn 主进程 RSS 最大采样增长约 11.79 MiB。这里的 78 ms 是五条合成探针巡检整轮耗时，不是浏览器端到端稳定显示延迟；RSS 也只是计划采样最大值而非瞬时峰值。

## 第 9 章 局限性、结论与展望

### 9.1 局限性

第一，YIN 缺少 voiced probability 和显式多候选建模，对弱音、短音、次谐波与多音输入不够鲁棒。第二，和弦模板对调弦偏移、转位、残响、音色和跨演奏者域差异适应不足，confidence 也不是校准概率。第三，5 窗 3 票稳定化降低抖动但增加等待时间。第四，AudioWorklet 已在集成分支实现，但同源静态资源、CSP、权限回滚和跨浏览器行为仍未完成实机验收；运行时 schema、共享 PCM 解码和固定 hop 语义已补齐，仍需用浏览器采集到 UI paint 的统一时间戳复测。第五，真实 Chrome/Edge、20 次启停、真实设备 10 分钟、真实吉他/钢琴/和弦和 UI paint 时间戳仍需最终集中人工验收。

### 9.2 结论

SmartTuner 已形成从浏览器采集到反馈、练习、评测和系统门禁的完整可解释工程闭环。研究问题的答案不是简单的“是”：该方案在受控稳态和弦与合成网络工程链路上表现良好，能够支撑可复现演示；但公开钢琴准确率、跨演奏者和弦泛化和 500 ms 稳定决策目标尚未达到，真实设备效果也不能由自动证据代替。因此当前系统更适合作为可验证的毕业设计原型和后续研究基线，而不是已经达到普适产品质量的结论。

### 9.3 后续工作

后续优先级应为：建立未查看的多钢琴、多设备单音集并改进切片/voicing；在新的演奏者 holdout 上比较偏调补偿、归一化和传统分类器；将稳定判断从固定票数改为置信时序模型；完成 AudioWorklet 的 Chrome/Edge 部署验收并记录浏览器采集、网络、算法和 UI paint 的统一时间戳；最后再考虑扩展七和弦或轻量神经网络。

## 参考资料与证据入口

1. Mauch, M. et al. GuitarSet v1.1.0，固定 DOI 与仓库记录见 `Backend/scripts/fetch_guitarset.py`。
2. University of Iowa Musical Instrument Samples Piano，来源与许可文字见 `Backend/scripts/fetch_iowa_piano.py` 及 Stage 4 报告；公开发布前应复核原始授权页。
3. Isolated Guitar Chords，固定提交与 CC BY 4.0 记录见数据集 README 和准备脚本。
4. Stage 4 实验机器真值：[STAGE4_REPORT.md](../experiments/stage4/STAGE4_REPORT.md) 及其 `raw/*.json`、CSV、PNG。
5. Stage 6 正式证据：[2026-08-12-stage6-system-soak-v2.json](../acceptance/evidence/2026-08-12-stage6-system-soak-v2.json)。
6. 跨浏览器与实机人工协议：[STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md](../acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md)。

