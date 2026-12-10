"use strict";
(() => {
const $ = id => document.getElementById(id);
const TAU = Math.PI * 2;
const { PX, fitScale, blit } = window.SM.Pixel; // the battlefield is drawn PX pixels per tile, then scaled up
let PLAYER_COLOURS = ["#d8a93c", "#4fa3c7", "#b4524a", "#7fae57", "#9a77c4", "#d9d3c1"];
const BIOMES = {
  ash:    { ground: "#36312c", speck: "#4a433b", path: "#6a5b49", edge: "#221d19", rock: "#7a6f62", label: "Ash wastes" },
  ice:    { ground: "#46525a", speck: "#63737d", path: "#8b8f8c", edge: "#2a3136", rock: "#a9bcc6", label: "Frozen hive" },
  rust:   { ground: "#47281c", speck: "#5e3826", path: "#8a6440", edge: "#2b160f", rock: "#8e5a3c", label: "Rust desert" },
  blight: { ground: "#2b3524", speck: "#3d4a2f", path: "#5f5a3c", edge: "#171e13", rock: "#6c7a4a", label: "Blight marsh" },
};
const PROTOCOL = 6; // must match content.PROTOCOL on the server
const SIZE_LABELS = { small: "Small", medium: "Medium", large: "Large" };
const MODES = { first: "Nearest the citadel", last: "Furthest back", strong: "Toughest" };

let ws, content, myName = "", roomPassword = null, room = null, wasIdentified = false, rejoin = null, retries = 0;
let map = null, terrain = null, snap = null, prev = null, snapAt = 0, snapGap = 100;
let tab = "towers", troopKind = null;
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
      myName = m.name; content = m.content; PLAYER_COLOURS = content.palette; buildCurses(); wasIdentified = true; retries = 0;
      $("stale").hidden = m.protocol === PROTOCOL;
      $("offline").hidden = true; $("who").textContent = myName;
      buildArmoury();
      room = null; show("lobby");
      if (rejoin !== null) { send({ t: "join", room: rejoin, password: roomPassword }); rejoin = null; }
      break;
    case "rooms": renderRooms(m.rooms); break;
    case "room":
      if (m.you) { myName = m.you; $("chat-log").replaceChildren(); map = snap = prev = null; closePasswordDialog(); }
      room = m; renderRoom();
      break;
    case "left": room = null; roomPassword = null; map = snap = prev = null; show("lobby"); break;
    case "start": startBattle(m.map); break;
    case "state": onState(m); break;
    case "chat": addChat(m.from, m.text); break;
    case "error":
      if (!wasIdentified) { $("login-error").textContent = m.msg; ws.close(); }
      else if (!$("offline").hidden) ws.close(); // old connection still holds our name
      else if ($("pw-dialog").open) $("pw-error").textContent = m.msg;
      else toast(m.msg);
      break;
  }
}

// ---------------------------------------------------------------- screens
function show(id) {
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== id;
  document.body.dataset.screen = id; // the floating Settings button is for every screen but the battle's, which has its own
  if (id !== "game" && window.SanctumAudio) window.SanctumAudio.setMusic("sanctum");
  if (id === "room") $("room-chat").append($("chat"));
  if (id === "game") { $("game-chat").append($("chat")); resize(); }
}
let toastTimer;
function toast(text) {
  if (window.SanctumAudio) window.SanctumAudio.play("ui_error", { volume: 0.34 });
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
      onclick: () => r.locked ? openPasswordDialog(r) : send({ t: "join", room: r.id }) });
    return el("li", {}, el("span", {}, el("b", { textContent: r.title }),
      el("div", { className: "muted small", textContent: `${r.players}/${content.maxPlayers} defenders. ${status}${r.locked ? ". Password required" : ""}` })), join);
  });
  if (!items.length) items.push(el("li", { className: "muted", textContent: "No war rooms are open yet." }));
  $("rooms").replaceChildren(...items);
}
const PRIVACY_NOTES = {
  public: "Anyone can see this war room and join it.",
  private: "Listed, but joining needs the password.",
  solo: "Hidden from the list. Nobody else can join, and anyone still here is removed when the battle begins.",
};
// The room's options as the server holds them. The host edits the dropdowns; everyone else reads the text beside them.
function renderRoom() {
  const host = room.host === myName, st = room.settings;
  $("room-title").textContent = room.title;
  $("room-players").replaceChildren(...room.players.map((n, i) => {
    const mine = n === myName, dot = el(mine ? "button" : "i", { className: "dot" });
    dot.style.background = PLAYER_COLOURS[room.colours[i]];
    if (mine) { // your own dot opens the palette
      dot.type = "button"; dot.title = "Change your colour";
      dot.dataset.pop = "colour-pop"; dot.setAttribute("aria-haspopup", "true"); dot.setAttribute("aria-expanded", "false");
    }
    const li = el("li", {}, el("span", { className: "who" }, dot, n), el("span", { className: "muted", textContent: n === room.host ? "Host" : "Ready" }));
    if (mine) li.append(el("div", { className: "pop swatches", id: "colour-pop", role: "group", ariaLabel: "Your colour", hidden: true }, ...PLAYER_COLOURS.map((c, k) => {
      const holder = room.players[room.colours.indexOf(k)], taken = holder !== undefined && holder !== myName;
      const b = el("button", { type: "button", className: "swatch", title: taken ? `${holder} has this one` : "Choose this colour",
        disabled: taken, onclick: () => { send({ t: "colour", colour: k }); openPop = null; applyPops(); } });
      b.style.background = c; b.setAttribute("aria-pressed", String(k === room.colours[i]));
      return b;
    })));
    return li;
  }));
  const pending = host && $("privacy").value === "private" && st.privacy !== "private"; // waiting on a password
  if (!(host && document.activeElement && document.activeElement.matches("#room select"))) { // do not yank a menu that is open
    $("difficulty").value = st.difficulty; $("map-size").value = st.map.size; $("mode").value = st.mode;
    if (!pending) $("privacy").value = st.privacy;
  }
  for (const v of document.querySelectorAll("#room .opt-value")) {
    const sel = $(v.dataset.for);
    v.textContent = sel.options[sel.selectedIndex].text;
    v.hidden = host; sel.hidden = !host;
  }
  for (const box of document.querySelectorAll("#curse-list input")) { box.checked = st.curses.includes(box.dataset.curse); box.disabled = !host; }
  $("curse-count").textContent = st.curses.length ? `${st.curses.length} active` : "None";
  $("curses-edit").hidden = !host;
  if (!host) closeCursesDialog();
  const active = st.curses.map(k => content.curses[k]);
  $("curses-sum").replaceChildren(...(active.length
    ? active.map(c => el("p", {}, el("b", { textContent: c.name }), " " + c.desc))
    : [el("p", { textContent: "No curses are active." })]));
  const askPassword = host && $("privacy").value === "private";
  $("password-row").hidden = !askPassword;
  $("room-password").placeholder = room.locked ? "Set (type to change)" : "Required";
  $("privacy-note").textContent = PRIVACY_NOTES[host ? $("privacy").value : st.privacy];
  $("start").hidden = !host;
  $("room-wait").hidden = host;
  $("again").hidden = !host; $("end-wait").hidden = host;
  applyPops();
  refreshWorldInfo();
  if (room.status === "waiting" || (room.status === "over" && !map)) show("room");
}
// Host: send the dropdowns. A move to Private waits until a password has been typed, so the room is never
// left "private" without one; until then the server keeps the previous privacy.
function pushSettings() {
  if (!room || room.host !== myName) return;
  const pw = $("room-password").value;
  let privacy = $("privacy").value;
  if (privacy === "private" && !pw && !room.locked) privacy = room.settings.privacy;
  const msg = { t: "settings", difficulty: $("difficulty").value, mode: $("mode").value,
    map: { size: $("map-size").value }, privacy,
    curses: [...document.querySelectorAll("#curse-list input:checked")].map(b => b.dataset.curse) };
  if (privacy === "private" && pw) msg.password = pw;
  send(msg);
  if (msg.password) { roomPassword = pw; $("room-password").value = ""; }
  if (privacy !== "private") roomPassword = null;
}
for (const id of ["difficulty", "map-size", "mode", "privacy"]) $(id).onchange = () => {
  pushSettings();
  if (id === "privacy") {
    renderRoom();
    if ($("privacy").value === "private" && !room.locked) $("room-password").focus();
  }
};
$("room-password").onchange = pushSettings;
$("room-password").onkeydown = e => { if (e.key === "Enter") e.target.blur(); };

