/** Build the editable Stage 7 defense deck with the Codex Grid visual system. */

import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const artifactToolModule = process.env.ARTIFACT_TOOL_MODULE || "@oai/artifact-tool";
const { Presentation, PresentationFile } = await import(artifactToolModule);

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(SCRIPT_DIR, "..");
const OUTPUT = path.join(ROOT, "deliverables", "SmartTuner_毕业设计答辩.pptx");
const QA_DIR = process.env.STAGE7_PPT_QA_DIR || path.join(os.tmpdir(), "smarttuner-stage7-ppt-qa");

const C = {
  bg: "#F7FAFC",
  paper: "#FFFFFF",
  ink: "#182433",
  muted: "#5B6573",
  blue: "#087DB7",
  blue2: "#38BDF8",
  pale: "#EAF5FB",
  pale2: "#D7EEF8",
  grid: "#C4D0D8",
  red: "#B74138",
  redPale: "#FBEAE8",
  green: "#167A5A",
  greenPale: "#E5F5EF",
  amber: "#9A5B10",
  amberPale: "#FFF2DD",
};

const FONT = "Microsoft YaHei";
const slides = [];

function addShape(slide, name, position, { fill = "none", line = "none", geometry = "roundRect" } = {}) {
  return slide.shapes.add({
    name,
    geometry,
    position,
    fill,
    line: line === "none" ? { style: "solid", fill: "none", width: 0 } : line,
  });
}

function addText(slide, name, text, position, {
  size = 24,
  color = C.ink,
  bold = false,
  align = "left",
  valign = "top",
  fill = "none",
  line = "none",
  geometry = "textbox",
  insets = { top: 0, right: 0, bottom: 0, left: 0 },
} = {}) {
  const box = slide.shapes.add({
    name,
    geometry,
    position,
    fill,
    line: line === "none" ? { style: "solid", fill: "none", width: 0 } : line,
  });
  box.text = text;
  box.text.style = {
    typeface: FONT,
    fontSize: size,
    color,
    bold,
    alignment: align,
    verticalAlignment: valign,
    autoFit: "shrinkText",
    insets,
  };
  return box;
}

function setNotes(slide, narration, sources) {
  slide.speakerNotes.textFrame.setText(
    `${narration}\n\n[Sources]\n${sources.map((source) => `- ${source}`).join("\n")}\n[/Sources]`,
  );
  slide.speakerNotes.setVisible(true);
}

function makeSlide(title, number, eyebrow = "SMARTTUNER / 毕业设计") {
  const slide = presentation.slides.add();
  slide.background.fill = C.bg;
  addText(slide, `eyebrow-${number}`, eyebrow, { left: 42, top: 30, width: 410, height: 28 }, {
    size: 14, color: C.blue, bold: true,
  });
  addText(slide, `title-${number}`, title, { left: 42, top: 64, width: 1150, height: 68 }, {
    size: 48, color: C.ink, bold: true,
  });
  addShape(slide, `title-rule-${number}`, { left: 42, top: 142, width: 1196, height: 2 }, {
    geometry: "rect", fill: C.blue,
  });
  addText(slide, `footer-${number}`, String(number).padStart(2, "0"), { left: 1182, top: 674, width: 56, height: 22 }, {
    size: 13, color: C.muted, align: "right",
  });
  slides.push(slide);
  return slide;
}

function addCard(slide, name, x, y, w, h, title, body, {
  fill = C.paper, accent = C.blue, titleSize = 22, bodySize = 17,
} = {}) {
  addShape(slide, `${name}-card`, { left: x, top: y, width: w, height: h }, {
    fill,
    line: { style: "solid", fill: C.grid, width: 1 },
  });
  addShape(slide, `${name}-accent`, { left: x, top: y, width: 8, height: h }, {
    geometry: "rect", fill: accent,
  });
  addText(slide, `${name}-title`, title, { left: x + 26, top: y + 20, width: w - 48, height: 42 }, {
    size: titleSize, color: C.ink, bold: true,
  });
  addText(slide, `${name}-body`, body, { left: x + 26, top: y + 72, width: w - 48, height: h - 92 }, {
    size: bodySize, color: C.muted,
  });
}

