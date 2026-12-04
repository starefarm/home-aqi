# Home AQI — ESP32 多房间空气质量监测系统

基于 **ESP32-C3 + 攀藤 PMS5003/PMSA003 + SHT40** 的低成本、高精度家庭多点位空气质量监测方案。
默认面向 **一室一厅 + 厨房（3 节点）**，所有节点通过家庭 Wi-Fi / MQTT 上报原始数据到本机 Mac，由轻量级本机服务完成**湿度修正、多节点线性校准、AQI 计算、SQLite 存储与单页实时看板展示**。

> 架构完全模块化：当前以低成本攀藤方案起步，已预留 **Sensirion SEN66（未来替换升级）**、**SFA30（可选甲醛）**、**SCD40（可选 CO₂）** 的即插即用固件包与看板自适应支持。

## 架构概览

```text
[客厅 ESP32-C3 + PMS + SHT40] ──┐
[卧室 ESP32-C3 + PMS + SHT40] ──┼── Wi-Fi / MQTT (aqi/<node>/<metric>) ──▶ [本机 Mac]
[厨房 ESP32-C3 + PMS + SHT40] ──┘                                           ├─ Mosquitto (MQTT Broker :1883)
                                                                            └─ aqi-server (FastAPI + SQLite + uPlot :8080)
                                                                                 ├─ EPA 2021 湿度修正 + 并排校准
                                                                                 ├─ 中国 HJ 633-2012 / US EPA AQI
                                                                                 └─ 浏览器实时看板（无需 Grafana）
```

## 目录结构

```text
├── firmware/                 # ESPHome 固件（模块化 packages + 3 房间配置）
│   ├── living.yaml           # 客厅节点
│   ├── bedroom.yaml          # 卧室节点
│   ├── kitchen.yaml          # 厨房节点
│   ├── secrets.example.yaml  # Wi-Fi / MQTT 密钥模板
│   └── packages/             # 可组合传感器包（PMS / SHT40 / 可选 SFA30 / SCD40 / 未来 SEN66）
├── server/                   # 本机采集、修正、校准与 Web 看板服务（Python）
│   ├── aqi_server/           # 核心代码与内置 uPlot 前端
│   ├── config.example.yaml   # 服务配置模板
│   └── tests/                # 单元测试
├── menubar/                  # macOS 原生菜单栏实时小组件（Swift）
├── ios/                      # iOS Scriptable 桌面 / 锁屏小组件
├── scripts/                  # macOS launchd 开机自启与副 IP 绑定脚本
├── enclosure/                # 3D 打印外壳（OpenSCAD 参数化模型 + 打印指南）
├── mosquitto/                # MQTT Broker 配置
├── docs/                     # 硬件 BOM、GitHub 同类调研、校准指南
└── docker-compose.yml        # 可选 Docker 部署方式
```

## 快速开始（macOS 本机运行，无需 Docker）

### 1. 启动 MQTT Broker（Mosquitto）

```bash
brew install mosquitto
mosquitto -c mosquitto/mosquitto.conf -v
# 或注册为后台服务后替换配置：brew services start mosquitto
```

### 2. 安装并启动本机服务与看板

```bash
cd server
cp config.example.yaml config.yaml
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# 没有硬件时，先灌入 48 小时模拟数据体验看板：
aqi-server --config config.yaml simulate backfill --hours 48

# 启动服务，浏览器访问 http://127.0.0.1:8080
aqi-server --config config.yaml serve
```

> 如果偏好 Docker，也可以复制 `server/config.example.yaml` 为 `server/config.yaml` 后执行 `docker compose up -d`。

### 3. 刷写 ESP32-C3 节点（ESPHome）

```bash
cd firmware
cp secrets.example.yaml secrets.yaml
# 编辑 secrets.yaml：填入 2.4GHz Wi-Fi 密码与 Mac 的局域网固定 IP

# 首次通过 USB-C 刷入客厅节点（之后全部支持 Wi-Fi OTA 无线更新）
uvx esphome run living.yaml
uvx esphome run bedroom.yaml
uvx esphome run kitchen.yaml
```

## 相关文档

- **[当前进度与到货后续步骤（断点续做指南）](docs/progress.md)**
- [硬件清单与接线表（3 节点约 ¥320–495，含 1.3 寸 OLED 选配）](docs/bom.md)
- [3D 打印外壳模型与打印建议](enclosure/README.md)
- [并排校准与 EPA 2021 湿度修正指南](docs/calibration.md)
- [GitHub 同类开源项目调研与改进点](docs/github_references.md)

## 未来升级路线

- [x] 软件骨架、轻量看板、3D 外壳模型与首台原型选型
- [x] 第 1 台原型节点（客厅，含 1.3 寸 OLED）接线、刷机与真机联调
- [x] macOS 原生菜单栏小组件、launchd 自启与 iOS Scriptable 桌面小组件
- [ ] 复购卧室/厨房节点、3D 打印 3 套外壳与 48h 并排校准
- [ ] 后续如换房（三室两厅等）按需增配节点（看板自动扩展）
- [ ] 可选：为新家具/装修房间启用 `sensor_hcho_sfa30.yaml`（甲醛）
- [ ] 可选：为卧室启用 `sensor_co2_scd40.yaml`（CO₂）
- [ ] 未来：客厅基准节点替换为 Sensirion SEN66（`sensor_sen66.yaml`）
- [x] 公开开源（MIT License）