// Popovers (the colour palette, the curse summary, each curse's description) are all the same thing: a button with
// data-pop naming the element it opens. One is open at a time; a click elsewhere or Escape closes it.
let openPop = null;
function applyPops() {
  for (const btn of document.querySelectorAll("[data-pop]")) {
    const pop = $(btn.dataset.pop), open = !!pop && btn.dataset.pop === openPop;
    if (pop) pop.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
  }
}
document.addEventListener("click", e => {
  const btn = e.target.closest("[data-pop]");
  if (btn) openPop = openPop === btn.dataset.pop ? null : btn.dataset.pop;
  else if (!e.target.closest(".pop")) openPop = null;
  applyPops();
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && openPop) { openPop = null; applyPops(); } });

// Curses: the host ticks them in a window; each has an "i" with what it does (like the "?" for the shortcuts).
function buildCurses() {
  $("curse-list").replaceChildren(...Object.entries(content.curses).map(([id, c]) => {
    const box = el("input", { type: "checkbox", onchange: pushSettings });
    box.dataset.curse = id;
    const desc = el("p", { className: "pop", id: `curse-${id}`, hidden: true, textContent: c.desc });
    const info = el("button", { type: "button", className: "info-btn", textContent: "i", title: `What ${c.name} does` });
    info.dataset.pop = desc.id; info.setAttribute("aria-haspopup", "true"); info.setAttribute("aria-expanded", "false");
    return el("li", {}, el("label", {}, box, el("span", { textContent: c.name })), info, desc);
  }));
}
const closeCursesDialog = () => { if ($("curses-dialog").open) $("curses-dialog").close(); };
$("curses-edit").onclick = () => $("curses-dialog").showModal();
$("curses-done").onclick = closeCursesDialog;
$("curses-dialog").onclick = e => { if (e.target === $("curses-dialog")) closeCursesDialog(); }; // a click on the backdrop
$("curses-dialog").onclose = () => { openPop = null; applyPops(); };

// Joining a locked war room asks for its password first.
let pwRoom = null;
function openPasswordDialog(r) {
  pwRoom = r.id; $("pw-title").textContent = r.title; $("pw-input").value = ""; $("pw-error").textContent = "";
  $("pw-dialog").showModal();
}
function closePasswordDialog() { if ($("pw-dialog").open) $("pw-dialog").close(); }
$("pw-form").onsubmit = e => {
  e.preventDefault();
  $("pw-error").textContent = "";
  roomPassword = $("pw-input").value;
  send({ t: "join", room: pwRoom, password: roomPassword });
};
$("pw-cancel").onclick = () => { roomPassword = null; closePasswordDialog(); };
function addChat(from, text) {
  const log = $("chat-log");
  log.append(from ? el("div", {}, el("b", { textContent: from + ": " }), text) : el("div", { className: "system", textContent: text }));
  while (log.children.length > 100) log.firstChild.remove();
  log.scrollTop = log.scrollHeight;
}

// ---------------------------------------------------------------- world info and shortcut popovers
const POPOVERS = { world: ["world", "world-info"], help: ["help", "keys-info"] };
function popover(which) { // "world", "help", or null to close both
  for (const [name, [button, panel]] of Object.entries(POPOVERS)) {
    $(panel).hidden = name !== which;
    $(button).setAttribute("aria-expanded", String(name === which));
  }
}
$("world").onclick = () => popover($("world-info").hidden ? "world" : null);
$("help").onclick = () => popover($("keys-info").hidden ? "help" : null);
document.addEventListener("pointerdown", e => {
  if (!$("world-box").contains(e.target)) popover(null);
}, true);
document.addEventListener("keydown", e => { if (e.key === "Escape") popover(null); });
// The parts of the world info that can change during a battle: the host may leave, and so on.
function refreshWorldInfo() {
  const label = snap && [...$("difficulty").options].find(o => o.value === snap.difficulty);
  $("world-diff").textContent = label ? label.text : (snap ? snap.difficulty : "");
  $("world-host").textContent = room ? room.host : "";
  const curses = (snap && snap.curses || []).map(k => content.curses[k].name);
  $("world-curses").textContent = curses.join(", "); $("world-curses-row").hidden = !curses.length;
}