async function readImageBlob(relativePath) {
  const bytes = await fs.readFile(path.join(ROOT, relativePath));
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
}

async function addLocalImage(slide, name, relativePath, alt, position, { fit = "contain", geometry = "roundRect" } = {}) {
  addShape(slide, `${name}-backing`, position, {
    fill: C.paper,
    line: { style: "solid", fill: C.grid, width: 1 },
    geometry,
  });
  return slide.images.add({
    name,
    blob: await readImageBlob(relativePath),
    contentType: "image/png",
    alt,
    fit,
    position,
    geometry,
  });
}

function addMetric(slide, name, x, y, w, value, label, {
  fill = C.pale, color = C.blue, valueSize = 46,
} = {}) {
  addShape(slide, `${name}-metric`, { left: x, top: y, width: w, height: 180 }, {
    fill,
    line: { style: "solid", fill: C.grid, width: 1 },
  });
  addText(slide, `${name}-value`, value, { left: x + 24, top: y + 30, width: w - 48, height: 72 }, {
    size: valueSize, color, bold: true, valign: "bottom",
  });
  addText(slide, `${name}-label`, label, { left: x + 24, top: y + 118, width: w - 48, height: 42 }, {
    size: 17, color: C.muted,
  });
}

const presentation = Presentation.create({ slideSize: { width: 1280, height: 720 } });

// 1. Cover — Codex Grid minimal cover.
{
  const slide = presentation.slides.add();
  slide.background.fill = C.bg;
  addText(slide, "cover-eyebrow", "SMARTTUNER  /  毕业设计答辩", { left: 42, top: 42, width: 560, height: 36 }, {
    size: 18, color: C.blue, bold: true,
  });
  addText(slide, "cover-title", "可解释的浏览器\n乐器练习闭环", { left: 42, top: 166, width: 850, height: 230 }, {
    size: 78, color: C.ink, bold: true, valign: "bottom",
  });
  addShape(slide, "cover-bar", { left: 950, top: 0, width: 330, height: 720 }, { geometry: "rect", fill: C.pale });
  addText(slide, "cover-scope", "YIN\nSTFT / CHROMA\nTEMPORAL STABILITY", { left: 992, top: 158, width: 240, height: 240 }, {
    size: 25, color: C.blue, bold: true,
  });
  addText(slide, "cover-meta", "[学生姓名]  ·  [学号]\n[学院 / 专业]  ·  [指导教师]\n[YYYY 年 MM 月]", { left: 42, top: 520, width: 650, height: 110 }, {
    size: 22, color: C.muted,
  });
  addText(slide, "cover-boundary", "论文内容与实验事实已固定；身份字段和最终实机验收待填写", { left: 950, top: 612, width: 268, height: 62 }, {
    size: 14, color: C.red, bold: true,
  });
  slides.push(slide);
  setNotes(slide, "开场只说研究问题，不把页面数量当作主要贡献。提醒身份字段需要本人填写。", [
    "docs/thesis/SMARTTUNER_THESIS_DRAFT.md",
    "docs/DELIVERABLES_INDEX.md",
  ]);
}

// 2. Research question and scope.
{
  const slide = makeSlide("研究问题：轻量算法能否真正支撑练习反馈？", 2, "01 / 问题与边界");
  addCard(slide, "rq", 42, 176, 566, 196, "核心问题", "普通浏览器 + 消费级麦克风下，YIN、时频/色度和时间稳定化能否兼顾准确、稳定与实时？", { fill: C.pale });
  addCard(slide, "scope", 630, 176, 608, 196, "最低范围", "吉他调音 · A0–C8 单音 · 24 类大小三和弦 · 三组练习 · 量化评测", { fill: C.paper });
  addCard(slide, "evidence", 42, 396, 566, 222, "证据分层", "实现 / 自动测试 / 合成网络 / 公开录音 / 真实设备；低层证据不能替代高层验收。", { fill: C.paper });
  addCard(slide, "answer", 630, 396, 608, 222, "当前答案", "受控和弦与工程链路可行；钢琴、跨演奏者泛化和首次稳定延迟仍未达标。", { fill: C.redPale, accent: C.red });
  setNotes(slide, "把“能否”拆为功能、准确率、泛化、延迟和真实设备五个维度。", [
    "goal-objective.md sections 2, 4, 5",
    "docs/thesis/SYSTEM_REQUIREMENTS.md",
    "docs/TEST_AND_EVALUATION_REPORT.md",
  ]);
}

