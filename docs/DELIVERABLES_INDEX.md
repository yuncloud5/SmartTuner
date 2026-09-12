# SmartTuner 毕业设计交付物索引

## 1. 先从这里开始

| 目的 | 文件 | 状态 |
| --- | --- | --- |
| 安装与启动 | [INSTALLATION.md](INSTALLATION.md) | 已验证 Python 3.11 干净安装 |
| 项目概览 | [../README.md](../README.md) | 当前实现与边界 |
| 阶段与验收 | [../PROJECT_PLAN.md](../PROJECT_PLAN.md) | Stage 7 进行中 |
| 从零理解代码 | [IMPLEMENTATION_GUIDE.md](IMPLEMENTATION_GUIDE.md) | 覆盖各功能实现逻辑 |
| 系统需求 | [thesis/SYSTEM_REQUIREMENTS.md](thesis/SYSTEM_REQUIREMENTS.md) | 完成 |
| 系统架构 | [thesis/SYSTEM_ARCHITECTURE.md](thesis/SYSTEM_ARCHITECTURE.md) | 完成 |
| 算法说明 | [thesis/ALGORITHM_DESIGN.md](thesis/ALGORITHM_DESIGN.md) | 完成 |
| API | [API_REFERENCE.md](API_REFERENCE.md) | 完成 |
| 测试与评测 | [TEST_AND_EVALUATION_REPORT.md](TEST_AND_EVALUATION_REPORT.md) | 完成 |
| 已知问题 | [KNOWN_ISSUES_AND_FUTURE_WORK.md](KNOWN_ISSUES_AND_FUTURE_WORK.md) | 完成 |
| 论文内容稿 | [thesis/SMARTTUNER_THESIS_DRAFT.md](thesis/SMARTTUNER_THESIS_DRAFT.md) | 通用内容稿；学校格式待套用 |
| 答辩讲稿 | [defense/DEFENSE_SCRIPT.md](defense/DEFENSE_SCRIPT.md) | 完成 |
| 演示脚本/分镜 | [defense/DEMO_SCRIPT.md](defense/DEMO_SCRIPT.md) / [DEMO_STORYBOARD.md](defense/DEMO_STORYBOARD.md) | 自动部分完成；实机镜头待录 |
| 最终人工验收 | [acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md](acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md) | PENDING |

## 2. 可编辑成品

`deliverables/` 已保存可编辑的 `SmartTuner_毕业论文内容稿.docx` 和 `SmartTuner_毕业设计答辩.pptx`。身份字段保持 `[学校名称]` 等占位符，不虚构作者或导师。演示视频的真实设备成片在最终人工验收后制作；在此之前只交付脚本、分镜、镜头账本和录制清单，不把静态/合成素材冒充实机。

- [SmartTuner 毕业论文内容稿（DOCX）](../deliverables/SmartTuner_毕业论文内容稿.docx)
- [SmartTuner 毕业设计答辩（PPTX）](../deliverables/SmartTuner_毕业设计答辩.pptx)

## 3. 证据矩阵

| 结论 | 数值/状态 | 证据类型 | 机器真值 |
| --- | --- | --- | --- |
| 后端完整测试 | 618 passed, 2 warnings | L2 自动测试 | Stage 6 正式门禁日志/固定报告 |
| 前端完整测试 | 136 tests；四项覆盖率 >80% | L2 自动测试 | README、Stage 6 报告 |
| Isolated 和弦 | N=144，Macro-F1 0.9650 | L4 公开真实录音 | `experiments/stage4/evaluation/raw/isolated-test/summary.json` |
| GuitarSet 跨演奏者 | N=973，Macro-F1 0.6102 | L4 公开真实录音 | `experiments/stage4/evaluation/raw/guitarset-test/summary.json` |
| Iowa 钢琴 | N=33，accuracy 0.4848，MAE 11.30 cents | L4 公开真实录音 | `experiments/stage4/piano-evaluation/raw/summary.json` |
| 产品首次 stable | 最低 P95 656.0 ms | 后端内存稳态片段实验 | `experiments/stage4/isolated-holdout-ablations/summary.json` |
| 合成网络持续运行 | 600.094 s，1942/1942，0 error | L3 合成 PCM + 真实协议 | `acceptance/evidence/2026-08-12-stage6-system-soak-v2.json` |
| B5 外放观察 | 音名/键位一致，状态为音高波动 | 既往单次观察 | `acceptance/evidence/2026-08-01-piano-b5-live-observation.md` |
| Chrome/Edge、真实设备 | PENDING | L5 人工验收 | 最终集中人工表 |

## 4. 定稿前需用户填写

- 学校、学院、专业、班级；
- 论文作者、学号、指导教师、职称；
- 学校要求的中图分类号、保密级别、日期与声明；
- 真实 Chrome/Edge 版本、麦克风/声卡、吉他/钢琴和录制环境；
- 最终视频文件、编码信息、SHA-256 与镜头时间戳。
