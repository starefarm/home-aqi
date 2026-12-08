(() => {
  const METRIC_META = {
    pm25: { label: "PM2.5", unit: "µg/m³", fixed: 1 },
    pm10: { label: "PM10", unit: "µg/m³", fixed: 1 },
    pm1: { label: "PM1.0", unit: "µg/m³", fixed: 1 },
    pm03_count: { label: "≥0.3µm", unit: "/0.1L", fixed: 0 },
    temperature: { label: "温度", unit: "°C", fixed: 1 },
    humidity: { label: "湿度", unit: "%", fixed: 1 },
    pressure: { label: "气压", unit: "hPa", fixed: 2 },
    altitude: { label: "海拔", unit: "m", fixed: 1 },
    co2: { label: "CO₂", unit: "ppm", fixed: 0 },
    hcho: { label: "甲醛", unit: "µg/m³", fixed: 1 },
    voc_index: { label: "VOC指数", unit: "", fixed: 0 },
    nox_index: { label: "NOx指数", unit: "", fixed: 0 },
    aqi: { label: "AQI", unit: "", fixed: 0 },
  };

  const SERIES_COLORS = [
    "#58a6ff", "#a78bfa", "#3fb950", "#f0883e", "#ff7b72",
    "#39d353", "#e3b341", "#79c0ff", "#f778ba", "#56d4dd",
  ];

  let currentMetric = "pm25";
  let currentHours = 24;
  let chart = null;
  let lastHistory = null;
  let calFieldsLoaded = false;

  const $ = (id) => document.getElementById(id);

  function fmtTimeAgo(ts) {
    if (!ts) return "从未上报";
    const diff = Math.max(0, Math.round(Date.now() / 1000 - ts));
    if (diff < 60) return `${diff} 秒前`;
    if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
    if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前`;
    return `${Math.floor(diff / 86400)} 天前`;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function trendLabel(trend, delta) {
    const map = { rising: "↑ 趋晴", falling: "↓ 趋阴", steady: "→ 平稳" };
    const text = map[trend] || "→ 平稳";
    if (delta !== null && delta !== undefined && !Number.isNaN(Number(delta))) {
      const sign = Number(delta) >= 0 ? "+" : "";
      return `${text} (${sign}${Number(delta).toFixed(2)} hPa)`;
    }
    return text;
  }

  function ensureOptionalTabs(nodes, envEnabled) {
    const tabs = $("metric-tabs");
    const present = new Set();
    nodes.forEach((n) => {
      Object.keys(n.current || {}).forEach((k) => present.add(k));
      Object.keys(n.last_known || {}).forEach((k) => present.add(k));
    });
    if (envEnabled) {
      present.add("pressure");
      present.add("altitude");
    }
    for (const opt of ["pm03_count", "pressure", "altitude", "co2", "hcho", "voc_index", "nox_index"]) {
      const exists = tabs.querySelector(`button[data-metric="${opt}"]`);
      if (present.has(opt) && !exists) {
        const btn = document.createElement("button");
        btn.dataset.metric = opt;
        btn.textContent = METRIC_META[opt].label;
        tabs.appendChild(btn);
      }
    }
  }

  function renderStm32Card(node) {
    const extra = node.extra || {};
    const vals = node.online ? (node.current || {}) : (node.last_known || node.current || {});
    const isStale = !node.online && Object.keys(vals).length > 0;
    const temp = vals.temperature;
    const humi = vals.humidity;
    const pres = vals.pressure;
    const alt = extra.altitude_m !== null && extra.altitude_m !== undefined ? extra.altitude_m : vals.altitude;

    const statusText = node.online
      ? `在线 · ${fmtTimeAgo(node.last_seen)}`
      : `离线 · ${fmtTimeAgo(node.last_seen)}`;

    const deviceBadge = node.device
      ? `<span class="device-badge">${escapeHtml(node.device)}${extra.fw_version ? ` · v${extra.fw_version}` : ""}</span>`
      : "";

    const trendTxt = trendLabel(extra.pres_trend, extra.pres_delta_hpa);
    const baseSrc = extra.sea_level_source === "manual" ? "手动" : (extra.sea_level_source === "auto" ? "自动" : "默认");
    const seaText = extra.sea_level_hpa ? `${Number(extra.sea_level_hpa).toFixed(1)} hPa (${baseSrc})` : "--";

    const tiles = [
      { k: "温度", v: temp !== undefined ? Number(temp).toFixed(1) : "--", u: "°C", hint: isStale ? "上次读数" : "" },
      { k: "湿度", v: humi !== undefined ? Number(humi).toFixed(1) : "--", u: "%RH", hint: "" },
      { k: "气压", v: pres !== undefined ? Number(pres).toFixed(2) : "--", u: "hPa", hint: "" },
      { k: "防抖海拔", v: alt !== null && alt !== undefined ? Math.round(Number(alt)) : "--", u: "m", hint: extra.altitude_raw_m != null ? `原始 ${Number(extra.altitude_raw_m).toFixed(1)}m` : "" },
      { k: "海平面基准", v: extra.sea_level_hpa != null ? Number(extra.sea_level_hpa).toFixed(1) : "--", u: "hPa", hint: baseSrc },
      { k: "气压趋势", v: extra.pres_trend === "rising" ? "↑ 趋晴" : (extra.pres_trend === "falling" ? "↓ 趋阴" : "→ 平稳"), u: "", hint: extra.pres_delta_hpa != null ? `${extra.pres_delta_hpa >= 0 ? "+" : ""}${Number(extra.pres_delta_hpa).toFixed(2)} hPa` : "等待 15m 基准" },
    ];

    const metricsHtml = tiles.map((t) => `
      <div class="metric">
        <div class="k">${t.k}</div>
        <div class="v">${escapeHtml(t.v)}<span class="u">${t.u}</span></div>
        ${t.hint ? `<div class="raw">${escapeHtml(t.hint)}</div>` : ""}
      </div>`).join("");

    const chips = [];
    if (extra.city) chips.push(`<span class="chip info">城市 · ${escapeHtml(extra.city)}</span>`);
    chips.push(`<span class="chip ${node.online ? "ok" : "warn"}">${node.online ? "✓ 实时遥测" : "! 离线等待自动重连"}</span>`);
    if (extra.ota && extra.ota.version && (!extra.fw_version || extra.ota.version > extra.fw_version)) {
      chips.push(`<span class="chip warn">待升级 OTA v${extra.ota.version}</span>`);
    }

    return `
      <article class="card ${node.online ? "" : "offline"}" style="--accent: var(--accent-stm)">
        <div class="card-head">
          <div class="card-title">
            <h2>${escapeHtml(node.name)}</h2>
            ${deviceBadge}
          </div>
          <div class="status"><span class="dot ${node.online ? "on" : "off"}"></span>${escapeHtml(statusText)}</div>
        </div>
        <div class="aqi-row">
          <div class="hero-temp">${temp !== undefined ? Number(temp).toFixed(1) : "--"}<span class="hero-unit">°C</span></div>
          <div class="aqi-meta">
            <div class="aqi-level">${humi !== undefined ? `${Number(humi).toFixed(1)}% RH` : "等待上报"}</div>
            <div class="aqi-caption">${escapeHtml(isStale ? `上次读数 · ${trendTxt}` : trendTxt)}</div>
          </div>
          <div class="aqi-24">
            <div class="v" style="color:var(--accent-stm)">${alt !== null && alt !== undefined ? `${Math.round(Number(alt))} m` : "--"}</div>
            <div class="l">海拔 · ${escapeHtml(seaText)}</div>
          </div>
        </div>
        <div class="metrics">${metricsHtml}</div>
        <div class="chips">${chips.join("")}</div>
      </article>`;
  }

  function renderAqiCard(node) {
    const aqiMain = node.aqi_now || node.aqi_1h;
    const aqi1 = node.aqi_1h;
    const aqi24 = node.aqi_24h;
    const accent = aqiMain ? aqiMain.color : "#3b434f";
    const cur = node.online ? (node.current || {}) : (node.last_known || node.current || {});
    const isStale = !node.online && Object.keys(cur).length > 0;

    const metricKeys = ["pm25", "pm10", "pm1", "pm03_count", "temperature", "humidity", "pressure", "altitude", "co2", "hcho", "voc_index", "nox_index"]
      .filter((k) => cur[k] !== undefined && cur[k] !== null);

    const metricsHtml = metricKeys.map((k) => {
      const m = METRIC_META[k] || { label: k, unit: "", fixed: 1 };
      const val = Number(cur[k]).toFixed(m.fixed);
      let rawHint = "";
      if (k === "pm25" && node.online && node.pm25_raw !== null && node.pm25_raw !== undefined && node.pm25_correction && !node.pm25_correction.startsWith("none")) {
        rawHint = `<div class="raw">原始 ${Number(node.pm25_raw).toFixed(1)}</div>`;
      } else if (isStale && k === "pm25") {
        rawHint = `<div class="raw">上次读数</div>`;
      }
      return `
        <div class="metric">
          <div class="k">${m.label}</div>
          <div class="v">${val}<span class="u">${m.unit}</span></div>
          ${rawHint}
        </div>`;
    }).join("");

    const chipsHtml = (node.compliance || []).map((c) => {
      const cls = c.ok ? "ok" : "bad";
      const mark = c.ok ? "✓" : "!";
      return `<span class="chip ${cls}">${mark} ${escapeHtml(c.label)} ${c.window}均值 ${c.value}/${c.limit} ${escapeHtml(c.unit)}</span>`;
    }).join("");

    const rssi = cur.rssi !== undefined ? ` · ${cur.rssi} dBm` : "";
    const statusText = node.online ? `在线 · ${fmtTimeAgo(node.last_seen)}${rssi}` : `离线 · ${fmtTimeAgo(node.last_seen)}`;
    const primaryText = aqiMain && aqiMain.primary
      ? `${node.aqi_now ? "实时" : "1h均值"} · 首要污染物 ${aqiMain.primary}`
      : (aqiMain ? (node.aqi_now ? "实时颗粒物 AQI" : "1小时均值 AQI（离线前）") : "暂无足够数据");

    const deviceBadge = node.device
      ? `<span class="device-badge">${escapeHtml(node.device)}</span>`
      : "";

    return `
      <article class="card ${node.online ? "" : "offline"}" style="--accent: ${accent}">
        <div class="card-head">
          <div class="card-title">
            <h2>${escapeHtml(node.name)}</h2>
            ${deviceBadge}
          </div>
          <div class="status"><span class="dot ${node.online ? "on" : "off"}"></span>${escapeHtml(statusText)}</div>
        </div>
        <div class="aqi-row">
          <div class="aqi-num">${aqiMain ? aqiMain.aqi : "--"}</div>
          <div class="aqi-meta">
            <div class="aqi-level">${aqiMain ? escapeHtml(aqiMain.level) : "等待上报"}</div>
            <div class="aqi-caption">${escapeHtml(primaryText)}</div>
          </div>
          ${(aqi1 || aqi24) ? `
            <div class="aqi-24">
              ${aqi1 ? `<div class="v" style="color:${aqi1.color}">${aqi1.aqi}</div><div class="l">1h AQI</div>` : ""}
              ${aqi24 ? `<div class="l" style="margin-top:4px">24h: <strong style="color:${aqi24.color}">${aqi24.aqi}</strong></div>` : ""}
            </div>` : ""}
        </div>
        <div class="metrics">${metricsHtml || '<div class="metric"><div class="k">状态</div><div class="v">--</div></div>'}</div>
        ${chipsHtml ? `<div class="chips">${chipsHtml}</div>` : ""}
      </article>`;
  }

  function renderCard(node) {
    if (node.extra && node.extra.kind === "stm32_env" && !node.aqi_now && !node.aqi_1h) {
      return renderStm32Card(node);
    }
    return renderAqiCard(node);
  }

  function updateStm32Tools(data) {
    const env = data.env_station || {};
    const toolsEl = $("stm32-tools");
    const stmConnEl = $("stm-conn");
    if (!env.enabled) {
      toolsEl.hidden = true;
      stmConnEl.hidden = true;
      return;
    }
    toolsEl.hidden = false;
    stmConnEl.hidden = false;
    $("stm-dot").className = "dot " + (env.connected ? "on" : "off");
    $("stm-text").textContent = env.connected ? "STM32 桥接在线" : "STM32 桥接断开";

    const latest = env.latest || {};
    const srcMap = { auto: "Open-Meteo 自动", manual: "手动基准", default: "默认 1013.25" };
    const p0 = latest.sea_level_hpa != null ? `${Number(latest.sea_level_hpa).toFixed(1)} hPa` : "--";
    $("cal-summary").textContent = `当前基准 ${p0}（${srcMap[latest.sea_level_source] || "默认"}）${latest.city ? ` · ${latest.city}` : ""}`;
    $("city-now").textContent = latest.city ? `当前：${latest.city}` : "";

    document.querySelectorAll(".modebtn").forEach((b) => {
      b.classList.toggle("on", b.dataset.mode === (latest.mode || "auto"));
    });

    if (!calFieldsLoaded && latest.sea_level_hpa != null) {
      if (latest.city) $("in-city").value = latest.city;
      if (latest.temp_offset != null) $("in-temp-off").value = latest.temp_offset;
      if (latest.humi_offset != null) $("in-humi-off").value = latest.humi_offset;
      calFieldsLoaded = true;
    }

    const fw = latest.fw_version != null ? `v${latest.fw_version}` : "待上报";
    const ota = latest.ota;
    const otaStr = ota ? `v${ota.version} (${(ota.size / 1024).toFixed(1)} KB, CRC ${ota.crc32})` : "无";
    $("ota-summary").textContent = `设备固件: ${fw} · 待升级包: ${otaStr}`;
    if (!$("in-ota-ver").value && latest.fw_version != null) {
      $("in-ota-ver").placeholder = `建议 ${Number(latest.fw_version) + 1}`;
    }
  }

  function renderSummary(data) {
    document.title = data.title || "家庭环境监测";
    $("title").textContent = data.title || "家庭环境监测";
    const stdText = data.aqi_standard === "cn" ? "中国 HJ 633-2012" : "US EPA 2024";
    const corrText = data.pm_correction === "epa2021" ? "EPA 2021 湿度修正" : "未启用湿度修正";
    const nodeNames = (data.nodes || []).map((n) => n.device ? `${n.name}(${n.device})` : n.name).join(" · ");
    $("subtitle").textContent = nodeNames ? `${stdText} · ${corrText} · ${nodeNames}` : `${stdText} · ${corrText}`;

    const house = data.house_aqi;
    const houseAqiEl = $("house-aqi");
    const houseLevelEl = $("house-level");
    if (house) {
      houseAqiEl.textContent = house.aqi;
      houseAqiEl.style.color = house.color;
      houseLevelEl.textContent = house.level;
    } else {
      houseAqiEl.textContent = "--";
      houseAqiEl.style.color = "";
      houseLevelEl.textContent = "等待数据";
    }

    const dot = $("mqtt-dot");
    dot.className = "dot " + (data.mqtt_connected ? "on" : "off");
    $("mqtt-text").textContent = data.mqtt_connected ? "MQTT 已连接" : "MQTT 未连接";
    const d = new Date((data.generated_at || Date.now() / 1000) * 1000);
    $("updated").textContent = `更新于 ${d.toLocaleTimeString("zh-CN", { hour12: false })}`;

    const net = data.network || {};
    const alertEl = $("net-alert");
    const expectedList = Array.isArray(net.expected_lan_ips) && net.expected_lan_ips.length
      ? net.expected_lan_ips
      : (net.expected_lan_ip ? [net.expected_lan_ip] : []);
    const missingList = Array.isArray(net.missing_lan_ips) && net.missing_lan_ips.length
      ? net.missing_lan_ips
      : (!net.lan_ip_ok ? expectedList : []);
    if (expectedList.length && !net.lan_ip_ok) {
      const curIps = (net.local_ips || []).join(", ") || "无";
      const missStr = missingList.join(", ");
      const argStr = expectedList.join(",");
      alertEl.hidden = false;
      alertEl.innerHTML = `⚠️ <strong>本机缺少目标局域网 IP <code>${escapeHtml(missStr)}</code></strong>（当前已绑定 <code>${escapeHtml(curIps)}</code>），对应网段的手机或传感器将无法直连。请在仓库目录执行双段副 IP 守护脚本：<code>sudo ./scripts/install_macos_ip_alias.sh en1 ${escapeHtml(argStr)} 255.255.255.0</code>`;
    } else {
      alertEl.hidden = true;
    }

    updateStm32Tools(data);
    ensureOptionalTabs(data.nodes || [], Boolean(data.env_station && data.env_station.enabled));
    $("cards").innerHTML = (data.nodes || []).map(renderCard).join("");

    $("legend").innerHTML = (data.levels || []).map((lv) => {
      const range = lv.max ? `${lv.min}-${lv.max}` : `>${lv.min - 1}`;
      return `<span><i style="background:${lv.color}"></i>${escapeHtml(lv.label)} ${range}</span>`;
    }).join("");
    $("foot-note").textContent = "室内达标参考 GB/T 18883-2022（PM2.5 24h ≤ 50 µg/m³，PM10 24h ≤ 100 µg/m³）· 双板统一看板";
  }

  function renderChart(hist) {
    lastHistory = hist;
    const el = $("chart");
    const emptyEl = $("chart-empty");
    if (!hist || !hist.x || hist.x.length === 0 || !hist.series || hist.series.length === 0) {
      if (chart) { chart.destroy(); chart = null; }
      el.innerHTML = "";
      emptyEl.hidden = false;
      return;
    }
    emptyEl.hidden = true;

    const meta = METRIC_META[hist.metric] || { label: hist.metric, unit: "", fixed: 1 };
    const data = [hist.x, ...hist.series.map((s) => s.values)];
    const series = [
      { label: "时间" },
      ...hist.series.map((s, idx) => ({
        label: s.name,
        stroke: SERIES_COLORS[idx % SERIES_COLORS.length],
        width: 2,
        spanGaps: true,
        value: (u, v) => (v == null ? "--" : `${Number(v).toFixed(meta.fixed)}${meta.unit ? " " + meta.unit : ""}`),
      })),
    ];

    const opts = {
      width: Math.max(300, el.clientWidth),
      height: 320,
      scales: {
        x: { time: true },
        y: { auto: true },
      },
      axes: [
        { stroke: "#8b98a8", grid: { stroke: "rgba(139,152,168,0.12)" } },
        {
          stroke: "#8b98a8",
          grid: { stroke: "rgba(139,152,168,0.12)" },
          label: meta.unit ? `${meta.label} (${meta.unit})` : meta.label,
          labelSize: 20,
          size: 62,
        },
      ],
      series,
      cursor: { drag: { x: true, y: false } },
    };

    if (chart) {
      chart.destroy();
      chart = null;
    }
    el.innerHTML = "";
    chart = new uPlot(opts, data, el);
  }

  async function refreshSummary() {
    try {
      const res = await fetch("/api/summary", { cache: "no-store" });
      if (!res.ok) return;
      renderSummary(await res.json());
    } catch (err) {
      console.error("summary fetch failed", err);
    }
  }

  async function refreshHistory() {
    try {
      const res = await fetch(`/api/history?metric=${encodeURIComponent(currentMetric)}&hours=${currentHours}`, { cache: "no-store" });
      if (!res.ok) return;
      renderChart(await res.json());
    } catch (err) {
      console.error("history fetch failed", err);
    }
  }

  function showToolMsg(id, text, isErr = false) {
    const el = $(id);
    el.textContent = text;
    el.classList.toggle("err", isErr);
  }

  async function postStm32Json(subpath, payload) {
    const res = await fetch(`/api/stm32/${subpath}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  $("cal-toggle").addEventListener("click", () => {
    const body = $("cal-body");
    body.hidden = !body.hidden;
    $("cal-toggle").textContent = body.hidden ? "展开" : "收起";
  });

  $("ota-toggle").addEventListener("click", () => {
    const body = $("ota-body");
    body.hidden = !body.hidden;
    $("ota-toggle").textContent = body.hidden ? "展开" : "收起";
  });

  $("btn-city").addEventListener("click", async () => {
    const city = $("in-city").value.trim();
    if (!city) return showToolMsg("cal-msg", "请输入城市名", true);
    showToolMsg("cal-msg", "正在同步城市海平面气压…");
    try {
      const r = await postStm32Json("location", { city });
      showToolMsg("cal-msg", `已设置城市 ${r.city}，海平面气压 ${r.sea_level_hpa} hPa`);
      setTimeout(refreshSummary, 500);
    } catch (e) {
      showToolMsg("cal-msg", `失败：${e.message}`, true);
    }
  });

  document.querySelectorAll(".modebtn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const mode = btn.dataset.mode;
      if (mode === "manual") {
        showToolMsg("cal-msg", "请在下方输入已知海平面气压或已知真实海拔并点击应用");
        return;
      }
      showToolMsg("cal-msg", "正在切换至自动天气同步…");
      try {
        const r = await postStm32Json("calibrate", { mode: "auto" });
        showToolMsg("cal-msg", `已切换为自动同步（基准 ${r.sea_level_hpa} hPa）`);
        setTimeout(refreshSummary, 500);
      } catch (e) {
        showToolMsg("cal-msg", `失败：${e.message}`, true);
      }
    });
  });

  $("btn-sea").addEventListener("click", async () => {
    const val = parseFloat($("in-sea").value);
    if (!Number.isFinite(val)) return showToolMsg("cal-msg", "请输入有效气压值", true);
    try {
      const r = await postStm32Json("calibrate", { sea_level_hpa: val });
      showToolMsg("cal-msg", `已设定手动海平面气压 ${r.sea_level_hpa} hPa`);
      setTimeout(refreshSummary, 500);
    } catch (e) {
      showToolMsg("cal-msg", `失败：${e.message}`, true);
    }
  });

  $("btn-alt").addEventListener("click", async () => {
    const val = parseFloat($("in-alt").value);
    if (!Number.isFinite(val)) return showToolMsg("cal-msg", "请输入有效海拔高度", true);
    try {
      const r = await postStm32Json("calibrate", { known_altitude_m: val });
      showToolMsg("cal-msg", `已按 ${val} m 反算基准气压为 ${r.sea_level_hpa} hPa`);
      setTimeout(refreshSummary, 500);
    } catch (e) {
      showToolMsg("cal-msg", `失败：${e.message}`, true);
    }
  });

  $("btn-offsets").addEventListener("click", async () => {
    const tOff = parseFloat($("in-temp-off").value || "0");
    const hOff = parseFloat($("in-humi-off").value || "0");
    if (!Number.isFinite(tOff) || !Number.isFinite(hOff)) {
      return showToolMsg("cal-msg", "请输入有效的温湿度补偿值", true);
    }
    try {
      const r = await postStm32Json("calibrate", { temp_offset: tOff, humi_offset: hOff });
      showToolMsg("cal-msg", `已应用补偿：温度 ${r.temp_offset} °C，湿度 ${r.humi_offset} %RH`);
      setTimeout(refreshSummary, 500);
    } catch (e) {
      showToolMsg("cal-msg", `失败：${e.message}`, true);
    }
  });

  $("btn-ota-upload").addEventListener("click", async () => {
    const file = $("in-ota-file").files && $("in-ota-file").files[0];
    if (!file) return showToolMsg("ota-msg", "请先选择 firmware.bin 文件", true);
    const ver = $("in-ota-ver").value.trim();
    const qs = new URLSearchParams({ filename: file.name });
    if (ver) qs.set("version", ver);
    showToolMsg("ota-msg", "正在上传固件…");
    try {
      const buf = await file.arrayBuffer();
      const res = await fetch(`/api/stm32/ota/upload?${qs.toString()}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: buf,
      });
      const r = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
      if (!res.ok || r.ok === false) throw new Error(r.error || `HTTP ${res.status}`);
      showToolMsg("ota-msg", `已暂存 v${r.ota.version}（${r.ota.size} B，CRC ${r.ota.crc32}），等待 STM32 下次上报自动拉取升级`);
      setTimeout(refreshSummary, 500);
    } catch (e) {
      showToolMsg("ota-msg", `上传失败：${e.message}`, true);
    }
  });

  $("btn-ota-clear").addEventListener("click", async () => {
    try {
      await postStm32Json("ota/clear", {});
      showToolMsg("ota-msg", "已清除待升级 OTA 包");
      setTimeout(refreshSummary, 500);
    } catch (e) {
      showToolMsg("ota-msg", `清除失败：${e.message}`, true);
    }
  });

  $("metric-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-metric]");
    if (!btn) return;
    currentMetric = btn.dataset.metric;
    $("metric-tabs").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
    refreshHistory();
  });

  $("range-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-hours]");
    if (!btn) return;
    currentHours = Number(btn.dataset.hours);
    $("range-tabs").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
    refreshHistory();
  });

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (chart && lastHistory) {
        chart.setSize({ width: Math.max(300, $("chart").clientWidth), height: 320 });
      }
    }, 120);
  });

  refreshSummary();
  refreshHistory();
  setInterval(refreshSummary, 5000);
  setInterval(refreshHistory, 15000);
})();