// 3. Four-function loop.
{
  const slide = makeSlide("四个功能形成一个从识别到复盘的闭环", 3, "02 / 产品闭环");
  addCard(slide, "guitar", 42, 176, 566, 196, "01  吉他实时调音", "Standard / Drop D / Open G / 自定义；频率、目标弦、cents 与滞回状态。", { fill: C.pale });
  addCard(slide, "piano", 630, 176, 608, 196, "02  钢琴 88 键单音", "MIDI 21–108；只用稳定单音更新音名与键位，多键不等于和弦成功。", { fill: C.paper });
  addCard(slide, "chord", 42, 396, 566, 222, "03  24 类基础和弦", "STFT 色度模板、候选排序、显式拒识、5 窗 3 票与稳定页面。", { fill: C.paper });
  addCard(slide, "practice", 630, 396, 608, 222, "04  和弦练习", "C→G→Am→F 等三组预设；稳定命中、计分、建议与版本化本地历史。", { fill: C.greenPale, accent: C.green });
  setNotes(slide, "讲清楚练习只消费稳定和弦，不复制识别算法；历史不保存音频。", [
    "README.md implemented features",
    "docs/IMPLEMENTATION_GUIDE.md sections 4-10",
    "Frontend/src/practice/presets.ts",
  ]);
}

// 4. Architecture diagram.
{
  const slide = makeSlide("浏览器采集、三条算法链、统一稳定反馈", 4, "03 / 系统架构");
  const y = 250;
  const nodes = [
    [42, 210, "浏览器麦克风", "实际采样率\n单声道 Float32"],
    [300, 210, "WebSocket", "二进制 PCM\n连接级资源"],
    [558, 210, "识别器", "YIN 或\nSTFT / Chroma"],
    [816, 210, "稳定器", "中值 / 滞回\n5 窗 3 票"],
    [1074, 164, "Vue / Pinia", "音名 · 键位\n候选 · 练习"],
  ];
  for (let i = 0; i < nodes.length; i += 1) {
    const [x, w, title, body] = nodes[i];
    addShape(slide, `arch-card-${i}`, { left: x, top: y, width: w, height: 220 }, {
      fill: i === 2 ? C.pale : C.paper,
      line: { style: "solid", fill: C.grid, width: 1 },
    });
    addText(slide, `arch-title-${i}`, title, { left: x + 20, top: y + 34, width: w - 40, height: 44 }, { size: 22, bold: true });
    addText(slide, `arch-body-${i}`, body, { left: x + 20, top: y + 104, width: w - 40, height: 80 }, { size: 17, color: C.muted });
    if (i < nodes.length - 1) {
      addShape(slide, `arch-arrow-${i}`, { left: x + w + 8, top: y + 92, width: 30, height: 36 }, {
        geometry: "rightArrow", fill: C.blue,
      });
    }
  }
  addText(slide, "arch-note", "REST = 独立窗口诊断    ·    WebSocket = 连接级时间状态    ·    页面生命周期过滤旧回调", { left: 42, top: 540, width: 1120, height: 54 }, {
    size: 20, color: C.blue, bold: true,
  });
  setNotes(slide, "说明每条 WebSocket 都新建缓冲和稳定器，断开不会共享票数。CPU 分析在线程池，页面用 lifecycleVersion 防迟到事件。", [
    "docs/thesis/SYSTEM_ARCHITECTURE.md",
    "Backend/app/api/websocket.py",
    "Backend/app/api/piano_websocket.py",
    "Backend/app/api/chord_websocket.py",
  ]);
}

