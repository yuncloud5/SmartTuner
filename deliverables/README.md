# SmartTuner 可编辑交付物

| 文件 | 说明 | SHA-256 |
| --- | --- | --- |
| `SmartTuner_毕业论文内容稿.docx` | 15 页量级的通用内容稿；含中英文摘要、9 章正文、6 幅固定实验图、证据附录；学校/作者/导师字段待填 | `C579A1A0724D8281E62A038F67F02121BBE68DB2A8351186A89D7E115ECD8B63` |
| `SmartTuner_毕业设计答辩.pptx` | 13 页可编辑答辩；每页含演讲者备注与 `[Sources]` | `09F1BD489C1BDAF5922A0C50D04ECC3EAD11494A9AAED2213AE25B0B76F63DE7` |

## QA 记录

- DOCX：ZIP/OOXML 包完整，140 个段落、2 个表格、43 个标题、6 幅内嵌图、无空白非分页段落；通过 python-docx 回读。本机没有 Word/LibreOffice，官方 `render_docx.py` 无法完成原生转换，因此另从已保存 DOCX 回读生成 15 页 PDF 内容证明并逐页检查，未发现截断、重叠或图片越界。最终提交前仍应在学校指定 Word 版本和模板中更新目录并复核。
- PPTX：ZIP 包完整，13 个 slide XML、13 个 notes XML、3 个媒体资源；13 页逐页 PNG 与总览人工检查通过；布局 JSON 检查无越界，文本 autofit scale 均不低于 0.60。
- 两个文件中的个人身份与学校格式均保持占位，不代表最终学校版式。
- 最终真实设备 MP4 不在本目录：它只能在 Chrome/Edge、麦克风、乐器和人工验收回填后制作。原始录屏和隐私音频不得提交 Git。

生成入口：`scripts/build_stage7_docx.py` 与 `scripts/build_stage7_pptx.mjs`。事实源与导航见 `docs/DELIVERABLES_INDEX.md`。
