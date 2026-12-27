# SmartTuner 集成实施记录（2026-09-12）

## 1. 本轮目标

本轮在没有真实吉他、钢琴等乐器的条件下继续推进软件工程工作，重点是：

1. 在独立集成分支中接入阶段分支已经形成的和弦、练习、评测和自动验收能力。
2. 修复集成后发现的 Stage 6 PowerShell 生命周期门禁环境探测问题。
3. 同步记录本轮实现的功能、调用链、协议边界、验证命令和未覆盖范围。
4. 暂不执行真实乐器验收；真实乐器、真实麦克风声学效果和 Chrome/Edge 实机观察继续标记为 `PENDING`。

本轮不把合成 PCM、公开录音回放或单元测试写成真实乐器通过证据。

## 2. 分支与集成边界

| 项目 | 本轮状态 |
| --- | --- |
| 稳定基线 | `main @ 1097a9b` |
| 阶段来源 | `codex/stage6-system-acceptance @ 40b93ac` |
| 本轮工作分支 | `codex/integration-stage6` |
| 工作树 | `D:\SmartTuner\.worktrees\integration-stage6` |
| main 是否直接修改 | 否 |
| 真实乐器是否检验 | 否，`PENDING` |

阶段分支采用保留历史的方式合入集成分支。合入内容包括：

- 24 类大/小三和弦识别；
- 和弦实时 WebSocket、稳定化和 `/chord` 页面；
- `/practice` 和弦练习、评分、建议和本地历史；
- manifest、评估器、指标、混淆矩阵和结果发布工具；
- 虚拟输入验收工具和 Stage 6 系统门禁；
- 分层 Python 依赖和前端 Vitest 测试配置。

## 3. 已实现功能与实现方式

### 3.1 吉他与钢琴单音链

实时输入路径为：

```text
MicrophoneCapture.start()
  → AudioContext.sampleRate
  → 单声道 Float32Array
  → AudioWorkletNode（固定帧聚合）
  → WebSocket.sendAudio()
  → _bytes_to_float32()
  → AudioBuffer.write()/read_window()
  → RealTimeTuner.process() 或 PianoRecognizer.process()
  → PitchDetector.detect()
  → frequency_to_note()
  → TuningEngine.analyze() 或钢琴范围约束
  → ResultStabilizer.push() 或 NoteStabilizer.push()
  → JSON
  → TypeScript 运行时守卫
  → Pinia Store
  → Vue 页面
```

单音预处理顺序固定为：

```text
原始 RMS 判断
  → 去除 DC 偏移
  → 峰值归一化
  → YIN 基频检测
  → 音符/MIDI/音分换算
```

原始 RMS 必须在归一化之前计算，避免把很弱的环境噪声放大为伪有效音高。

### 3.2 和弦识别

和弦不复用单音 YIN，而使用复音特征链：

```text
ChordRecognizer.process()
  → StftChromaExtractor.extract()
  → Hann STFT 功率谱
  → 12 维 Chroma
  → ChordTemplateClassifier.classify()
  → 24 个大/小三和弦模板余弦相似度排序
  → 相似度、margin、和弦音比例和拒识规则
  → ChordStabilizer.push()
  → chord_result_payload()/chord_stabilization_payload()
```

实时和弦使用每连接独立的稳定器，短暂拒识保留旧结果，持续拒识或静音才清屏。

### 3.3 和弦练习

练习规则集中在纯 TypeScript 状态机中：

- `createPracticeSession()` 创建会话；
- `tickPracticeSession()` 处理倒计时、反馈和超时；
- `applyPracticeRecognition()` 处理正确、错误和稳定命中；
- `skipCurrentChord()` 处理用户跳过；
- `calculatePracticeMetrics()` 计算完成率、准确率和得分；
- `buildPracticeSuggestions()` 生成可解释建议；
- `createPracticeHistoryRepository()` 负责版本化本地历史。

Vue 页面只负责界面、定时器和 WebSocket 生命周期，不复制练习规则。

### 3.4 评测设施

评测链使用固定 manifest 和来源元数据：

