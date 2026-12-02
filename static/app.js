"use strict";
(() => {
const $ = id => document.getElementById(id);
const TAU = Math.PI * 2;
const PLAYER_COLOURS = ["#d8a93c", "#4fa3c7", "#b4524a", "#7fae57", "#9a77c4", "#d9d3c1"];
const BIOMES = {
  ash:    { ground: "#36312c", speck: "#4a433b", path: "#6a5b49", edge: "#221d19", rock: "#7a6f62", label: "Ash wastes" },
  ice:    { ground: "#46525a", speck: "#63737d", path: "#8b8f8c", edge: "#2a3136", rock: "#a9bcc6", label: "Frozen hive" },
  rust:   { ground: "#47281c", speck: "#5e3826", path: "#8a6440", edge: "#2b160f", rock: "#8e5a3c", label: "Rust desert" },
  blight: { ground: "#2b3524", speck: "#3d4a2f", path: "#5f5a3c", edge: "#171e13", rock: "#6c7a4a", label: "Blight marsh" },
};
const PROTOCOL = 2; // must match content.PROTOCOL on the server
const SIZE_LABELS = { small: "Small", medium: "Medium", large: "Large" };
const MODES = { first: "Nearest the citadel", last: "Furthest back", strong: "Toughest" };

let ws, content, myName = "", room = null, wasIdentified = false, rejoin = null, retries = 0;
let map = null, terrain = null, snap = null, prev = null, snapAt = 0, snapGap = 100;
let buildKind = null, striking = false, selectedId = null, hover = null, effects = [], flash = 0, shiftDown = false;
const sigs = {};

// ---------------------------------------------------------------- network
function connect(name) {
  const url = new URL("ws", location.href);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(url);
  ws.onopen = () => send({ t: "hello", name });
  ws.onmessage = e => handle(JSON.parse(e.data));
  ws.onclose = () => {
    if (!wasIdentified) { $("login-error").textContent ||= "Could not reach the server."; return; }
    if (rejoin === null && room) rejoin = room.id;
    retry();
  };
}
function retry() {
  $("offline").hidden = false;
  if (++retries > 20) { $("offline-text").textContent = "The server is not responding."; return; }
  $("offline-text").textContent = "Reconnecting...";
  setTimeout(() => connect(myName), 2500);
}
function send(msg) { if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg)); }

function handle(m) {
  switch (m.t) {
    case "welcome":
      myName = m.name; content = m.content; wasIdentified = true; retries = 0;
      $("stale").hidden = m.protocol === PROTOCOL;
      $("offline").hidden = true; $("who").textContent = myName;
      buildArmoury();
      room = null; show("lobby");
      if (rejoin !== null) { send({ t: "join", room: rejoin }); rejoin = null; }
      break;
    case "rooms": renderRooms(m.rooms); break;
    case "room":
      if (m.you) { myName = m.you; $("chat-log").replaceChildren(); map = snap = prev = null; }
      room = m; renderRoom();
      break;
    case "left": room = null; map = snap = prev = null; show("lobby"); break;
    case "start": startBattle(m.map); break;
    case "state": onState(m); break;
    case "chat": addChat(m.from, m.text); break;
    case "error":
      if (!wasIdentified) { $("login-error").textContent = m.msg; ws.close(); }
      else if (!$("offline").hidden) ws.close(); // old connection still holds our name
      else toast(m.msg);
      break;
  }
}

// ---------------------------------------------------------------- screens
function show(id) {
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== id;
  if (id === "room") $("room-chat").append($("chat"));
  if (id === "game") { $("game-chat").append($("chat")); resize(); }
}
let toastTimer;
function toast(text) {
  $("toast").textContent = text; $("toast").classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("show"), 2200);
}
function el(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
}
function renderRooms(rooms) {
  const items = rooms.map(r => {
    const status = r.status === "waiting" ? "Mustering" : r.status === "playing" ? `Fighting, wave ${r.wave}` : "Battle over";
    const join = el("button", { textContent: "Join", disabled: r.players >= content.maxPlayers,
      onclick: () => send({ t: "join", room: r.id }) });
    return el("li", {}, el("span", {}, el("b", { textContent: r.title }),
      el("div", { className: "muted small", textContent: `${r.players}/${content.maxPlayers} defenders. ${status}` })), join);
  });
  if (!items.length) items.push(el("li", { className: "muted", textContent: "No war rooms are open yet." }));
  $("rooms").replaceChildren(...items);
}
function renderRoom() {
  const host = room.host === myName;
  $("room-title").textContent = room.title;
  $("room-players").replaceChildren(...room.players.map(n =>
    el("li", {}, el("span", { textContent: n }), el("span", { className: "muted", textContent: n === room.host ? "Host" : "Ready" }))));
  for (const e of document.querySelectorAll("#room .host-only")) e.hidden = !host;
  $("room-wait").hidden = host;
  $("again").hidden = !host; $("end-wait").hidden = host;
  if (room.status === "waiting" || (room.status === "over" && !map)) show("room");
}
function addChat(from, text) {
  const log = $("chat-log");
  log.append(from ? el("div", {}, el("b", { textContent: from + ": " }), text) : el("div", { className: "system", textContent: text }));
  while (log.children.length > 100) log.firstChild.remove();
  log.scrollTop = log.scrollHeight;
}

