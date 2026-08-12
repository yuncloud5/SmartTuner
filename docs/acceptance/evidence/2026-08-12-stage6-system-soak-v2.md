# Stage 6 系统持续运行证据

- 状态：**PASS**
- Run ID：`d3feb72073384d4b9cd9df5247ee90f5`
- 证据等级：`L3_SYNTHETIC_NETWORK`
- 源码版本：`dd2e6f3dcfb75accd0526ae98dafff7ad0266178`；dirty=`False`
- 请求时长：`600.000 s`
- 实际计时时长：`600.094 s`
- 成功轮次：`1942 / 1942`
- 稳定响应数：`9710`
- 完整五探针轮次 P95：`78.0 ms`
- 连接/PCM 帧/分析窗口：`9710` / `36898` / `29130`
- PCM 样本/字节：`75567104` / `302268416`
- 后端 RSS 起点/终点/最大采样值：`202018816` / `214384640` / `214384640` bytes
- RSS 终点/最大采样增长：`12365824` / `12365824` bytes

## 分层耗时

- `guitar-standard-d2`：算法 P95 `1.178 ms`；send-start→response P95 `2.502 ms`；connected→stable P95 `7.618 ms`
- `guitar-drop-d-d2`：算法 P95 `1.226 ms`；send-start→response P95 `2.496 ms`；connected→stable P95 `7.632 ms`
- `piano-a0`：算法 P95 `1.189 ms`；send-start→response P95 `2.298 ms`；connected→stable P95 `6.869 ms`
- `piano-a4`：算法 P95 `1.14 ms`；send-start→response P95 `1.776 ms`；connected→stable P95 `5.17 ms`
- `chord-c-major`：算法 P95 `2.743 ms`；send-start→response P95 `5.951 ms`；connected→stable P95 `10.891 ms`

## 错误

- 无

## 证据边界

该结果只覆盖运行中的 HTTP/WebSocket 与合成 PCM。算法耗时来自服务端识别器；client send-start→response 仍混合了发送、服务端排队/计算和网络，不能称作纯 RTT；connected→stable 还包含 PCM 累积和稳定投票。它不覆盖浏览器 UI paint、麦克风/扬声器、真实乐器、人工听感或 Chrome/Edge 人工验收。