```text
load_manifest_snapshot()
  → verified_audio_set_identity()
  → EvaluatorRegistry.create()
  → PianoEvaluator/ChordEvaluator.predict()
  → evaluate_manifest()
  → classification_metrics()
  → predictions/summary/confusion matrix
  → load_validated_result()
  → staged_output_directory()
```

产品实时和弦使用 STFT；离线研究可以使用 CQT，但两者的指标和结论必须分开记录。

### 3.5 浏览器采集与 AudioWorklet

浏览器采集由 `MicrophoneCapture.start()` 负责，调用链为：

```text
navigator.mediaDevices.getUserMedia()
  → new AudioContext()
  → AudioContext.resume()
  → AudioWorklet.addModule('/audio/microphone-processor.js')
  → new AudioWorkletNode(..., { processorOptions: { bufferSize } })
  → AudioWorkletProcessor.process()
  → MessagePort.postMessage(Float32Array)
  → MicrophoneCapture.onmessage
  → WebSocket 客户端 sendAudio()
```

Worklet 接收浏览器的底层 render quantum，再在 `AudioWorkletProcessor.process()` 内聚合为
`bufferSize`（默认 `2048`）的单声道 Float32 帧，通过 transferable `ArrayBuffer` 发送到
主线程；主线程再次复制后交给 WebSocket，避免调用方持有可变的 Worklet 缓冲。采集链通过
零增益 `GainNode` 接到 `AudioContext.destination`，只维持处理图运行，不回放麦克风声音。

采集边界如下：

- 必须具备 `AudioWorklet` 和 `AudioWorkletNode`；不再回退到已废弃的 `ScriptProcessorNode`；
- Worklet 脚本作为 `Frontend/public/audio/microphone-processor.js` 静态资源发布，使用
  `import.meta.env.BASE_URL` 生成 URL，避免被 Vite 内联为 `data:` URL；
- `bufferSize` 必须为正整数，否则 Worklet 使用 `2048`；发送给后端的帧仍需满足 Float32
  little-endian PCM 协议；
- `stop()` 必须清除 `MessagePort.onmessage`、断开节点、停止所有轨道并关闭 AudioContext；
- 浏览器不支持 AudioWorklet 或 Worklet 资源加载失败时，启动失败会回滚全部已获取资源并向页面
  抛出明确错误；这属于浏览器能力边界，不等于真实麦克风声学验收。

## 4. 音频与响应协议边界

### 4.1 音频输入

- 单声道；
- `Float32`；
- little-endian；
- WebSocket 二进制帧；
- `sample_rate` 取浏览器真实 `AudioContext.sampleRate`；
- 二进制长度不是 4 的整数倍时必须拒绝或明确报错；
- 非有限 Float32 必须拒绝；
- 每条连接拥有独立缓冲区和稳定器；
- 大分包必须按固定 hop 语义处理，不能静默丢弃窗口。

### 4.2 结果状态

统一区分：

- `stable`：时间上稳定，不代表音乐内容一定正确；
- `unstable`：有候选，但未达到显示稳定条件；
- `silence`：静音、持续拒识或清除状态；
- `silence: false`：成功检测结果；
- `silence: true`：静音响应；
- `clear_display`：是否清除旧的稳定显示。

前端必须使用 `response.silence === true` 判断静音，不能只判断响应是否含有 `silence` 字段。

### 4.3 真实设备边界

本轮只验证代码、合成输入、本机 HTTP/WebSocket 和自动化页面行为，不验证：

- 真实乐器的泛音、非谐性和起音瞬态；
- 麦克风频响、AGC、回声消除和房间混响；
- 真实浏览器麦克风权限后的端到端声学效果；
- Chrome/Edge 实机准确率和用户感知延迟。

这些内容必须保留为 `PENDING`，不能通过自动化结果推断。

## 5. 本轮实际修复

### Stage 6 生命周期门禁的 Python 探测

原问题：

- `scripts/run_stage6_gate.ps1` 只查找项目 `.venv`；
- 当前生命周期回归测试环境使用可用的系统 Python；
- 脚本在启动服务前直接报 `No project Python found`；
- 因此进程启动、健康检查和清理逻辑没有被测试到。

修复方式：

