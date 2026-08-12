# SmartTuner 从零安装、启动与环境边界

本文说明如何在一台新的 Windows 电脑上安装可运行的浏览器产品，以及如何建立开发测试环境。命令默认从仓库根目录执行。Stage 4 的历史实验数字使用独立的 `Backend/requirements-stage4-lock.txt`，不要用本文的 Python 3.11 锁覆盖它。

## 1. 经过验证的工具版本

Stage 6 在以下组合上执行了干净安装验证：

- Windows 11 x64；
- CPython `3.11.15`；
- Node.js `22.16.0`；
- npm `10.9.2`。

Vite 8 的最低 Node 约束是 `20.19+` 或 `22.12+`，仓库也在 `package.json#engines` 固定了同一边界；“任意 Node 20”并不都满足要求。

Python 3.12 仍用于回归既有 Stage 4 精确证据，但新的产品与开发安装以 Python 3.11 为准。请使用 64 位 Python；浏览器端麦克风采集不需要本机 PortAudio、PyTorch、TensorFlow、CREPE 或 CUDA。

## 2. Python 依赖为什么分层

| 文件 | 用途 | 是否精确锁定 |
| --- | --- | --- |
| `Backend/requirements.txt` | 默认浏览器产品入口，转到产品直接依赖 | 直接依赖精确，传递依赖由解析器选择 |
| `Backend/requirements-runtime.txt` | FastAPI、YIN/STFT 和 WebSocket 产品直接依赖 | 直接依赖精确 |
| `Backend/requirements-py311-runtime-lock.txt` | 可复现的 Python 3.11 产品完整闭包 | 是 |
| `Backend/requirements-dev.txt` | 完整自动测试、报告生成与进程 RSS 监测 | 直接依赖精确 |
| `Backend/requirements-py311-dev-lock.txt` | 可复现的 Python 3.11 开发完整闭包 | 是 |
| `Backend/requirements-optional-audio.txt` | 本机 PortAudio 设备枚举/录音诊断 | 独立可选 |
| `Backend/requirements-optional-ml.txt` | CREPE/TensorFlow 等离线研究对照 | 独立可选，未作为产品验收锁 |
| `Backend/requirements-stage4-lock.txt` | 重现已经发布的 Stage 4 实验 | 历史精确锁，保持不变 |

日常开发可用直接依赖文件获得有意升级；论文复现、交付验收和故障回放应使用完整锁。这样既避免传递依赖悄悄漂移，也不会把大型研究依赖强加给产品服务器。

## 3. 从零安装产品后端

先确认命令中的 `python` 是 Python 3.11：

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r .\Backend\requirements-py311-runtime-lock.txt
.\.venv\Scripts\python.exe -m pip check
```

然后验证核心服务不会偷载可选模块：

```powershell
Set-Location .\Backend
$env:PYTHONPATH='.'
..\.venv\Scripts\python.exe -c "import sys; import app.main; blocked={'torch','tensorflow','crepe','music21','sounddevice'}; loaded=sorted(name for name in blocked if name in sys.modules); print(loaded); raise SystemExit(1 if loaded else 0)"
```

正常输出为 `[]`。这条检查证明导入边界，不查询麦克风，也不证明真实设备可用。

## 4. 从零安装开发测试环境

如果需要运行 pytest、Stage 4 报告校验或全部自动门槛，使用开发锁：

```powershell
# 当前目录保持在仓库根目录
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r .\Backend\requirements-py311-dev-lock.txt
.\.venv\Scripts\python.exe -m pip check
Set-Location .\Backend
$env:PYTHONPATH='.'
..\.venv\Scripts\python.exe -m pytest -q
```

Stage 6 的干净 Python 3.11 证据为 `581 passed, 2 warnings`。两个 warning 来自长度为 768 的固定音频夹具小于 `n_fft=1024`，没有被隐藏或转成通过条件。

## 5. 安装并启动前端

```powershell
Set-Location .\Frontend
npm ci --cache ..\.npm-cache
npm run test:coverage
npm run build
npm run dev -- --host 127.0.0.1
```

使用项目本地 npm 缓存是为了避开这台 Windows 电脑全局 npm 缓存的 `EPERM` 权限冲突；`.npm-cache` 已被 Git 忽略。

## 6. 启动后端并检查真实网络端口

在一个终端启动后端：

```powershell
Set-Location .\Backend
$env:PYTHONPATH='.'
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

在另一个终端运行合成网络探针：

