# Stage 6 系统测试、干净安装与跨浏览器验收报告

状态：**IN PROGRESS**。Python 3.11 干净安装、前端依赖/构建治理、完整自动门禁、L3 合成网络 600 秒持续运行和应用内浏览器自动静态检查已有通过证据；Chrome/Edge/真实设备集中人工验收尚未完成，所以 Stage 6 和总目标都不能标记完成。

## 1. 本次目标

把 SmartTuner 收敛为可从精确锁安装、可重复执行完整自动化、可在真实 HTTP/WebSocket 服务上持续验证并能安全清理的系统候选版本；明确区分合成网络、自动浏览器与真实设备三种证据，最后只向用户请求一次集中功能和效果检验。

## 2. 已实现内容

1. 产品运行、开发测试、本机音频、可选 ML 与 Stage 4 历史实验依赖分层；Python 3.11.15 产品/开发锁均在空环境复装。
2. 后端产品导入不再隐式加载 `sounddevice`、PyTorch、TensorFlow、CREPE 或 music21。
3. 前端升级到受支持工具链，删除未用 Axios/ECharts，四页面懒加载，Element Plus 只引入 Button/Alert，audit 归零并增加 raw/gzip 资源预算。
4. `run_system_soak.py` 实现暖机排除、单调时钟、五探针库存、部分失败的 `failed_probe` 归因、nearest-rank P50/P95、PID 创建时间、RSS 起止/最大采样值门槛、JSON 与 Markdown 输出。两份报告均先完整暂存；任一暂存失败会删除所有临时文件且不替换旧发布文件。
5. `run_stage6_gate.ps1` 串联环境身份、锁比较、全部测试、前端干净安装、audit、覆盖率、构建、真实端口 smoke、duration soak 和精确进程清理；启动后固定并输出 PID/创建时间。独立 ProcessGuard 以 PID、创建时间、Python 路径、完整 `uvicorn`/`--port` 令牌（也接受 `--port=值`）核验命令行，监听时还核验端口 owner；启动失败且尚未监听时，四项进程身份一致仍允许安全清理，避免遗留本门禁启动的进程。
6. 应用内浏览器在桌面和 390×844 手机宽度检查四路由、导航、控制台、布局、88 键库存、练习预设和刷新空态；没有申请麦克风权限。

## 3. 修改文件

- 依赖：`Backend/requirements-*.txt`。
- 持续运行与测试：`Backend/scripts/check_live_websockets.py`、`Backend/scripts/run_system_soak.py`、`Backend/tests/test_live_websocket_smoke.py`、`Backend/tests/test_system_soak.py`。
- 一键门禁与生命周期测试：`scripts/run_stage6_gate.ps1`、`scripts/Stage6Gate.ProcessGuard.psm1`、`Backend/stage6_hanging_asgi.py`、`Backend/tests/test_stage6_gate_lifecycle.py`。
- 构建治理：`Frontend/package.json`、`Frontend/package-lock.json`、`Frontend/vite.config.ts`、`Frontend/scripts/check-bundle-size.mjs` 及其测试、按需入口/路由。
- 文档：`README.md`、`PROJECT_PLAN.md`、`docs/INSTALLATION.md`、`docs/IMPLEMENTATION_GUIDE.md` 和本报告。

## 4. 测试命令

```powershell
# API 分层耗时、网络 smoke、持续运行器与 PowerShell 生命周期聚焦测试
Set-Location Backend
..\.venv\python.exe -m pytest -q tests/test_api.py tests/test_live_websocket_smoke.py tests/test_system_soak.py tests/test_stage6_gate_lifecycle.py

# 一键编排接线验证；小于 600 秒不会冒充十分钟证据
Set-Location ..
.\scripts\run_stage6_gate.ps1 -Port 18088 -SoakDurationSeconds 3

# 正式门禁默认时长为 600 秒
.\scripts\run_stage6_gate.ps1 -Port 18091
```

正式 600 秒证据在干净提交 `dd2e6f3`、端口 `18091` 的同一 Python 3.11 Uvicorn PID 上执行，随后对 JSON 不变量、源码身份、流量恒等式、内存门槛、共同 run ID 和端口释放做独立复核。门禁按 PID、创建时间、Python 路径、完整命令行和端口监听快照停止该精确进程。quick 编排只证明一键顺序和 UTF-8/清理接线，不覆盖正式结果。

## 5. 测试结果

| 门槛 | 结果 |
| --- | --- |
| API 分层耗时 + live smoke + 持续运行器 + 生命周期聚焦测试 | `143 passed` |
| Python 3.11 完整后端（v2 修复后） | `618 passed, 2 warnings` |
| Python 开发锁 vs `pip freeze` | 完全一致；`pip check` 无冲突 |
| 前端干净 `npm ci` / audit | 206 packages；`0 vulnerabilities` |
| 前端测试 | 15 文件，`136 passed` |
| 前端覆盖率 | Statements `87.15%`、Branches `81.77%`、Functions `87.38%`、Lines `88.95%` |
| 类型检查、生产构建、资源预算 | 通过；12 个 JS/CSS 资源全部 PASS |
| 一键 quick 真实端口编排 | smoke 5/5；soak 11/11；精确 PID 清理与端口释放通过 |
| v2 正式 600 秒 L3 合成网络 | PASS；`600.094 s`，`1942/1942` 轮，零错误，见下一节与[机器证据](evidence/2026-08-12-stage6-system-soak-v2.json) |
| 应用内浏览器自动静态验收 | 四路由/导航/桌面与手机布局/88 键/练习刷新 PASS；console 0 warning/error |

