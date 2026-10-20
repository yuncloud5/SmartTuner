# SmartTuner 已知问题与未来改进

## 2026-09-16 续推进边界

集成分支新增共享 little-endian PCM 编码器，三条 WebSocket 客户端不再依赖宿主机
`Float32Array` 的底层字节序；对应的视图切片、端序和构建回归已通过。该修复只覆盖
软件协议，真实浏览器、麦克风和设备仍保持 `PENDING`。

## 2026-09-12 集成边界

本轮优先推进软件集成、自动化验证和项目文档，不执行真实乐器检验。真实乐器、
真实麦克风声学、Chrome/Edge 实机行为和真实设备持续运行继续保持 `PENDING`；
它们不能由合成 PCM、jsdom、公开录音或历史截图替代。

本轮自动化基线为后端 `627 passed, 6 warnings`、前端 `146 passed`、前端覆盖率
Statements `87.66%`、Branches `82.42%`、Functions `88.44%`、Lines `89.31%`，
生产构建和 bundle budget 通过。`npm audit` 仍报告 3 个 moderate 漏洞，当前没有
可用的自动修复，不应通过强制升级破坏锁文件；后续应单独评估 Vitest 版本迁移。

Stage 6 PowerShell 生命周期门禁已允许 `-LifecycleOnly` 在没有项目 `.venv` 时回退到
系统 Python，但正式完整门禁仍要求 Python 3.11 和精确开发锁。

## P0：影响最终结论

1. **钢琴公开指标失败**：Iowa N=33 accuracy 0.4848，正确样本 MAE 11.30 cents。需要新的开发/holdout 切分、voicing 判定、短音与高音鲁棒性，而不是后验修改同一测试集。
2. **跨演奏者和弦泛化失败**：GuitarSet N=973 Macro-F1 0.6102。需要在 development 上研究偏调补偿、音色归一化、时序上下文或传统分类器，并在新的演奏者 holdout 上复测。
3. **实时稳定延迟失败**：后端稳态片段最低 P95 656.0 ms。应缩短上下文、改进置信时序模型，并建立浏览器采集到 UI paint 的统一时间戳。
4. **最终实机证据缺失**：Chrome/Edge、20 次启停、真实乐器 10 分钟、吉他/钢琴/和弦/练习和最终视频仍需集中人工验收。

## P1：协议与运行质量

1. 前端已在 2026-09-12 迁移到 AudioWorklet；当前边界是浏览器必须支持 AudioWorklet，
   且生产静态资源 `/audio/microphone-processor.js` 必须能被同源加载。后续应补充
   Chrome/Edge 实机权限、CSP、反向代理基路径和 AudioContext 生命周期验收。
2. 吉他/钢琴 WS 客户端的运行时 schema 守卫和服务端 PCM 解码已在 2026-09-12 集成批次补齐；后续新增字段仍必须同步类型、守卫和测试。
3. 三条 WS 的超大分包已统一按 1024-sample hop 拆分；后续仍需用浏览器实际采集时间戳验证端到端排队延迟。
4. 钢琴二进制发送和后端接收均已明确 little-endian 约束；正式部署仍需验证 HTTPS/WSS、代理和跨浏览器行为。
5. 实时路径不重采样，错误的 `sample_rate` 会按比例缩放频率。
6. 开发 CORS 允许所有来源；生产应限制 origin 并验证 HTTPS/WSS。
7. REST 吉他/钢琴与和弦的 CPU 隔离策略尚未完全统一。
8. health 只检查路由，不检查识别器预热、依赖或设备。

## P2：算法研究

1. YIN 增加 voiced probability、多个周期候选和次谐波纠错。
2. 色度对整体偏调进行估计和补偿。
3. 比较模板、逻辑回归/SVM 与轻量神经网络，但保持新 holdout。
4. 对转位、残响、延音、开放弦、连续伴奏和真实房间噪声建立分层数据集。
5. 把 confidence 校准为可解释概率或改名为 heuristic score。
6. 在不牺牲拒识的前提下研究可变票数、指数平滑或隐状态模型。

## 工程维护债务

- 评测结果目录缺少跨进程发布锁；逐文件原子替换也不是断电事务。
- localStorage 历史是单机单浏览器，不支持迁移和账号同步。
- 产品锁已经在 Python 3.11 验证，旧 Anaconda 可选 PyTorch 的 DLL 错误与产品链无关但仍应隔离说明。
- 当前 `npm audit` 报告 3 个 moderate 的 Vitest 相关问题且无自动修复；应单独评估
  Vitest 升级，而不是使用 `npm audit fix --force` 破坏锁文件。
- 原始真实录屏和隐私音频应放在仓库外，最终脱敏成片只记录哈希和来源。

## 推荐迭代顺序

先完成真实设备集中验收并固定失败；再建立新钢琴与跨演奏者 holdout；随后优化 voicing/偏调/稳定延迟；再完善 AudioWorklet 的浏览器部署验收和统一协议。扩展七和弦或深度模型应排在这些基础质量问题之后。

