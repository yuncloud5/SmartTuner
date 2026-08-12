# SmartTuner 系统架构说明

## 1. 组件视图

```mermaid
flowchart TB
  subgraph Browser[Vue 3 浏览器端]
    Mic[microphone.ts] --> Ws[三类 WebSocket 客户端]
    Ws --> Guard[协议校验与生命周期守卫]
    Guard --> Stores[Pinia stores]
    Stores --> Views[Tuner / Piano / Chord / Practice]
    Stores --> Hist[版本化 localStorage]
  end
  subgraph Backend[FastAPI 后端]
    API[REST 与 WebSocket 路由] --> Buffer[连接级滑动缓冲]
    Buffer --> Pitch[YIN 单音链]
    Buffer --> Chroma[STFT 色度和弦链]
    Pitch --> Stable1[单音稳定与滞回]
    Chroma --> Stable2[和弦投票与拒识]
  end
  Ws <--> API
  subgraph Evaluation[离线评测]
    Manifest[严格 manifest] --> Runner[同构 runner]
    Runner --> Raw[预测/混淆/summary]
    Raw --> Publication[暂存与发布]
  end
```

## 2. 目录职责

- `Backend/app/api`：REST/WS 边界、请求校验、序列化、连接隔离。
- `Backend/app/audio`、`pitch`、`music`、`tuning`、`piano`：预处理、YIN、音符换算和单音产品逻辑。
- `Backend/app/chord`：产品 STFT 色度、模板分类、解释模型。
- `Backend/app/realtime`：缓冲、调音器、单音/和弦稳定器。
- `Backend/app/evaluation`：manifest、音频准备、指标、runner、CQT 评测和发布。
- `Frontend/src/audio`、`api`：媒体资源和协议客户端。
- `Frontend/src/stores`、`views`、`components`：状态协调和用户界面。
- `Frontend/src/practice`：纯函数预设、状态机、评分和历史。
- `scripts`、`Backend/scripts`：公开数据、实验、网络 smoke、持续运行和一键门禁。

## 3. 实时序列

```mermaid
sequenceDiagram
  participant U as 用户
  participant V as Vue 页面
  participant M as 麦克风
  participant W as WebSocket
  participant B as FastAPI
  participant A as 识别器/稳定器
  U->>V: 点击开始
  V->>M: 请求权限并取得实际采样率
  V->>W: 建立带 sample_rate 的连接
  W->>B: 升级连接
  loop 每个 PCM 分包
    M-->>V: Float32 单声道帧
    V->>W: 复制并发送 little-endian PCM
    W->>B: 二进制消息
    B->>A: 滑窗、分析、稳定化
    A-->>B: 原始解释与显示决策
    B-->>V: JSON
    V->>V: 校验生命周期/协议后更新 store
  end
  U->>V: 点击停止
  V->>V: 先使 lifecycle 失效
  V->>W: 关闭连接
  V->>M: 断开节点并停止 tracks
```

## 4. 关键架构决策

1. REST 无状态、WebSocket 有状态：单窗调试不能带入上一请求；实时显示需要连接级时间上下文。
2. 识别与目标匹配分离：调弦配置不改变 YIN，只决定检测后的最近目标。
3. 连接级稳定器：不同浏览器标签页或重连不会共享票数。
4. CPU 分析放在线程池：避免阻塞事件循环；它不是多 worker 性能结论。
5. 练习状态机为纯函数：时间、识别事件和跳过操作可确定性测试，页面只管理资源。
6. 评测器与产品边界显式：离线 CQT 可以研究分类上限，但不能冒充产品 STFT。
7. 证据先于结论：Stage 6 报告绑定 Git revision、配置、进程身份和 run ID。

## 5. 故障边界

麦克风未授权发生在浏览器端；连接失败发生在前后端边界；非法 PCM 和采样率发生在 API；无音高/拒识发生在算法；旧回调污染发生在生命周期；历史损坏发生在持久化。调试时应按这条边界从外向内定位，不应先改算法阈值。