// ---------------------------------------------------------------- world info popover
function worldInfo(open) {
  $("world-info").hidden = !open;
  $("world").setAttribute("aria-expanded", String(open));
}
$("world").onclick = () => worldInfo($("world-info").hidden);
document.addEventListener("pointerdown", e => {
  if (!$("world-info").hidden && !$("world-box").contains(e.target)) worldInfo(false);
}, true);
document.addEventListener("keydown", e => { if (e.key === "Escape") worldInfo(false); });

// ---------------------------------------------------------------- battle state
function startBattle(m) {
  map = m; snap = prev = null; effects = []; flash = 0;
  buildKind = null; striking = false; selectedId = null;
  for (const k in sigs) delete sigs[k];
  $("end").hidden = true;
  $("world").textContent = m.name;
  $("world-type").textContent = BIOMES[m.biome].label;
  $("world-size").textContent = `${SIZE_LABELS[m.options.size]} (${m.w} \u00d7 ${m.h})`;
  $("world-seed").textContent = m.seed;
  worldInfo(false);
  show("game");
  addChat(null, `Deploying to ${m.name}.`);
}
function onState(s) {
  const now = performance.now();
  if (snap) snapGap = Math.min(300, Math.max(50, snapGap * 0.8 + (now - snapAt) * 0.2));
  prev = snap; snap = s; snapAt = now;
  if (prev) prev.byId = new Map(prev.enemies.map(e => [e[0], e]));
  for (const ev of s.events || []) addEffect(ev, now);
  updateHud();
}
const me = () => snap && snap.players.find(p => p.name === myName);
const towerById = id => snap && snap.towers.find(t => t[0] === id);
const colourOf = name => PLAYER_COLOURS[Math.max(0, snap.players.findIndex(p => p.name === name)) % PLAYER_COLOURS.length];

function changed(key, value) {
  const s = JSON.stringify(value);
  if (sigs[key] === s) return false;
  sigs[key] = s; return true;
}
function updateHud() {
  const p = me(); if (!p) return;
  $("lives").textContent = snap.lives;
  $("wave").textContent = snap.mode === "endless" ? snap.wave : `${snap.wave}/${content.maxWaves}`;
  const income = snap.towers.reduce((sum, t) => t[5] === myName ? sum + (content.towers[t[1]].levels[t[4] - 1].income || 0) : sum, 0);
  $("req").textContent = income ? `${p.req} (+${+income.toFixed(2)}/s)` : p.req;
  const call = $("call");
  const building = snap.phase === "build";
  call.disabled = !building;
  call.textContent = building ? `Call wave ${snap.wave + 1} now (${Math.ceil(snap.countdown)}s)` :
    snap.phase === "wave" ? "Enemy attacking" : "Battle over";
  [...$("armoury").children].forEach(b => b.classList.toggle("poor", p.req < content.towers[b.dataset.kind].levels[0].cost));
  const strike = $("strike");
  strike.disabled = p.cd > 0;
  strike.textContent = p.cd > 0 ? `Orbital strike recharging (${Math.ceil(p.cd)}s)` : striking ? "Choose a target" : "Orbital strike (Q)";
  strike.classList.toggle("on", striking);
  renderSelected();
  renderAllies();
  renderEnd();
}
function renderSelected() {
  const box = $("selected"), p = me();
  const t = selectedId !== null && towerById(selectedId);
  if (!t) {
    if (selectedId !== null) selectedId = null;
    const kind = buildKind;
    if (changed("sel", ["build", kind])) {
      box.replaceChildren();
      if (kind) {
        const d = content.towers[kind];
        box.append(el("h3", { textContent: d.name }), el("p", { textContent: d.desc }),
          el("p", { className: "muted", textContent: statLine(d.levels[0]) }));
      }
    }
    return;
  }
  const [id, kind, x, y, level, owner, mode, , invested] = t;
  const d = content.towers[kind], next = d.levels[level];
  const ownerOnline = snap.players.some(q => q.name === owner && q.online);
  const command = owner === myName || !ownerOnline;
  if (!changed("sel", [id, level, mode, owner, command, next && p.req >= next.cost])) return;
  const relic = map.tiles[y][x] === "*";
  box.replaceChildren(
    el("h3", { textContent: `${d.name}, rank ${level}` }),
    el("p", { className: "muted", textContent: `Held by ${owner}${relic ? ". Hallowed ground: +25% range" : ""}` }),
    el("p", { textContent: statLine(d.levels[level - 1]) }));
  const row = el("div", { className: "row" });
  if (command && next) row.append(el("button", { textContent: `Upgrade ${next.cost} (U)`, disabled: p.req < next.cost, onclick: upgrade }));
  if (command && content.towers[kind].levels[0].rate) row.append(el("button", { textContent: `Target: ${MODES[mode]} (T)`, onclick: cycleMode }));
  if (owner === myName) row.append(el("button", { textContent: `Dismantle +${Math.floor(invested * content.sellRefund)} (X)`, onclick: sell }));
  if (command && next) box.append(el("p", { className: "muted small", textContent: "Next rank: " + statLine(next) }));
  box.append(row);
}
function statLine(s) {
  const out = [];
  if (s.damage) out.push(`Damage ${s.damage}`, `${s.rate}/s`);
  if (s.slow) out.push(`Slow ${Math.round(s.slow * 100)}%`);
  if (s.income) out.push(`Income +${s.income}/s`);
  if (s.range) out.push(`Range ${s.range}`);
  if (s.chain) out.push(`Leaps to ${s.chain}`);
  return out.join(", ");
}
function renderAllies() {
  const p = me();
  const view = snap.players.map(q => [q.name, q.req, q.online, q.kills]);
  if (!changed("allies", [view, p.req >= 50])) return;
  $("allies").replaceChildren(...snap.players.map(q => {
    const mark = el("i"); mark.style.background = colourOf(q.name);
    const row = el("div", { className: "ally" + (q.online ? "" : " off") }, mark,
      el("span", { textContent: q.name + (q.online ? "" : " (away)") }),
      el("small", { textContent: `${q.req} req, ${q.kills} kills` }));
    if (q.name !== myName && q.online)
      row.append(el("button", { textContent: "+50", title: `Send 50 requisition to ${q.name}`, disabled: p.req < 50,
        onclick: () => send({ t: "gift", to: q.name, amount: 50 }) }));
    return row;
  }));
}
const bestCleared = {}; // endless records for this page session, per field size and difficulty
const waves = n => `${n} wave${n === 1 ? "" : "s"}`;

