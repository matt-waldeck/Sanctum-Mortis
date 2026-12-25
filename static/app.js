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
const PROTOCOL = 8; // must match content.PROTOCOL on the server
const SIZE_LABELS = { small: "Small", medium: "Medium", large: "Large" };
const MODES = { first: "Nearest the citadel", last: "Furthest back", strong: "Toughest" };

let ws, content, myName = "", roomPassword = null, room = null, wasIdentified = false, rejoin = null, retries = 0;
let map = null, terrain = null, snap = null, prev = null, snapAt = 0, snapGap = 100;
let tab = "towers", troopKind = null;
let popMoved = null, popFor = null; // where the player dragged the tower panel (null: beside the tower), and for which tower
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
      room = m; if (m.you) restoreCitadel();
      renderRoom();
      break;
    case "left": room = null; roomPassword = null; map = snap = prev = null; closeCitadelDialog(); show("lobby"); break;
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
// A button with its label on the left and its keyboard shortcut on the right.
function keyed(label, key, props = {}, ...extra) {
  const { className = "", ...rest } = props;
  return el("button", { className: `keyed ${className}`.trim(), ...rest },
    el("span", { className: "lbl", textContent: label }), ...extra, ...(key ? [el("span", { className: "hk", textContent: `[${key}]` })] : []));
}
// Rank pips for an upgrade track, in the colour of that track's bars on the tower: filled for the ranks bought, an outline for the one the
// button buys next, dim for the rest.
function rankPips(track, rank, max) {
  const colour = (window.SM.Towers.gauge || {})[track] || "#d8a93c";
  const box = el("span", { className: "pips", title: rank >= max ? `Level ${rank} of ${max}` : `Level ${rank} of ${max}, upgrades to level ${rank + 1}` });
  box.style.setProperty("--pip", colour);
  for (let i = 0; i < max; i++) box.append(el("i", { className: i < rank ? "on" : i === rank ? "next" : "" }));
  return box;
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
  if (!(host && document.querySelector("#room .dd-list:not([hidden])"))) { // do not yank a menu that is open
    $("difficulty").value = st.difficulty; $("map-size").value = st.map.size; $("mode").value = st.mode;
    if (!pending) $("privacy").value = st.privacy;
  }
  if (document.activeElement !== $("seed")) $("seed").value = st.seed == null ? "" : st.seed; // not while it is being typed in
  $("seed-value").textContent = st.seed == null ? "Random" : st.seed;
  $("seed").hidden = !host; $("seed-value").hidden = host;
  for (const v of document.querySelectorAll("#room .opt-value[data-for]")) {
    const sel = $(v.dataset.for);
    v.textContent = sel.options[sel.selectedIndex].text;
    v.hidden = host; (sel.closest(".dd") || sel).hidden = !host;
  }
  for (const d of dropdowns) d.sync();
  renderCitadel();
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
  const seed = $("seed").value.trim();
  if (+seed > MAX_SEED) { toast(`A seed is a number up to ${MAX_SEED}.`); $("seed").value = room.settings.seed == null ? "" : room.settings.seed; }
  else msg.seed = seed; // empty: a new random map each battle
  if (privacy === "private" && pw) msg.password = pw;
  send(msg);
  if (msg.password) { roomPassword = pw; $("room-password").value = ""; }
  if (privacy !== "private") roomPassword = null;
}
const MAX_SEED = 2 ** 31 - 1; // the biggest map seed the server accepts, and the biggest it makes
$("seed").oninput = e => { e.target.value = e.target.value.replace(/\D/g, "").slice(0, 10); }; // digits only, so a pasted "Seed: 123" still works
$("seed").onchange = pushSettings;
$("seed").onkeydown = e => { if (e.key === "Enter") e.target.blur(); };
for (const id of ["difficulty", "map-size", "mode", "privacy"]) $(id).onchange = () => {
  pushSettings();
  if (id === "privacy") {
    renderRoom();
    if ($("privacy").value === "private" && !room.locked) $("room-password").focus();
  }
};
// Styled dropdowns. A native <select> opens the operating system's own menu, which looks nothing like the game, so each one in the room
// options is wrapped in a button and a list drawn here. The <select> stays in the page, invisible, and remains the source of truth: the
// list sets its value and fires its "change" event, so everything that already listens to the <select> keeps working.
const dropdowns = [];
function buildDropdown(select) {
  const btn = el("button", { type: "button", className: "dd-btn", id: `${select.id}-btn` });
  const list = el("div", { className: "dd-list", role: "listbox", hidden: true });
  const wrap = el("div", { className: "dd" });
  btn.setAttribute("aria-haspopup", "listbox"); btn.setAttribute("aria-expanded", "false");
  list.addEventListener("pointerdown", e => e.preventDefault()); // keep the focus on the button
  select.before(wrap);
  select.classList.add("dd-native"); select.tabIndex = -1; select.setAttribute("aria-hidden", "true");
  wrap.append(btn, list, select);
  const label = document.querySelector(`label[for="${select.id}"]`);
  if (label) label.htmlFor = btn.id;
  let active = 0;
  const items = [...select.options].map((o, i) => el("div", { className: "dd-opt", role: "option", textContent: o.text,
    onpointermove: () => highlight(i), onclick: () => choose(i) }));
  list.append(...items);
  const isOpen = () => !list.hidden;
  function highlight(i) { active = i; items.forEach((it, k) => it.classList.toggle("active", k === i)); }
  function sync() {
    const sel = select.options[select.selectedIndex];
    btn.textContent = sel ? sel.text : "";
    items.forEach((it, k) => it.setAttribute("aria-selected", String(k === select.selectedIndex)));
  }
  function setOpen(open) {
    if (open) for (const d of dropdowns) if (d.wrap !== wrap) d.close();
    list.hidden = !open; btn.setAttribute("aria-expanded", String(open));
    if (open) highlight(Math.max(0, select.selectedIndex));
  }
  function choose(i) {
    setOpen(false); btn.focus();
    if (select.selectedIndex === i) return;
    select.selectedIndex = i; sync();
    select.dispatchEvent(new Event("change", { bubbles: true }));
  }
  btn.onclick = () => setOpen(!isOpen());
  btn.onkeydown = e => {
    const n = items.length;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!isOpen()) setOpen(true);
      else highlight((active + (e.key === "ArrowDown" ? 1 : n - 1)) % n);
    } else if (e.key === "Home" && isOpen()) { e.preventDefault(); highlight(0); }
    else if (e.key === "End" && isOpen()) { e.preventDefault(); highlight(n - 1); }
    else if ((e.key === "Enter" || e.key === " ") && isOpen()) { e.preventDefault(); choose(active); }
    else if (e.key === "Escape" && isOpen()) { e.preventDefault(); e.stopPropagation(); setOpen(false); }
    else if (e.key === "Tab") setOpen(false);
  };
  btn.onblur = () => setOpen(false);
  select.addEventListener("change", sync);
  sync();
  dropdowns.push({ wrap, sync, close: () => setOpen(false) });
}
for (const sel of document.querySelectorAll("#room-options select")) buildDropdown(sel);
document.addEventListener("pointerdown", e => { for (const d of dropdowns) if (!d.wrap.contains(e.target)) d.close(); });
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