// ---------------------------------------------------------------- battle state
function startBattle(m) {
  if (window.SanctumAudio) window.SanctumAudio.setMusic("sanctum");
  map = m; snap = prev = null; effects = []; flash = 0;
  buildKind = null; striking = false; selectedId = null; troopKind = null; tab = "towers";
  for (const k in sigs) delete sigs[k];
  $("tabs").hidden = !m.citadels;
  buildArmoury();
  $("end").hidden = true;
  $("world").textContent = m.name;
  $("world-type").textContent = BIOMES[m.biome].label;
  $("world-size").textContent = `${SIZE_LABELS[m.options.size]} (${m.w} \u00d7 ${m.h})`;
  $("world-seed").textContent = m.seed;
  popover(null);
  for (const e of document.querySelectorAll(".pvp-only")) e.hidden = !m.citadels;
  refreshWorldInfo();
  show("game");
  addChat(null, `Deploying to ${m.name}.`);
}
function onState(s) {
  const now = performance.now();
  if (snap) snapGap = Math.min(300, Math.max(50, snapGap * 0.8 + (now - snapAt) * 0.2));
  prev = snap; snap = s; snapAt = now;
  if (prev) prev.byId = new Map(prev.enemies.map(e => [e[0], e]));
  const terminal = s.phase === "won" || s.phase === "lost";
  if (window.SanctumAudio) {
    if (terminal) {
      const won = isPvp() ? s.winner === myName : s.phase === "won";
      window.SanctumAudio.setMusic(won ? "victory" : "defeat");
    } else window.SanctumAudio.setMusic(s.phase === "wave" ? "battle" : "sanctum");
  }
  for (const ev of s.events || []) {
    addEffect(ev, now);
    if (window.SanctumAudio) {
      const tower = (ev[0] === "shot" || ev[0] === "beam" || ev[0] === "flame" || ev[0] === "chain" || ev[0] === "lob") ? towerById(ev[1]) : null;
      window.SanctumAudio.event(ev, map && map.w, tower && tower[1]);
    }
  }
  updateHud();
}
const me = () => snap && snap.players.find(p => p.name === myName);
const meIndex = () => snap ? snap.players.findIndex(p => p.name === myName) : -1;
const isPvp = () => !!(map && map.citadels);
const rankedStat = (track, base, rank) => rank ? track.steps[rank - 1].value : base;
// A tower's stats at the given upgrade ranks (mirrors content.tower_stats on the server).
function towerStats(kind, speed = 0, power = 0, reach = 0) {
  const d = content.towers[kind], s = { ...d.base };
  for (const [key, rank] of [["speed", speed], ["power", power], ["range", reach]])
    if (d.tracks[key] && rank) s[d.tracks[key].stat] = d.tracks[key].steps[rank - 1].value;
  return s;
}
// A troop type's stats at the given ranks.
function troopStats(kind, speed = 0, power = 0) {
  const d = content.troops[kind];
  return { ...d, speed: rankedStat(d.tracks.speed, d.speed, speed), hp: rankedStat(d.tracks.power, d.hp, power) };
}
const troopRanks = kind => {
  const p = me(), i = Object.keys(content.troops).indexOf(kind);
  return (p && p.ranks && p.ranks[i]) || [0, 0];
};
const towerById = id => snap && snap.towers.find(t => t[0] === id);
// A seat's colour is the one its player chose in the room (the server sends it with each player).
const seatColour = i => { const q = snap && snap.players[i]; return PLAYER_COLOURS[(q ? q.colour : Math.max(0, i)) % PLAYER_COLOURS.length]; };
const colourOf = name => seatColour(snap.players.findIndex(p => p.name === name));

function changed(key, value) {
  const s = JSON.stringify(value);
  if (sigs[key] === s) return false;
  sigs[key] = s; return true;
}
function updateHud() {
  const p = me(); if (!p) return;
  refreshWorldInfo();
  $("lives").textContent = isPvp() ? (p.alive ? `${p.hp}/${content.pvpHealth}` : "Fallen") : snap.lives;
  $("wave").textContent = snap.mode === "campaign" ? `${snap.wave}/${content.maxWaves}` : snap.wave;
  // A broken shrine pays nothing until it is repaired (t[11] is its broken flag).
  const income = snap.towers.reduce((sum, t) => t[6] === myName && !t[11] ? sum + (towerStats(t[1], t[4], t[5], t[10]).income || 0) : sum, 0);
  $("req").textContent = income ? `${p.req} (+${+income.toFixed(2)}/s)` : p.req;
  const call = $("call");
  const building = snap.phase === "build";
  call.disabled = !building;
  call.textContent = building ? `Call wave ${snap.wave + 1} now (${Math.ceil(snap.countdown)}s)` :
    snap.phase === "wave" ? "Enemy attacking" : "Battle over";
  [...$("armoury").children].forEach(b => b.classList.toggle("poor", p.req < (tab === "troops" ? content.troops : content.towers)[b.dataset.kind].cost));
  const strike = $("strike");
  strike.disabled = p.cd > 0;
  strike.textContent = p.cd > 0 ? `Orbital strike recharging (${Math.ceil(p.cd)}s)` : striking ? "Choose a target" : "Orbital strike (Q)";
  strike.classList.toggle("on", striking);
  renderSelected();
  renderAllies();
  renderEnd();
}
const fmt = (v, stat) => stat === "slow" ? `${Math.round(v * 100)}%` : `${+(+v).toFixed(2)}`;
// One upgrade button for a track (a tower's or a troop type's), or null if there is no such track.
function trackRow(d, track, rank, base, p, hint, run, locked = false) {
  const t = d.tracks[track];
  if (!t) return null;
  const next = t.steps[rank], now = fmt(rankedStat(t, base, rank), t.stat);
  if (!next) return el("button", { textContent: `${t.label} ${now}: fully upgraded`, disabled: true });
  const cost = priced(next.cost);
  return el("button", { textContent: `${t.label} ${now} \u2192 ${fmt(next.value, t.stat)}  (${cost})  [${hint}]`,
    disabled: locked || p.req < cost, onclick: run });
}
const priced = cost => Math.round(cost * ((snap && snap.costMult) || 1)); // upgrade prices under the Ruinous Toll curse
const affordable = (d, ranks, p) => ["speed", "power", "range"].map((k, i) => !!(d.tracks[k] && d.tracks[k].steps[ranks[i]] && p.req >= priced(d.tracks[k].steps[ranks[i]].cost)));

