# SmartTuner REST 与 WebSocket 接口

## 1. 通用约定

- 后端默认地址：`http://127.0.0.1:8000`；WebSocket 为 `ws://127.0.0.1:8000`。
- 音频统一为单声道 Float32 little-endian PCM。REST 使用 JSON 数字列表；WebSocket 使用二进制。
- `sample_rate` 必须等于浏览器 AudioContext 的实际采样率。实时路径不重采样。
- REST 表示单次独立分析；WebSocket 结果可包含稳定化状态。stable 仍不等于 correct。
- 无效输入通常返回 HTTP 422 或 WebSocket `{"error":"..."}`；服务端异常会关闭实时连接。

## 2. 健康与根路由

### `GET /`

返回应用名称、版本或路由说明，用于确认 FastAPI 应用可访问。

### `GET /api/tuning/health`

```json
{"status":"ok","version":"0.1.0"}
```

该路由只证明路由可响应，不证明识别器、音频设备或依赖均健康。

## 3. 吉他调音

### `POST /api/tuning/analyze`

请求：

```json
{
  "audio": [0.0, 0.01, -0.02],
  "sample_rate": 16000,
  "target_notes": ["E4", "B3", "G3", "D3", "A2", "E2"]
}
```

`target_notes` 可省略，默认 Standard。响应：

```json
{
  "frequency": 110.1,
  "note": "A2",
  "target_note": "A2",
  "target_frequency": 110.0,
  "cents_error": 1.57,
  "status": "IN_TUNE",
  "string_index": 5,
  "midi_note": 45
}
```

静音、信号过弱、目标配置错误或无有效音高返回 422。

### `WS /ws/tuner?sample_rate=16000&target_notes=<JSON>`

客户端持续发送二进制 PCM。稳定/波动结果：

```json
{
  "silence": false,
  "signal_state": "stable",
  "stability": "stable",
  "sample_count": 3,
  "frequency": 110.1,
  "note": "A2",
  "target_note": "A2",
  "target_frequency": 110.0,
  "cents_error": 1.57,
  "status": "IN_TUNE",
  "string_index": 5,
  "midi_note": 45,
  "analysis_time_ms": 1.2
}
```

静音响应只保证包含 `silence=true`、`signal_state`、`clear_display` 与算法耗时。

## 4. 钢琴单音

### `POST /api/piano/analyze`

请求字段为 `audio` 与 `sample_rate`。响应：

```json
{
  "frequency": 440.0,
  "note": "A4",
  "midi_note": 69,
  "target_frequency": 440.0,
  "cents_error": 0.0
}
```

未检测到 A0–C8 范围内有效单音返回 422。

### `WS /ws/piano?sample_rate=16000`

客户端发送二进制 PCM。非静音结果在 REST 字段基础上加入 `signal_state`、`stability`、`sample_count` 和 `analysis_time_ms`。仅 stable 结果适合更新主音名和琴键高亮。

## 5. 基础和弦

### `POST /api/chord/analyze`

请求：

```json
{"audio":[0.0,0.01,-0.02],"sample_rate":16000}
```

响应示意：

```json
{
  "recognized": true,
  "silence": false,
  "label": "C_major",
  "root": "C",
  "quality": "major",
  "confidence": 0.88,
  "similarity": 0.93,
  "margin": 0.21,
  "chord_tone_ratio": 0.81,
  "candidates": [
    {"label":"C_major","root":"C","quality":"major","similarity":0.93,"chord_tone_ratio":0.81}
  ],
  "rejection_reason": "",
  "analysis_window_size": 4096,
  "analysis_time_ms": 2.7
}
```

该端点无时间稳定语义。`recognized=true` 只代表该窗口通过启发式拒识。

### `WS /ws/chord?sample_rate=16000`

响应在上述字段上加入：

```json
{
  "signal_state": "stable",
  "stability": "stable",
  "sample_count": 3,
  "clear_display": false
}
```

和弦端点按 1024 样本 hop 消费任意大小分包；一个较大消息可产生多个响应。文本帧、非 4 字节对齐或非有限 PCM 返回 error。

## 6. 前端 origin 配置

前端可通过构建变量指定 HTTP/WS 后端 origin。生产 HTTPS 页面必须使用 WSS；localhost 开发 HTTP 可使用 WS。浏览器安全上下文和权限失败发生在请求到达后端之前，应先检查地址栏、权限和控制台。

## 7. 兼容与版本边界

当前没有公开 API 版本前缀。和弦客户端已有运行时 schema 守卫；吉他和钢琴客户端仍主要依赖 TypeScript 类型。新增字段宜保持向后兼容；删除、改名或改变 silence/stable 语义时必须同步后端契约测试、客户端 guard/store、页面测试和本文档。

