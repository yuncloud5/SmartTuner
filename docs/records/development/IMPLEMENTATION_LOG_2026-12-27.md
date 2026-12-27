# SmartTuner 开发记录｜2026-12-27

## 目标

完成 AR 视觉引导的第一步，提供摄像头采集与预览。无需实物钢琴或专用 AR 设备。

## 实现

- `Frontend/src/video/cameraCapture.ts` 通过 `getUserMedia({ video: true, audio: false })` 采集视频。重复请求复用进行中的授权，停止后到达的流立即释放。
- `Frontend/src/composables/useCamera.ts` 管理开启、取消、错误和断开状态，组件卸载时停止采集。
- `Frontend/src/components/CameraPreview.vue` 将流绑定到 video，支持播放失败重试。`/practice/piano` 提供可选预览。
- 摄像头请求与现有麦克风会话独立，视频仅在本地显示，无录制、上传或持久化。

## 使用与验证

在 `Frontend` 目录运行 `npm.cmd run dev`，打开终端显示的 localhost 地址下的 `/practice/piano`。点击开启并允许摄像头访问。关闭或切换页面后释放轨道。若权限被拒绝、没有设备或设备被占用，页面显示相应提示。

| 命令 | 本次结果 | 范围 |
| --- | --- | --- |
| `npm.cmd test` | 27 个文件、167 项通过 | 包括权限失败、取消后的迟到流、断开和播放重试 |
| `npm.cmd run build` | 类型检查、构建及 18 项资源预算通过 | 编译与打包 |
| `npm.cmd run test:browser:camera` | Chrome 虚拟摄像头通过 | 预览、关闭、重启及路由退出后的轨道释放 |

浏览器检查需要 Node.js 22 和 Chrome，可用 `CHROME_PATH` 指定路径。脚本使用虚拟摄像头并自动授权，未验证真实设备的权限弹窗、画质、设备占用行为或 Edge。

## 后续

使用打印或屏幕键盘图实现人工选点、坐标映射和 Canvas 目标高亮，再接入练习目标。使用未参与校准的参考点测量映射误差。真实摄像头及跨浏览器验收保持待完成。
