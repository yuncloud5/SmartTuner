# SmartTuner 学习记录（2026-12-26）

## 1. 今日学习主题

围绕频率、MIDI、音分换算，理解 YIN、Worker、稳定器和浏览器本地练习链路，并完成钢琴麦克风启停检查。

## 2. 频率与音分

十二平均律中，A4 的标准频率为 440 Hz，一个半音为 100 音分。给定频率时，先求最近 MIDI 编号，再求该音符的标准频率，最后计算偏差。

```ts
const frequency = 438
const midi = Math.round(69 + 12 * Math.log2(frequency / 440))
const target = 440 * 2 ** ((midi - 69) / 12)
const cents = 1200 * Math.log2(frequency / target)
```

438 Hz 对应最近的 A4，MIDI 为 69，音分约为 -7.89。负值表示低于目标频率，正值表示偏高。练习文件 [frequencyToPianoNote.ts](../../../Frontend/src/study/frequencyToPianoNote.ts) 保存了这段换算练习。当前文件是可运行的计算脚本，后续可以封装为接收频率并返回结果的函数。

### 负音分测试

在 [pitchDetector.test.ts](../../../Frontend/src/audio/piano/pitchDetector.test.ts) 中，用 `440 * 2 ** (-10 / 1200)` 构造低 10 音分的频率，约 437.466 Hz。测试检查音名 A4、MIDI 69 和音分接近 -10。

`toBeCloseTo(-10, 6)` 用于容忍浮点计算误差。该测试验证频率到音分的转换。完整波形识别还需要生成采样信号并调用 `detectPianoNote()`。

## 3. YIN、Worker 和稳定器

| 模块 | 职责 | 代码入口 |
| --- | --- | --- |
| YIN | 比较不同延迟下的波形差异，估计基频 | [pitchDetector.ts](../../../Frontend/src/audio/piano/pitchDetector.ts) |
| Worker | 在独立线程处理音频，减少页面主线程阻塞 | [pianoAnalysis.worker.ts](../../../Frontend/src/audio/piano/pianoAnalysis.worker.ts)、[guitarAnalysis.worker.ts](../../../Frontend/src/audio/local/guitarAnalysis.worker.ts) |
| 稳定器 | 综合多个窗口，减少短时跳变，处理静音清屏 | [pianoStream.ts](../../../Frontend/src/audio/piano/pianoStream.ts)、[chordAnalyzer.ts](../../../Frontend/src/audio/local/chordAnalyzer.ts) |

采集链路为麦克风 → AudioWorklet → Worker → 稳定结果 → 页面与练习状态机。稳定表示多次结果较一致，实际识别仍可能出错。

吉他调音先检测频率，再匹配最近目标弦。和弦包含多个音高，使用 STFT 与 Chroma 匹配模板。吉他练习接收稳定和弦，按预设目标、连续命中和保持时间推进。

## 4. 麦克风检查

你已反馈钢琴麦克风启停无问题。该反馈没有附设备型号、浏览器版本及逐项操作记录，详细实机证据仍需补充。Chrome 虚拟麦克风自动化覆盖了钢琴页面和吉他页面的启停及识别，吉他练习完成 C 和弦后推进至 G。

## 5. 今日清单

- [x] 不启动后端体验钢琴页面。
- [x] 完成频率换算练习脚本。
- [x] 增加负音分测试。
- [x] 整理 YIN、Worker、稳定器的职责说明。个人理解可用下方问题自查。
- [x] 完成麦克风启停检查，依据你的反馈记录。
- [x] 整理开发记录和学习记录。

## 6. 自查问题

1. 低于 440 Hz 的 A4 为什么得到负音分？因为频率比值小于 1，其以 2 为底的对数为负。
2. 为什么把音频分析放入 Worker？为了让计算不阻塞页面交互。
3. 为什么稳定音名也可能错误？稳定器检查时间一致性，持续噪声或泛音仍可能产生错误候选。
4. 为什么吉他和弦使用 STFT 与 Chroma？和弦含多个音高，需要提取音级分布并与模板比较。

## 7. 后续练习

尝试将换算脚本封装成纯函数，增加零频率、非有限值和正音分测试。随后阅读 [useLocalGuitar.ts](../../../Frontend/src/composables/useLocalGuitar.ts)，说明停止时如何防止旧回调更新页面。AR 视觉引导按计划后续开发。