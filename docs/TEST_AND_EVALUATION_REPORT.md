# SmartTuner 测试与评测总报告

## 1. 2026-09-16 集成分支续推进新鲜验证

本节记录 `codex/integration-stage6` 工作树中的新鲜结果。后文 Stage 6 表格保留为历史证据，不能覆盖本节结果。

| 范围 | 结果 | 结论边界 |
| --- | --- | --- |
| 后端完整回归 | `627 passed, 6 warnings` | 软件单元/API/评测/生命周期测试通过，不证明真实乐器 |
| Stage 6 生命周期回归 | `7 passed` | 验证 PowerShell 门禁的启动、端口、失败保留和清理 |
| 前端测试 | 18 个文件、146 项通过 | jsdom 和模拟 WebSocket 范围 |
| 前端覆盖率 | Statements 87.66%、Branches 82.42%、Functions 88.44%、Lines 89.31% | 不等于声学识别准确率 |
| 类型检查、生产构建、bundle budget | 通过，12 个资源通过预算，独立 Worklet 静态资源生成 | 不证明真实麦克风权限和实机表现 |
| npm audit | 3 个 moderate，退出码 1，无可用修复 | 依赖治理待单独处理 |
| 真实乐器/真实麦克风 | 未执行 | `PENDING`，遵循本轮范围约束 |

本轮没有把真实乐器验收作为推进条件，也没有用合成 PCM、公开录音或历史截图替代真实设备证据。

本轮还补齐了共享 `encodeFloat32LittleEndian()`，并在三类客户端测试中验证了 little-endian
编码和 `Float32Array` 子视图边界；它只证明字节协议，不证明浏览器声学输入。

## 2. 历史阶段证据与结论摘要

当前工程自动门禁通过，但三个研究指标仍未全部达标。可确认的是：后端、前端和真实 HTTP/WebSocket 合成 PCM 链路具有可复现证据；不能确认的是完整 Chrome/Edge、麦克风、真实乐器和 UI 端到端效果。

| 层级 | 当前结果 | 判定 |
| --- | --- | --- |
| 后端完整测试 | 618 passed，2 warnings | 通过 |
| 前端测试 | 15 文件，136 tests | 通过 |
| 前端覆盖率 | S 87.15 / B 81.77 / F 87.38 / L 88.95% | 通过 80% 门槛 |
| 类型/构建/资源预算 | 通过；12 个资源受预算约束 | 通过 |
| npm audit | 0 | 通过 |
| Stage 6 L3 持续运行 | 600.094 s，1942/1942 轮，0 error | 通过合成网络范围 |
| Iowa 钢琴 N=33 | accuracy 0.4848；正确样本 MAE 11.30 cents | 未达 95% / 10 cents |
| Isolated 和弦 N=144 | Macro-F1 0.9650 | 仅该固定单演奏者集通过 |
| GuitarSet test N=973 | Macro-F1 0.6102 | 跨演奏者未达 0.75 |
| 产品首次 stable P95 | 最低 656.0 ms | 未达 500 ms |
| Chrome/Edge 与真实设备 | PENDING | 不得外推 |

## 2. 自动化测试范围

后端覆盖预处理、YIN、音符换算、调弦、钢琴、和弦特征/模板/拒识、稳定器、REST/WS、评测清单/指标/发布、公开数据脚本、运行中 smoke、系统 soak 与 PowerShell 生命周期。前端覆盖 AudioWorklet 模块加载与固定帧消息、麦克风错误和幂等清理、PCM 复制、三类 WS 客户端、四页面启动/停止/卸载、旧会话隔离、运行时协议守卫、练习状态机/评分/历史和页面交互。

两个警告来自 Stage 4 固定 768-sample 短夹具小于 librosa `n_fft=1024`，已保留用于可追溯实验，不代表测试失败。

## 3. 公开样本评测

机器可读真值位于 `docs/experiments/stage4/**/summary.json` 与原始 predictions。总入口为 [Stage 4 报告](experiments/stage4/STAGE4_REPORT.md)。

### 3.1 钢琴

Iowa 33 条固定样本覆盖三种力度和三个音区。coverage 0.6970 表示部分样本被静音/范围/无音高拒绝；accuracy 0.4848 以全部样本为分母。cents MAE 11.30 只对音名正确样本计算，不能与 accuracy 合并为一个总体质量分。后验诊断发现前导空白和次谐波问题，但不改写首次分数。

### 3.2 和弦

GuitarSet development 只用于锁定 CQT 参数和门限。跨演奏者 test 使用未参与选择的演奏者 02–05，共 973 条，Macro-F1 0.6102。Isolated test 是另一来源的 144 条单演奏者稳态片段，Macro-F1 0.9650。两个 test 都应报告，避免选择性呈现。

### 3.3 消融

白噪声只测试确定性加性噪声；窗口实验只测试固定稳态片段；STFT 首次 stable 只从后端内存片段起算。稳定器把 hop 1024 可见标签变化率从 0.0441 降到 0.00351，但首次 stable P95 为 656.0 ms。

## 4. 系统持续运行

正式 schema 2 证据绑定 run ID `d3feb72073384d4b9cd9df5247ee90f5` 和 revision `dd2e6f3dcfb75accd0526ae98dafff7ad0266178`。五探针为 Standard D2、Drop D D2、钢琴 A0、钢琴 A4、C major；每轮重新连接。总流量 9710 连接、36898 PCM 帧、75567104 float32 样本、302268416 bytes、29130 计划窗口和同数响应。暖机后 RSS 最大采样增长 12365824 bytes（约 11.79 MiB）。

这些数字证明合成 PCM 经本机真实网络和产品代码运行；不覆盖声卡、AGC、房间噪声、权限、UI paint、多 worker 或真实设备。

## 5. 人工验收

一次 B5 外放输入的既往截图显示音名 B5、MIDI 83、1005.3 Hz、+30.4 cents 和对应键位，但页面状态是“音高波动”。用户曾把基础钢琴实机子项视为通过，这只支持基础链路观察，不生成 27 音准确率、20 次启停或跨浏览器结论。

最终集中协议见 [STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md](acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md)，必须回填真实浏览器版本、设备、权限、吉他调弦、钢琴低中高音、C/G/Am/F、练习、停止释放、20 次启停和真实设备 10 分钟。

## 6. 复现入口

- 从零安装：[INSTALLATION.md](INSTALLATION.md)
- 一键门禁：仓库根目录 `scripts/run_stage6_gate.ps1`
- Stage 4 数据与命令：[experiments/README.md](../experiments/README.md)
- 正式系统证据：[JSON](acceptance/evidence/2026-08-12-stage6-system-soak-v2.json) / [Markdown](acceptance/evidence/2026-08-12-stage6-system-soak-v2.md)