function renderTroopBox(box, p) {
  const kind = troopKind, d = content.troops[kind], ranks = troopRanks(kind);
  if (!changed("sel", ["troop", kind, ranks, affordable(d, ranks, p)])) return;
  const s = troopStats(kind, ...ranks);
  box.replaceChildren(
    el("h3", { textContent: d.name }), el("p", { textContent: d.desc }),
    el("p", { className: "muted", textContent: `Health ${s.hp}, speed ${+s.speed.toFixed(2)}, armour ${s.armor}. Takes ${s.damage} from a citadel when it lands.` }),
    el("p", { className: "muted", textContent: `Costs ${d.cost}. Pays you ${d.arrive} if it lands; a defender who kills it earns ${d.bounty}.` }),
    el("div", { className: "stack" },
      trackRow(d, "speed", ranks[0], d.speed, p, "S", () => upgradeTrack("speed")),
      trackRow(d, "power", ranks[1], d.hp, p, "P", () => upgradeTrack("power"))),
    el("p", { className: "muted small", textContent: "Upgrades apply to troops you send from now on. Click a rival's citadel to send one." }));
}
function renderSelected() {
  const box = $("selected"), p = me();
  const t = selectedId !== null && towerById(selectedId);
  if (!t) {
    if (selectedId !== null) selectedId = null;
    $("tower-pop").hidden = true; changed("pop", null);
    if (troopKind && tab === "troops") return renderTroopBox(box, p);
    const kind = buildKind;
    if (changed("sel", ["build", kind])) {
      box.replaceChildren();
      if (kind) {
        const d = content.towers[kind];
        box.append(el("h3", { textContent: d.name }), el("p", { textContent: d.desc }),
          el("p", { className: "muted", textContent: statLine(d.base) }));
      }
    }
    return;
  }
  if (changed("sel", ["tower"])) box.replaceChildren(); // a selected tower is shown in its own popup
  renderTowerPop(t, p);
}
// The popup beside a selected tower: current stats, repair, upgrades, targeting and dismantling.
function renderTowerPop(t, p) {
  const [id, kind, x, y, speed, power, owner, mode, , invested, reach = 0, repairCost = 0] = t, broken = repairCost > 0;
  const d = content.towers[kind], pop = $("tower-pop");
  const noRepairs = (snap.curses || []).includes("unmending");
  const ownerOnline = snap.players.some(q => q.name === owner && q.online);
  const command = owner === myName || (!isPvp() && !ownerOnline);
  if (changed("pop", [id, speed, power, reach, mode, owner, command, repairCost, p.req >= repairCost, noRepairs, affordable(d, [speed, power, reach], p)])) {
    const relic = map.tiles[y][x] === "*";
    const stack = el("div", { className: "stack" });
    if (command) {
      stack.append(...[trackRow(d, "speed", speed, d.base[d.tracks.speed && d.tracks.speed.stat], p, "S", () => upgradeTrack("speed"), !!broken),
        trackRow(d, "power", power, d.base[d.tracks.power && d.tracks.power.stat], p, "P", () => upgradeTrack("power"), !!broken),
        trackRow(d, "range", reach, d.base.range, p, "R", () => upgradeTrack("range"), !!broken)].filter(Boolean));
    }
    const row = el("div", { className: "row" });
    if (command && d.base.rate) row.append(el("button", { textContent: `Target: ${MODES[mode]} (T)`, onclick: cycleMode }));
    if (owner === myName) row.append(el("button", { textContent: `Dismantle +${Math.floor(invested * content.sellRefund)} (X)`, onclick: sell }));
    const parts = [
      el("button", { className: "close", textContent: "\u00d7", title: "Close (Esc)", onclick: cancel }),
      el("h3", { textContent: d.name }),
      el("p", { className: "muted", textContent: `Held by ${owner}${relic ? ". Hallowed ground: +25% range" : ""}` })];
    if (broken) {
      parts.push(el("p", { className: "broken", textContent: noRepairs
        ? "Broken down for good. The Unmending curse forbids repairs: dismantle it and build again."
        : "Broken down. It does nothing until repaired." }));
      if (command && !noRepairs) parts.push(el("button", { className: "repair", textContent: `Repair (${repairCost}) [F]`, disabled: p.req < repairCost,
        onclick: () => send({ t: "repair", id: selectedId }) }));
    }
    parts.push(el("p", { textContent: statLine(towerStats(kind, speed, power, reach)) }), stack, row);
    pop.replaceChildren(...parts);
  }
  pop.hidden = false;
  positionPop(t);
}
// Put the popup beside the tower, on whichever side has room, and keep it inside the field.
function positionPop(t) {
  const pop = $("tower-pop"), field = $("field");
  const w = pop.offsetWidth, h = pop.offsetHeight;
  const cx = canvas.offsetLeft + (t[2] + 0.5) / map.w * canvas.offsetWidth;
  const cy = canvas.offsetTop + (t[3] + 0.5) / map.h * canvas.offsetHeight, gap = tile * 0.9;
  let left = cx + gap;
  if (left + w > field.clientWidth - 4) left = cx - gap - w;
  pop.style.left = `${Math.max(4, left)}px`;
  pop.style.top = `${Math.max(4, Math.min(field.clientHeight - h - 4, cy - h / 2))}px`;
}
function statLine(s) {
  const out = [];
  if (s.damage) out.push(`Damage ${s.damage}`, `${+s.rate.toFixed(2)}/s`);
  if (s.slow) out.push(`Slow ${Math.round(s.slow * 100)}%`);
  if (s.income) out.push(`Income +${s.income}/s`);
  if (s.range) out.push(`Range ${s.range}`);
  if (s.chain) out.push(`Leaps to ${s.chain}`);
  return out.join(", ");
}
function renderAllies() {
  const p = me(), pvp = isPvp();
  const view = snap.players.map(q => [q.name, q.req, q.online, q.kills, q.hp, q.alive, q.landed]);
  if (!changed("allies", [view, p.req >= 1])) return;
  $("allies").replaceChildren(...snap.players.map(q => {
    const mark = el("i"); mark.style.background = colourOf(q.name);
    if (pvp) {
      const bar = el("div", { className: "bar" }, el("div"));
      bar.firstChild.style.width = `${Math.max(0, q.hp) / content.pvpHealth * 100}%`;
      const detail = q.alive ? `${q.hp} hp, ${q.kills} kills, ${q.landed} landed` : "fallen";
      return el("div", { className: "ally pv" + (q.online && q.alive ? "" : " off") }, mark,
        el("span", { textContent: q.name + (q.online ? "" : " (away)") }), el("small", { textContent: detail }), bar);
    }
    const row = el("div", { className: "ally" + (q.online ? "" : " off") }, mark,
      el("span", { textContent: q.name + (q.online ? "" : " (away)") }),
      el("small", { textContent: `${q.req} req, ${q.kills} kills` }));
    if (q.name !== myName && q.online)
      row.append(el("button", { textContent: "Send\u2026", title: `Send requisition credits to ${q.name}`, disabled: p.req < 1,
        onclick: () => openGift(q.name) }));
    return row;
  }));
}
const bestCleared = {}; // endless records for this page session, per field size and difficulty
const waves = n => `${n} wave${n === 1 ? "" : "s"}`;