// Your citadel. In PvP every defender has one; elsewhere there is one shared citadel and it follows the host. A choice is: null
// (automatic: random in PvP, the original otherwise), "classic" (the original), or a seed (the citadel generated from it). The seed is what
// makes one reusable, so it is shown here and in the battle's map info. The choice is kept in this browser and sent again when joining a room.
const CITADEL_KEY = "sanctum.citadel";
const sameChoice = (a, b) => a === b;
function savedCitadel() { // undefined when nothing is saved
  try {
    const v = localStorage.getItem(CITADEL_KEY);
    if (v === "auto") return null;
    if (v === "classic") return "classic";
    if (/^\d{1,12}$/.test(v || "") && +v <= window.SM.Citadels.MAX_SEED) return +v;
  } catch (e) { /* storage blocked */ }
  return undefined;
}
let citadelLocal; // what the player just picked, shown at once until the server's room message agrees
const citadelNow = () => citadelLocal !== undefined ? citadelLocal : room.citadels[room.players.indexOf(myName)];
function setCitadel(v) {
  citadelLocal = v;
  send({ t: "citadel", design: v });
  try { localStorage.setItem(CITADEL_KEY, v === null ? "auto" : String(v)); } catch (e) { /* kept for this visit only */ }
  renderCitadel();
}
function restoreCitadel() { // called when joining a room
  citadelLocal = undefined;
  if (room.status === "playing") return; // joined a battle already under way: the server only takes a pick between battles
  const v = savedCitadel();
  if (v !== undefined && !sameChoice(v, room.citadels[room.players.indexOf(myName)])) setCitadel(v);
}
function renderCitadel() {
  if (!room || !room.players.includes(myName)) return;
  if (citadelLocal !== undefined && sameChoice(citadelLocal, room.citadels[room.players.indexOf(myName)])) citadelLocal = undefined; // the server agrees
  const v = citadelNow(), pvp = room.settings.mode === "pvp", playing = room.status === "playing";
  const colour = pvp ? PLAYER_COLOURS[room.colours[room.players.indexOf(myName)]] : "#c29b52"; // the shared citadel is brass
  const g = $("citadel-canvas").getContext("2d"), random = v === null && pvp;
  g.clearRect(0, 0, 46, 46);
  $("citadel-qmark").hidden = !random;
  if (!random) g.drawImage(window.SM.Terrain.citadelPicture("ash", colour, v === null ? "classic" : v), 0, 0);
  const caption = typeof v === "number" ? ["A generated citadel. Its seed is ", el("b", { textContent: String(v) }), ". Keep it to use this one again."]
    : v === "classic" ? ["The original citadel."]
    : [pvp ? "Automatic: every battle gives you a new random citadel." : "Automatic: the original citadel."];
  $("citadel-caption").replaceChildren(...caption);
  $("citadel-summary").textContent = v === null ? "Automatic" : v === "classic" ? "Original" : `Seed ${v}`;
  $("citadel-hint").textContent = pvp ? "In PvP every defender's citadel is drawn as they chose. The seed of yours is also under the map info during the battle."
    : "Co-op, endless and solo battles share one citadel, and the host's choice is used.";
  $("citadel-classic").setAttribute("aria-pressed", String(v === "classic")); $("citadel-auto").setAttribute("aria-pressed", String(v === null));
  for (const id of ["citadel-use", "citadel-random", "citadel-classic", "citadel-auto", "citadel-seed"]) $(id).disabled = playing;
  if (document.activeElement !== $("citadel-seed")) $("citadel-seed").value = typeof v === "number" ? v : "";
}
function closeCitadelDialog() { if ($("citadel-dialog").open) $("citadel-dialog").close(); }
function useTypedCitadelSeed() {
  const t = $("citadel-seed").value.trim();
  if (!t) return;
  const max = window.SM.Citadels.MAX_SEED;
  if (+t > max) { $("citadel-caption").textContent = `A seed is a number up to ${max}.`; return; }
  setCitadel(+t);
}
$("citadel-open").onclick = () => { renderCitadel(); $("citadel-dialog").showModal(); };
$("citadel-close").onclick = closeCitadelDialog;
$("citadel-dialog").onclick = e => { if (e.target === $("citadel-dialog")) closeCitadelDialog(); }; // a click on the backdrop
$("citadel-random").onclick = () => setCitadel(window.SM.Citadels.randomSeed());
$("citadel-classic").onclick = () => setCitadel("classic");
$("citadel-auto").onclick = () => setCitadel(null);
$("citadel-use").onclick = useTypedCitadelSeed;
$("citadel-seed").oninput = e => { e.target.value = e.target.value.replace(/\D/g, "").slice(0, 12); };
$("citadel-seed").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); useTypedCitadelSeed(); } };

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
  const mine = map && map.designs ? map.designs[map.citadels ? Math.max(0, meIndex()) : 0] : "classic"; // your citadel: a seed to save, or the original
  $("world-citadel").textContent = Number.isFinite(mine) ? mine : "Original";
  const curses = (snap && snap.curses || []).map(k => content.curses[k]).filter(Boolean);
  $("world-curses").hidden = !curses.length;
  $("world-info").classList.toggle("has-curses", curses.length > 0);
  if (changed("worldCurses", curses.map(c => c.name)))
    $("world-curses-list").replaceChildren(...curses.flatMap(c => [el("dt", { textContent: c.name }), el("dd", { textContent: c.desc })]));
}

