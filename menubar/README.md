# macOS 顶部菜单栏实时小组件（HomeAQI.app）

纯原生 Swift（AppKit `NSStatusBar`）编写，极低内存占用，不在 Dock 栏显示图标。每 5 秒自动拉取本机 `http://127.0.0.1:8080/api/summary`：

- 顶部菜单栏显示 **彩色状态圆点 + 实时 AQI 与 PM2.5**（如 `● AQI 46 · 32µg`）
- 点击展开所有已上线房间的 **实时 / 1h / 24h AQI、PM2.5/PM10/PM1.0、温湿度与 GB/T 18883 达标状态**
- 支持一键打开本地网页看板、手动刷新与退出；后续接入卧室、厨房等更多节点时自动展示

## 编译与运行

```bash
cd /Volumes/dcf/inspire/aqi/menubar
bash build.sh
open HomeAQI.app
```

如需指向非默认端口或局域网其他主机，可通过环境变量启动：

```bash
AQI_SERVER_URL="http://192.168.31.70:8080" ./HomeAQI.app/Contents/MacOS/HomeAQI
```

如需开机自启，可在 macOS **系统设置 → 通用 → 登录项与扩展** 中把 `HomeAQI.app` 加入登录项。
