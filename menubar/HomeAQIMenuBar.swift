import AppKit
import Foundation

// MARK: - API Models

struct AqiInfo: Decodable {
    let aqi: Int
    let level: String
    let color: String
    let primary: String?
}

struct ComplianceItem: Decodable {
    let metric: String
    let label: String
    let value: Double
    let limit: Double
    let unit: String
    let window: String
    let ok: Bool
}

struct NodeExtra: Decodable {
    let kind: String?
    let pres_trend: String?
    let pres_delta_hpa: Double?
    let altitude_m: Double?
    let sea_level_hpa: Double?
    let city: String?
    let fw_version: Int?
}

struct NetworkStatus: Decodable {
    let expected_lan_ip: String?
    let expected_lan_ips: [String]?
    let missing_lan_ips: [String]?
    let local_ips: [String]?
    let lan_ip_ok: Bool
}

struct NodeSummary: Decodable {
    let id: String
    let name: String
    let device: String?
    let online: Bool
    let last_seen: Double?
    let current: [String: Double]
    let last_known: [String: Double]?
    let pm25_raw: Double?
    let pm25_correction: String?
    let aqi_now: AqiInfo?
    let aqi_1h: AqiInfo?
    let aqi_24h: AqiInfo?
    let compliance: [ComplianceItem]
    let extra: NodeExtra?
}

struct SummaryResponse: Decodable {
    let title: String
    let generated_at: Double
    let aqi_standard: String
    let pm_correction: String
    let mqtt_connected: Bool
    let network: NetworkStatus?
    let house_aqi: AqiInfo?
    let nodes: [NodeSummary]
}

// MARK: - Helpers

func colorFromHex(_ hex: String) -> NSColor {
    let cleaned = hex.trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
    guard cleaned.count == 6, let rgb = UInt64(cleaned, radix: 16) else {
        return .systemGray
    }
    let r = CGFloat((rgb >> 16) & 0xFF) / 255.0
    let g = CGFloat((rgb >> 8) & 0xFF) / 255.0
    let b = CGFloat(rgb & 0xFF) / 255.0
    return NSColor(srgbRed: r, green: g, blue: b, alpha: 1.0)
}

func makeDotImage(color: NSColor, diameter: CGFloat = 9.0) -> NSImage {
    let size = NSSize(width: diameter + 2, height: diameter + 2)
    let image = NSImage(size: size)
    image.lockFocus()
    color.setFill()
    let rect = NSRect(x: 1, y: 1, width: diameter, height: diameter)
    let path = NSBezierPath(ovalIn: rect)
    path.fill()
    image.unlockFocus()
    image.isTemplate = false
    return image
}

func formatAgo(_ ts: Double?) -> String {
    guard let ts else { return "从未上报" }
    let diff = max(0, Int(Date().timeIntervalSince1970 - ts))
    if diff < 60 { return "\(diff) 秒前" }
    if diff < 3600 { return "\(diff / 60) 分钟前" }
    return "\(diff / 3600) 小时前"
}

// MARK: - App Delegate

