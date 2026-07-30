# SmartTuner

## 基于公开时序音频特征的智能乐器（吉他/钢琴）调音与和弦练习辅助系统

SmartTuner 是一个面向吉他与钢琴学习者的网页端音频分析系统。项目以时序音频信号为输入，提供实时音高检测、音符识别和吉他调音分析能力，并将逐步扩展为钢琴单音识别与和弦练习辅助系统。

当前项目的详细开发路线见 [PROJECT_PLAN.md](PROJECT_PLAN.md)。

## 当前进度

已完成：

- 后端音频预处理、静音判断与实时滑动缓冲区。
- 基于 YIN 的单音音高检测。
- 频率、MIDI 编号、音名和音分偏差的相互转换。
- 吉他标准调弦、Drop D、Open G 预设，以及逐根弦自定义目标音符。
- 单次音频分析 REST API 与实时调音 WebSocket API。
- Vue 前端调音页面、音符显示、音分仪表与连接状态展示。
- 浏览器麦克风采集、单声道 PCM 分帧与 WebSocket 实时音频发送。
- 用户主动停止后的连接清理、前后端调音状态字段统一与原始信号静音门限。
- 固定 hop 分析、同弦音分中值滤波、稳定性判定、调音状态滞回与静音防抖。
- 真实吉他与浏览器的人工验收已完成，本轮未发现阻塞问题。
- 钢琴 `A0` 至 `C8` 单音识别、稳定化实时 WebSocket 与 88 键可视化键盘。
- 后端核心测试：277 项通过（环境测试除外）。

尚待完成：

- 基于公开音频特征的和弦识别、练习任务与历史记录。

## 项目结构

```text
SmartTuner/
├── Backend/
│   ├── app/
│   │   ├── api/           # REST 与 WebSocket 接口
│   │   ├── audio/         # 音频采集辅助与预处理
│   │   ├── music/         # 频率、MIDI、音名转换
│   │   ├── pitch/         # 音高检测
│   │   ├── realtime/      # 实时缓冲与调音流程编排
│   │   ├── tuning/        # 吉他调弦判定引擎
│   │   └── main.py        # FastAPI 入口
│   ├── tests/             # 后端单元与接口测试
│   └── requirements.txt
├── Frontend/
│   └── src/
│       ├── api/           # HTTP / WebSocket 客户端
│       ├── components/    # 音符与音分仪表组件
│       ├── stores/        # Pinia 状态管理
│       └── views/         # 调音页面
├── dataset/               # 公开数据集或音频样本
├── experiments/           # 特征与算法实验
├── README.md
└── PROJECT_PLAN.md
```

## 技术栈

- 后端：Python 3.11、FastAPI、Uvicorn、NumPy、SciPy、librosa、sounddevice。
- 音频算法：YIN 音高检测、短时音频处理、频率—MIDI—音名映射、音分误差计算。
- 前端：Vue 3、TypeScript、Vite、Pinia、Element Plus。
- 通信：WebSocket 传输单声道 `float32 little-endian` PCM 音频流。

## 环境准备

建议使用 Python 3.11 和 Node.js 18 或更高版本。

### 后端依赖

在 `Backend` 目录执行：

```powershell
python -m pip install -r requirements.txt
```

如需使用 CUDA 版 PyTorch，请按 `Backend/requirements.txt` 中的官方安装说明安装与本机 CUDA 版本匹配的 PyTorch。当前 Windows 环境下完整测试可能因 PyTorch 的 CUDA 动态库加载失败而中断；这不影响已通过的核心业务测试。

### 前端依赖

在 `Frontend` 目录执行：

```powershell
npm install
```

## 启动方式

### 启动后端

```powershell
cd Backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

服务启动后可访问：

- API 根信息：`http://localhost:8000/`
- 接口文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/api/tuning/health`
- 实时调音：`ws://localhost:8000/ws/tuner`

### 启动前端

```powershell
cd Frontend
npm run dev
```

Vite 将输出本地访问地址。后端默认监听 `localhost:8000`。

> 使用调音功能时，浏览器会请求麦克风权限。请使用 HTTPS 或 `localhost` 页面，并确认后端服务已启动。

## API 概览

### 健康检查

`GET /api/tuning/health`

返回服务状态与版本号。

### 单次音频分析

`POST /api/tuning/analyze`

请求体示例：

```json
{
  "audio": [0.0, 0.12, -0.08],
  "sample_rate": 16000,
  "target_notes": ["E4", "B3", "G3", "D3", "A2", "D2"]
}
```

`target_notes` 可省略；省略时使用标准吉他调弦。传入时按目标序号排序，支持 `E2`、`C#4`、`Bb3` 等音名。

响应包含检测频率、音名、目标弦、目标频率、音分偏差、调音状态和 MIDI 编号。

### 实时调音

`WS /ws/tuner?sample_rate=16000&target_notes=["E4","B3","G3","D3","A2","D2"]`

- 客户端发送：单声道 `float32 little-endian` PCM 二进制数据。
- 服务端返回：调音 JSON 结果；无有效音高时返回 `{ "silence": true }`。
- 前端可选择标准吉他、Drop D、Open G，或逐根设置自定义目标音符；目标调弦只影响识别后的弦匹配，不会改变音频检测门限。

### 钢琴单音识别

`POST /api/piano/analyze`

- 请求体为 `audio`（单声道 PCM float 列表）与可选 `sample_rate`。
- 返回最近的 `A0` 至 `C8` 键名、MIDI 编号、频率和音分误差；静音、弱信号或范围外结果返回 `422`。

`WS /ws/piano?sample_rate=16000`

- 客户端发送：单声道 `float32 little-endian` PCM 二进制数据。
- 服务端返回：`signal_state` 为 `stable`、`unstable` 或 `silence`；仅稳定结果应更新键盘高亮。

## 测试与构建

后端核心测试：

```powershell
cd Backend
$env:PYTHONPATH='.'
python -m pytest -q --ignore=tests/test_env.py
```

当前结果以本地测试输出为准（环境测试除外）。

前端生产构建：

```powershell
cd Frontend
npm run build
```

## 后续工作

1. 完成真实浏览器与吉他音频的端到端联调，并完善实时结果平滑。
2. 实现钢琴单音识别与虚拟键盘。
3. 基于公开音频数据和色度特征实现基础和弦识别。
4. 增加和弦练习任务、成绩记录和评估报告。