function renderEnd() {
  const over = snap.phase === "won" || snap.phase === "lost";
  $("end").hidden = !over;
  if (!over || !changed("end", snap.phase)) return;
  const won = snap.phase === "won";
  $("end-title").textContent = won ? "The citadel stands" : "The citadel has fallen";
  let text = won ? `All ${content.maxWaves} waves broken on ${map.name}.` : `Overrun at wave ${snap.wave} on ${map.name}.`;
  if (snap.mode === "endless") {
    const cleared = Math.max(0, snap.wave - 1), key = `${map.options.size}/${snap.difficulty}`, before = bestCleared[key] || 0;
    bestCleared[key] = Math.max(before, cleared);
    text += ` ${waves(cleared)} cleared. `;
    if (cleared > before && before > 0) text += "A new best for this session!";
    else if (bestCleared[key] > 0) text += `Best this session (${SIZE_LABELS[map.options.size].toLowerCase()} field, ${snap.difficulty}): ${waves(bestCleared[key])}.`;
  }
  $("end-text").textContent = text;
  $("end-table").replaceChildren(el("tr", {}, el("th", { textContent: "Defender" }), el("th", { textContent: "Kills" })),
    ...[...snap.players].sort((a, b) => b.kills - a.kills).map(q =>
      el("tr", {}, el("td", { textContent: q.name }), el("td", { textContent: q.kills }))));
}

// ---------------------------------------------------------------- commands
function buildArmoury() {
  $("armoury").replaceChildren(...Object.entries(content.towers).map(([kind, d], i) => {
    const icon = el("canvas", { width: 68, height: 68 });
    const g = icon.getContext("2d");
    g.scale(68, 68);
    drawTower(g, kind, 0.5, 0.5, 1, -Math.PI / 2, PLAYER_COLOURS[0], 0);
    const b = el("button", { title: d.desc, onclick: () => pick(kind) }, icon,
      el("span", {}, `${i + 1}. ${d.name}`, el("em", { textContent: d.levels[0].cost })));
    b.dataset.kind = kind;
    return b;
  }));
}
function pick(kind) {
  buildKind = buildKind === kind ? null : kind;
  striking = false; selectedId = null;
  refreshSelection();
}
function refreshSelection() {
  for (const b of $("armoury").children) b.classList.toggle("on", b.dataset.kind === buildKind);
  if (snap) updateHud();
}
function upgrade() { if (selectedId !== null) send({ t: "upgrade", id: selectedId }); }
function sell() { if (selectedId !== null) send({ t: "sell", id: selectedId }); }
function cycleMode() {
  const t = selectedId !== null && towerById(selectedId);
  if (!t) return;
  const keys = Object.keys(MODES);
  send({ t: "mode", id: t[0], mode: keys[(keys.indexOf(t[6]) + 1) % keys.length] });
}
function toggleStrike() {
  const p = me(); if (!p || p.cd > 0) return;
  striking = !striking; buildKind = null; selectedId = null;
  refreshSelection();
}
function cancel() { buildKind = null; striking = false; selectedId = null; refreshSelection(); }

$("login-form").onsubmit = e => {
  e.preventDefault();
  $("login-error").textContent = "";
  if (!ws || ws.readyState === WebSocket.CLOSED) connect($("name").value);
};
$("create").onclick = () => send({ t: "create" });
$("start").onclick = $("again").onclick = () =>
  send({ t: "start", difficulty: $("difficulty").value, mode: $("mode").value, map: { size: $("map-size").value } });
