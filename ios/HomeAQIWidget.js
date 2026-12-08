// HomeAQI iOS Scriptable Widget（支持小号 / 中号桌面组件与锁屏组件）
// 使用方法：复制本文件全部内容到 iOS Scriptable App 新建脚本，桌面添加 Scriptable 小组件并选中此脚本。
// 优先访问家里局域网 IP，出门在外自动回退到 Tailscale IP。

// 请替换为你本机 Mac 的局域网 IP（支持双网段自动按顺序回退 + 可选 Tailscale IP）
const ENDPOINTS = [
  "http://192.168.1.100:8080",
  "http://192.168.31.100:8080",
  // "http://100.x.y.z:8080", // 可选：Tailscale IP，出门在外自动回退
];

// 可选：在 Scriptable 小组件 Parameter 里填房间 ID（如 living / bedroom / kitchen）可固定显示单房间
const PREFERRED_NODE = (args.widgetParameter || "").trim();

async function fetchSummary() {
  for (const base of ENDPOINTS) {
    try {
      const req = new Request(`${base}/api/summary`);
      req.timeoutInterval = 4;
      const data = await req.loadJSON();
      if (data && Array.isArray(data.nodes)) {
        return { data, base };
      }
    } catch (_) {
      // 自动尝试下一个地址
    }
  }
  return null;
}

function hexColor(hex, fallback = "#8b98a8") {
  try {
    return new Color((hex || fallback).replace("#", ""));
  } catch (_) {
    return new Color(fallback.replace("#", ""));
  }
}

function pickPrimaryNode(nodes) {
  if (PREFERRED_NODE) {
    const found = nodes.find((n) => n.id === PREFERRED_NODE);
    if (found) return found;
  }
  const online = nodes.filter((n) => n.online);
  if (online.length > 0) {
    online.sort((a, b) => {
      const va = (a.aqi_now || a.aqi_1h || { aqi: -1 }).aqi;
      const vb = (b.aqi_now || b.aqi_1h || { aqi: -1 }).aqi;
      return vb - va;
    });
    return online[0];
  }
  return nodes[0] || null;
}