function renderEnd() {
  const over = snap.phase === "won" || snap.phase === "lost";
  $("end").hidden = !over;
  if (!over || !changed("end", [snap.phase, snap.winner])) return;
  if (isPvp()) return renderPvpEnd();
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

function renderPvpEnd() {
  const mine = snap.winner === myName;
  $("end-title").textContent = mine ? "The last citadel stands" : `${snap.winner} holds the field`;
  $("end-text").textContent = mine ? `Every rival has fallen on ${map.name}. The Sanctum is yours.` : `Your citadel is ash. ${snap.winner} stands alone on ${map.name}.`;
  const order = [...snap.players].sort((a, b) => (b.name === snap.winner) - (a.name === snap.winner) || b.hp - a.hp || b.dealt - a.dealt);
  $("end-table").replaceChildren(
    el("tr", {}, ...["Commander", "Citadel", "Troops landed", "Damage dealt", "Kills"].map(h => el("th", { textContent: h }))),
    ...order.map(q => el("tr", {}, el("td", { textContent: q.name }), el("td", { textContent: q.alive ? `${q.hp}` : "fallen" }),
      el("td", { textContent: `${q.landed}/${q.sent}` }), el("td", { textContent: q.dealt }), el("td", { textContent: q.kills }))));
}

// ---------------------------------------------------------------- commands
function buildArmoury() {
  const troops = tab === "troops", items = Object.entries(troops ? content.troops : content.towers);
  $("tab-towers").classList.toggle("on", !troops); $("tab-troops").classList.toggle("on", troops);
  $("armoury").replaceChildren(...items.map(([kind, d], i) => {
    const icon = el("canvas", { width: 68, height: 68 });
    const g = icon.getContext("2d");
    g.scale(68, 68);
    if (troops) drawTroop(g, kind, 0.5, 0.5, -Math.PI / 2, 0, 1, seatColour(meIndex()));
    else drawTower(g, kind, 0.5, 0.5, [0, 0, 0], -Math.PI / 2, seatColour(meIndex()), 0);
    const b = el("button", { title: d.desc, onclick: () => (troops ? pickTroop : pick)(kind) }, icon,
      el("span", {}, `${i + 1}. ${d.name}`, el("em", { textContent: d.cost })));
    b.dataset.kind = kind;
    return b;
  }));
  refreshSelection();
}
function setTab(name) {
  if (name === tab || !isPvp()) return;
  tab = name; buildKind = null; troopKind = null; striking = false; selectedId = null;
  buildArmoury();
}
function pick(kind) {
  buildKind = buildKind === kind ? null : kind;
  striking = false; selectedId = null; troopKind = null;
  refreshSelection();
}
function pickTroop(kind) {
  troopKind = troopKind === kind ? null : kind;
  striking = false; selectedId = null; buildKind = null;
  refreshSelection();
}
function refreshSelection() {
  const armed = tab === "troops" ? troopKind : buildKind;
  for (const b of $("armoury").children) b.classList.toggle("on", b.dataset.kind === armed);
  if (snap) updateHud();
}
function upgradeTrack(track) {
  if (selectedId !== null) send({ t: "upgrade", id: selectedId, track });
  else if (troopKind && tab === "troops" && track !== "range") send({ t: "upgrade_troop", kind: troopKind, track });
}
function sell() { if (selectedId !== null) send({ t: "sell", id: selectedId }); }
function cycleMode() {
  const t = selectedId !== null && towerById(selectedId);
  if (!t) return;
  const keys = Object.keys(MODES);
  send({ t: "mode", id: t[0], mode: keys[(keys.indexOf(t[7]) + 1) % keys.length] });
}
function toggleStrike() {
  const p = me(); if (!p || p.cd > 0) return;
  striking = !striking; buildKind = null; selectedId = null; troopKind = null;
  refreshSelection();
}
function cancel() { buildKind = null; striking = false; selectedId = null; troopKind = null; refreshSelection(); }
$("tab-towers").onclick = () => setTab("towers");
$("tab-troops").onclick = () => setTab("troops");

$("login-form").onsubmit = e => {
  e.preventDefault();
  $("login-error").textContent = "";
  if (!ws || ws.readyState === WebSocket.CLOSED) connect($("name").value);
};
$("create").onclick = () => send({ t: "create" });
$("start").onclick = () => {
  if ($("privacy").value === "private" && !room.locked) { toast("Set a password first."); $("room-password").focus(); return; }
  send({ t: "start" }); // the server uses the options it holds for the room
};
$("again").onclick = () => send({ t: "start" });
for (const b of document.querySelectorAll(".leave")) b.onclick = () => send({ t: "leave" });
// Settings: one window, opened from the battle's sidebar or the floating button on the other screens. It holds audio for
// now; add a <section class="settings-section"> to #settings-dialog for anything else.
for (const b of document.querySelectorAll(".settings-open")) b.onclick = () => $("settings-dialog").showModal();
$("settings-close").onclick = () => $("settings-dialog").close();
$("settings-dialog").onclick = e => { if (e.target === $("settings-dialog")) $("settings-dialog").close(); }; // the backdrop
$("call").onclick = () => send({ t: "call" });
$("strike").onclick = toggleStrike;
$("reload").onclick = () => location.reload();
// Sending requisition credits to an ally: a small dialog to type the amount.
let giftTo = null;
function openGift(name) {
  const credits = Math.floor(me().req);
  giftTo = name;
  $("gift-title").textContent = `Send credits to ${name}`;
  $("gift-note").textContent = `You have ${credits} credits.`;
  $("gift-amount").value = Math.min(50, credits);
  $("gift-dialog").showModal();
  $("gift-amount").select();
}
$("gift-form").onsubmit = e => {
  e.preventDefault();
  const amount = Math.floor(+$("gift-amount").value), credits = Math.floor(me().req);
  if (!(amount >= 1)) { $("gift-note").textContent = "Enter a whole number of credits, at least 1."; return; }
  if (amount > credits) { $("gift-note").textContent = `You only have ${credits} credits.`; return; }
  send({ t: "gift", to: giftTo, amount });
  $("gift-dialog").close();
};
$("gift-cancel").onclick = () => $("gift-dialog").close();
$("chat-form").onsubmit = e => {
  e.preventDefault();
  const text = $("chat-input").value.trim();
  if (text) send({ t: "chat", text });
  $("chat-input").value = "";
  $("chat-input").blur();
};
document.addEventListener("keydown", e => {
  shiftDown = e.shiftKey;
  if (/INPUT|SELECT/.test(e.target.tagName) || $("game").hidden || e.ctrlKey || e.metaKey || e.altKey
      || document.querySelector("dialog[open]")) return;
  const k = e.key.toLowerCase(), digit = /^Digit([1-9])$/.exec(e.code);
  if (e.code === "Backquote") { e.preventDefault(); setTab(tab === "troops" ? "towers" : "troops"); }
  else if (digit) {
    const kind = Object.keys(tab === "troops" ? content.troops : content.towers)[digit[1] - 1];
    if (kind) (tab === "troops" ? pickTroop : pick)(kind);
  }
  else if (k === "escape") cancel();
  else if (k === "p") upgradeTrack("power");
  else if (k === "s") upgradeTrack("speed");
  else if (k === "r") upgradeTrack("range");
  else if (k === "x") sell();
  else if (k === "f" && selectedId !== null) send({ t: "repair", id: selectedId });
  else if (k === "t") cycleMode();
  else if (k === "q") toggleStrike();
  else if (k === " ") { e.preventDefault(); send({ t: "call" }); }
  else if (k === "enter") { e.preventDefault(); $("chat-input").focus(); } // even with a button focused after a click
});
$("chat-input").addEventListener("keydown", e => { if (e.key === "Escape") { $("chat-input").value = ""; $("chat-input").blur(); } });
document.addEventListener("keyup", e => { shiftDown = e.shiftKey; });

// ---------------------------------------------------------------- canvas input
// `canvas` is what the player sees; `buf` is the low-resolution picture the world is drawn into.
const canvas = $("canvas"), buf = document.createElement("canvas"), bctx = buf.getContext("2d");
let tile = 24, dpr = 1, scale = 1, terrainFor = null; // tile: CSS pixels per tile; scale: device pixels per buffer pixel

function point(e) {
  const r = canvas.getBoundingClientRect();
  return { x: (e.clientX - r.left) / r.width * map.w, y: (e.clientY - r.top) / r.height * map.h };
}
// Index of the citadel under a point (tile units), or -1.
function citadelAt(p) {
  return (map.citadels || []).findIndex(([cx, cy]) => Math.abs(p.x - cx - 0.5) <= 1.4 && Math.abs(p.y - cy - 0.5) <= 1.4);
}
canvas.onpointermove = e => { if (map) hover = point(e); };
canvas.onpointerleave = () => { hover = null; };
canvas.oncontextmenu = e => { e.preventDefault(); cancel(); };
canvas.onpointerdown = e => {
  if (!map || !snap || e.button !== 0) return;
  const p = hover = point(e), x = Math.floor(p.x), y = Math.floor(p.y);
  if (troopKind && tab === "troops") { // one click, one troop
    const i = citadelAt(p);
    if (i < 0 || i === meIndex()) toast("Click a rival's citadel to send a troop.");
    else send({ t: "send", kind: troopKind, to: snap.players[i].name });
    return;
  }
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
  dpr = window.devicePixelRatio || 1;
  scale = fitScale(box.width, box.height, dpr, map.w, map.h);
  tile = PX * scale / dpr;
  canvas.style.width = `${tile * map.w}px`;
  canvas.style.height = `${tile * map.h}px`;
  canvas.width = Math.round(PX * map.w * scale);
  canvas.height = Math.round(PX * map.h * scale);
  buf.width = PX * map.w; buf.height = PX * map.h; // fixed per map, whatever the window does
  if (terrainFor !== map) { paintTerrain(); terrainFor = map; }
  window.SM.view = { px: PX, scale, tile, dpr, buffer: [buf.width, buf.height], canvas: [canvas.width, canvas.height] };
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
  terrain.width = buf.width; terrain.height = buf.height;
  const g = terrain.getContext("2d"), b = BIOMES[map.biome], rnd = seeded(map.seed);
  g.scale(PX, PX);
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
  if (map.claims) { // each player's ground, faintly tinted in their colour
    map.claims.forEach((row, y) => [...row].forEach((c, x) => {
      if (c !== ".") { g.fillStyle = seatColour(+c); g.globalAlpha = 0.17; g.fillRect(x, y, 1, 1); }
    }));
    g.globalAlpha = 1;
  }
  g.lineCap = "round"; g.lineJoin = "round";
  for (const [colour, width] of [[b.edge, 1.08], [b.path, 0.86]]) {
    for (const path of map.roads || map.paths) {
      g.strokeStyle = colour; g.lineWidth = width; g.beginPath();
      path.forEach(([x, y], i) => i ? g.lineTo(x + 0.5, y + 0.5) : g.moveTo(x + 0.5, y + 0.5));
      g.stroke();
    }
  }
  map.tiles.forEach((row, y) => [...row].forEach((c, x) => {
    if (c === "#") {
      for (let i = 0; i < 4; i++) { g.fillStyle = b.edge; g.globalAlpha = 0.35; g.fillRect(x + rnd(), y + rnd(), 0.09, 0.07); }
      g.globalAlpha = 1;
    } else if (c === "x" && !(map.citadels || [map.citadel]).some(([cx, cy]) => Math.max(Math.abs(x - cx), Math.abs(y - cy)) <= 1)) {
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
  if (map.citadels) { // PvP: gates here, citadels are drawn live (they have owners and health)
    for (const [x, y] of map.gates) drawGate(g, x + 0.5, y + 0.5);
  } else {
    for (const path of map.paths) drawGate(g, path[0][0] + 0.5, path[0][1] + 0.5);
    drawCitadel(g, map.citadel[0] + 0.5, map.citadel[1] + 0.5);
  }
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
function drawCitadel(g, x, y, colour = "#c29b52") {
  g.fillStyle = "#0007"; g.fillRect(x - 1.25, y - 1.15, 2.7, 2.65);
  g.fillStyle = "#57514a"; g.fillRect(x - 1.3, y - 1.3, 2.6, 2.6);
  g.strokeStyle = colour; g.lineWidth = 0.1; g.strokeRect(x - 1.3, y - 1.3, 2.6, 2.6);
  for (const dx of [-1.15, 1.15]) for (const dy of [-1.15, 1.15]) {
    disc(g, x + dx, y + dy, 0.36, "#6d665c", "#23201c", 0.07);
    poly(g, [[x + dx - 0.2, y + dy + 0.1], [x + dx, y + dy - 0.5], [x + dx + 0.2, y + dy + 0.1]], "#6a231c", "#23201c", 0.04);
  }
  poly(g, [[x - 0.72, y + 0.9], [x - 0.72, y - 0.3], [x, y - 1.2], [x + 0.72, y - 0.3], [x + 0.72, y + 0.9]], "#3a342e", colour, 0.07);
  disc(g, x, y - 0.15, 0.32, "#e8a63c", "#23201c", 0.07);
  for (let i = 0; i < 4; i++) {
    const a = i * Math.PI / 4;
    line(g, x - Math.cos(a) * 0.3, y - 0.15 - Math.sin(a) * 0.3, x + Math.cos(a) * 0.3, y - 0.15 + Math.sin(a) * 0.3, "#23201c", 0.035);
  }
  g.fillStyle = "#17130f"; g.beginPath(); g.arc(x, y + 0.55, 0.24, Math.PI, 0);
  g.lineTo(x + 0.24, y + 0.9); g.lineTo(x - 0.24, y + 0.9); g.fill();
}

function drawTower(g, kind, x, y, ranks, angle, colour, time, broken = false) {
  if (!broken) return drawTowerBody(g, kind, x, y, ranks, angle, colour, time);
  g.save(); g.globalAlpha = 0.45;
  drawTowerBody(g, kind, x, y, ranks, angle, colour, time);
  g.restore();
  line(g, x - 0.3, y - 0.3, x + 0.3, y + 0.3, "#d0402a", 0.08); line(g, x + 0.3, y - 0.3, x - 0.3, y + 0.3, "#d0402a", 0.08);
  for (let i = 0; i < 3; i++) { // smoke
    const k = (time * 0.6 + i / 3) % 1;
    disc(g, x + Math.sin(time * 2 + i * 2) * 0.1, y - 0.2 - k * 0.7, 0.07 + k * 0.1, `rgba(95,95,95,${0.6 * (1 - k)})`);
  }
}
function drawTowerBody(g, kind, x, y, ranks, angle, colour, time) {
  g.save(); g.translate(x, y); g.lineCap = "round";
  poly(g, [[-0.28, -0.46], [0.28, -0.46], [0.46, -0.28], [0.46, 0.28], [0.28, 0.46], [-0.28, 0.46], [-0.46, 0.28], [-0.46, -0.28]],
    "#2c2925", colour, 0.08);
  if (kind === "sentry") {
    g.rotate(angle);
    for (const o of ranks[0] + ranks[1] >= 3 ? [-0.15, 0, 0.15] : [-0.09, 0.09]) line(g, 0.05, o, 0.47, o, "#c9c4b8", 0.08);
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
  for (let i = 0; i < ranks[1]; i++) disc(g, x - 0.34 + i * 0.14, y + 0.38, 0.06, "#ffd27a", "#201a10", 0.025); // power studs, gold
  for (let i = 0; i < ranks[0]; i++) disc(g, x + 0.34 - i * 0.14, y + 0.38, 0.06, "#7fd8d4", "#102022", 0.025); // speed studs, cyan
  for (let i = 0; i < (ranks[2] || 0); i++) disc(g, x - 0.14 + i * 0.14, y + 0.46, 0.055, "#b6e06a", "#18220c", 0.025); // range studs, green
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

function drawTroop(g, kind, x, y, angle, time, id, colour) {
  g.save(); g.translate(x, y); g.rotate(angle); g.lineCap = "round";
  const w = Math.sin(time * 10 + id) * 0.05;
  g.fillStyle = "#0006"; g.beginPath(); g.ellipse(0.02, 0.08, 0.3, 0.2, 0, 0, TAU); g.fill();
  if (kind === "conscript") { // shaven, shackled, expendable
    poly(g, [[0.18, 0], [-0.12, -0.18 - w], [-0.2, 0], [-0.12, 0.18 - w]], "#6f675a", "#17140f", 0.05);
    g.fillStyle = colour; g.fillRect(-0.08, -0.17, 0.1, 0.34);
    disc(g, 0.05, 0, 0.09, "#cdbfa2", "#17140f", 0.03); line(g, 0, 0.14, 0.26, 0.14, "#9b958a", 0.04);
  } else if (kind === "outrider") { // a rider low over a bike
    disc(g, 0.26, 0, 0.12, "#111", "#a8a395", 0.04); disc(g, -0.26, 0, 0.12, "#111", "#a8a395", 0.04);
    poly(g, [[0.3, -0.05], [0.3, 0.05], [-0.28, 0.1], [-0.28, -0.1]], "#5a4f3a", "#17140f", 0.04);
    disc(g, -0.02, 0, 0.12, "#8c836f", "#17140f", 0.04); g.fillStyle = colour; g.fillRect(-0.3, -0.03, 0.14, 0.06);
    line(g, -0.12, -0.04, -0.44, -0.04 + w, colour, 0.05);
  } else if (kind === "zealot") { // robed, trailing a burning censer
    poly(g, [[0.2, -0.1], [0.2, 0.1], [-0.3, 0.26 + w], [-0.3, -0.26 - w]], "#7a2a22", "#190a08", 0.05);
    g.fillStyle = colour; g.fillRect(-0.12, -0.24, 0.07, 0.48);
    disc(g, 0.06, 0, 0.11, "#d8c7a4", "#190a08", 0.03);
    line(g, 0.1, 0.12, 0.38, 0.3 + w * 2, "#bdb6a4", 0.03); disc(g, 0.38, 0.3 + w * 2, 0.08 + Math.abs(w), "#ff9a2e");
  } else if (kind === "legionary") { // plate and pauldrons
    for (const s of [-1, 1]) disc(g, 0, s * 0.26, 0.14, colour, "#17140f", 0.05);
    disc(g, -0.02, 0, 0.26, "#6a7077", "#17140f", 0.06);
    disc(g, 0.04, 0, 0.12, "#a9adb2", "#17140f", 0.04); line(g, 0.1, 0, 0.18, 0, "#c34a32", 0.06);
    line(g, 0.06, 0.17, 0.5, 0.17, "#2b2e32", 0.08);
  } else { // walker: a siege engine on legs
    for (const s of [-1, 1]) for (const i of [-0.28, 0.2]) line(g, i, s * 0.3, i + 0.22 * Math.sign(w + 1e-6) * s * 0.4, s * 0.68, "#2d2a26", 0.12);
    poly(g, [[0.5, -0.24], [0.5, 0.24], [0.24, 0.46], [-0.46, 0.4], [-0.46, -0.4], [0.24, -0.46]], "#5d5a52", "#171512", 0.07);
    g.fillStyle = colour; g.fillRect(-0.4, -0.12, 0.5, 0.24);
    disc(g, -0.05, 0, 0.18, "#3c3a35", "#171512", 0.05);
    line(g, 0.1, 0, 0.82, 0, "#2b2a27", 0.17); disc(g, 0.82, 0, 0.09, "#ff7a36");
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
  } else if (type === "broke") {
    const [, id, x, y, owner] = ev, t = towerById(id);
    add(900, (g, k) => { g.globalAlpha = 1 - k; disc(g, x + 0.5, y + 0.5, 0.3 + k * 0.9, null, "#d0402a", 0.07); });
    if (!isPvp() || owner === myName)
      addChat(null, `${owner === myName ? "Your" : owner + "'s"} ${t ? content.towers[t[1]].name : "tower"} has broken down.`);
  } else if (type === "fixed") {
    const t = towerById(ev[1]);
    if (t) add(700, (g, k) => { g.globalAlpha = 1 - k; disc(g, t[2] + 0.5, t[3] + 0.5, 0.3 + k * 0.8, null, "#9ac25a", 0.07); });
  } else if (type === "hit" && map.citadels) { // a troop or a leaked enemy reaches a citadel
    const [, i, dmg] = ev, c = map.citadels[i];
    add(900, (g, k) => {
      g.globalAlpha = 1 - k;
      disc(g, c[0] + 0.5, c[1] + 0.5, 1.2 + k * 1.4, null, "#ff4a32", 0.12);
      g.fillStyle = "#ffd8c0"; g.font = "bold 0.75px system-ui, sans-serif"; g.textAlign = "center";
      g.fillText(`-${dmg}`, c[0] + 0.5, c[1] - 1.5 - k);
    });
    if (i === meIndex()) flash = now;
  } else if (type === "fall" && map.citadels) {
    const c = map.citadels[ev[1]];
    add(1400, (g, k) => {
      g.globalAlpha = 1 - k;
      disc(g, c[0] + 0.5, c[1] + 0.5, 0.6 + k * 3.2, "#ffb04a"); disc(g, c[0] + 0.5, c[1] + 0.5, 0.4 + k * 2.4, null, "#fff2c4", 0.15);
    });
    addChat(null, `${snap.players[ev[1]].name}'s citadel has fallen!`);
  }
}

function rangeCircle(g, x, y, r, min, good) {
  disc(g, x, y, r, good ? "#e4dac41a" : "#d0402a22", good ? "#e4dac4aa" : "#d0402a", 0.04);
  if (min) disc(g, x, y, min, null, "#d0402a99", 0.04);
}

function drawLiveCitadel(g, cx, cy, i, time) {
  const q = snap.players[i], colour = seatColour(i);
  g.save();
  if (q && !q.alive) g.globalAlpha = 0.35;
  drawCitadel(g, cx + 0.5, cy + 0.5, colour);
  g.restore();
  if (!q) return;
  const above = cy >= 3, ty = above ? cy - 1.62 : cy + 2.2, frac = Math.max(0, q.hp) / content.pvpHealth;
  g.fillStyle = "#000a"; g.fillRect(cx - 0.8, ty, 2.6, 0.2);
  g.fillStyle = frac > 0.5 ? "#9ac25a" : frac > 0.25 ? "#e0b13c" : "#d0402a"; g.fillRect(cx - 0.8, ty, 2.6 * frac, 0.2);
  g.fillStyle = q.alive ? colour : "#8a8a8a"; g.font = "bold 0.62px system-ui, sans-serif"; g.textAlign = "center";
  g.fillText(q.alive ? q.name : `${q.name} (fallen)`, cx + 0.5, above ? ty - 0.12 : ty + 0.78);
}

function frame(now) {
  requestAnimationFrame(frame);
  if (!map || !snap || !terrain || $("game").hidden) return;
  const g = bctx, time = now / 1000;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.drawImage(terrain, 0, 0);
  g.setTransform(PX, 0, 0, PX, 0, 0);
  g.lineCap = "round";

  const selected = selectedId !== null && towerById(selectedId);
  if (isPvp() && buildKind) { // show whose ground this is while placing
    g.fillStyle = seatColour(meIndex()) + "30";
    map.claims.forEach((row, y) => { for (let x = 0; x < row.length; x++) if (row[x] === String(meIndex())) g.fillRect(x, y, 1, 1); });
  }
  if (selected) {
    const [, kind, x, y, sp, pw, , , , , rc] = selected, s = towerStats(kind, sp, pw, rc);
    if (s.range) rangeCircle(g, x + 0.5, y + 0.5, s.range * (map.tiles[y][x] === "*" ? content.relicBonus : 1), s.min_range, true);
  }
  for (const [, kind, x, y, sp, pw, owner, , angle, , rc, bk] of snap.towers)
    drawTower(g, kind, x + 0.5, y + 0.5, [sp, pw, rc], angle, colourOf(owner), time, !!bk);
  if (map.citadels) map.citadels.forEach(([cx, cy], i) => drawLiveCitadel(g, cx, cy, i, time));

  const alpha = Math.min(1, (now - snapAt) / snapGap), bars = [];
  for (const [id, kind, lane, d, hp, flags, from] of snap.enemies) {
    const before = prev && prev.byId.get(id);
    const p = enemyPosition(lane, before ? before[3] + (d - before[3]) * alpha : d);
    if (from >= 0) drawTroop(g, kind, p.x, p.y, p.angle, time, id, seatColour(from));
    else drawEnemy(g, kind, p.x, p.y, p.angle, time, id);
    if (flags & 1) disc(g, p.x, p.y, 0.3, "#6fd6e033", "#9ff2f8aa", 0.03);
    if (flags & 2) disc(g, p.x + Math.sin(time * 20 + id) * 0.1, p.y - 0.18, 0.08, "#ff9a2e");
    const big = kind === "boss" || kind === "walker";
    if (hp < 1 || big) bars.push([p.x, p.y, hp, big ? 1.6 : 0.64, big ? 0.75 : 0.4]);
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
  } else if (hover && troopKind && tab === "troops") { // aim at a rival's citadel
    const i = citadelAt(hover), q = i >= 0 && snap.players[i];
    if (q && i !== meIndex()) {
      const [cx, cy] = map.citadels[i], ok = q.alive && me().req >= content.troops[troopKind].cost;
      disc(g, cx + 0.5, cy + 0.5, 2.1, ok ? "#ff4a3222" : "#80808022", ok ? "#ff4a32" : "#8a8a8a", 0.08);
      line(g, cx - 1.9, cy + 0.5, cx + 2.9, cy + 0.5, ok ? "#ff4a3299" : "#8a8a8a88", 0.04);
      line(g, cx + 0.5, cy - 1.9, cx + 0.5, cy + 2.9, ok ? "#ff4a3299" : "#8a8a8a88", 0.04);
    }
  } else if (hover && buildKind) {
    const x = Math.floor(hover.x), y = Math.floor(hover.y), c = map.tiles[y]?.[x];
    const d = content.towers[buildKind], s = d.base, p = me();
    const ok = (c === "." || c === "*") && !snap.towers.some(t => t[2] === x && t[3] === y) && p && p.req >= d.cost
      && (!isPvp() || (p.alive && map.claims[y][x] === String(meIndex())));
    if (s.range) rangeCircle(g, x + 0.5, y + 0.5, s.range * (c === "*" ? content.relicBonus : 1), s.min_range, ok);
    else disc(g, x + 0.5, y + 0.5, 0.5, ok ? "#e4dac41a" : "#d0402a22", ok ? "#e4dac4aa" : "#d0402a", 0.04);
    g.globalAlpha = ok ? 0.8 : 0.35;
    drawTower(g, buildKind, x + 0.5, y + 0.5, [0, 0], -Math.PI / 2, p ? colourOf(myName) : "#fff", time);
    g.globalAlpha = 1;
  }

  if (now - flash < 400) {
    g.strokeStyle = `rgba(210,40,25,${1 - (now - flash) / 400})`; g.lineWidth = 0.9;
    g.strokeRect(0, 0, map.w, map.h);
  }
  blit(canvas, buf, scale);
}
requestAnimationFrame(frame);
})();