for (const b of document.querySelectorAll(".leave")) b.onclick = () => send({ t: "leave" });
$("call").onclick = () => send({ t: "call" });
$("strike").onclick = toggleStrike;
$("reload").onclick = () => location.reload();
$("chat-form").onsubmit = e => {
  e.preventDefault();
  const text = $("chat-input").value.trim();
  if (text) send({ t: "chat", text });
  $("chat-input").value = "";
  $("chat-input").blur();
};
document.addEventListener("keydown", e => {
  shiftDown = e.shiftKey;
  if (/INPUT|SELECT/.test(e.target.tagName) || $("game").hidden || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase(), digit = /^Digit([1-9])$/.exec(e.code);
  if (digit) { const kind = Object.keys(content.towers)[digit[1] - 1]; if (kind) pick(kind); }
  else if (k === "escape") cancel();
  else if (k === "u") upgrade();
  else if (k === "x") sell();
  else if (k === "t") cycleMode();
  else if (k === "q") toggleStrike();
  else if (k === " ") { e.preventDefault(); send({ t: "call" }); }
  else if (k === "enter" && e.target.tagName !== "BUTTON") $("chat-input").focus();
});
document.addEventListener("keyup", e => { shiftDown = e.shiftKey; });

// ---------------------------------------------------------------- canvas input
const canvas = $("canvas"), ctx = canvas.getContext("2d");
let tile = 24, dpr = 1;

function point(e) {
  const r = canvas.getBoundingClientRect();
  return { x: (e.clientX - r.left) / r.width * map.w, y: (e.clientY - r.top) / r.height * map.h };
}
canvas.onpointermove = e => { if (map) hover = point(e); };
canvas.onpointerleave = () => { hover = null; };
canvas.oncontextmenu = e => { e.preventDefault(); cancel(); };
canvas.onpointerdown = e => {
  if (!map || !snap || e.button !== 0) return;
  const p = hover = point(e), x = Math.floor(p.x), y = Math.floor(p.y);
  if (striking) { send({ t: "strike", x: p.x, y: p.y }); striking = false; }
  else {
    const t = snap.towers.find(t => t[2] === x && t[3] === y);
    if (t) { selectedId = t[0]; buildKind = null; }
    else if (buildKind) {
      send({ t: "build", kind: buildKind, x, y });
      if (!e.shiftKey) buildKind = null;
    } else selectedId = null;
  }
  refreshSelection();
};

// ---------------------------------------------------------------- drawing
function resize() {
  if (!map || $("game").hidden) return;
  const box = $("field").getBoundingClientRect();
  tile = Math.max(8, Math.min(box.width / map.w, box.height / map.h));
  dpr = window.devicePixelRatio || 1;
  canvas.style.width = `${tile * map.w}px`;
  canvas.style.height = `${tile * map.h}px`;
  canvas.width = Math.round(tile * map.w * dpr);
  canvas.height = Math.round(tile * map.h * dpr);
  paintTerrain();
}
new ResizeObserver(resize).observe($("field"));

function seeded(seed) { // mulberry32, so scenery looks the same for everyone
  return () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function poly(g, pts, fill, stroke, width) {
  g.beginPath(); pts.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath();
  if (fill) { g.fillStyle = fill; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = width; g.stroke(); }
}
function disc(g, x, y, r, fill, stroke, width) {
  g.beginPath(); g.arc(x, y, r, 0, TAU);
  if (fill) { g.fillStyle = fill; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = width; g.stroke(); }
}
function line(g, x1, y1, x2, y2, colour, width) {
  g.strokeStyle = colour; g.lineWidth = width; g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke();
}

function paintTerrain() {
  terrain = document.createElement("canvas");
  terrain.width = canvas.width; terrain.height = canvas.height;
  const g = terrain.getContext("2d"), b = BIOMES[map.biome], rnd = seeded(map.seed);
  g.scale(tile * dpr, tile * dpr);
  g.fillStyle = b.ground; g.fillRect(0, 0, map.w, map.h);
  for (let i = 0; i < 2600; i++) {
    g.globalAlpha = 0.25 + rnd() * 0.5;
    g.fillStyle = rnd() < 0.5 ? b.speck : b.edge;
    const s = 0.04 + rnd() * 0.14;
    g.fillRect(rnd() * map.w, rnd() * map.h, s, s);
  }
  for (let i = 0; i < 14; i++) { // craters
    const x = rnd() * map.w, y = rnd() * map.h, r = 0.4 + rnd() * 1.1;
    g.globalAlpha = 0.35; disc(g, x, y, r, b.edge, b.speck, 0.1);
  }
  g.globalAlpha = 1;
  g.lineCap = "round"; g.lineJoin = "round";
  for (const [colour, width] of [[b.edge, 1.08], [b.path, 0.86]]) {
    for (const path of map.paths) {
      g.strokeStyle = colour; g.lineWidth = width; g.beginPath();
      path.forEach(([x, y], i) => i ? g.lineTo(x + 0.5, y + 0.5) : g.moveTo(x + 0.5, y + 0.5));
      g.stroke();
    }
  }
  map.tiles.forEach((row, y) => [...row].forEach((c, x) => {
    if (c === "#") {
      for (let i = 0; i < 4; i++) { g.fillStyle = b.edge; g.globalAlpha = 0.35; g.fillRect(x + rnd(), y + rnd(), 0.09, 0.07); }
      g.globalAlpha = 1;
    } else if (c === "x" && Math.max(Math.abs(x - map.citadel[0]), Math.abs(y - map.citadel[1])) > 1) {
      drawRuin(g, x, y, b, rnd);
    } else if (c === "*") {
      g.strokeStyle = "#e8c66a"; g.lineWidth = 0.05; g.globalAlpha = 0.85;
      g.strokeRect(x + 0.1, y + 0.1, 0.8, 0.8);
      disc(g, x + 0.5, y + 0.5, 0.24, null, "#e8c66a", 0.04);
      line(g, x + 0.5, y + 0.18, x + 0.5, y + 0.82, "#e8c66a", 0.04);
      line(g, x + 0.18, y + 0.5, x + 0.82, y + 0.5, "#e8c66a", 0.04);
      g.globalAlpha = 1;
    } else if (c === ".") {
      g.strokeStyle = "#00000022"; g.lineWidth = 0.02; g.strokeRect(x, y, 1, 1);
    }
  }));
  for (const path of map.paths) drawGate(g, path[0][0] + 0.5, path[0][1] + 0.5);
  drawCitadel(g, map.citadel[0] + 0.5, map.citadel[1] + 0.5);
}
function drawRuin(g, x, y, b, rnd) {
  g.fillStyle = "#0005"; g.fillRect(x + 0.18, y + 0.22, 0.78, 0.74);
  if (rnd() < 0.45) { // broken gothic masonry
    const h = () => 0.1 + rnd() * 0.35;
    poly(g, [[x + 0.08, y + 0.92], [x + 0.08, y + h()], [x + 0.35, y + h() + 0.15], [x + 0.55, y + h()],
      [x + 0.92, y + h() + 0.2], [x + 0.92, y + 0.92]], b.rock, b.edge, 0.07);
    g.fillStyle = b.edge; g.beginPath(); g.arc(x + 0.5, y + 0.62, 0.13, Math.PI, 0);
    g.lineTo(x + 0.63, y + 0.86); g.lineTo(x + 0.37, y + 0.86); g.fill();
  } else { // rock outcrop
    const pts = [];
    for (let i = 0; i < 7; i++) {
      const a = i / 7 * TAU, r = 0.28 + rnd() * 0.22;
      pts.push([x + 0.5 + Math.cos(a) * r, y + 0.5 + Math.sin(a) * r]);
    }
    poly(g, pts, b.rock, b.edge, 0.07);
    poly(g, [pts[3], pts[4], pts[5], [x + 0.5, y + 0.5]], "#ffffff1c");
  }
}
function drawGate(g, x, y) {
  x = Math.min(map.w - 0.7, Math.max(0.7, x)); y = Math.min(map.h - 0.7, Math.max(0.7, y));
  disc(g, x, y, 0.68, "#1a0707", "#8e2b20", 0.14);
  for (let i = 0; i < 8; i++) {
    const a = i / 8 * TAU;
    poly(g, [[x + Math.cos(a - 0.18) * 0.62, y + Math.sin(a - 0.18) * 0.62], [x + Math.cos(a) * 0.98, y + Math.sin(a) * 0.98],
      [x + Math.cos(a + 0.18) * 0.62, y + Math.sin(a + 0.18) * 0.62]], "#5c1a14");
  }
  disc(g, x, y, 0.3, "#c2452c");
}
function drawCitadel(g, x, y) {
  g.fillStyle = "#0007"; g.fillRect(x - 1.25, y - 1.15, 2.7, 2.65);
  g.fillStyle = "#57514a"; g.fillRect(x - 1.3, y - 1.3, 2.6, 2.6);
  g.strokeStyle = "#c29b52"; g.lineWidth = 0.1; g.strokeRect(x - 1.3, y - 1.3, 2.6, 2.6);
  for (const dx of [-1.15, 1.15]) for (const dy of [-1.15, 1.15]) {
    disc(g, x + dx, y + dy, 0.36, "#6d665c", "#23201c", 0.07);
    poly(g, [[x + dx - 0.2, y + dy + 0.1], [x + dx, y + dy - 0.5], [x + dx + 0.2, y + dy + 0.1]], "#6a231c", "#23201c", 0.04);
  }
  poly(g, [[x - 0.72, y + 0.9], [x - 0.72, y - 0.3], [x, y - 1.2], [x + 0.72, y - 0.3], [x + 0.72, y + 0.9]], "#3a342e", "#c29b52", 0.07);
  disc(g, x, y - 0.15, 0.32, "#e8a63c", "#23201c", 0.07);
  for (let i = 0; i < 4; i++) {
    const a = i * Math.PI / 4;
    line(g, x - Math.cos(a) * 0.3, y - 0.15 - Math.sin(a) * 0.3, x + Math.cos(a) * 0.3, y - 0.15 + Math.sin(a) * 0.3, "#23201c", 0.035);
  }
  g.fillStyle = "#17130f"; g.beginPath(); g.arc(x, y + 0.55, 0.24, Math.PI, 0);
  g.lineTo(x + 0.24, y + 0.9); g.lineTo(x - 0.24, y + 0.9); g.fill();
}

function drawTower(g, kind, x, y, level, angle, colour, time) {
  g.save(); g.translate(x, y); g.lineCap = "round";
  poly(g, [[-0.28, -0.46], [0.28, -0.46], [0.46, -0.28], [0.46, 0.28], [0.28, 0.46], [-0.28, 0.46], [-0.46, 0.28], [-0.46, -0.28]],
    "#2c2925", colour, 0.08);
  if (kind === "sentry") {
    g.rotate(angle);
    for (const o of level > 2 ? [-0.15, 0, 0.15] : [-0.09, 0.09]) line(g, 0.05, o, 0.47, o, "#c9c4b8", 0.08);
    disc(g, 0, 0, 0.25, "#7b8087", "#17151a", 0.06);
    g.fillStyle = colour; g.fillRect(-0.17, -0.07, 0.2, 0.14);
  } else if (kind === "pyre") {
    disc(g, 0, 0, 0.28, "#6d3b22", "#c29b52", 0.07);
    const f = 1 + Math.sin(time * 11 + x * 3) * 0.12;
    disc(g, 0, 0, 0.18 * f, "#e2621f"); disc(g, 0, 0, 0.09 * f, "#ffd166");
    g.rotate(angle); line(g, 0.24, 0, 0.45, 0, "#c29b52", 0.12);
  } else if (kind === "mortar") {
    disc(g, 0, 0, 0.3, "#4f5740", "#17151a", 0.06);
    g.rotate(angle);
    line(g, -0.1, 0, 0.34, 0, "#8d9575", 0.3); disc(g, 0.34, 0, 0.12, "#111", "#c9c4b8", 0.05);
  } else if (kind === "lance") {
    g.rotate(angle);
    poly(g, [[-0.3, -0.22], [0.12, -0.12], [0.12, 0.12], [-0.3, 0.22]], "#87631f", "#17151a", 0.05);
    line(g, 0, 0, 0.5, 0, "#e9d9a8", 0.1);
    for (const o of [0.18, 0.3]) line(g, o, -0.11, o, 0.11, "#c29b52", 0.05);
    disc(g, -0.08, 0, 0.09, "#fff1b8");
  } else if (kind === "obelisk") {
    const p = (Math.sin(time * 2.5 + x) + 1) / 2;
    disc(g, 0, 0, 0.3 + p * 0.07, null, "#7fd8d477", 0.04);
    poly(g, [[0, -0.42], [0.18, 0], [0, 0.42], [-0.18, 0]], "#15262b", "#7fd8d4", 0.06);
    disc(g, 0, 0, 0.07, "#c8fffb");
  } else if (kind === "storm") {
    disc(g, 0, 0, 0.3, "#32304a", "#c29b52", 0.06);
    for (let i = 0; i < 3; i++) {
      const a = i / 3 * TAU + time * 0.8;
      line(g, 0, 0, Math.cos(a) * 0.36, Math.sin(a) * 0.36, "#9a8fd0", 0.07);
      disc(g, Math.cos(a) * 0.36, Math.sin(a) * 0.36, 0.07, "#d9d2ff");
    }
    disc(g, 0, 0, 0.12, "#eeeaff");
  } else if (kind === "tithe") {
    const p = (Math.sin(time * 1.6 + x * 2 + y) + 1) / 2;
    poly(g, [[-0.26, 0.3], [-0.2, 0.12], [0.2, 0.12], [0.26, 0.3]], "#4a3d22", "#17151a", 0.05); // plinth
    disc(g, 0, 0.0, 0.2, "#a98225", "#17151a", 0.05); // offering bowl
    disc(g, 0, -0.03, 0.12 + p * 0.03, "#e8c45a");
    for (const o of [-0.07, 0.06]) disc(g, o, -0.16 - p * 0.04, 0.04, "#fff0b0"); // rising coins
  }
  g.restore();
  for (let i = 0; i < level - 1; i++) { // rank studs
    disc(g, x - 0.32 + i * 0.18, y + 0.36, 0.065, "#ffd27a", "#201a10", 0.025);
  }
}

function drawEnemy(g, kind, x, y, angle, time, id) {
  g.save(); g.translate(x, y); g.rotate(angle);
  const w = Math.sin(time * 9 + id) * 0.05;
  g.fillStyle = "#0006"; g.beginPath(); g.ellipse(0.02, 0.08, 0.28, 0.2, 0, 0, TAU); g.fill();
  if (kind === "cultist") {
    poly(g, [[0.24, 0], [-0.14, -0.2 - w], [-0.24, 0], [-0.14, 0.2 - w]], "#8c2f2a", "#1c0b0a", 0.05);
    disc(g, 0.04, 0, 0.1, "#d8c7a4"); line(g, 0, 0.17, 0.3, 0.17, "#b9b4a8", 0.05);
  } else if (kind === "skitter") {
    for (const s of [-1, 1]) for (let i = -1; i <= 1; i++)
      line(g, i * 0.07, 0, i * 0.14 + w * i * s, s * 0.22, "#c68be0", 0.035);
    g.fillStyle = "#5b2f6e"; g.beginPath(); g.ellipse(-0.02, 0, 0.17, 0.11, 0, 0, TAU); g.fill();
    disc(g, 0.15, 0, 0.065, "#e4b6f5");
  } else if (kind === "brute") {
    disc(g, -0.02, 0, 0.27, "#a4685a", "#2d1410", 0.06);
    for (const s of [-1, 1]) disc(g, 0.17 + w * s, s * 0.27, 0.12, "#c08574", "#2d1410", 0.05);
    disc(g, 0.17, 0, 0.11, "#e0bfa8"); line(g, -0.18, -0.12, 0.02, 0.14, "#4c1d17", 0.05);
  } else if (kind === "husk") {
    for (const s of [-1, 1]) { g.fillStyle = "#22221f"; g.fillRect(-0.36, s * 0.3 - 0.08, 0.72, 0.16); }
    poly(g, [[0.34, -0.16], [0.34, 0.16], [0.12, 0.26], [-0.34, 0.24], [-0.34, -0.24], [0.12, -0.26]], "#69716a", "#161815", 0.06);
    disc(g, -0.04, 0, 0.14, "#4b524b", "#161815", 0.04);
    line(g, 0.04, 0, 0.46, 0, "#2b2e2a", 0.09); disc(g, 0.25, 0, 0.045, "#ff5a36");
  } else if (kind === "choir") {
    disc(g, 0, 0, 0.38 + w, null, "#a8d65a55", 0.04);
    poly(g, [[0.2, -0.1], [0.2, 0.1], [-0.28, 0.26], [-0.28, -0.26]], "#56702c", "#17200a", 0.05);
    disc(g, 0.06, 0, 0.13, "#c3da7c"); disc(g, 0.11, -0.04, 0.025, "#1a1f08"); disc(g, 0.11, 0.04, 0.025, "#1a1f08");
  } else { // boss
    for (const s of [-1, 1]) for (const i of [-0.3, 0.1]) line(g, i, 0, i + 0.18 + w * s * 2, s * 0.72, "#5a201c", 0.15);
    disc(g, -0.08, 0, 0.52, "#7d2b27", "#1d0807", 0.09);
    disc(g, 0.36, 0, 0.27, "#a8574a", "#1d0807", 0.07);
    for (const s of [-1, 1]) {
      poly(g, [[0.46, s * 0.14], [0.86, s * 0.42], [0.35, s * 0.27]], "#e3d6b4", "#1d0807", 0.04);
      disc(g, 0.48, s * 0.08, 0.05, "#ffd23c");
    }
    for (let i = 0; i < 4; i++) disc(g, -0.38 + i * 0.17, Math.sin(i * 2.4) * 0.22, 0.09, "#b9786a");
  }
  g.restore();
}

function enemyPosition(lane, d) {
  const path = map.paths[lane], i = Math.max(0, Math.min(path.length - 2, Math.floor(d))), f = Math.min(1, d - i);
  const [ax, ay] = path[i], [bx, by] = path[i + 1];
  return { x: ax + (bx - ax) * f + 0.5, y: ay + (by - ay) * f + 0.5, angle: Math.atan2(by - ay, bx - ax) };
}

function addEffect(ev, now) {
  const [type] = ev;
  const add = (ms, draw) => effects.push({ start: now, ms, draw });
  const origin = id => { const t = towerById(id); return t && { x: t[2] + 0.5, y: t[3] + 0.5 }; };
  if (type === "shot" || type === "beam" || type === "flame" || type === "lob" || type === "chain") {
    const o = origin(ev[1]); if (!o) return;
    if (type === "shot") add(90, g => {
      const [, , x, y] = ev;
      line(g, o.x + (x - o.x) * 0.35, o.y + (y - o.y) * 0.35, x, y, "#ffe9a0", 0.05);
      disc(g, x, y, 0.08, "#fff6d0");
    });
    if (type === "beam") add(260, (g, k) => {
      g.globalAlpha = 1 - k;
      line(g, o.x, o.y, ev[2], ev[3], "#ffb52e", 0.2); line(g, o.x, o.y, ev[2], ev[3], "#fffbe6", 0.07);
      disc(g, ev[2], ev[3], 0.22, "#ffe08a");
    });
    if (type === "flame") add(300, (g, k) => {
      for (let i = 0; i < 12; i++) {
        const f = (i / 12 + k) % 1, j = Math.sin(i * 7.3) * 0.5 * f;
        g.globalAlpha = (1 - k) * 0.85;
        disc(g, o.x + (ev[2] - o.x) * f - (ev[3] - o.y) * j * 0.4, o.y + (ev[3] - o.y) * f + (ev[2] - o.x) * j * 0.4,
          0.07 + f * 0.2, f > 0.6 ? "#d9481c" : "#ffb02e");
      }
    });
    if (type === "lob") add(ev[4] * 1000, (g, k) => {
      const x = o.x + (ev[2] - o.x) * k, y = o.y + (ev[3] - o.y) * k, h = Math.sin(k * Math.PI);
      g.globalAlpha = 0.4; disc(g, x, y, 0.1, "#000");
      g.globalAlpha = 1; disc(g, x, y - h * 1.4, 0.11 + h * 0.07, "#d6d0bd", "#222", 0.04);
    });
    if (type === "chain") add(180, (g, k) => {
      g.globalAlpha = 1 - k;
      let from = [o.x, o.y];
      for (const to of ev[2]) {
        g.strokeStyle = "#cfc6ff"; g.lineWidth = 0.07; g.beginPath(); g.moveTo(...from);
        for (let i = 1; i < 5; i++) g.lineTo(from[0] + (to[0] - from[0]) * i / 5 + (Math.random() - 0.5) * 0.3,
          from[1] + (to[1] - from[1]) * i / 5 + (Math.random() - 0.5) * 0.3);
        g.lineTo(...to); g.stroke(); from = to;
      }
    });
  } else if (type === "boom") {
    const [, x, y, r, kind] = ev, big = kind === "strike";
    add(big ? 800 : 400, (g, k) => {
      g.globalAlpha = 1 - k;
      disc(g, x, y, r * (0.35 + 0.65 * k), big ? "#ffd98a" : "#e8772b");
      disc(g, x, y, r * (0.5 + 0.7 * k), null, "#fff2c4", 0.1);
      if (big) { g.fillStyle = "#fff8e0"; g.fillRect(x - 0.3 * (1 - k), 0, 0.6 * (1 - k), y); }
    });
  } else if (type === "mark") {
    const [, x, y, r, delay] = ev;
    add(delay * 1000, (g, k) => {
      disc(g, x, y, r, null, "#ff4a32", 0.08);
      disc(g, x, y, r * (1 - k), null, "#ff4a32", 0.05);
      line(g, x - r, y, x + r, y, "#ff4a3299", 0.04); line(g, x, y - r, x, y + r, "#ff4a3299", 0.04);
    });
  } else if (type === "die") {
    const [, x, y, kind] = ev, big = kind === "boss" ? 2.4 : kind === "husk" || kind === "brute" ? 1.4 : 1;
    add(700, (g, k) => {
      g.globalAlpha = (1 - k) * 0.8;
      const colour = kind === "skitter" ? "#8c4ba8" : kind === "choir" ? "#7d9a34" : kind === "husk" ? "#8a8f86" : "#8e1f18";
      for (let i = 0; i < 7; i++) disc(g, x + Math.cos(i * 2.4) * k * 0.5 * big, y + Math.sin(i * 2.4) * k * 0.5 * big, 0.09 * big, colour);
    });
  } else if (type === "leak") {
    flash = now;
  }
}

function rangeCircle(g, x, y, r, min, good) {
  disc(g, x, y, r, good ? "#e4dac41a" : "#d0402a22", good ? "#e4dac4aa" : "#d0402a", 0.04);
  if (min) disc(g, x, y, min, null, "#d0402a99", 0.04);
}

function frame(now) {
  requestAnimationFrame(frame);
  if (!map || !snap || !terrain || $("game").hidden) return;
  const g = ctx, time = now / 1000;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.drawImage(terrain, 0, 0);
  g.setTransform(tile * dpr, 0, 0, tile * dpr, 0, 0);
  g.lineCap = "round";

  const selected = selectedId !== null && towerById(selectedId);
  if (selected) {
    const [, kind, x, y, level] = selected, s = content.towers[kind].levels[level - 1];
    if (s.range) rangeCircle(g, x + 0.5, y + 0.5, s.range * (map.tiles[y][x] === "*" ? content.relicBonus : 1), s.min_range, true);
  }
  for (const [, kind, x, y, level, owner, , angle] of snap.towers)
    drawTower(g, kind, x + 0.5, y + 0.5, level, angle, colourOf(owner), time);

  const alpha = Math.min(1, (now - snapAt) / snapGap), bars = [];
  for (const [id, kind, lane, d, hp, flags] of snap.enemies) {
    const before = prev && prev.byId.get(id);
    const p = enemyPosition(lane, before ? before[3] + (d - before[3]) * alpha : d);
    drawEnemy(g, kind, p.x, p.y, p.angle, time, id);
    if (flags & 1) disc(g, p.x, p.y, 0.3, "#6fd6e033", "#9ff2f8aa", 0.03);
    if (flags & 2) disc(g, p.x + Math.sin(time * 20 + id) * 0.1, p.y - 0.18, 0.08, "#ff9a2e");
    if (hp < 1 || kind === "boss") bars.push([p.x, p.y, hp, kind === "boss" ? 1.6 : 0.64, kind === "boss" ? 0.75 : 0.4]);
  }
  for (const [x, y, hp, w, up] of bars) {
    g.fillStyle = "#000a"; g.fillRect(x - w / 2, y - up, w, 0.09);
    g.fillStyle = hp > 0.5 ? "#9ac25a" : hp > 0.25 ? "#e0b13c" : "#d0402a";
    g.fillRect(x - w / 2, y - up, w * hp, 0.09);
  }

  effects = effects.filter(f => now - f.start < f.ms);
  for (const f of effects) { g.save(); f.draw(g, Math.max(0, (now - f.start) / f.ms)); g.restore(); }

  if (hover && striking) {
    disc(g, hover.x, hover.y, content.strikeRadius, "#ff4a3222", "#ff4a32", 0.07);
  } else if (hover && buildKind) {
    const x = Math.floor(hover.x), y = Math.floor(hover.y), c = map.tiles[y]?.[x];
    const s = content.towers[buildKind].levels[0], p = me();
    const ok = (c === "." || c === "*") && !snap.towers.some(t => t[2] === x && t[3] === y) && p && p.req >= s.cost;
    if (s.range) rangeCircle(g, x + 0.5, y + 0.5, s.range * (c === "*" ? content.relicBonus : 1), s.min_range, ok);
    else disc(g, x + 0.5, y + 0.5, 0.5, ok ? "#e4dac41a" : "#d0402a22", ok ? "#e4dac4aa" : "#d0402a", 0.04);
    g.globalAlpha = ok ? 0.8 : 0.35;
    drawTower(g, buildKind, x + 0.5, y + 0.5, 1, -Math.PI / 2, p ? colourOf(myName) : "#fff", time);
    g.globalAlpha = 1;
  }

  if (now - flash < 400) {
    g.strokeStyle = `rgba(210,40,25,${1 - (now - flash) / 400})`; g.lineWidth = 0.9;
    g.strokeRect(0, 0, map.w, map.h);
  }
}
requestAnimationFrame(frame);
})();