// 5. Algorithm blocks.
{
  const slide = makeSlide("算法不是一个黑盒：每一步都保留解释字段", 5, "04 / 核心算法");
  addCard(slide, "rms", 42, 176, 566, 196, "原始 RMS → 静音", "先判静音再归一化，防止弱噪声被放大；窗口随采样率扩展。", { fill: C.pale });
  addCard(slide, "yin", 630, 176, 608, 196, "YIN → frequency / MIDI / cents", "周期估计后再匹配吉他目标；钢琴限制 MIDI 21–108。", { fill: C.paper });
  addCard(slide, "stft", 42, 396, 566, 222, "STFT → 12 维色度 → 24 模板", "余弦排序 + top1/top2 分差 + 和弦音比例；confidence 是启发值。", { fill: C.paper });
  addCard(slide, "stable", 630, 396, 608, 222, "稳定显示 ≠ 分类正确", "投票与短拒识保留降低抖动，却增加首次 stable 等待时间。", { fill: C.amberPale, accent: C.amber });
  setNotes(slide, "强调目标调弦不参与基频检测；和弦不能由单个主频解决；confidence 不是概率。", [
    "docs/thesis/ALGORITHM_DESIGN.md",
    "Backend/app/pitch/pitch_detector.py",
    "Backend/app/chord/features.py",
    "Backend/app/chord/classifier.py",
  ]);
}

// 6. Practice timeline.
{
  const slide = makeSlide("练习判定是一条确定性的时间状态机", 6, "05 / 练习实现");
  addShape(slide, "timeline", { left: 70, top: 344, width: 1120, height: 3 }, { geometry: "rect", fill: C.ink });
  const steps = [
    [72, "连接成功", "3 s 倒计时"],
    [350, "识别中", "3 stable / ≥500 ms"],
    [628, "目标完成", "700 ms 反馈"],
    [906, "练习结束", "评分 + 历史"],
  ];
  steps.forEach(([x, title, body], i) => {
    addShape(slide, `timeline-dot-${i}`, { left: x, top: 330, width: 28, height: 28 }, { geometry: "ellipse", fill: C.blue });
    addText(slide, `timeline-title-${i}`, title, { left: x, top: 245, width: 220, height: 42 }, { size: 22, bold: true });
    addText(slide, `timeline-body-${i}`, body, { left: x, top: 388, width: 220, height: 70 }, { size: 18, color: C.muted });
  });
  addText(slide, "practice-formula", "score = round(0.60 × completion + 0.40 × accuracy)", { left: 150, top: 520, width: 980, height: 64 }, {
    size: 30, color: C.blue, bold: true, align: "center",
  });
  setNotes(slide, "倒计时只在连接成功后开始；deadline-first 避免后台 tick 延迟伪造时间。稳定错误按连续错误段计一次。", [
    "Frontend/src/practice/session.ts",
    "Frontend/src/practice/scoring.ts",
    "Frontend/src/practice/history.ts",
    "docs/IMPLEMENTATION_GUIDE.md section 10",
  ]);
}