两个后端 warning 都是 Stage 4 固定长度 768 的音频夹具小于 `n_fft=1024`；未隐藏、未转成通过。`npm audit` 为 0，但 `@vue/test-utils → js-beautify → glob 10.5.0` 仍有弃用提示，属于上游维护债务而非当前漏洞结论。

## 6. 量化指标变化

| 指标 | 旧状态 | 当前证据 |
| --- | --- | --- |
| 系统持续运行 v2 | 未执行 | `600.094 s`，达到不少于 600 秒；schema 2、run ID `d3feb72073384d4b9cd9df5247ee90f5` |
| 五探针轮次 | 短 smoke | `1942/1942` 成功，零错误、零失败半轮 |
| 最终稳定响应 | 未汇总 | `9710`，严格等于 `1942 × 5` |
| 网络流量库存 | 未分层 | `9710` 连接、`36898` PCM 帧、`75567104` 样本、`302268416` bytes、`29130` 分析窗/响应；字节严格等于样本 × 4 |
| 五探针整轮耗时 | 未记录 | P50 `62 ms`，P95 `78 ms`，最大 `109 ms` |
| 分探针算法 P95 | 未记录 | 标准吉他 `1.178 ms`、Drop D `1.226 ms`、A0 `1.189 ms`、A4 `1.140 ms`、C major `2.743 ms` |
| 分探针 send-start→response P95 | 未记录 | `2.502 / 2.496 / 2.298 / 1.776 / 5.951 ms`，按上述探针顺序；不是纯 RTT |
| 分探针 connected→stable P95 | 未记录 | `7.618 / 7.632 / 6.869 / 5.170 / 10.891 ms`；不含浏览器 UI paint |
| 暖机后 RSS | 未记录 | 起点 `202018816`、终点/最大采样值 `214384640` bytes |
| RSS 增长 | 未记录 | 终点/最大采样均 `12365824` bytes，约 `11.79 MiB`；61 样本、无漏采计划点 |
| RSS 门槛 | 无 | 终点 ≤64 MiB、最大采样 ≤128 MiB，均通过 |
| 主入口 JS | `1066.15 kB` / gzip `353.01 kB` | `135.57 kB` / gzip `51.60 kB` |
| npm audit | 基线 26 个依赖节点问题 | 0 |

正式证据的源码 revision 为 `dd2e6f3dcfb75accd0526ae98dafff7ad0266178`，分支 `codex/stage6-system-acceptance`，运行开始时 `dirty=false` 且 changed path 为 0。JSON 与 Markdown 共用同一 run ID；原始结果见 [JSON](evidence/2026-08-12-stage6-system-soak-v2.json) 和[人读摘要](evidence/2026-08-12-stage6-system-soak-v2.md)。五探针整轮耗时是顺序网络巡检周期，不是单窗算法耗时或浏览器稳定显示 P95；Stage 4 的产品后端首次 stable P95 `656.0 ms` 失败不会被本指标覆盖。

## 7. 人工验收需求

当前不需要用户逐项播放音源。自动浏览器检查完成后，将提供一次最短集中流程，分别在 Chrome 与 Edge 记录：浏览器完整版本、OS、输入设备类别/采样率/权限、吉他标准/Drop D/Open G、钢琴低中高区、真实大小三和弦、C→G→Am→F 练习、刷新历史、20 次启动停止、真实设备 10 分钟、麦克风占用释放、异常提示和主观稳定效果。

用户此前确认的 B5/C4 与“这部分直接通过”只支持基础钢琴人工子项；不会自动生成 27 音准确率、音分、20 次启停、跨浏览器或和弦/练习通过记录。

## 8. 尚未解决的问题

1. Chrome/Edge、真实麦克风/扬声器/乐器、真实设备 10 分钟和 UI paint 时间戳仍 PENDING。
2. Iowa 钢琴 accuracy `0.4848` / 正确样本 MAE `11.30 cents`、GuitarSet 跨演奏者 Macro-F1 `0.6102`、产品后端首次 stable P95 `656.0 ms` 仍为失败指标。
3. 旧 Anaconda 可选 PyTorch 仍有 `nvfuser_codegen.dll / WinError 126`；核心浏览器产品不依赖它。
4. `glob 10.5.0` 弃用链等待上游测试依赖更新。

## 9. 风险与边界

- 证据等级是 `L3_SYNTHETIC_NETWORK`：真实 FastAPI、TCP/WebSocket 和产品识别器，但输入为确定性合成 PCM。
- 内存只监测单 worker Uvicorn 主进程 RSS；不代表浏览器、GPU、多 worker 或系统总内存。
- 正式运行前同一服务已有短跑，故正式 JSON 的 warmup 是稳态前置门槛，不是冷启动测量。
- 暖机若由某个 live probe 失败，报告会把该 probe 写入结构化 `failed_probe`；这比只读异常文本更适合后续按端点聚合。
- 两份报告逐文件原子替换仍不是跨文件事务；若第二份暂存失败，旧发布文件保持不变且临时文件会清理，若替换阶段断电则仍须凭共享 run ID 识别混配。
- `sample_count` 是稳定器票数，不能当作 PCM 帧、分析窗口或吞吐量。
- 终点/最大采样 RSS 阈值是泄漏预警；最大采样值不是进程生命周期的真正瞬时峰值，也不证明数学意义上的“零泄漏”。
- 600 秒通过不能消除已知公开数据准确率和稳定显示延迟失败，也不能替代人工听感。

## 10. 下一步建议

1. **已完成（自动范围）**：Stage 6 只读复审、文档一致性、正式 v2 600 秒门禁与干净源码身份审计。
2. 进入 Stage 7，整理实验总表、论文实现/结果/局限性章节、答辩 PPT、演示脚本和视频拍摄清单。
3. 所有自动材料齐备后，一次性交给用户执行 [Chrome/Edge/真实设备集中人工表](STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md)。
