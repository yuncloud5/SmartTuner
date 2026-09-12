# Stage 6 Chrome / Edge / 真实设备集中人工验收表

总状态：**PENDING**。本表是最终一次性功能和效果检验协议；自动测试、应用内浏览器和合成网络结果不得预填本表。每个实际观察必须写 `PASS`、`FAIL` 或 `BLOCKED`，并保留原始现象；失败不改写为通过。

## A. 环境身份

| 字段 | Chrome | Edge |
| --- | --- | --- |
| 完整版本 | PENDING | PENDING |
| Windows 版本 | PENDING | PENDING |
| 输入设备类别/名称（可脱敏） | PENDING | PENDING |
| 浏览器实际 sample rate | PENDING | PENDING |
| 外放/真实乐器/接口方式 | PENDING | PENDING |
| 麦克风权限 | PENDING | PENDING |
| 测试日期与观察人 | PENDING | PENDING |

## B. 双浏览器核心流程

| 编号 | 操作与通过标准 | Chrome | Edge | 观察/证据 |
| --- | --- | --- | --- | --- |
| B01 | 打开四页面；标题、导航和初始状态完整，控制台无阻塞错误 | PENDING | PENDING | |
| B02 | 首次开始时权限提示清楚；允许后进入识别，拒绝后有明确错误 | PENDING | PENDING | |
| B03 | 吉他/钢琴/和弦/练习均可开始、停止；停止后麦克风占用消失 | PENDING | PENDING | |
| B04 | 后端不可用或连接断开时提示明确；页面不崩溃、不伪造结果 | PENDING | PENDING | |
| B05 | 页面间切换后旧会话不继续更新；再次开始只有一个活动会话 | PENDING | PENDING | |
| B06 | 练习完成后刷新，历史仍可见；清空后刷新仍为空 | PENDING | PENDING | |

## C. 吉他真实输入

按稳定发声记录，不能只写“听起来差不多”。若没有真实吉他，可将外放样本明确标为外放，不冒充真实乐器。

| 编号 | 调弦/输入 | 预期 | Chrome | Edge | 实际音名/目标/频率/cents/稳定耗时 |
| --- | --- | --- | --- | --- | --- |
| G01–G06 | 标准调弦 E2/A2/D3/G3/B3/E4 | 六弦目标不随机跳弦，cents 正负与偏高/偏低一致 | PENDING | PENDING | |
| G07 | Drop D 的 D2 | 目标弦 6、目标 D2 | PENDING | PENDING | |
| G08 | Open G 的代表低音 D2/G2 | 与 Open G 目标一致 | PENDING | PENDING | |
| G09 | 自定义调弦代表弦 | 只改变目标匹配，不改变检测音名 | PENDING | PENDING | |
| G10 | 人为略调高/略调低 | sharp/flat 与 cents 符号一致 | PENDING | PENDING | |

## D. 钢琴真实/外放单音

用户此前确认的 C4/B5 只属于基础钢琴子项；本表仍需记录双浏览器实际环境。和弦输入显示某个主频不算单音成功。

| 编号 | 音区/音 | Chrome | Edge | 实际音名/MIDI/频率/cents/高亮/稳定耗时 |
| --- | --- | --- | --- | --- |
| P01 | 低音区代表音（建议 A2 或可稳定提供的最低音） | PENDING | PENDING | |
| P02 | 中音 C4 | PENDING | PENDING | |
| P03 | A4 | PENDING | PENDING | |
| P04 | 高音区代表音（建议 C6 或设备可提供音） | PENDING | PENDING | |
| P05 | 短音 | PENDING | PENDING | |
| P06 | 富泛音/延音场景 | PENDING | PENDING | |
| P07 | 同时多键 | PENDING | PENDING | 必须注明该单音读数不代表和弦成功 |

## E. 真实/外放和弦与练习闭环

| 编号 | 操作与通过标准 | Chrome | Edge | 实际标签/置信度/稳定耗时/备注 |
| --- | --- | --- | --- | --- |
| C01 | C major 持续发声后 stable C_major | PENDING | PENDING | |
| C02 | G major 持续发声后 stable G_major | PENDING | PENDING | |
| C03 | A minor 持续发声后 stable A_minor | PENDING | PENDING | |
| C04 | F major 持续发声后 stable F_major | PENDING | PENDING | |
| C05 | 静音/单音/不确定输入不强行更新稳定和弦 | PENDING | PENDING | |
| C06 | 完成 C→G→Am→F；每目标需连续稳定保持，不可瞬时跳过 | PENDING | PENDING | |
| C07 | 结果显示完成率、准确率、耗时、错误、各和弦用时和建议 | PENDING | PENDING | |
| C08 | 刷新后历史恢复；记录不含音频或设备身份 | PENDING | PENDING | |

## F. 启停、持续运行和资源释放

为减少重复，Chrome 连续启停 10 次、Edge 连续启停 10 次，共 20 次。每次记录页面、序号、是否成功、停止后占用是否消失和异常；任一残留都保留 FAIL。

| 项目 | Chrome | Edge | 观察/证据 |
| --- | --- | --- | --- |
| 10 次开始/停止 | PENDING | PENDING | |
| 未决权限/连接时取消 | PENDING | PENDING | |
| 页面卸载/切换后资源释放 | PENDING | PENDING | |
| 用户主动停止后无自动重连 | PENDING | PENDING | |
| 真实设备连续运行不少于 10 分钟 | PENDING | PENDING/NOT REQUIRED（若 Chrome 已完整执行） | 记录起止时间、模式、异常、任务管理器/占用观察 |
| 运行后再次开始/停止 | PENDING | PENDING | |

## G. 最终人工结论

| 结论 | Chrome | Edge |
| --- | --- | --- |
| 核心流程 | PENDING | PENDING |
| 功能正确性 | PENDING | PENDING |
| 视觉与提示效果 | PENDING | PENDING |
| 设备释放 | PENDING | PENDING |
| 阻塞缺陷编号 | PENDING | PENDING |

只有所有必填项有真实观察后，才能把 Stage 6 从 `IN PROGRESS` 改为 `PASS`。若某浏览器或设备不可用，写 `BLOCKED` 和原因，不用另一个浏览器、合成 PCM 或旧截图代替。