@MainActor
final class MenuBarAppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private var timer: Timer?
    private let baseURL: String
    private let session: URLSession
    private var latestSummary: SummaryResponse?
    private var lastError: String?

    override init() {
        let envURL = ProcessInfo.processInfo.environment["AQI_SERVER_URL"] ?? "http://127.0.0.1:8080"
        self.baseURL = envURL.hasSuffix("/") ? String(envURL.dropLast()) : envURL
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 4
        config.timeoutIntervalForResource = 5
        self.session = URLSession(configuration: config)
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.imagePosition = .imageLeading
            button.font = NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)
            button.image = makeDotImage(color: .systemGray)
            button.title = " AQI --"
        }
        rebuildMenu()
        fetchSummary()

        timer = Timer.scheduledTimer(withTimeInterval: 5.0, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.fetchSummary()
            }
        }
    }

    @objc private func refreshNow() {
        fetchSummary()
    }

    @objc private func openDashboard() {
        if let url = URL(string: baseURL) {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func quitApp() {
        NSApplication.shared.terminate(nil)
    }

    private func fetchSummary() {
        guard let url = URL(string: "\(baseURL)/api/summary") else { return }
        var req = URLRequest(url: url)
        req.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData

        session.dataTask(with: req) { [weak self] data, response, error in
            guard let self else { return }
            if let error {
                Task { @MainActor in
                    self.lastError = "服务未连接：\(error.localizedDescription)"
                    self.latestSummary = nil
                    self.updateUI()
                }
                return
            }
            guard let data,
                  let http = response as? HTTPURLResponse,
                  (200..<300).contains(http.statusCode) else {
                Task { @MainActor in
                    self.lastError = "服务返回异常状态"
                    self.latestSummary = nil
                    self.updateUI()
                }
                return
            }
            do {
                let decoded = try JSONDecoder().decode(SummaryResponse.self, from: data)
                Task { @MainActor in
                    self.latestSummary = decoded
                    self.lastError = nil
                    self.updateUI()
                }
            } catch {
                Task { @MainActor in
                    self.lastError = "数据解析失败：\(error.localizedDescription)"
                    self.updateUI()
                }
            }
        }.resume()
    }

    private func updateUI() {
        guard let button = statusItem.button else { return }
        if let summary = latestSummary {
            let onlineNodes = summary.nodes.filter { $0.online }
            let ipMissing = (summary.network?.lan_ip_ok == false)
            let stmOnline = onlineNodes.first { $0.extra?.kind == "stm32_env" }

            if let house = summary.house_aqi {
                button.image = makeDotImage(color: colorFromHex(house.color))
                if let stm = stmOnline, let t = stm.current["temperature"] {
                    button.title = String(format: " AQI %d · %.1f°C", house.aqi, t)
                } else if let pmNode = onlineNodes.first(where: { $0.current["pm25"] != nil }),
                          let pm25 = pmNode.current["pm25"] {
                    button.title = String(format: " AQI %d · %.0fµg", house.aqi, pm25)
                } else {
                    button.title = " AQI \(house.aqi) \(house.level)"
                }
            } else if let stm = stmOnline, let t = stm.current["temperature"] {
                button.image = makeDotImage(color: .systemPurple)
                if let h = stm.current["humidity"], let alt = stm.extra?.altitude_m ?? stm.current["altitude"] {
                    button.title = String(format: " %.1f°C · %.0f%% · %.0fm", t, h, alt)
                } else if let h = stm.current["humidity"] {
                    button.title = String(format: " %.1f°C · %.0f%%", t, h)
                } else {
                    button.title = String(format: " %.1f°C", t)
                }
            } else if !onlineNodes.isEmpty {
                button.image = makeDotImage(color: .systemBlue)
                button.title = " 环境在线"
            } else if ipMissing {
                button.image = makeDotImage(color: .systemOrange)
                button.title = " 缺少副IP"
            } else {
                button.image = makeDotImage(color: .systemGray)
                button.title = " 环境离线"
            }
        } else {
            button.image = makeDotImage(color: .systemRed)
            button.title = " 服务断开"
        }
        rebuildMenu()
    }

    private func addDisabledItem(_ menu: NSMenu, title: String, indent: Int = 0) {
        let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        item.isEnabled = false
        item.indentationLevel = indent
        menu.addItem(item)
    }

    private func rebuildMenu() {
        let menu = NSMenu()
        menu.autoenablesItems = false

        if let summary = latestSummary {
            let titleText: String
            if let house = summary.house_aqi {
                titleText = "\(summary.title) · 实时 AQI \(house.aqi)（\(house.level)）"
            } else {
                titleText = "\(summary.title) · 等待数据"
            }
            addDisabledItem(menu, title: titleText)

            let mqttState = summary.mqtt_connected ? "MQTT 已连接" : "MQTT 未连接"
            let df = DateFormatter()
            df.dateFormat = "HH:mm:ss"
            let timeStr = df.string(from: Date(timeIntervalSince1970: summary.generated_at))
            addDisabledItem(menu, title: "\(mqttState) · 更新于 \(timeStr)")
            if let net = summary.network, !net.lan_ip_ok {
                let missing = (net.missing_lan_ips?.isEmpty == false ? net.missing_lan_ips! : (net.expected_lan_ip.map { [$0] } ?? []))
                if !missing.isEmpty {
                    addDisabledItem(menu, title: "⚠️ 本机未绑定 \(missing.joined(separator: ", "))，对应网段无法直连")
                }
            }
            menu.addItem(.separator())

            if summary.nodes.isEmpty {
                addDisabledItem(menu, title: "暂无已接入传感器节点")
            } else {
                for node in summary.nodes {
                    let vals = node.online ? node.current : (node.last_known ?? node.current)
                    let staleSuffix = (!node.online && !vals.isEmpty) ? " · 上次" : ""
                    let devTag: String
                    if let dev = node.device {
                        if let fw = node.extra?.fw_version {
                            devTag = " [\(dev) v\(fw)]"
                        } else {
                            devTag = " [\(dev)]"
                        }
                    } else {
                        devTag = ""
                    }
                    let rssiText = vals["rssi"].map { String(format: " · %.0f dBm", $0) } ?? ""
                    let statusDesc = node.online
                        ? "在线 · \(formatAgo(node.last_seen))\(rssiText)"
                        : "离线 · \(formatAgo(node.last_seen))"
                    let header = NSMenuItem(title: "\(node.name)\(devTag)（\(statusDesc)）", action: nil, keyEquivalent: "")
                    header.isEnabled = false
                    if let aqiMain = node.aqi_now ?? node.aqi_1h, node.online {
                        header.image = makeDotImage(color: colorFromHex(aqiMain.color), diameter: 8)
                    } else if node.online {
                        header.image = makeDotImage(color: .systemPurple, diameter: 8)
                    } else {
                        header.image = makeDotImage(color: .systemGray, diameter: 8)
                    }
                    menu.addItem(header)

                    if let nowAqi = node.aqi_now ?? node.aqi_1h {
                        var parts = ["实时 AQI \(nowAqi.aqi)（\(nowAqi.level)）"]
                        if let a1 = node.aqi_1h { parts.append("1h: \(a1.aqi)") }
                        if let a24 = node.aqi_24h { parts.append("24h: \(a24.aqi)") }
                        addDisabledItem(menu, title: parts.joined(separator: "  |  "), indent: 1)
                    }

                    var pmParts: [String] = []
                    if let pm25 = vals["pm25"] {
                        if node.online, let raw = node.pm25_raw, abs(raw - pm25) >= 0.5 {
                            pmParts.append(String(format: "PM2.5: %.1f (原%.0f)", pm25, raw))
                        } else {
                            pmParts.append(String(format: "PM2.5: %.1f", pm25))
                        }
                    }
                    if let pm10 = vals["pm10"] {
                        pmParts.append(String(format: "PM10: %.1f", pm10))
                    }
                    if let pm1 = vals["pm1"] {
                        pmParts.append(String(format: "PM1: %.0f", pm1))
                    }
                    if !pmParts.isEmpty {
                        addDisabledItem(menu, title: pmParts.joined(separator: "  ") + " µg/m³\(staleSuffix)", indent: 1)
                    }
                    if let pm03 = vals["pm03_count"] {
                        addDisabledItem(menu, title: String(format: "粒子数 (≥0.3µm): %.0f 个/0.1L%@", pm03, staleSuffix), indent: 1)
                    }

                    var envParts: [String] = []
                    if let temp = vals["temperature"] {
                        envParts.append(String(format: "温度: %.1f °C", temp))
                    }
                    if let hum = vals["humidity"] {
                        envParts.append(String(format: "湿度: %.1f%%", hum))
                    }
                    if let co2 = vals["co2"] {
                        envParts.append(String(format: "CO₂: %.0f ppm", co2))
                    }
                    if let hcho = vals["hcho"] {
                        envParts.append(String(format: "甲醛: %.1f µg/m³", hcho))
                    }
                    if !envParts.isEmpty {
                        addDisabledItem(menu, title: envParts.joined(separator: "   ") + staleSuffix, indent: 1)
                    }

                    var baroParts: [String] = []
                    if let pres = vals["pressure"] {
                        let trendKey = node.extra?.pres_trend ?? "steady"
                        let trendStr = trendKey == "rising" ? "↑趋晴" : (trendKey == "falling" ? "↓趋阴" : "→平稳")
                        baroParts.append(String(format: "气压: %.2f hPa (%@)", pres, trendStr))
                    }
                    if let alt = node.extra?.altitude_m ?? vals["altitude"] {
                        baroParts.append(String(format: "海拔: %.0f m", alt))
                    }
                    if !baroParts.isEmpty {
                        addDisabledItem(menu, title: baroParts.joined(separator: "   "), indent: 1)
                    }

                    for item in node.compliance {
                        let mark = item.ok ? "✓" : "!"
                        addDisabledItem(
                            menu,
                            title: String(format: "%@ %@ %@均值 %.1f/%.0f %@", mark, item.label, item.window, item.value, item.limit, item.unit),
                            indent: 1
                        )
                    }

                    menu.addItem(.separator())
                }
            }
        } else {
            addDisabledItem(menu, title: lastError ?? "正在连接本地看板服务…")
            addDisabledItem(menu, title: "目标地址：\(baseURL)")
            menu.addItem(.separator())
        }

        let openItem = NSMenuItem(title: "打开网页看板", action: #selector(openDashboard), keyEquivalent: "o")
        openItem.target = self
        menu.addItem(openItem)

        let refreshItem = NSMenuItem(title: "立即刷新", action: #selector(refreshNow), keyEquivalent: "r")
        refreshItem.target = self
        menu.addItem(refreshItem)

        menu.addItem(.separator())

        let quitItem = NSMenuItem(title: "退出", action: #selector(quitApp), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        statusItem.menu = menu
    }
}

// MARK: - Main

MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let delegate = MenuBarAppDelegate()
    app.delegate = delegate
    app.run()
}