// 7. Experiment method.
{
  const slide = makeSlide("实验先锁定开发集，再进入不可回写的测试证据", 7, "06 / 实验设计");
  addShape(slide, "experiment-line", { left: 82, top: 344, width: 1080, height: 3 }, { geometry: "rect", fill: C.ink });
  const steps = [
    [82, "01  固定来源", "Iowa 33\nGuitarSet 1516\nIsolated 144"],
    [456, "02  只在开发集选参", "GuitarSet\n00–01 演奏者\nN=543"],
    [830, "03  测试与发布", "02–05 N=973\nIsolated N=144\nraw + SHA"],
  ];
  steps.forEach(([x, title, body], i) => {
    addText(slide, `exp-label-${i}`, title, { left: x, top: 250, width: 300, height: 48 }, { size: 21, color: C.blue, bold: true });
    addShape(slide, `exp-dot-${i}`, { left: x, top: 329, width: 30, height: 30 }, { geometry: "ellipse", fill: C.blue });
    addText(slide, `exp-body-${i}`, body, { left: x, top: 390, width: 290, height: 132 }, { size: 22, bold: true });
  });
  addText(slide, "experiment-note", "离线 CQT 与产品实时 STFT 分开报告；后验诊断不能覆盖首次固定测试分数。", { left: 82, top: 570, width: 1080, height: 52 }, {
    size: 20, color: C.red, bold: true, align: "center",
  });
  setNotes(slide, "解释演奏者隔离和机器可读原始结果；历史“未看测试集”无法事后密码学证明，因此流程和账本都要保留。", [
    "docs/experiments/stage4/STAGE4_REPORT.md",
    "docs/experiments/stage4/development-selection/selection.json",
    "Backend/app/evaluation/manifest.py",
    "Backend/app/evaluation/publication.py",
  ]);
}

// 8. Chord generalization results.
{
  const slide = makeSlide("和弦：受控稳态通过，跨演奏者泛化失败", 8, "07 / 实验结果");
  await addLocalImage(slide, "dataset-comparison", "docs/experiments/stage4/evaluation/dataset_comparison.png", "Chord dataset comparison chart", {
    left: 42, top: 176, width: 650, height: 430,
  });
  addMetric(slide, "isolated", 732, 188, 228, "0.9650", "Isolated test\nN=144 / PASS", { fill: C.greenPale, color: C.green });
  addMetric(slide, "guitarset", 986, 188, 228, "0.6102", "GuitarSet test\nN=973 / FAIL", { fill: C.redPale, color: C.red });
  addCard(slide, "generalization", 732, 402, 482, 204, "结论边界", "0.9650 只属于固定单演奏者、单吉他稳态片段；不能写成系统跨演奏者准确率。", { fill: C.amberPale, accent: C.amber, bodySize: 18 });
  setNotes(slide, "同屏展示两个测试集，避免选择性呈现。minor 类、连续伴奏、开放弦与域差异是后续重点。", [
    "docs/experiments/stage4/evaluation/raw/isolated-test/summary.json",
    "docs/experiments/stage4/evaluation/raw/guitarset-test/summary.json",
    "docs/experiments/stage4/evaluation/dataset_comparison.png",
  ]);
}

// 9. Piano failures.
{
  const slide = makeSlide("钢琴：固定公开样本未达到准确率与音分门槛", 9, "08 / 实验结果");
  await addLocalImage(slide, "piano-accuracy", "docs/experiments/stage4/piano-evaluation/piano_accuracy_by_register.png", "Piano accuracy by register", {
    left: 42, top: 176, width: 560, height: 420,
  });
  await addLocalImage(slide, "piano-cents", "docs/experiments/stage4/piano-evaluation/piano_cents_error.png", "Piano cents error", {
    left: 630, top: 176, width: 410, height: 420,
  });
  addMetric(slide, "piano-acc", 1064, 188, 174, "0.4848", "accuracy\n目标 ≥0.95", { fill: C.redPale, color: C.red, valueSize: 34 });
  addMetric(slide, "piano-mae", 1064, 390, 174, "11.30", "cents MAE\n目标 ≤10", { fill: C.amberPale, color: C.amber, valueSize: 38 });
  addText(slide, "piano-boundary", "N=33；MAE 只统计音名正确样本", { left: 1060, top: 592, width: 178, height: 48 }, { size: 14, color: C.muted, align: "center" });
  setNotes(slide, "说明固定切片前导空白、弱音门限、YIN 次谐波和高音偏调；不能以后验移动切片覆盖首次分数。", [
    "docs/experiments/stage4/piano-evaluation/raw/summary.json",
    "docs/experiments/stage4/piano-evaluation/failure_cases.csv",
    "docs/experiments/stage4/piano-evaluation/piano_accuracy_by_register.png",
    "docs/experiments/stage4/piano-evaluation/piano_cents_error.png",
  ]);
}

