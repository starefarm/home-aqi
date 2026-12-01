# GitHub 开源同类项目调研与借鉴

在搭建本项目前，调研了 GitHub 上主流的 ESP32 + 攀藤 PMS 空气质量监测开源项目，梳理出各自优缺点与我们借鉴/改进的点。

## 1. 代表性开源项目

| 项目 | 协议 | 特点 | 局限 |
|---|---|---|---|
| **[MallocArray/airgradient_esphome](https://github.com/MallocArray/airgradient_esphome)** | GPL-3.0 | 模块化 ESPHome `packages/` 设计非常清晰；内置 **EPA 2021 PM2.5 湿度修正** 和 **PMS 延长寿命（extended life）** 间歇采样方案 | 深度绑定 AirGradient 硬件与 Home Assistant |
| **[Open-Air-Foundation/firmware-one-openair](https://github.com/Open-Air-Foundation/firmware-one-openair)** | CC-BY-SA-4.0 | AirGradient ONE 官方固件与开源外壳，文档和校准研究非常扎实 | C++ Arduino 固件为主，偏向配套商业套件 |
| **[koenvervloesem/ESPHome-Air-Quality-Monitor](https://github.com/koenvervloesem/ESPHome-Air-Quality-Monitor)** | MIT | ESPHome 节点配置干净、适合学习 | 面向单设备 + Home Assistant |
| **[Verstreubulator/aq-monitor](https://github.com/Verstreubulator/aq-monitor)** | MIT | 考虑了多房间监测与看板卡片、用过滤器减少网络噪音 | 同样依赖完整的 Home Assistant 栈 |
| **[opendata-stuttgart/sensors-software](https://github.com/opendata-stuttgart/sensors-software)** (Sensor.Community / Airrohr) | GPL-3.0 | 社区庞大、支持数十种颗粒物与温湿度传感器 | 固件较重，默认不做湿度修正，面向室外公开地图上报 |
| **[geerlingguy/airgradient-prometheus](https://github.com/geerlingguy/airgradient-prometheus)** | MIT | 轻量采集导出到 Prometheus/Grafana | 需要额外部署 Prometheus + Grafana |

## 2. 本项目的借鉴与改进

1. **借鉴 `airgradient_esphome` 的模块化 `packages/` + EPA 2021 湿度修正 + 间歇采样**
   - 节点 YAML 通过 `packages:` 组合，未来把攀藤 PMS 升级成 SEN66、或可选加上 SFA30 甲醛传感器时，只需改两行注释。
   - 同时接入 PMS 的 TX/RX 引脚并配置 `update_interval: 120s`，让 ESPHome 自动休眠并在读数前 30s 唤醒风扇，大幅延长激光与风扇寿命、降低卧室噪声。
2. **改进：所有修正与 AQI 计算放到本机服务端，节点只报原始值**
   - 多数开源项目把校准系数写死在固件里，重标定要重新刷机且无法回溯历史数据。
   - 本项目在 SQLite 中保存原始读数，服务端读取时动态叠加**并排线性校准 + 温度自热导致的湿度重算 + EPA 2021 湿度修正**，重校准零刷机、且历史曲线自动刷新。
3. **改进：去掉 Home Assistant / InfluxDB / Grafana 沉重栈，做一个单服务轻量看板**
   - 一室一厅加厨房只需一个清晰的看板，不需要维护 4 个容器。
   - 本机只需 `mosquitto` + 本项目 `aqi-server`（FastAPI + SQLite + 本地内置 uPlot），开箱即用、离线可用、Mac 上几乎零资源占用。
4. **改进：自带多节点并排校准命令（`aqi-server calibrate`）**
   - 三台便宜的攀藤 PMS 之间存在台间误差；放一起跑 24–48 小时后运行一条命令，即可拟合出每个节点的 `a, b` 系数和 $R^2$ 质量检查。
5. **改进：遵循中国国标**
   - 默认支持中国 **HJ 633-2012** AQI 分段（同时可一键切换 US EPA 2024），并在卡片上直接对照 **GB/T 18883-2022** 室内限值（PM2.5 24h ≤ 50 µg/m³、PM10 24h ≤ 100 µg/m³，未来开启 CO₂/甲醛也会自动显示达标标签）。
