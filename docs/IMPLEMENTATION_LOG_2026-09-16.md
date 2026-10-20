# SmartTuner 续推进实施记录（2026-09-16）

## 1. 本轮目标与范围

本轮继续在 `codex/integration-stage6` 工作树推进，不直接修改 `main`。上一批集成已经
把和弦、练习、评测、AudioWorklet 和系统门禁接入工作树；本轮聚焦一个容易被忽略但会
影响跨平台协议可靠性的边界：前端三类 WebSocket 必须明确发送 little-endian Float32 PCM。

本轮仍不执行真实吉他、钢琴、和弦或 Chrome/Edge 麦克风验收。自动化结果只说明软件链路
和合成输入范围，真实设备结论继续保持 `PENDING`。

## 2. 问题定位：为什么不能直接发送 Float32Array 的底层字节

后端 `decode_float32_frame()` 明确使用 `<f4` little-endian 解码。吉他客户端原先使用
`DataView.setFloat32(..., true)`，但钢琴和和弦客户端直接发送 `Float32Array.buffer` 的
切片。后者通常在当前桌面浏览器上表现为 little-endian，却把协议保证交给了宿主机实现，
与接口文档的显式约束不一致。

同时，传入的音频经常是一个更大的 backing buffer 的子视图。如果直接发送整个
`audio.buffer`，前后多余样本会进入 WebSocket，破坏后端的 hop 计数和窗口边界。因此编码器
必须同时满足两个条件：

1. 逐样本以 little-endian 写入；
2. 只编码 `Float32Array` 当前 view 的 `byteLength`，不读取 view 外的 backing buffer。

## 3. 实现方法

新增 `Frontend/src/audio/pcm.ts`：

```text
encodeFloat32LittleEndian(audio)
  → 按 audio.length 遍历当前 view
  → DataView.setFloat32(offset, value, true)
  → 返回独立 ArrayBuffer
```

三类客户端统一调用该函数：

```text
MicrophoneCapture AudioWorklet 帧
  → TunerWebSocket / PianoWebSocket / ChordWebSocket.sendAudio()
  → encodeFloat32LittleEndian()
  → WebSocket 二进制帧
  → Backend decode_float32_frame()
  → 4 字节对齐、有限值检查、连接级 hop 分析
```

对应测试把一个 `[99, 1.25, -2.5, 77]` backing buffer 截成 `[1.25, -2.5]` 子视图，
再用 `DataView.getFloat32(..., true)` 读取网络帧，验证长度、范围和端序。三类客户端各自
保留发送测试，避免某一个客户端日后绕过共享编码器而没有回归信号。

## 4. 文档同步

本轮同步更新了：

- `README.md`：当前快照、共享 PCM 编码器、最新前端测试和覆盖率；
- `PROJECT_MANUAL.md`：实现方法、分支边界和 AudioWorklet 部署边界；
- `docs/IMPLEMENTATION_GUIDE.md`：三类 WebSocket 的分包、端序、响应守卫和麦克风调用链；
- `docs/TEST_AND_EVALUATION_REPORT.md`：本轮自动化证据及其边界；
- `docs/KNOWN_ISSUES_AND_FUTURE_WORK.md`：审计问题和真实设备未覆盖范围；
- `docs/thesis/SMARTTUNER_THESIS_DRAFT.md`、`docs/defense/DEFENSE_SCRIPT.md`：移除已过时的
  “仍使用 ScriptProcessorNode/协议尚未统一”表述，改为集成分支已实现但待实机验收；
- `PROJECT_PROGRESS.md`：保留历史快照，并在顶部追加本轮续推进记录。

## 5. 本轮验证

| 验证项 | 命令/结果 | 能证明的范围 |
| --- | --- | --- |
| 后端完整回归 | `PYTHONPATH=. python -m pytest -q`：`627 passed, 6 warnings` | 后端业务、API、评测和生命周期测试 |
| 前端测试 | `npm test -- --run`：18 个文件、146 项通过 | jsdom、模拟 WebSocket、客户端协议和页面状态 |
| 前端覆盖率 | `npm run test:coverage`：Statements 87.66%、Branches 82.42%、Functions 88.44%、Lines 89.31% | 生产源码的自动化覆盖，不是声学准确率 |
| 类型检查、构建、资源预算 | `npm run build`：通过，12 个资源预算通过 | 可编译、可打包、Worklet 静态资源可产出 |
| 真实运行服务门禁 | `pwsh -NoProfile -File .\scripts\run_stage6_gate.ps1 -LifecycleOnly -SoakDurationSeconds 3 -Port 18123`：`11/11` 轮、`0` 错误、退出码 `0` | 本机 Uvicorn/HTTP/WebSocket 合成 PCM 和进程清理；不是十分钟或实机证据 |
| 依赖审计 | `npm audit --audit-level=low`：3 个 moderate，退出码 `1`，暂无自动修复 | 测试依赖治理仍待单独处理 |
| 格式检查 | `git diff --check`：退出码 `0`；仅有 Git 的 LF/CRLF 提示 | 本轮差异没有 whitespace error |

后端警告仍主要来自 Starlette/httpx、Paramiko 加密算法弃用和短 librosa 夹具的 `n_fft`
提示。它们未造成测试失败，但不应被文档写成“无警告”。

## 6. 未覆盖边界与下一步

- AudioWorklet 在 Chrome/Edge 的同源资源、CSP、反向代理基路径、权限拒绝和 AudioContext
  生命周期仍需人工验收；
- 真实麦克风采样率、AGC、回声消除、房间混响、乐器泛音、UI paint 和用户感知延迟仍未测量；
- `npm audit` 的 Vitest 依赖问题不能用强制升级解决，需在独立变更中重新验证锁文件；
- 下一步优先建立“浏览器采集时间 → 服务端响应 → 页面更新/paint”的统一时间戳，再进行
  Chrome/Edge 和真实设备集中验收；不能把本轮 3 秒合成门禁写成真实设备通过。