// 10. Realtime latency and stability.
{
  const slide = makeSlide("稳定器显著减抖，但首次 stable 延迟仍超标", 10, "09 / 实验结果");
  slide.charts.add("bar", {
    name: "latency-chart",
    position: { left: 42, top: 188, width: 640, height: 420 },
    categories: ["hop 512", "hop 1024", "hop 2048"],
    series: [{ name: "首次 stable P95 (ms)", values: [694.4, 656.0, 755.2], fill: C.blue }],
    hasLegend: false,
    dataLabels: { showValue: true, position: "outEnd" },
    chartFill: C.paper,
    chartLine: { style: "solid", width: 1, fill: C.grid },
    plotAreaFill: { type: "none" },
    xAxis: { visible: true, textStyle: { typeface: FONT, fontSize: 16, color: C.ink } },
    yAxis: {
      visible: true,
      min: 0,
      max: 800,
      majorUnit: 200,
      majorGridlines: { style: "solid", width: 1, fill: "#E3E9ED" },
      textStyle: { typeface: FONT, fontSize: 14, color: C.muted },
    },
    barOptions: { direction: "column", grouping: "clustered", gapWidth: 90 },
  });
  addMetric(slide, "best-p95", 732, 190, 228, "656.0 ms", "最低 P95\n目标 ≤500", { fill: C.redPale, color: C.red });
  addMetric(slide, "jitter", 986, 190, 228, "0.0441→\n0.00351", "hop 1024\n标签变化率", { fill: C.greenPale, color: C.green });
  addCard(slide, "latency-boundary", 732, 406, 482, 202, "测量边界", "从后端内存中的稳态片段开始，不含麦克风、网络与 UI paint；浏览器端到端只会更长。", { fill: C.amberPale, accent: C.amber, bodySize: 18 });
  setNotes(slide, "单窗 CPU 不是主要瓶颈，窗口累积、3 票稳定和拒识等待主导。", [
    "docs/experiments/stage4/isolated-holdout-ablations/summary.json",
    "docs/experiments/stage4/isolated-holdout-ablations/stability_latency.png",
  ]);
}

// 11. Engineering metrics.
{
  const slide = makeSlide("工程闭环可复现，但证据等级仍需讲清", 11, "10 / 工程质量");
  addMetric(slide, "backend", 42, 218, 364, "618", "后端测试通过\n2 个固定短夹具警告", { fill: C.pale });
  addMetric(slide, "frontend", 458, 218, 364, "136", "前端测试通过\n四项覆盖率 >80%", { fill: C.pale });
  addMetric(slide, "soak", 874, 218, 364, "600.094 s", "L3 合成网络\n1942/1942 · 0 error", { fill: C.greenPale, color: C.green });
  addText(slide, "engineering-detail", "npm audit 0  ·  类型/构建/12 个资源预算通过  ·  暖机后 RSS 最大采样增长约 11.79 MiB", {
    left: 42, top: 454, width: 1196, height: 54,
  }, { size: 21, color: C.blue, bold: true, align: "center" });
  addText(slide, "engineering-boundary", "600 秒只覆盖单 Uvicorn 主进程与合成 PCM；不代表 Chrome / Edge / 麦克风 / 真实乐器。", {
    left: 120, top: 548, width: 1040, height: 58,
  }, { size: 20, color: C.red, bold: true, align: "center" });
  setNotes(slide, "补充正式 run ID 与 revision；78 ms 是五探针整轮 P95，不是 UI 稳定显示延迟。", [
    "docs/acceptance/evidence/2026-08-12-stage6-system-soak-v2.json",
    "docs/acceptance/evidence/2026-08-12-stage6-system-soak-v2.md",
    "docs/acceptance/STAGE6_SYSTEM_ACCEPTANCE.md",
  ]);
}