- `-LifecycleOnly` 模式在没有项目 `.venv` 时允许回退到系统 Python；
- 完整 Stage 6 门禁仍然要求项目 Python 3.11 和精确开发锁；
- 非 3.11 的系统 Python 只能用于生命周期回归，不能被写成完整门禁通过；
- 保留原有 PID、创建时间、可执行文件、命令行和端口所有者校验。

这样既能在当前环境验证进程生命周期，又不会放宽正式依赖门禁。

### WebSocket 协议收敛

随后继续补齐三条实时 WebSocket 的共同边界：

- 新增 `Backend/app/audio/pcm.py` 的 `decode_float32_frame()`，统一 little-endian、4 字节对齐、有限值和拷贝规则；
- 吉他保留仅供旧诊断客户端使用的显式 JSON fallback，钢琴和和弦只接受二进制 PCM；
- 吉他、钢琴和和弦都按 1024-sample hop 拆分任意大小的输入帧，避免大分包跨过多个 hop 时丢掉分析窗口；
- 新增前端 `isWebSocketResponse()` 和 `isPianoWebSocketResponse()`，使无效 JSON 不会直接进入 Pinia；
- 新增共享 PCM、跨 hop、NaN/Infinity、吉他/钢琴 malformed JSON 的回归测试。

协议边界的直接验证属于软件链路证据，不等于浏览器麦克风或真实乐器声学验证。

### AudioWorklet 迁移

将 `Frontend/src/audio/microphone.ts` 从 `ScriptProcessorNode` 迁移到
`AudioWorkletNode`，并在 `Frontend/src/audio/microphone.test.ts` 覆盖模块加载、固定帧消息、
帧复制、重复停止和 Worklet 加载失败清理。生产构建还确认
`dist/audio/microphone-processor.js` 会作为独立静态资源输出。

## 6. 本轮验证结果

以下结果均为本轮在 `codex/integration-stage6` 工作树中重新执行的结果：

| 验证范围 | 命令 | 结果 | 证据边界 |
| --- | --- | --- | --- |
| 后端完整回归 | `$env:PYTHONPATH='.'; python -m pytest -q` | `627 passed, 6 warnings` | 不等于真实设备验收 |
| Stage 6 生命周期回归 | `$env:PYTHONPATH='.'; python -m pytest -q tests/test_stage6_gate_lifecycle.py` | `7 passed` | 主要验证进程启动、端口、失败保留和清理 |
| 前端测试 | `npm test` | 17 个文件、143 项通过 | jsdom/模拟边界 |
| 前端覆盖率 | `npm run test:coverage` | Statements 87.35%、Branches 82.59%、Functions 88.03%、Lines 89.07% | 不代表声学正确率 |
| 前端构建与资源预算 | `npm run build` | 类型检查、Vite 构建、12 个资源预算和独立 Worklet 静态资源全部通过 | 不代表浏览器麦克风通过 |
| npm 审计 | `npm audit --audit-level=low` | 退出码 1，3 个 moderate，当前无修复 | 需要后续依赖治理 |

后端警告主要来自 Starlette/httpx 兼容提示、Paramiko 加密算法弃用提示和短测试夹具的 librosa `n_fft` 警告；它们不影响本轮测试退出码，但应在依赖和测试夹具治理中单独处理。

## 7. 后续实施顺序

1. 保持当前集成分支，通过代码审查确认阶段分支内容没有误带入原始音频或隐私数据。
2. 建立浏览器采集时间戳、服务端分析时间和 UI 状态更新时间的延迟指标。
3. 继续用公开数据和合成输入改善钢琴准确率、和弦跨演奏者泛化和稳定延迟。
4. 完成集成分支的正式 Python 3.11 锁环境门禁。
5. 真实乐器和实机验收在具备设备后单独执行，不作为本轮软件推进的完成条件。

## 8. 维护规则

以后每完成一个功能，至少同步记录：

- 功能名称和用户可见行为；
- 后端/前端入口文件；
- 关键函数调用链；
- 输入、输出和错误协议；
- 静音、拒识、稳定性和采样率边界；
- 自动化验证命令和结果；
- 公开数据或虚拟输入证据；
- 未完成的真实设备边界。
