# 项目当前进度与到货后续步骤

> 最后更新：2026-12-01  
> 私有仓库：https://github.com/starefarm/home-aqi（前期私有，跑通完善后开源）

## 1. 已确定的技术与产品方案

- **部署规模**：当前按 **一室一厅 + 厨房（3 节点：`living` / `bedroom` / `kitchen`）** 起步；服务端与看板原生支持动态扩展到三室两厅、书房、阳台等任意多点位（最多 10 种内置曲线配色，自适应卡片网格，零改代码）。
- **传感器策略**：
  - 当前：**攀藤 PMS5003（颗粒物）+ Sensirion SHT40（温湿度）+ 1.3 寸 SH1106 OLED（选配，首台原型已配）**。
  - 可选扩展：甲醛（`packages/sensor_hcho_sfa30.yaml`）、CO₂（`packages/sensor_co2_scd40.yaml`）均已预留。
  - 未来升级：Sensirion **SEN66**（`packages/sensor_sen66.yaml`）作为未来替换升级项。
- **软件栈**：ESPHome（MQTT 上报原始值，PMS 120s 间歇采样延寿） → 本机 Mac 跑 Mosquitto + 轻量 `aqi-server`（FastAPI + SQLite + 本地 uPlot 单页看板，服务端统一做 EPA 2021 湿度修正、并排线性校准、中国 HJ 633-2012 AQI 与 GB/T 18883-2022 达标判定）。

## 2. 已完成事项

- [x] 调研 GitHub 同类开源项目并吸收优点（见 [github_references.md](github_references.md)）
- [x] 完成 ESPHome 模块化固件（含 `living` / `bedroom` / `kitchen` 及 `display_oled_13.yaml`、`sensor_hcho_sfa30.yaml`、`sensor_co2_scd40.yaml`、`sensor_sen66.yaml`）
- [x] 完成本机采集服务、单页暗色看板、模拟数据生成器与 `calibrate` 并排校准工具，7 项单元测试全部通过，已在浏览器验证 48h 模拟数据展示
- [x] 完成参数化 OpenSCAD 3D 打印外壳（[../enclosure/aqi_enclosure.scad](../enclosure/aqi_enclosure.scad)），已按 1.3 寸 OLED 实测尺寸做好正面开窗与安装柱
- [x] 推送至 GitHub 私有仓库 `starefarm/home-aqi`
- [x] 完成 **第 1 个原型节点** 淘宝选型与加购

### 第 1 个原型节点已选定硬件明细

| 器件 | 具体型号 / 规格 | 关键注意事项 |
|---|---|---|
| 主控 | ESP32-C3 SuperMini（黑色，焊针向下，已焊排针） | 固件已设 `output_power: 8.5dB` 缓解陶瓷天线掉线 |
| 颗粒物 | 攀藤 PMS5003（G5）+ 8 针转接板 + 排线 | `VCC` 必须接 `5V`；`TX/RX` 都要接以支持间歇休眠 |
| 温湿度 | GY-SHT40 模块（I²C 地址 `0x44`） | **收货确认排针是否已焊**；接 `3.3V / GND / GPIO6 / GPIO7` |
| 屏幕 | 1.3 寸 4 针 I²C 白色 OLED（SH1106 128×64，已焊排针，地址 `0x3C`） | PCB `36.2×31.5 mm`；⚠️ **引脚顺序为 `VCC - GND - SCL - SDA`**，切勿接反 |
| 原型辅料 | 400 孔面包板 + 公对母/母对母杜邦线（21cm） | 需自备一根**支持数据传输**的 USB-C 线用于首次刷机 |

## 3. 硬件到货后的下一步（回来直接从这里接着做）

1. **检查与面包板接线**
   - 确认 SHT40 排针已焊接；按 [bom.md](bom.md) 接线表在 400 孔面包板上接好 ESP32-C3 + PMS5003 + SHT40 + 1.3 寸 OLED。
2. **启动本机 MQTT Broker（Mosquitto）**
   ```bash
   brew install mosquitto
   mosquitto -c /Volumes/dcf/inspire/aqi/mosquitto/mosquitto.conf -v
   ```
   并在路由器里给 Mac 设一个局域网固定 IP。
3. **刷入第 1 个节点固件（`living.yaml`）**
   ```bash
   cd /Volumes/dcf/inspire/aqi/firmware
   cp secrets.example.yaml secrets.yaml   # 填入 2.4GHz Wi-Fi 与 Mac 固定 IP
   uvx esphome run living.yaml            # 首次走 USB-C，之后可 Wi-Fi OTA
   ```
   验证：OLED 亮屏显示 `living`、PM2.5、温湿度，串口日志看到 MQTT 连接成功。
4. **切到真机数据并验证看板**
   ```bash
   cd /Volumes/dcf/inspire/aqi/server
   rm -f data/aqi.db                      # 清除之前的模拟数据
   .venv/bin/aqi-server --config config.yaml serve
   ```
   打开 `http://127.0.0.1:8080`，确认右上角 `MQTT 已连接` 变绿且客厅卡片刷新真机数值。
5. **批量扩展与外壳打印**
   - 原型验证无误后，复购卧室、厨房 2 套硬件（按需决定是否也配 1.3 寸 OLED；卧室如配屏可加夜间自动息屏）。
   - 用 OpenSCAD 从 [../enclosure/aqi_enclosure.scad](../enclosure/aqi_enclosure.scad) 导出 `body.stl` 和 `lid.stl`，打印 3 套 PETG 外壳。
   - 3 个节点装壳后并排运行 24–48h，按 [calibration.md](calibration.md) 运行 `aqi-server calibrate` 填入校准系数，再分房间壁挂部署。
