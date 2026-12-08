/* Sanctum Mortis audio layer. Gameplay code sends semantic events; this module owns playback. */
(() => {
  "use strict";

  const ASSETS = {
    sanctum: "music_sanctum.wav",
    battle: "music_battle.wav",
    victory: "music_victory.wav",
    defeat: "music_defeat.wav",
    ui_click: "sfx_ui_click.wav",
    ui_confirm: "sfx_ui_confirm.wav",
    ui_error: "sfx_ui_error.wav",
    tower_shot: "sfx_tower_shot.wav",
    tower_beam: "sfx_tower_beam.wav",
    tower_flame: "sfx_tower_flame.wav",
    tower_chain: "sfx_tower_chain.wav",
    tower_mortar: "sfx_tower_mortar.wav",
    explosion: "sfx_explosion.wav",
    orbital_strike: "sfx_orbital_strike.wav",
    enemy_die: "sfx_enemy_die.wav",
    boss_die: "sfx_boss_die.wav",
    enemy_leak: "sfx_enemy_leak.wav",
    tower_break: "sfx_tower_break.wav",
    tower_repair: "sfx_tower_repair.wav",
    citadel_hit: "sfx_citadel_hit.wav",
    citadel_fall: "sfx_citadel_fall.wav",
    strike_mark: "sfx_strike_mark.wav",
  };
  const MUSIC = new Set(["sanctum", "battle"]);
  const LIMITS = {
    tower_shot: 0.105, tower_beam: 0.13, tower_flame: 0.22, tower_chain: 0.18,
    tower_mortar: 0.38, explosion: 0.10, orbital_strike: 0.8, enemy_die: 0.12,
    boss_die: 1.5, enemy_leak: 0.45, tower_break: 0.3, tower_repair: 0.25,
    citadel_hit: 0.28, citadel_fall: 1.5, strike_mark: 0.8, ui_click: 0.035,
  };
  const DEFAULTS = { master: 0.82, music: 0.54, sfx: 0.72, muted: false };
  const STORAGE_KEY = "sanctum-mortis-audio-v1";

  class SanctumAudio {
    constructor() {
      this.context = null;
      this.masterBus = null;
      this.musicBus = null;
      this.sfxBus = null;
      this.buffers = new Map();
      this.loadPromise = null;
      this.unlocked = false;
      this.desiredMusic = "sanctum";
      this.musicVoice = null;
      this.voices = new Map();
      this.lastPlayed = new Map();
      this.settings = this.readSettings();
      this.bindControls();
      const unlock = () => this.unlock();
      window.addEventListener("pointerdown", unlock, { once: true, passive: true });
      window.addEventListener("keydown", unlock, { once: true });
      window.addEventListener("touchstart", unlock, { once: true, passive: true });
      document.addEventListener("click", event => {
        const target = event.target;
        if (!target || target.closest("#audio-settings")) return;
        const button = target.closest("button, summary");
        if (button) this.play(button.classList.contains("primary") ? "ui_confirm" : "ui_click",
          { volume: button.classList.contains("primary") ? 0.48 : 0.34 });
      }, true);
      document.addEventListener("pointerdown", event => {
        if (event.target && event.target.id === "canvas") this.play("ui_click", { volume: 0.22 });
      }, true);
      this.updateControls();
    }

    readSettings() {
      try {
        const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
        return {
          master: this.clamp(saved.master, DEFAULTS.master),
          music: this.clamp(saved.music, DEFAULTS.music),
          sfx: this.clamp(saved.sfx, DEFAULTS.sfx),
          muted: typeof saved.muted === "boolean" ? saved.muted : DEFAULTS.muted,
        };
      } catch (_) { return { ...DEFAULTS }; }
    }

    clamp(value, fallback) {
      return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : fallback;
    }

    saveSettings() {
      try { localStorage.setItem(STORAGE_KEY, JSON.stringify(this.settings)); } catch (_) { /* storage may be disabled */ }
    }

    bindControls() {
      const ids = { master: "audio-master", music: "audio-music", sfx: "audio-sfx" };
      for (const [key, id] of Object.entries(ids)) {
        const input = document.getElementById(id);
        if (input) input.addEventListener("input", () => {
          this.settings[key] = this.clamp(Number(input.value), DEFAULTS[key]);
          this.saveSettings(); this.updateBuses(); this.updateReadouts();
        });
      }
      const mute = document.getElementById("audio-mute");
      if (mute) mute.addEventListener("click", () => {
        this.settings.muted = !this.settings.muted;
        this.saveSettings(); this.updateBuses(); this.updateControls();
      });
    }

    updateControls() {
      for (const [key, id] of Object.entries({ master: "audio-master", music: "audio-music", sfx: "audio-sfx" })) {
        const input = document.getElementById(id);
        if (input) input.value = String(this.settings[key]);
      }
      const mute = document.getElementById("audio-mute");
      if (mute) {
        mute.textContent = this.settings.muted ? "Unmute" : "Mute";
        mute.setAttribute("aria-pressed", String(this.settings.muted));
      }
      this.updateReadouts();
    }

    updateReadouts() {
      for (const key of ["master", "music", "sfx"]) {
        const node = document.getElementById(`audio-${key}-value`);
        if (node) node.textContent = `${Math.round(this.settings[key] * 100)}%`;
      }
    }

    updateBuses() {
      if (!this.context) return;
      const now = this.context.currentTime;
      this.masterBus.gain.setTargetAtTime(this.settings.muted ? 0 : this.settings.master, now, 0.025);
      this.musicBus.gain.setTargetAtTime(this.settings.music, now, 0.035);
      this.sfxBus.gain.setTargetAtTime(this.settings.sfx, now, 0.025);
    }

    async unlock() {
      if (!this.context) {
        const AudioContextClass = window.AudioContext || window.webkitAudioContext;
        if (!AudioContextClass) return;
        try {
          this.context = new AudioContextClass();
          this.masterBus = this.context.createGain();
          this.musicBus = this.context.createGain();
          this.sfxBus = this.context.createGain();
          this.musicBus.connect(this.masterBus);
          this.sfxBus.connect(this.masterBus);
          this.masterBus.connect(this.context.destination);
          this.updateBuses();
        } catch (_) { this.context = null; return; }
      }
      try { await this.context.resume(); } catch (_) { return; }
      if (!this.unlocked) {
        // Mark unlocked before awaiting downloads so simultaneous pointer/key gestures
        // cannot start duplicate music voices while the buffers are loading.
        this.unlocked = true;
        await this.loadAssets();
        this.startMusic(this.desiredMusic);
      }
    }

    loadAssets() {
      if (this.loadPromise) return this.loadPromise;
      this.loadPromise = Promise.all(Object.entries(ASSETS).map(async ([key, filename]) => {
        try {
          const response = await fetch(`audio/${filename}`, { cache: "force-cache" });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const data = await response.arrayBuffer();
          const buffer = await this.context.decodeAudioData(data);
          this.buffers.set(key, buffer);
        } catch (error) {
          console.warn(`Sanctum Mortis audio asset unavailable: ${filename}`, error);
        }
      }));
      return this.loadPromise;
    }

    setMusic(track) {
      if (!ASSETS[track] || this.desiredMusic === track) return;
      this.desiredMusic = track;
      if (this.unlocked) this.startMusic(track);
    }

    async startMusic(track) {
      if (!this.context || !this.unlocked) return;
      await this.loadAssets();
      const buffer = this.buffers.get(track);
      if (!buffer || track !== this.desiredMusic) return;
      const now = this.context.currentTime;
      const previous = this.musicVoice;
      if (previous) {
        previous.gain.gain.cancelScheduledValues(now);
        previous.gain.gain.setValueAtTime(previous.gain.gain.value, now);
        previous.gain.gain.linearRampToValueAtTime(0, now + 1.4);
        try { previous.source.stop(now + 1.45); } catch (_) { /* already stopped */ }
      }
      const source = this.context.createBufferSource();
      const gain = this.context.createGain();
      source.buffer = buffer;
      source.loop = MUSIC.has(track);
      gain.gain.setValueAtTime(0, now);
      source.connect(gain); gain.connect(this.musicBus);
      source.start();
      gain.gain.linearRampToValueAtTime(1, now + (MUSIC.has(track) ? 1.8 : 0.25));
      const voice = { source, gain, track };
      this.musicVoice = voice;
      source.onended = () => { if (this.musicVoice === voice) this.musicVoice = null; };
    }

    play(key, options = {}) {
      if (!ASSETS[key]) return;
      if (!this.unlocked) { this.unlock(); return; }
      const buffer = this.buffers.get(key);
      if (!buffer) { this.loadAssets().then(() => this.play(key, options)); return; }
      const now = this.context.currentTime;
      const last = this.lastPlayed.get(key) || -Infinity;
      if (now - last < (LIMITS[key] || 0.1)) return;
      this.lastPlayed.set(key, now);
      const active = this.voices.get(key) || new Set();
      const maxVoices = key === "enemy_die" || key === "tower_shot" ? 5 : 3;
      if (active.size >= maxVoices) return;
      const source = this.context.createBufferSource();
      const gain = this.context.createGain();
      const panner = this.context.createStereoPanner ? this.context.createStereoPanner() : null;
      source.buffer = buffer;
      source.playbackRate.value = options.pitch || (0.96 + Math.random() * 0.08);
      gain.gain.value = Math.max(0, Math.min(1.5, options.volume ?? 0.72));
      source.connect(gain);
      if (panner) {
        panner.pan.value = Math.max(-1, Math.min(1, options.pan || 0));
        gain.connect(panner); panner.connect(this.sfxBus);
      } else gain.connect(this.sfxBus);
      active.add(source); this.voices.set(key, active);
      source.onended = () => { active.delete(source); if (!active.size) this.voices.delete(key); };
      source.start();
    }

    event(event, mapWidth, towerKind) {
      if (!event || !event.length) return;
      const type = event[0];
      let key = null, x = null, volume = 0.72;
      if (type === "shot") { key = "tower_shot"; x = event[2]; }
      else if (type === "beam") { key = "tower_beam"; x = event[2]; }
      else if (type === "flame") { key = "tower_flame"; x = event[2]; }
      else if (type === "chain") { key = "tower_chain"; x = event[2]?.[0]?.[0]; }
      else if (type === "lob") { key = "tower_mortar"; x = event[2]; }
      else if (type === "boom") { key = event[4] === "strike" ? "orbital_strike" : "explosion"; x = event[1]; volume = event[4] === "strike" ? 1.0 : 0.78; }
      else if (type === "mark") { key = "strike_mark"; x = event[1]; volume = 0.65; }
      else if (type === "die") { key = event[3] === "boss" ? "boss_die" : "enemy_die"; x = event[1]; volume = event[3] === "boss" ? 1 : 0.46; }
      else if (type === "leak") { key = "enemy_leak"; volume = 0.9; }
      else if (type === "broke") { key = "tower_break"; x = event[2]; volume = 0.82; }
      else if (type === "fixed") { key = "tower_repair"; volume = 0.72; }
      else if (type === "hit") { key = "citadel_hit"; volume = 0.85; }
      else if (type === "fall") { key = "citadel_fall"; volume = 1.0; }
      if (!key) return;
      const pan = Number.isFinite(x) && mapWidth ? (x / mapWidth) * 1.7 - 0.85 : 0;
      this.play(key, { pan, volume });
    }
  }

  window.SanctumAudio = new SanctumAudio();
})();