// 12. Contributions and limitations.
{
  const slide = makeSlide("贡献不是回避失败，而是把失败变成可复测问题", 12, "11 / 贡献与局限");
  addCard(slide, "contribution", 42, 176, 566, 196, "工程贡献", "三条可解释实时链；24 类拒识与稳定化；练习闭环；来源隔离评测；一键系统门禁。", { fill: C.greenPale, accent: C.green });
  addCard(slide, "quality", 630, 176, 608, 196, "研究发现", "受控稳态和弦可行；跨演奏者、钢琴与首次稳定延迟决定真实实用性。", { fill: C.pale });
  addCard(slide, "pending", 42, 396, 566, 222, "最终人工 PENDING", "Chrome / Edge、20 次启停、真实设备 10 分钟、吉他/钢琴/和弦/练习和最终成片。", { fill: C.redPale, accent: C.red });
  addCard(slide, "future", 630, 396, 608, 222, "下一步优先级", "新 holdout → voicing/偏调补偿 → 置信时序 → AudioWorklet 与统一 UI paint 时间戳。", { fill: C.amberPale, accent: C.amber });
  setNotes(slide, "明确最终人工仍待完成，不能把一次 B5 波动截图剪成稳定识别证据。", [
    "docs/KNOWN_ISSUES_AND_FUTURE_WORK.md",
    "docs/acceptance/STAGE6_CROSS_BROWSER_MANUAL_ACCEPTANCE.md",
    "docs/acceptance/evidence/2026-08-01-piano-b5-live-observation.md",
  ]);
}

// 13. Closing.
{
  const slide = presentation.slides.add();
  slide.background.fill = C.bg;
  addText(slide, "closing-eyebrow", "SMARTTUNER  /  结论", { left: 42, top: 42, width: 320, height: 34 }, {
    size: 18, color: C.blue, bold: true,
  });
  addText(slide, "closing-title", "完整闭环已经形成\n真正的难题仍在泛化与延迟", { left: 42, top: 164, width: 1000, height: 240 }, {
    size: 66, color: C.ink, bold: true, valign: "bottom",
  });
  addText(slide, "closing-subtitle", "轻量算法可以成为可解释、可评估的毕业设计原型；\n它还不是已经完成真实设备普适验证的产品。", {
    left: 42, top: 510, width: 850, height: 100,
  }, { size: 27, color: C.blue, bold: true });
  addText(slide, "closing-thanks", "谢谢 · 请批评指正", { left: 940, top: 566, width: 280, height: 56 }, {
    size: 24, color: C.muted, align: "right",
  });
  slides.push(slide);
  setNotes(slide, "结论用限定语：在受控和弦与工程链路可行，跨域、钢琴和端到端仍需改进。", [
    "docs/thesis/SMARTTUNER_THESIS_DRAFT.md section 9",
    "docs/TEST_AND_EVALUATION_REPORT.md",
  ]);
}

async function writeBlob(target, blob) {
  await fs.writeFile(target, new Uint8Array(await blob.arrayBuffer()));
}

await fs.mkdir(path.dirname(OUTPUT), { recursive: true });
await fs.mkdir(QA_DIR, { recursive: true });

for (const [index, slide] of presentation.slides.items.entries()) {
  const stem = `slide-${String(index + 1).padStart(2, "0")}`;
  const png = await presentation.export({ slide, format: "png", scale: 1 });
  await writeBlob(path.join(QA_DIR, `${stem}.png`), png);
  const layout = await slide.export({ format: "layout" });
  await fs.writeFile(path.join(QA_DIR, `${stem}.layout.json`), await layout.text(), "utf8");
}

const montage = await presentation.export({ format: "webp", montage: true, scale: 1 });
await writeBlob(path.join(QA_DIR, "deck-montage.webp"), montage);
const pptx = await PresentationFile.exportPptx(presentation);
await pptx.save(OUTPUT);

console.log(JSON.stringify({ output: OUTPUT, qaDir: QA_DIR, slides: slides.length }, null, 2));