function fmtTime(ts) {
  const d = new Date((ts || Date.now() / 1000) * 1000);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

function buildErrorWidget(w) {
  w.backgroundColor = new Color("11161d");
  const t = w.addText("HomeAQI");
  t.font = Font.boldSystemFont(14);
  t.textColor = Color.white();
  w.addSpacer(6);
  const msg = w.addText("无法连接本地服务\n请检查 Wi-Fi 或 Tailscale");
  msg.font = Font.systemFont(12);
  msg.textColor = new Color("9aa6b2");
  return w;
}

function buildLockScreen(w, data) {
  const node = pickPrimaryNode(data.nodes || []);
  const aqiObj = (node && (node.aqi_now || node.aqi_1h)) || data.house_aqi;
  const cur = (node && node.current) || {};

  if (config.widgetFamily === "accessoryCircular") {
    const stack = w.addStack();
    stack.layoutVertically();
    stack.centerAlignContent();
    const l = stack.addText("AQI");
    l.font = Font.boldSystemFont(10);
    const v = stack.addText(aqiObj ? String(aqiObj.aqi) : "--");
    v.font = Font.boldRoundedSystemFont(20);
    return w;
  }

  const title = w.addText(
    `${node ? node.name : "室内"} · AQI ${aqiObj ? aqiObj.aqi : "--"} ${aqiObj ? aqiObj.level : ""}`
  );
  title.font = Font.boldSystemFont(13);
  const pm25 = cur.pm25 != null ? `PM2.5 ${Number(cur.pm25).toFixed(0)}` : "PM2.5 --";
  const temp = cur.temperature != null ? `${Number(cur.temperature).toFixed(1)}°C` : "--°C";
  const hum = cur.humidity != null ? `${Number(cur.humidity).toFixed(0)}%` : "--%";
  const sub = w.addText(`${pm25}  ${temp} ${hum}`);
  sub.font = Font.systemFont(12);
  return w;
}

function buildSmall(w, data) {
  const node = pickPrimaryNode(data.nodes || []);
  const aqiObj = (node && (node.aqi_now || node.aqi_1h)) || data.house_aqi;
  const cur = (node && node.current) || {};
  const accent = hexColor(aqiObj && aqiObj.color, "#58a6ff");

  w.setPadding(14, 14, 12, 14);
  const grad = new LinearGradient();
  grad.locations = [0, 1];
  grad.colors = [new Color("161c24"), new Color("0d1117")];
  w.backgroundGradient = grad;

  // 顶部：房间名 + 状态点
  const head = w.addStack();
  head.centerAlignContent();
  const dot = head.addText("● ");
  dot.font = Font.systemFont(10);
  dot.textColor = node && node.online ? accent : new Color("6e7681");

  const name = head.addText(node ? node.name : "家庭空气");
  name.font = Font.boldSystemFont(13);
  name.textColor = Color.white();
  head.addSpacer();

  const tm = head.addText(fmtTime(data.generated_at));
  tm.font = Font.systemFont(10);
  tm.textColor = new Color("8b98a8");

  w.addSpacer(6);

  // 中部：实时 AQI 大数字 + 等级
  const aqiRow = w.addStack();
  aqiRow.bottomAlignContent();
  const aqiNum = aqiRow.addText(aqiObj ? String(aqiObj.aqi) : "--");
  aqiNum.font = Font.boldRoundedSystemFont(34);
  aqiNum.textColor = accent;
  aqiRow.addSpacer(6);

  const lvlStack = aqiRow.addStack();
  lvlStack.layoutVertically();
  const lvl = lvlStack.addText(aqiObj ? aqiObj.level : "等待");
  lvl.font = Font.boldSystemFont(13);
  lvl.textColor = Color.white();
  const cap = lvlStack.addText("实时 AQI");
  cap.font = Font.systemFont(10);
  cap.textColor = new Color("8b98a8");

  w.addSpacer();

  // 底部：PM2.5 / PM10 / 温湿度
  const pm25 = cur.pm25 != null ? `${Number(cur.pm25).toFixed(1)}` : "--";
  const pm10 = cur.pm10 != null ? `${Number(cur.pm10).toFixed(0)}` : "--";
  const r1 = w.addText(`PM2.5 ${pm25}  ·  PM10 ${pm10}`);
  r1.font = Font.mediumSystemFont(11);
  r1.textColor = new Color("d0d7de");

  w.addSpacer(3);

  const temp = cur.temperature != null ? `${Number(cur.temperature).toFixed(1)}°C` : "--°C";
  const hum = cur.humidity != null ? `${Number(cur.humidity).toFixed(0)}%` : "--%";
  const r2 = w.addText(`${temp}   湿度 ${hum}`);
  r2.font = Font.systemFont(11);
  r2.textColor = new Color("8b98a8");

  return w;
}

function buildMedium(w, data) {
  w.setPadding(14, 16, 12, 16);
  const grad = new LinearGradient();
  grad.locations = [0, 1];
  grad.colors = [new Color("161c24"), new Color("0d1117")];
  w.backgroundGradient = grad;

  // 顶栏
  const top = w.addStack();
  top.centerAlignContent();
  const title = top.addText(data.title || "家庭空气质量");
  title.font = Font.boldSystemFont(14);
  title.textColor = Color.white();
  top.addSpacer();
  const sub = top.addText(`更新 ${fmtTime(data.generated_at)}`);
  sub.font = Font.systemFont(11);
  sub.textColor = new Color("8b98a8");

  w.addSpacer(10);

  const nodes = (data.nodes || []).slice(0, 3);
  if (nodes.length === 0) {
    const empty = w.addText("暂无在线节点");
    empty.textColor = new Color("8b98a8");
    return w;
  }

  const row = w.addStack();
  row.spacing = 10;

  for (const node of nodes) {
    const aqiObj = node.aqi_now || node.aqi_1h;
    const cur = node.current || {};
    const accent = hexColor(aqiObj && aqiObj.color, "#58a6ff");

    const card = row.addStack();
    card.layoutVertically();
    card.backgroundColor = new Color("1c232d");
    card.cornerRadius = 10;
    card.setPadding(10, 10, 10, 10);

    const head = card.addStack();
    head.centerAlignContent();
    const dot = head.addText("● ");
    dot.font = Font.systemFont(9);
    dot.textColor = node.online ? accent : new Color("6e7681");
    const nm = head.addText(node.name);
    nm.font = Font.boldSystemFont(12);
    nm.textColor = Color.white();
    head.addSpacer();
    const lv = head.addText(aqiObj ? aqiObj.level : "离线");
    lv.font = Font.boldSystemFont(11);
    lv.textColor = accent;

    card.addSpacer(4);

    const big = card.addStack();
    big.bottomAlignContent();
    const num = big.addText(aqiObj ? String(aqiObj.aqi) : "--");
    num.font = Font.boldRoundedSystemFont(26);
    num.textColor = accent;
    big.addSpacer(4);
    const unit = big.addText("AQI");
    unit.font = Font.systemFont(10);
    unit.textColor = new Color("8b98a8");

    card.addSpacer(4);

    const pm25 = cur.pm25 != null ? Number(cur.pm25).toFixed(1) : "--";
    const pm10 = cur.pm10 != null ? Number(cur.pm10).toFixed(0) : "--";
    const t = cur.temperature != null ? `${Number(cur.temperature).toFixed(1)}°C` : "--";
    const h = cur.humidity != null ? `${Number(cur.humidity).toFixed(0)}%` : "--";

    const l1 = card.addText(`PM2.5 ${pm25}  PM10 ${pm10}`);
    l1.font = Font.mediumSystemFont(10);
    l1.textColor = new Color("d0d7de");

    const l2 = card.addText(`${t} · ${h}`);
    l2.font = Font.systemFont(10);
    l2.textColor = new Color("8b98a8");
  }

  return w;
}

async function run() {
  const res = await fetchSummary();
  const w = new ListWidget();
  w.refreshAfterDate = new Date(Date.now() + 5 * 60 * 1000);

  if (!res) {
    buildErrorWidget(w);
  } else {
    w.url = res.base;
    const fam = config.widgetFamily || "small";
    if (fam.startsWith("accessory")) {
      buildLockScreen(w, res.data);
    } else if (fam === "medium" || fam === "large") {
      buildMedium(w, res.data);
    } else {
      buildSmall(w, res.data);
    }
  }

  if (config.runsInWidget) {
    Script.setWidget(w);
  } else {
    await w.presentSmall();
  }
  Script.complete();
}

await run();
