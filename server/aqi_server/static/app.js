(() => {
  const METRIC_META = {
    pm25: { label: "PM2.5", unit: "µg/m³", fixed: 1 },
    pm10: { label: "PM10", unit: "µg/m³", fixed: 1 },
    pm1: { label: "PM1.0", unit: "µg/m³", fixed: 1 },
    temperature: { label: "温度", unit: "°C", fixed: 1 },
    humidity: { label: "湿度", unit: "%", fixed: 1 },
    co2: { label: "CO₂", unit: "ppm", fixed: 0 },
    hcho: { label: "甲醛", unit: "µg/m³", fixed: 1 },
    voc_index: { label: "VOC指数", unit: "", fixed: 0 },
    nox_index: { label: "NOx指数", unit: "", fixed: 0 },
    aqi: { label: "AQI", unit: "", fixed: 0 },
  };

  const SERIES_COLORS = [
    "#58a6ff", "#3fb950", "#f0883e", "#bc8cff", "#ff7b72",
    "#39d353", "#e3b341", "#79c0ff", "#f778ba", "#56d4dd",
  ];

  let currentMetric = "pm25";
  let currentHours = 24;
  let chart = null;
  let lastHistory = null;

  const $ = (id) => document.getElementById(id);

  function fmtTimeAgo(ts) {
    if (!ts) return "从未上报";
    const diff = Math.max(0, Math.round(Date.now() / 1000 - ts));
    if (diff < 60) return `${diff} 秒前`;
    if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
    return `${Math.floor(diff / 3600)} 小时前`;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function ensureOptionalTabs(nodes) {
    const tabs = $("metric-tabs");
    const present = new Set();
    nodes.forEach((n) => {
      Object.keys(n.current || {}).forEach((k) => present.add(k));
    });
    for (const opt of ["co2", "hcho", "voc_index", "nox_index"]) {
      const exists = tabs.querySelector(`button[data-metric="${opt}"]`);
      if (present.has(opt) && !exists) {
        const btn = document.createElement("button");
        btn.dataset.metric = opt;
        btn.textContent = METRIC_META[opt].label;
        tabs.appendChild(btn);
      }
    }
  }

  function renderCard(node) {
    const aqiMain = node.aqi_now || node.aqi_1h;
    const aqi1 = node.aqi_1h;
    const aqi24 = node.aqi_24h;
    const accent = aqiMain ? aqiMain.color : "#3b434f";
    const cur = node.current || {};
    const metricKeys = ["pm25", "pm10", "pm1", "temperature", "humidity", "co2", "hcho", "voc_index", "nox_index"]
      .filter((k) => cur[k] !== undefined && cur[k] !== null);

    const metricsHtml = metricKeys.map((k) => {
      const m = METRIC_META[k] || { label: k, unit: "", fixed: 1 };
      const val = Number(cur[k]).toFixed(m.fixed);
      const rawHint = (k === "pm25" && node.pm25_raw !== null && node.pm25_raw !== undefined && node.pm25_correction && !node.pm25_correction.startsWith("none"))
        ? `<div class="raw">原始 ${Number(node.pm25_raw).toFixed(1)}</div>` : "";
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
      ? `实时 · 首要污染物 ${aqiMain.primary}`
      : (aqiMain ? (node.aqi_now ? "实时颗粒物 AQI" : "1小时均值 AQI") : "暂无足够数据");

    return `
      <article class="card ${node.online ? "" : "offline"}" style="--accent: ${accent}">
        <div class="card-head">
          <h2>${escapeHtml(node.name)}</h2>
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

  function renderSummary(data) {
    document.title = data.title || "家庭空气质量";
    $("title").textContent = data.title || "家庭空气质量";
    const stdText = data.aqi_standard === "cn" ? "中国 HJ 633-2012" : "US EPA 2024";
    const corrText = data.pm_correction === "epa2021" ? "EPA 2021 湿度修正" : "未启用湿度修正";
    $("subtitle").textContent = `${stdText} · ${corrText}`;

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

    ensureOptionalTabs(data.nodes || []);
    $("cards").innerHTML = (data.nodes || []).map(renderCard).join("");

    $("legend").innerHTML = (data.levels || []).map((lv) => {
      const range = lv.max ? `${lv.min}-${lv.max}` : `>${lv.min - 1}`;
      return `<span><i style="background:${lv.color}"></i>${escapeHtml(lv.label)} ${range}</span>`;
    }).join("");
    $("foot-note").textContent = "室内达标参考 GB/T 18883-2022（PM2.5 24h ≤ 50 µg/m³，PM10 24h ≤ 100 µg/m³）";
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
          size: 56,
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
