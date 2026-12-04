# iOS Scriptable 桌面 / 锁屏小组件

通过免费 App **Scriptable** 在 iPhone 桌面或锁屏实时展示家里的 AQI、PM2.5、PM10 与温湿度，点击小组件即可直接跳转到网页看板。

- **多地址自动切换**：在家优先连局域网 IP（如 `http://192.168.1.100:8080`），出门在外可自动切到 Tailscale IP（如 `http://100.x.y.z:8080`）。
- **多尺寸自适应**：支持小号（单房间大数字）、中号（自动并排展示最多 3 个房间）以及 iOS 锁屏组件。

## 安装步骤（2 分钟）

1. 在 iPhone App Store 免费下载 **Scriptable**。
2. 打开 Scriptable，点右上角 **`+`** 新建脚本，将 [HomeAQIWidget.js](HomeAQIWidget.js) 的全部代码粘贴进去，并将顶部 `ENDPOINTS` 改成你本机 Mac 的局域网 / Tailscale IP，命名为 **`HomeAQI`**（可先点右下角 `▶` 预览效果）。
3. 回到 iPhone 桌面长按空白处 → 左上角 **`+`** → 搜索 **Scriptable** → 选择「小号」或「中号」添加到桌面。
4. 长按刚添加的小组件 → **编辑小组件**：
   - **Script**：选择 `HomeAQI`
   - **When Interacting**：选择 `Open URL`（点击直接打开网页看板）
   - **Parameter**（可选）：留空自动展示当前最高 AQI 房间；填 `living` / `bedroom` / `kitchen` 可固定某个房间。