```powershell
Set-Location .\Backend
$env:PYTHONPATH='.'
..\.venv\Scripts\python.exe -m scripts.check_live_websockets --host 127.0.0.1 --port 8000 --timeout 30
```

第一次执行可能触发 Numba 即时编译，冷启动时间会明显高于后续稳态。`--timeout 30` 用于安装验收，不应被解释成产品允许 30 秒响应；实时 P95 仍按实验报告中的独立口径统计。该探针发送确定性合成 PCM，只证明正在运行的 HTTP/WebSocket 产品链，不证明浏览器权限、声卡、麦克风或真实乐器效果。

## 7. 运行完整 Stage 6 自动门禁

开发环境安装完成后，可在仓库根目录一次执行依赖一致性、完整后端、前端干净安装/audit/覆盖率/构建、真实端口 smoke 和十分钟持续运行：

```powershell
.\scripts\run_stage6_gate.ps1
```

脚本默认使用端口 `18087` 和 `600` 秒；若端口已被占用会拒绝复用或停止未知进程。接线调试可使用：

```powershell
.\scripts\run_stage6_gate.ps1 -Port 18088 -SoakDurationSeconds 3
```

小于 600 秒的运行只生成 `stage6-system-soak-quick.json/.md` 并显示 warning，不满足十分钟验收。正式与 quick 原始输出位于被 Git 忽略的 `Backend/results/`；正式验收摘要和固定证据副本位于 `docs/acceptance/`。服务日志强制 UTF-8；脚本结束时必须同时匹配 PID、创建时间、Python 路径及完整 Uvicorn/端口参数。若端口已有监听者，还必须属于该 PID；若启动挂起尚未监听，前四项身份仍允许安全清理本门禁刚创建的进程。

`psutil` 只存在于开发锁中，用来读取已启动 Uvicorn 的 RSS 和识别 PID 复用；产品运行锁不依赖它。五探针周期 P95 是完整合成网络巡检的脚本耗时，不是浏览器 UI 的端到端延迟。

## 8. 可选本机录音与设备诊断

产品使用浏览器 Web Audio，不需要 `sounddevice`。只有需要列出 PortAudio 设备或调试后端录音器时才安装：

```powershell
# 当前目录保持在仓库根目录
.\.venv\Scripts\python.exe -m pip install -r .\Backend\requirements-optional-audio.txt
Set-Location .\Backend
..\.venv\Scripts\python.exe scripts\list_audio_devices.py
```

成功列出设备只代表驱动可枚举，不代表网页已取得权限、音频输入正确或启停不会残留占用。

## 9. 可选 ML/CUDA 环境

PyTorch、TensorFlow、CREPE 和 music21 不参与当前浏览器产品的 YIN/STFT 实时链。建议创建独立 `.venv-ml`，不要在已经验证的产品环境或全局 Anaconda base 中修补。先安装 `Backend/requirements-optional-ml.txt`，再从 PyTorch 官方安装选择器按本机 CPU/CUDA 组合生成命令：<https://pytorch.org/get-started/locally/>。

本机旧 Anaconda 环境当前可复现 `nvfuser_codegen.dll / WinError 126`。PyTorch 的 Windows FAQ 将 DLL 加载失败归入本机运行库/二进制依赖问题：<https://docs.pytorch.org/docs/main/notes/windows.html>。正确处理顺序是新建隔离环境、按官方选择器安装匹配 wheel、验证 `import torch`，而不是改动产品锁。TensorFlow 官方说明原生 Windows 从 2.11 起不再提供 CUDA GPU 支持；本项目的 2.15/CREPE 可选组应按 CPU 使用，GPU 对照需转到 WSL2：<https://www.tensorflow.org/install/pip>。

```powershell
Set-Location .\Backend
..\.venv-ml\Scripts\python.exe scripts\check_environment.py
```

该脚本失败不会阻塞产品测试，但必须在论文中按“可选研究环境未通过”如实记录，不能写成系统启动失败或系统已通过 GPU 验收。

## 10. 常见边界与排障顺序

1. 页面能打开不表示它连接到本次启动的后端；先检查 `/api/tuning/health` 和后端端口。
2. 合成 WebSocket 通过不表示真实外放、吉他或钢琴通过；最终仍需 Chrome/Edge 与设备表。
3. 锁文件安装通过不表示源代码测试通过；继续执行完整 pytest、前端覆盖率和生产构建。
4. 首次 Numba 编译、算法稳态耗时、WebSocket 往返和 UI 绘制是四种不同时间，报告时不要合并。
5. 不提交 `.venv`、`node_modules`、构建产物、缓存、凭据或用户录音。