// ---------------------------------------------------------------- battle state
function startBattle(m) {
  closeCitadelDialog();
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
  if (snap) {  // the server leaves out what has not changed since the last state; keep it
    if (!s.towers) s.towers = snap.towers;
    if (!s.players) s.players = snap.players;
    if (!s.curses && snap.curses) s.curses = snap.curses;
    if (!s.costMult && snap.costMult) s.costMult = snap.costMult;
  }
  if (s.aim) {  // turrets that turned: [tower id, octant]
    const byId = new Map(s.towers.map(t => [t[0], t]));
    for (const [id, octant] of s.aim) { const t = byId.get(id); if (t) t[8] = octant * Math.PI / 4; }
  }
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
  const pips = rankPips(track, rank, t.steps.length);
  if (!next) return keyed(`${t.label} ${now}: fully upgraded`, null, { disabled: true }, pips);
  const cost = priced(next.cost);
  return keyed(`${t.label} ${now} \u00bb ${fmt(next.value, t.stat)}  (${cost})`, hint, { disabled: locked || p.req < cost, onclick: run }, pips);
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
    $("tower-pop").hidden = true; changed("pop", null); popFor = popMoved = null;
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
  const d = content.towers[kind], pop = $("tower-pop"), docked = towerDocked();
  if (popFor !== id) { popFor = id; popMoved = null; } // a different tower: back to the default spot
  const noRepairs = (snap.curses || []).includes("unmending");
  const ownerOnline = snap.players.some(q => q.name === owner && q.online);
  const command = owner === myName || (!isPvp() && !ownerOnline);
  if (changed("pop", [id, speed, power, reach, mode, owner, command, repairCost, p.req >= repairCost, noRepairs, affordable(d, [speed, power, reach], p), docked])) {
    const relic = map.tiles[y][x] === "*";
    const stack = el("div", { className: "stack" });
    if (command) {
      stack.append(...[trackRow(d, "speed", speed, d.base[d.tracks.speed && d.tracks.speed.stat], p, "S", () => upgradeTrack("speed"), !!broken),
        trackRow(d, "power", power, d.base[d.tracks.power && d.tracks.power.stat], p, "P", () => upgradeTrack("power"), !!broken),
        trackRow(d, "range", reach, d.base.range, p, "R", () => upgradeTrack("range"), !!broken)].filter(Boolean));
    }
    if (command && d.base.rate) stack.append(keyed(`Target: ${MODES[mode]}`, "T", { onclick: cycleMode }));
    if (owner === myName) stack.append(keyed(`Dismantle +${Math.floor(invested * content.sellRefund)}`, "X", { onclick: sell }));
    const parts = [
      el("button", { className: "close", textContent: "\u00d7", title: "Close (Esc)", onclick: cancel }),
      el("h3", { textContent: d.name }),
      el("p", { className: "muted", textContent: `Held by ${owner}${relic ? ". Hallowed ground: +25% range" : ""}` })];
    if (broken) {
      parts.push(el("p", { className: "broken", textContent: noRepairs
        ? "Broken down for good. The Unmending curse forbids repairs: dismantle it and build again."
        : "Broken down. It does nothing until repaired." }));
      if (command && !noRepairs) parts.push(keyed(`Repair (${repairCost})`, "F", { className: "repair", disabled: p.req < repairCost,
        onclick: () => send({ t: "repair", id: selectedId }) }));
    }
    parts.push(el("p", { textContent: statLine(towerStats(kind, speed, power, reach)) }), stack);
    if (docked) { $("selected").replaceChildren(el("div", { className: "tower-card" }, ...parts)); pop.replaceChildren(); }
    else { pop.replaceChildren(...parts); $("selected").replaceChildren(); }
  }
  pop.hidden = docked;
  if (!docked) positionPop(t);
}
// Docked panels live in the side panel; floating ones can be dragged. The choice is a setting (Settings, Tower panel), kept in
// this browser. With no choice yet, small screens start docked, because there the battlefield is too small to cover.
const DOCK_KEY = "sanctum.towerPanel";
let dockChoice = null;
function towerDocked() {
  if (dockChoice === null) {
    try { dockChoice = ({ dock: true, float: false })[localStorage.getItem(DOCK_KEY)] ?? null; } catch (e) { /* storage blocked */ }
  }
  return dockChoice ?? window.matchMedia("(max-width: 800px)").matches;
}
function setDocked(on) {
  dockChoice = on;
  try { localStorage.setItem(DOCK_KEY, on ? "dock" : "float"); } catch (e) { /* kept for this visit only */ }
  popMoved = null; changed("pop", null); refreshSelection();
}
$("dock-towers").onchange = e => setDocked(e.target.checked);
// Names over citadels in PvP: off unless the player asks, since the player list already says whose citadel is whose. Kept in this browser.
const NAMES_KEY = "sanctum.citadelNames";
let namesChoice = null;
function showCitadelNames() {
  if (namesChoice === null) {
    try { namesChoice = localStorage.getItem(NAMES_KEY) === "show"; } catch (e) { namesChoice = false; /* storage blocked */ }
  }
  return namesChoice;
}
$("show-citadel-names").onchange = e => {
  namesChoice = e.target.checked;
  try { localStorage.setItem(NAMES_KEY, namesChoice ? "show" : "hide"); } catch (err) { /* kept for this visit only */ }
};
$("tower-pop").addEventListener("pointerdown", e => {
  if (e.button !== 0 || e.target.closest("button")) return;
  const pop = e.currentTarget, from = { x: e.clientX, y: e.clientY, left: pop.offsetLeft, top: pop.offsetTop };
  pop.setPointerCapture(e.pointerId); pop.classList.add("dragging"); e.preventDefault();
  const move = ev => {
    popMoved = { left: from.left + ev.clientX - from.x, top: from.top + ev.clientY - from.y };
    const t = selectedId !== null && towerById(selectedId); if (t) positionPop(t);
  };
  const stop = () => {
    pop.classList.remove("dragging");
    for (const [type, fn] of [["pointermove", move], ["pointerup", stop], ["pointercancel", stop]]) pop.removeEventListener(type, fn);
  };
  pop.addEventListener("pointermove", move); pop.addEventListener("pointerup", stop); pop.addEventListener("pointercancel", stop);
});
// Put the popup beside the tower, on whichever side has room, and keep it inside the field.
function positionPop(t) {
  const pop = $("tower-pop"), field = $("field");
  const w = pop.offsetWidth, h = pop.offsetHeight;
  const cx = canvas.offsetLeft + (t[2] + 0.5) / map.w * canvas.offsetWidth;
  const cy = canvas.offsetTop + (t[3] + 0.5) / map.h * canvas.offsetHeight, gap = tile * 0.9;
  let left = cx + gap, top = cy - h / 2;
  if (left + w > field.clientWidth - 4) left = cx - gap - w;
  if (popMoved) ({ left, top } = popMoved); // dragged: keep it where the player put it, inside the field
  pop.style.left = `${Math.max(4, Math.min(field.clientWidth - w - 4, left))}px`;
  pop.style.top = `${Math.max(4, Math.min(field.clientHeight - h - 4, top))}px`;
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
    const icon = el("canvas", { width: 32, height: 32 });
    const g = icon.getContext("2d");
    g.scale(32, 32);
    if (troops) drawTroop(g, kind, 0.5, 0.5, -Math.PI / 2, 0, 1, seatColour(meIndex()), true);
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
// Settings: one window, opened from the battle's sidebar or the floating button on the other screens. It holds audio and the tower panel
// choice; add a <section class="settings-section"> to #settings-dialog for anything else.
for (const b of document.querySelectorAll(".settings-open")) b.onclick = () => {
  $("dock-towers").checked = towerDocked(); $("show-citadel-names").checked = showCitadelNames(); $("settings-dialog").showModal();
};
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
    if (t) { selectedId = t[0]; buildKind = null; popMoved = null; }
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

function paintTerrain() {
  terrain = window.SM.Terrain.render(map, { seatColour });
}

function drawTower(g, kind, x, y, ranks, angle, colour, time, broken = false) {
  const d = content.towers[kind], tracks = d && ["speed", "power", "range"].map(k => !!d.tracks[k]);
  window.SM.Towers.draw(g, kind, x, y, ranks, angle, colour, time, broken, (map && map.biome) || "ash", tracks);
}

function drawEnemy(g, kind, x, y, angle, time, id) {
  window.SM.Units.draw(g, kind, x, y, angle, time, id, null);
}
function drawTroop(g, kind, x, y, angle, time, id, colour, fit = false) {
  window.SM.Units.draw(g, kind, x, y, angle, time, id, colour, fit);
}

function enemyPosition(lane, d) {
  const path = map.paths[lane], i = Math.max(0, Math.min(path.length - 2, Math.floor(d))), f = Math.min(1, d - i);
  const [ax, ay] = path[i], [bx, by] = path[i + 1];
  return { x: ax + (bx - ax) * f + 0.5, y: ay + (by - ay) * f + 0.5, angle: Math.atan2(by - ay, bx - ax) };
}

function addEffect(ev, now) {
  const [type] = ev, FX = window.SM.Effects;
  const add = (ms, draw) => effects.push({ start: now, ms, draw });
  const origin = id => { const t = towerById(id); return t && { x: t[2] + 0.5, y: t[3] + 0.5 }; };
  if (type === "shot" || type === "beam" || type === "flame" || type === "lob" || type === "chain") {
    const o = origin(ev[1]); if (!o) return;
    if (type === "shot") add(90, g => FX.shot(g, o.x, o.y, ev[2], ev[3]));
    if (type === "beam") add(260, (g, k) => FX.beam(g, o.x, o.y, ev[2], ev[3], k));
    if (type === "flame") add(300, (g, k) => FX.flame(g, o.x, o.y, ev[2], ev[3], k));
    if (type === "lob") add(ev[4] * 1000, (g, k) => FX.lob(g, o.x, o.y, ev[2], ev[3], k));
    if (type === "chain") add(180, (g, k) => FX.chain(g, o.x, o.y, ev[2], k));
  } else if (type === "boom") {
    const [, x, y, r, kind] = ev, big = kind === "strike";
    add(big ? 800 : 400, (g, k) => FX.boom(g, x, y, r, big, k));
  } else if (type === "mark") {
    const [, x, y, r, delay] = ev;
    add(delay * 1000, (g, k) => FX.mark(g, x, y, r, k));
  } else if (type === "die") {
    const [, x, y, kind] = ev;
    add(700, (g, k) => FX.die(g, x, y, kind, k));
  } else if (type === "leak") {
    flash = now;
  } else if (type === "broke") {
    const [, id, x, y, owner] = ev, t = towerById(id);
    add(900, (g, k) => FX.pulse(g, x + 0.5, y + 0.5, 0.3, 1.2, k, "I"));
    if (!isPvp() || owner === myName)
      addChat(null, `${owner === myName ? "Your" : owner + "'s"} ${t ? content.towers[t[1]].name : "tower"} has broken down.`);
  } else if (type === "fixed") {
    const t = towerById(ev[1]);
    if (t) add(700, (g, k) => FX.pulse(g, t[2] + 0.5, t[3] + 0.5, 0.3, 1.1, k, "V"));
  } else if (type === "hit" && map.citadels) { // a troop or a leaked enemy reaches a citadel
    const [, i, dmg] = ev, c = map.citadels[i];
    add(900, (g, k) => FX.hit(g, c[0] + 0.5, c[1] + 0.5, dmg, k));
    if (i === meIndex()) flash = now;
  } else if (type === "fall" && map.citadels) {
    const c = map.citadels[ev[1]];
    add(1400, (g, k) => FX.fall(g, c[0] + 0.5, c[1] + 0.5, k));
    addChat(null, `${snap.players[ev[1]].name}'s citadel has fallen!`);
  }
}

function rangeCircle(g, x, y, r, min, good) {
  window.SM.Effects.range(g, x, y, r, min, good);
}

function drawLiveCitadel(g, cx, cy, i, time) {
  const q = snap.players[i], colour = seatColour(i);
  g.save();
  if (q && !q.alive) g.globalAlpha = 0.35;
  window.SM.Terrain.drawCitadel(g, cx, cy, colour, map.biome, (map.designs || [])[i]);
  g.restore();
  if (!q) return;
  window.SM.Effects.citadelLabel(g, cx, cy, Math.max(0, q.hp) / content.pvpHealth, q.name, colour, q.alive, showCitadelNames());
}

function frame(now) {
  requestAnimationFrame(frame);
  if (!map || !snap || !terrain || $("game").hidden) return;
  const g = bctx, time = now / 1000;
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.drawImage(terrain.base, 0, 0);
  if (terrain.water) g.drawImage(terrain.water[Math.floor(time * 2.5) % terrain.water.length], 0, 0);
  if (terrain.deck) g.drawImage(terrain.deck, 0, 0);
  g.setTransform(PX, 0, 0, PX, 0, 0);

  const selected = selectedId !== null && towerById(selectedId);
  if (isPvp() && buildKind) { // show whose ground this is while placing
    window.SM.Effects.drawClaims(g, map, meIndex(), seatColour(meIndex()));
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
    window.SM.Units.status(g, p.x, p.y, flags, time, id);
    const big = kind === "boss" || kind === "walker";
    if (hp < 1 || big) bars.push([p.x, p.y, hp, big]);
  }
  for (const [x, y, hp, big] of bars) window.SM.Units.bar(g, x, y, hp, big);

  effects = effects.filter(f => now - f.start < f.ms);
  for (const f of effects) { g.save(); f.draw(g, Math.max(0, (now - f.start) / f.ms)); g.restore(); }

  if (hover && striking) {
    window.SM.Effects.range(g, hover.x, hover.y, content.strikeRadius, 0, false);
  } else if (hover && troopKind && tab === "troops") { // aim at a rival's citadel
    const i = citadelAt(hover), q = i >= 0 && snap.players[i];
    if (q && i !== meIndex()) {
      const [cx, cy] = map.citadels[i], ok = q.alive && me().req >= content.troops[troopKind].cost;
      const FX = window.SM.Effects, glyph = ok ? "I" : "w";
      FX.ringAt(g, cx + 0.5, cy + 0.5, 2.1, glyph);
      FX.line(g, cx - 1.9, cy + 0.5, cx + 2.9, cy + 0.5, glyph, 2);
      FX.line(g, cx + 0.5, cy - 1.9, cx + 0.5, cy + 2.9, glyph, 2);
    }
  } else if (hover && buildKind) {
    const x = Math.floor(hover.x), y = Math.floor(hover.y), c = map.tiles[y]?.[x];
    const d = content.towers[buildKind], s = d.base, p = me();
    const ok = (c === "." || c === "*") && !snap.towers.some(t => t[2] === x && t[3] === y) && p && p.req >= d.cost
      && (!isPvp() || (p.alive && map.claims[y][x] === String(meIndex())));
    if (s.range) rangeCircle(g, x + 0.5, y + 0.5, s.range * (c === "*" ? content.relicBonus : 1), s.min_range, ok);
    else window.SM.Effects.ringAt(g, x + 0.5, y + 0.5, 0.5, ok ? "N" : "I");
    g.globalAlpha = ok ? 0.8 : 0.35;
    drawTower(g, buildKind, x + 0.5, y + 0.5, [0, 0], -Math.PI / 2, p ? colourOf(myName) : "#fff", time);
    g.globalAlpha = 1;
  }

  if (now - flash < 400) window.SM.Effects.flash(g, buf.width, buf.height, (now - flash) / 400);
  blit(canvas, buf, scale);
}
requestAnimationFrame(frame);
})();
