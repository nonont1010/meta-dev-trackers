"use strict";

function play_allowed(reducedMotion, gestured) {
  return !reducedMotion && gestured;
}

var ROOT_NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];

var SCALES = {
  "major": { intervals: [0, 2, 4, 5, 7, 9, 11] },
  "minor": { intervals: [0, 2, 3, 5, 7, 8, 10] },
  "dorian": { intervals: [0, 2, 3, 5, 7, 9, 10] },
  "lydian": { intervals: [0, 2, 4, 6, 7, 9, 11] },
  "mixolydian": { intervals: [0, 2, 4, 5, 7, 9, 10] },
  "harmonic_minor": { intervals: [0, 2, 3, 5, 7, 8, 11] },
  "pentatonic_major": { intervals: [0, 2, 4, 7, 9] },
  "pentatonic_minor": { intervals: [0, 3, 5, 7, 10] },
  "hirajoshi": { intervals: [0, 2, 3, 7, 8] },
  "in_sen": { intervals: [0, 1, 5, 7, 10] },
  "yo": { intervals: [0, 2, 5, 7, 9] },
  "gong": { intervals: [0, 2, 4, 7, 9] },
  "pelog": { intervals: [0, 1, 3, 7, 8] },
  "hijaz": { intervals: [0, 1, 4, 5, 7, 8, 11] },
  "maqam_bayati": { intervals: [0, 1.5, 3, 5, 7, 8.5, 10] },
  "maqam_rast": { intervals: [0, 2, 3.5, 5, 7, 9, 10.5] },
  "double_harmonic": { intervals: [0, 1, 4, 5, 7, 8, 11] },
  "hungarian_minor": { intervals: [0, 2, 3, 6, 7, 8, 11] },
  "enigmatic": { intervals: [0, 1, 4, 6, 8, 10, 11] },
  "prometheus": { intervals: [0, 2, 4, 6, 9, 10] },
  "whole_tone": { intervals: [0, 2, 4, 6, 8, 10] },
  "octatonic": { intervals: [0, 2, 3, 5, 6, 8, 9, 11] }
};

var EPISODES = {
  "magnetosphere": { id: "magnetosphere", scale: "prometheus", root: "D", octave: 4, reactivity: 0.78 },
  "glass_minimal": { id: "glass_minimal", scale: "lydian", root: "C", octave: 4, reactivity: 0.82 },
  "asmr_bubbles": { id: "asmr_bubbles", scale: "pentatonic_major", root: "G", octave: 4, reactivity: 0.72 },
  "tron_1977": { id: "tron_1977", scale: "dorian", root: "A", octave: 3, reactivity: 0.80 },
  "zen_garden": { id: "zen_garden", scale: "hirajoshi", root: "E", octave: 4, reactivity: 0.65 },
  "desert_oud": { id: "desert_oud", scale: "maqam_bayati", root: "D", octave: 3, reactivity: 0.75 }
};

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function midiToFreq(midi) { return 440 * Math.pow(2, (midi - 69) / 12); }

function scaleNoteFreq(cfg, degree, octOffset) {
  var sc = SCALES[cfg.scale] || SCALES.lydian;
  var iv = sc.intervals;
  var len = iv.length;
  var rootIdx = Math.max(0, ROOT_NOTES.indexOf(cfg.root));
  var octShift = Math.floor(degree / len);
  var idx = ((degree % len) + len) % len;
  var midi = (Number(cfg.octave) + 1 + (octOffset || 0) + octShift) * 12 + rootIdx + iv[idx];
  return midiToFreq(midi);
}

function Engine() {
  var ep = EPISODES.magnetosphere;
  this.cfg = {
    episode: ep.id, scale: ep.scale, root: ep.root, octave: ep.octave,
    tempo: 72, reactivity: ep.reactivity, master: 0.35,
    mix: { melody: 0, bubbles: 0, magnetosphere: 0, drone: 0 }
  };
  this.enabled = false;
  this.ctx = null;
  this.nodes = null;
  this.state = null;
  this.seen = {};
  this.primed = false;
  this.arpStep = 0;
  this.cellCursor = 0;
  this.arpTimer = null;
  this.bubbleTimer = null;
  this.vlfTimer = null;
  this.failedSeen = 0;
  this.lastEventToneAt = 0;
}

Engine.prototype.runningCount = function () {
  return (this.state && this.state.counts && this.state.counts.running) || 0;
};

Engine.prototype.activity = function () {
  var running = this.runningCount();
  var total = Math.max(1, (this.state && this.state.agents && this.state.agents.length) || 1);
  return clamp(0.15 + this.cfg.reactivity * clamp(running / Math.min(8, total), 0, 1), 0.08, 1);
};

Engine.prototype.ensureAudio = function () {
  if (this.ctx) return true;
  var AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return false;
  var ctx = new AC();
  this.ctx = ctx;
  var comp = ctx.createDynamicsCompressor();
  comp.threshold.value = -16;
  comp.knee.value = 18;
  comp.ratio.value = 3.5;
  comp.attack.value = 0.01;
  comp.release.value = 0.25;
  var master = ctx.createGain();
  master.gain.value = this.cfg.master * 0.72;
  comp.connect(master);
  master.connect(ctx.destination);
  if (ctx.createMediaStreamDestination) {
    this.recDest = ctx.createMediaStreamDestination();
    master.connect(this.recDest);
  }

  var chMelody = ctx.createGain();
  var chBubbles = ctx.createGain();
  var chMag = ctx.createGain();
  var chDrone = ctx.createGain();
  chMelody.connect(comp);
  chBubbles.connect(comp);
  chMag.connect(comp);
  chDrone.connect(comp);

  var delayL = ctx.createDelay(1.0);
  var delayR = ctx.createDelay(1.0);
  delayL.delayTime.value = 0.23;
  delayR.delayTime.value = 0.31;
  var fbL = ctx.createGain(); fbL.gain.value = 0.26;
  var fbR = ctx.createGain(); fbR.gain.value = 0.24;
  var wetLpf = ctx.createBiquadFilter();
  wetLpf.type = "lowpass"; wetLpf.frequency.value = 2600;
  var wetGain = ctx.createGain(); wetGain.gain.value = 0.28;
  delayL.connect(fbL); fbL.connect(delayR);
  delayR.connect(fbR); fbR.connect(delayL);
  delayL.connect(wetLpf); delayR.connect(wetLpf);
  wetLpf.connect(wetGain); wetGain.connect(comp);
  var melodyWetSend = ctx.createGain(); melodyWetSend.gain.value = 0.35;
  melodyWetSend.connect(delayL);
  var magWetSend = ctx.createGain(); magWetSend.gain.value = 0.45;
  magWetSend.connect(delayR);

  var len = ctx.sampleRate * 4;
  var brownBuf = ctx.createBuffer(1, len, ctx.sampleRate);
  var pinkBuf = ctx.createBuffer(1, len, ctx.sampleRate);
  var bd = brownBuf.getChannelData(0);
  var pd = pinkBuf.getChannelData(0);
  var last = 0, b0 = 0, b1 = 0, b2 = 0, i, w;
  for (i = 0; i < len; i++) {
    w = Math.random() * 2 - 1;
    last = (last + 0.03 * w) / 1.03;
    bd[i] = last * 2.4;
    b0 = 0.99765 * b0 + w * 0.0990460;
    b1 = 0.96300 * b1 + w * 0.2965164;
    b2 = 0.57000 * b2 + w * 1.0526913;
    pd[i] = (b0 + b1 + b2 + w * 0.1848) * 0.14;
  }

  var waterSrc = ctx.createBufferSource();
  waterSrc.buffer = brownBuf; waterSrc.loop = true;
  var waterLpf = ctx.createBiquadFilter();
  waterLpf.type = "lowpass"; waterLpf.frequency.value = 280; waterLpf.Q.value = 1.5;
  var waterLfo = ctx.createOscillator();
  waterLfo.frequency.value = 0.18;
  var waterLfoGain = ctx.createGain();
  waterLfoGain.gain.value = 95;
  waterLfo.connect(waterLfoGain); waterLfoGain.connect(waterLpf.frequency);
  var waterGain = ctx.createGain(); waterGain.gain.value = 0;
  waterSrc.connect(waterLpf); waterLpf.connect(waterGain); waterGain.connect(chBubbles);
  waterSrc.start(); waterLfo.start();

  var hissSrc = ctx.createBufferSource();
  hissSrc.buffer = pinkBuf; hissSrc.loop = true;
  var hissBpf = ctx.createBiquadFilter();
  hissBpf.type = "bandpass"; hissBpf.frequency.value = 1850; hissBpf.Q.value = 0.8;
  var hissGain = ctx.createGain(); hissGain.gain.value = 0;
  hissSrc.connect(hissBpf); hissBpf.connect(hissGain); hissGain.connect(chMag);
  hissSrc.start();

  var schOsc = ctx.createOscillator();
  schOsc.type = "sine";
  schOsc.frequency.value = scaleNoteFreq(this.cfg, 0, -2);
  var schLfo = ctx.createOscillator();
  schLfo.type = "sine";
  schLfo.frequency.value = 7.83;
  var schAm = ctx.createGain();
  schAm.gain.value = 0.35;
  var schLfoDepth = ctx.createGain();
  schLfoDepth.gain.value = 0.28;
  schLfo.connect(schLfoDepth); schLfoDepth.connect(schAm.gain);
  var schGain = ctx.createGain(); schGain.gain.value = 0;
  schOsc.connect(schAm); schAm.connect(schGain); schGain.connect(chMag);
  schOsc.start(); schLfo.start();

  var droneOsc1 = ctx.createOscillator();
  var droneOsc2 = ctx.createOscillator();
  var droneOsc3 = ctx.createOscillator();
  droneOsc1.type = "triangle";
  droneOsc2.type = "sine";
  droneOsc3.type = "sine";
  var droneLpf = ctx.createBiquadFilter();
  droneLpf.type = "lowpass"; droneLpf.frequency.value = 520; droneLpf.Q.value = 1.2;
  var droneGain = ctx.createGain(); droneGain.gain.value = 0;
  droneOsc1.connect(droneLpf); droneOsc2.connect(droneLpf); droneOsc3.connect(droneLpf);
  droneLpf.connect(droneGain); droneGain.connect(chDrone);
  droneOsc1.start(); droneOsc2.start(); droneOsc3.start();

  this.nodes = {
    master: master, chMelody: chMelody, chBubbles: chBubbles, chMag: chMag, chDrone: chDrone,
    melodyWetSend: melodyWetSend, magWetSend: magWetSend,
    waterLpf: waterLpf, waterGain: waterGain, hissBpf: hissBpf, hissGain: hissGain,
    schOsc: schOsc, schGain: schGain,
    droneOsc1: droneOsc1, droneOsc2: droneOsc2, droneOsc3: droneOsc3,
    droneLpf: droneLpf, droneGain: droneGain
  };
  this.updateContinuousNodes();
  return true;
};

Engine.prototype.updateContinuousNodes = function () {
  if (!this.nodes || !this.ctx) return;
  var t = this.ctx.currentTime;
  var n = this.nodes;
  var act = this.activity();
  var on = this.enabled ? 1 : 0;
  var mix = this.cfg.mix;
  n.master.gain.setTargetAtTime(this.cfg.master * 0.72, t, 0.06);
  n.chMelody.gain.setTargetAtTime((mix.melody || 0) * on, t, 0.08);
  n.chBubbles.gain.setTargetAtTime((mix.bubbles || 0) * on, t, 0.08);
  n.chMag.gain.setTargetAtTime((mix.magnetosphere || 0) * on, t, 0.08);
  n.chDrone.gain.setTargetAtTime((mix.drone || 0) * on, t, 0.08);
  n.waterGain.gain.setTargetAtTime(this.enabled ? 0.05 + act * 0.18 : 0, t, 0.35);
  n.waterLpf.frequency.setTargetAtTime(210 + act * 280, t, 0.35);
  n.hissGain.gain.setTargetAtTime(this.enabled ? 0.015 + act * 0.045 : 0, t, 0.4);
  n.hissBpf.frequency.setTargetAtTime(1200 + act * 1400, t, 0.4);
  var rootLow = scaleNoteFreq(this.cfg, 0, -1);
  n.droneOsc1.frequency.setTargetAtTime(rootLow, t, 0.18);
  n.droneOsc2.frequency.setTargetAtTime(rootLow * 1.4983, t, 0.18);
  n.droneOsc3.frequency.setTargetAtTime(rootLow * 0.5, t, 0.18);
  n.droneLpf.frequency.setTargetAtTime(340 + act * 540, t, 0.35);
  n.droneGain.gain.setTargetAtTime(this.enabled ? 0.07 + act * 0.09 : 0, t, 0.35);
  n.schOsc.frequency.setTargetAtTime(rootLow * 0.5, t, 0.2);
  n.schGain.gain.setTargetAtTime(this.enabled ? 0.055 + act * 0.06 : 0, t, 0.35);
};

Engine.prototype.playScaleTone = function (freq, delay, durSec, opts) {
  opts = opts || {};
  if (!this.enabled || !this.ctx || this.ctx.state !== "running") return;
  if (this.cfg.mix.melody <= 0.01 && !opts.force) return;
  var t = this.ctx.currentTime + (delay || 0);
  var ep = this.cfg.episode;
  var amp = opts.amp == null ? 0.14 : opts.amp;
  var g = this.ctx.createGain();
  var pan = this.ctx.createStereoPanner ? this.ctx.createStereoPanner() : null;
  var f = this.ctx.createBiquadFilter();
  f.type = "lowpass";
  var o1 = this.ctx.createOscillator();
  var o2 = this.ctx.createOscillator();
  if (ep === "desert_oud" || ep === "zen_garden") {
    o1.type = ep === "desert_oud" ? "sawtooth" : "triangle";
    o2.type = "sine";
    var g2 = this.ctx.createGain();
    g2.gain.setValueAtTime(0.32, t);
    g2.gain.exponentialRampToValueAtTime(0.01, t + durSec * 0.45);
    f.frequency.setValueAtTime(Math.min(5800, freq * (ep === "desert_oud" ? 4.2 : 5.5)), t);
    f.frequency.exponentialRampToValueAtTime(Math.max(260, freq * 1.25), t + durSec * 0.85);
    f.Q.value = ep === "desert_oud" ? 2.4 : 1.6;
    o2.connect(g2); g2.connect(f);
  } else if (ep === "tron_1977") {
    o1.type = opts.wave || "sawtooth";
    o2.type = "triangle";
    o2.frequency.setValueAtTime(freq * 1.0045, t);
    f.frequency.setValueAtTime(Math.min(6200, freq * (3.2 + this.activity() * 2.5)), t);
    f.frequency.exponentialRampToValueAtTime(Math.max(200, freq * 1.3), t + durSec);
    f.Q.value = 3.2;
    o2.connect(f);
    amp *= 0.85;
  } else {
    o1.type = opts.wave || "triangle";
    o2.type = "sine";
    var bell = this.ctx.createGain(); bell.gain.value = 0.18;
    f.frequency.setValueAtTime(Math.min(6800, freq * 4.5), t);
    f.Q.value = 0.8;
    o2.connect(bell); bell.connect(f);
  }
  if (ep !== "tron_1977") o2.frequency.setValueAtTime(freq * 2, t);
  o1.frequency.setValueAtTime(freq, t);
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(Math.max(0.0002, amp), t + 0.012);
  g.gain.exponentialRampToValueAtTime(0.0001, t + durSec);
  o1.connect(f);
  o1.start(t); o2.start(t);
  o1.stop(t + durSec + 0.03); o2.stop(t + durSec + 0.03);
  var dest = opts.force ? this.nodes.master : this.nodes.chMelody;
  if (pan) {
    pan.pan.value = clamp(opts.pan || 0, -0.85, 0.85);
    f.connect(g); g.connect(pan); pan.connect(dest);
    if (!opts.force) pan.connect(this.nodes.melodyWetSend);
  } else {
    f.connect(g); g.connect(dest);
    if (!opts.force) g.connect(this.nodes.melodyWetSend);
  }
};

Engine.prototype.playBubble = function (baseHz, durSec, amp, force) {
  if (!this.enabled || !this.ctx || this.ctx.state !== "running") return;
  if (!force && this.cfg.mix.bubbles <= 0.01) return;
  var t = this.ctx.currentTime;
  var osc = this.ctx.createOscillator();
  var bpf = this.ctx.createBiquadFilter();
  var g = this.ctx.createGain();
  var pan = this.ctx.createStereoPanner ? this.ctx.createStereoPanner() : null;
  osc.type = "sine";
  osc.frequency.setValueAtTime(baseHz, t);
  osc.frequency.exponentialRampToValueAtTime(baseHz * (1.85 + Math.random() * 0.75), t + durSec);
  bpf.type = "bandpass"; bpf.frequency.setValueAtTime(baseHz * 1.45, t); bpf.Q.value = 3.2;
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(amp, t + 0.012);
  g.gain.exponentialRampToValueAtTime(0.0001, t + durSec);
  var dest = force ? this.nodes.master : this.nodes.chBubbles;
  if (pan) {
    pan.pan.value = Math.random() * 1.4 - 0.7;
    osc.connect(bpf); bpf.connect(g); g.connect(pan); pan.connect(dest);
  } else {
    osc.connect(bpf); bpf.connect(g); g.connect(dest);
  }
  osc.start(t); osc.stop(t + durSec + 0.025);
};

Engine.prototype.playGurgleBurst = function (count, force) {
  var self = this;
  var n, i;
  n = count || 2;
  for (i = 0; i < n; i++) {
    (function (k) {
      setTimeout(function () {
        self.playBubble(220 + k * 75 + Math.random() * 130, 0.065 + Math.random() * 0.045, 0.18, force);
      }, k * (52 + Math.random() * 48));
    })(i);
  }
};

Engine.prototype.playWhistlerSweep = function (force) {
  if (!this.enabled || !this.ctx || this.ctx.state !== "running") return;
  if (!force && this.cfg.mix.magnetosphere <= 0.01) return;
  var t = this.ctx.currentTime;
  var durSec = 0.85 + Math.random() * 0.95;
  var startHz = 3200 + Math.random() * 900;
  var endHz = 340 + Math.random() * 90;
  var o1 = this.ctx.createOscillator();
  var o2 = this.ctx.createOscillator();
  o1.type = "sine"; o2.type = "sine";
  o1.frequency.setValueAtTime(startHz, t);
  o1.frequency.exponentialRampToValueAtTime(endHz, t + durSec);
  o2.frequency.setValueAtTime(startHz * 1.009, t);
  o2.frequency.exponentialRampToValueAtTime(endHz * 1.007, t + durSec);
  var bpf = this.ctx.createBiquadFilter();
  bpf.type = "bandpass";
  bpf.frequency.setValueAtTime(startHz * 0.85, t);
  bpf.frequency.exponentialRampToValueAtTime(endHz * 1.15, t + durSec);
  bpf.Q.value = 1.8;
  var g = this.ctx.createGain();
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(0.11, t + 0.07);
  g.gain.exponentialRampToValueAtTime(0.06, t + durSec * 0.7);
  g.gain.exponentialRampToValueAtTime(0.0001, t + durSec);
  var pan = this.ctx.createStereoPanner ? this.ctx.createStereoPanner() : null;
  var dest = force ? this.nodes.master : this.nodes.chMag;
  o1.connect(bpf); o2.connect(bpf); bpf.connect(g);
  if (pan) {
    pan.pan.value = Math.random() * 1.2 - 0.6;
    g.connect(pan); pan.connect(dest);
    if (!force) pan.connect(this.nodes.magWetSend);
  } else {
    g.connect(dest);
    if (!force) g.connect(this.nodes.magWetSend);
  }
  o1.start(t); o2.start(t);
  o1.stop(t + durSec + 0.04); o2.stop(t + durSec + 0.04);
};

Engine.prototype.playDawnChorusCluster = function (count, force) {
  if (!this.enabled || !this.ctx || this.ctx.state !== "running") return;
  if (!force && this.cfg.mix.magnetosphere <= 0.01) return;
  var i, delay, t, f0, f1, d, osc, g, dest;
  for (i = 0; i < count; i++) {
    delay = i * (0.065 + Math.random() * 0.07);
    t = this.ctx.currentTime + delay;
    f0 = 750 + Math.random() * 1100;
    f1 = f0 * (1.45 + Math.random() * 0.65);
    d = 0.07 + Math.random() * 0.07;
    osc = this.ctx.createOscillator();
    g = this.ctx.createGain();
    osc.type = i % 2 === 0 ? "sine" : "triangle";
    osc.frequency.setValueAtTime(f0, t);
    osc.frequency.exponentialRampToValueAtTime(f1, t + d);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.065, t + 0.012);
    g.gain.exponentialRampToValueAtTime(0.0001, t + d);
    dest = force ? this.nodes.master : this.nodes.chMag;
    osc.connect(g); g.connect(dest);
    if (!force) g.connect(this.nodes.magWetSend);
    osc.start(t); osc.stop(t + d + 0.02);
  }
};

Engine.prototype.stepMelody = function () {
  if (!this.enabled) return;
  var self = this;
  var bpm = clamp(this.cfg.tempo || 72, 48, 160);
  var stepMs = Math.round((60 / bpm / 2) * 1000);
  if (this.cfg.mix.melody > 0.02) {
    var sc = SCALES[this.cfg.scale] || SCALES.lydian;
    var cell = this.cfg.episode === "glass_minimal"
      ? (this.arpStep % 16 < 8 ? [0, 2, 4, 0, 2, 4, 1, 3] : [0, 1, 3, 4, 0, 2, 3])
      : [0, 2, 4, 5, 4, 2, 1, 3];
    var deg = cell[this.cellCursor % cell.length];
    this.cellCursor++;
    var running = this.runningCount();
    if (running > 0 || this.arpStep % 4 === 0) {
      this.playScaleTone(scaleNoteFreq(this.cfg, deg % 3, -1), 0, 0.48, { amp: 0.13, pan: -0.25, wave: "triangle" });
      this.playScaleTone(scaleNoteFreq(this.cfg, (deg + (this.arpStep % sc.intervals.length)) % (sc.intervals.length * 2), 0), 0.02, 0.34, { amp: 0.11, pan: 0.15 });
      if (running > 2) {
        this.playScaleTone(scaleNoteFreq(this.cfg, (deg + 2) % sc.intervals.length, 1), 0.04, 0.24, { amp: 0.075, pan: 0.45, wave: "sine" });
      }
    }
    this.arpStep++;
  }
  this.arpTimer = setTimeout(function () { self.stepMelody(); }, stepMs);
};

Engine.prototype.stepBubbles = function () {
  if (!this.enabled) return;
  var self = this;
  var running = this.runningCount();
  var act = this.activity();
  var wait = running > 0 ? Math.max(480, 2200 - act * 1450) + Math.random() * 800 : 3200 + Math.random() * 1400;
  if (this.cfg.mix.bubbles > 0.02 && (running > 0 || Math.random() < 0.35)) {
    if (Math.random() < 0.45) this.playGurgleBurst(Math.min(4, 1 + Math.ceil((running || 1) / 2)), false);
    else this.playBubble(270 + Math.random() * 190, 0.075 + Math.random() * 0.05, 0.22, false);
  }
  this.bubbleTimer = setTimeout(function () { self.stepBubbles(); }, wait);
};

Engine.prototype.stepMagnetosphere = function () {
  if (!this.enabled) return;
  var self = this;
  var running = this.runningCount();
  var act = this.activity();
  var wait = running > 0 ? Math.max(1100, 4800 - act * 3100) + Math.random() * 1800 : 5200 + Math.random() * 2400;
  if (this.cfg.mix.magnetosphere > 0.02) {
    if (Math.random() < 0.55) this.playWhistlerSweep(false);
    else this.playDawnChorusCluster(Math.min(5, 2 + Math.ceil(act * 3)), false);
  }
  this.vlfTimer = setTimeout(function () { self.stepMagnetosphere(); }, wait);
};

Engine.prototype.startLoops = function () {
  this.stopLoops();
  this.stepMelody();
  this.stepBubbles();
  this.stepMagnetosphere();
};

Engine.prototype.stopLoops = function () {
  clearTimeout(this.arpTimer);
  clearTimeout(this.bubbleTimer);
  clearTimeout(this.vlfTimer);
  this.arpTimer = this.bubbleTimer = this.vlfTimer = null;
};

Engine.prototype.playAgentEvent = function (ev) {
  if (!this.enabled || !this.ctx || this.ctx.state !== "running") return;
  var nowMs = Date.now();
  if (nowMs - this.lastEventToneAt < 65) return;
  this.lastEventToneAt = nowMs;
  var model = "flash";
  var agents = (this.state && this.state.agents) || [];
  var i;
  for (i = 0; i < agents.length; i++) if (agents[i].id === ev.agent) model = agents[i].model || "flash";
  var octOff = (model === "pro" || model === "opus") ? -1 : (model === "haiku" ? 1 : 0);
  var hash = 0;
  var id = ev.agent || "x";
  for (i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) | 0;
  var sc = SCALES[this.cfg.scale] || SCALES.lydian;
  var baseDeg = Math.abs(hash) % sc.intervals.length;
  var self = this;
  if (ev.state === "start") {
    this.playScaleTone(scaleNoteFreq(this.cfg, baseDeg, octOff), 0, 0.24, { amp: 0.14, force: true });
    this.playScaleTone(scaleNoteFreq(this.cfg, baseDeg + 2, octOff), 0.08, 0.30, { amp: 0.12, force: true });
  } else if (ev.state === "done") {
    [0, 2, 4].forEach(function (off, n) {
      self.playScaleTone(scaleNoteFreq(self.cfg, baseDeg + off, octOff), n * 0.075, 0.42, { amp: 0.14, force: true });
    });
  } else if (ev.state === "blocked" || ev.state === "failed") {
    this.playScaleTone(scaleNoteFreq(this.cfg, 1, -1), 0, 0.18, { amp: 0.15, wave: "triangle", force: true });
    this.playScaleTone(scaleNoteFreq(this.cfg, 0, -2), 0.09, 0.28, { amp: 0.16, wave: "triangle", force: true });
  } else if (this.cfg.mix.bubbles >= 0.35) {
    this.playGurgleBurst(2, false);
  } else if (this.cfg.mix.magnetosphere >= 0.55) {
    this.playDawnChorusCluster(2, false);
  } else {
    this.playScaleTone(scaleNoteFreq(this.cfg, baseDeg + 1, octOff), 0, 0.22, { amp: 0.09 });
  }
};

Engine.prototype.applyMix = function (snap) {
  var mix = (snap && snap.studio && snap.studio.mix) || {};
  this.cfg.mix = {
    melody: Number(mix.melody) || 0,
    bubbles: Number(mix.bubbles) || 0,
    magnetosphere: Number(mix.magnetosphere) || 0,
    drone: Number(mix.drone) || 0
  };
  if (mix.tempo) this.cfg.tempo = clamp(Number(mix.tempo) || this.cfg.tempo, 48, 160);
  this.state = snap || this.state;
  var failed = (snap && snap.counts && snap.counts.failed) || 0;
  if (this.enabled && failed > this.failedSeen) this.playAgentEvent({ agent: "failed", state: "failed" });
  this.failedSeen = failed;
  this.updateContinuousNodes();
  this.consumeFeed(snap);
};

Engine.prototype.consumeFeed = function (snap) {
  var feed = (snap && snap.feed) || [];
  var i, ev, key, fresh;
  if (!this.primed) {
    for (i = 0; i < feed.length; i++) {
      ev = feed[i];
      this.seen[(ev.t || "") + "|" + (ev.agent || "") + "|" + (ev.state || "") + "|" + (ev.msg || "")] = true;
    }
    this.primed = true;
    return;
  }
  fresh = [];
  for (i = 0; i < feed.length; i++) {
    ev = feed[i];
    key = (ev.t || "") + "|" + (ev.agent || "") + "|" + (ev.state || "") + "|" + (ev.msg || "");
    if (!this.seen[key]) {
      this.seen[key] = true;
      fresh.push(ev);
    }
  }
  var self = this;
  fresh.slice(0, 3).forEach(function (item, n) {
    setTimeout(function () { self.playAgentEvent(item); }, n * 105);
  });
};

Engine.prototype.setEpisode = function (id) {
  var ep = EPISODES[id];
  if (!ep) return;
  this.cfg.episode = ep.id;
  this.cfg.scale = ep.scale;
  this.cfg.root = ep.root;
  this.cfg.octave = ep.octave;
  this.cfg.reactivity = ep.reactivity;
  this.updateContinuousNodes();
};

Engine.prototype.start = function () {
  if (!this.ensureAudio()) return false;
  this.enabled = true;
  var self = this;
  var go = function () {
    self.updateContinuousNodes();
    self.startLoops();
    if (self.cfg.mix.magnetosphere >= 0.2) self.playWhistlerSweep(true);
    else if (self.cfg.mix.bubbles >= 0.2) self.playGurgleBurst(3, true);
    else self.playScaleTone(scaleNoteFreq(self.cfg, 0, 0), 0, 0.45, { amp: 0.14, force: true });
  };
  if (this.ctx.state === "suspended") this.ctx.resume().then(go);
  else go();
  return true;
};

Engine.prototype.stop = function () {
  this.enabled = false;
  this.stopLoops();
  this.updateContinuousNodes();
};

var engine = new Engine();

function play(reducedMotion) {
  if (engine.enabled) {
    engine.stop();
    return;
  }
  if (!play_allowed(reducedMotion, true)) return;
  engine.start();
}

var MIMES = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm", "audio/mp4"];

function pickMime() {
  if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported) return "";
  for (var i = 0; i < MIMES.length; i++) {
    if (MediaRecorder.isTypeSupported(MIMES[i])) return MIMES[i];
  }
  return "";
}

var rec = {
  listeners: [], onchange: null,
  st: {recording: false, starting: false, id: null, startedAt: 0, bytes: 0, config: null,
       stopReason: "", note: "", shots: 0, error: ""},
  mr: null, queue: null, timers: [], stream: null, video: null, mime: ""
};

function recNotify() {
  if (typeof rec.onchange === "function") {
    try { rec.onchange(recState()); } catch (err) { /* ignore a UI error */ }
  }
}

function recState() {
  var s = rec.st;
  return {recording: s.recording, starting: s.starting, id: s.id, startedAt: s.startedAt,
          elapsedSec: s.recording ? Math.floor((Date.now() - s.startedAt) / 1000) : 0,
          bytes: s.bytes, config: s.config, stopReason: s.stopReason, note: s.note,
          shots: s.shots, error: s.error};
}

function recFetchJson(path, opts) {
  return fetch(path, opts).then(function (r) {
    return r.json().catch(function () { return {}; }).then(function (body) {
      return {status: r.status, ok: r.ok, body: body};
    });
  });
}

function recErrCode(res) {
  var e = res && res.body && res.body.error;
  return (e && e.code) || ("http_" + (res ? res.status : 0));
}

function recEnqueue(task) {
  rec.queue = (rec.queue || Promise.resolve()).then(task).catch(function () { /* keep the queue alive */ });
  return rec.queue;
}

function recUpload(path, blob, mime) {
  var id = rec.st.id;
  return fetch(path, {method: "POST", headers: {"Content-Type": mime}, body: blob}).then(function (r) {
    return r.json().catch(function () { return {}; }).then(function (body) {
      if (id !== rec.st.id) return;
      if (r.status === 409 || (body && body.stopped)) {
        var reason = (body && body.recording && body.recording.stopReason) || (r.status === 409 ? "not_recording" : "server");
        recStopLocal(reason, false);
        return;
      }
      if (r.ok) {
        rec.st.bytes += blob.size;
        if (rec.st.config && rec.st.bytes >= rec.st.config.maxBytes) recStopLocal("max_bytes", true);
        recNotify();
      } else if (r.status !== 400 && r.status !== 429) {
        rec.st.note = "upload failed: " + recErrCode({status: r.status, body: body});
        recNotify();
      }
    });
  });
}

function recClearTimers() {
  rec.timers.forEach(function (t) { clearInterval(t); clearTimeout(t); });
  rec.timers = [];
}

function recStopMedia() {
  if (rec.stream) {
    rec.stream.getTracks().forEach(function (t) { t.stop(); });
    rec.stream = null;
  }
  rec.video = null;
}

function recStopLocal(reason, tellServer) {
  if (!rec.st.recording) return Promise.resolve();
  var id = rec.st.id;
  rec.st.recording = false;
  rec.st.stopReason = reason;
  recClearTimers();
  recStopMedia();
  var mr = rec.mr;
  rec.mr = null;
  var done = Promise.resolve();
  if (mr && mr.state !== "inactive") {
    done = new Promise(function (resolve) {
      mr.addEventListener("stop", function () { resolve(); });
      try { mr.stop(); } catch (err) { resolve(); }
    });
  }
  recNotify();
  return done.then(function () { return rec.queue || Promise.resolve(); }).then(function () {
    if (!tellServer) return null;
    return fetch("/api/recordings/stop", {method: "POST", headers: {"Content-Type": "application/json"},
                                          body: JSON.stringify({id: id})}).catch(function () { return null; });
  }).then(function () { recNotify(); });
}

function recTakeShot(cfg) {
  var v = rec.video;
  if (!v || !v.videoWidth) return;
  var scale = Math.min(1, cfg.shotMaxWidth / v.videoWidth);
  var c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(v.videoWidth * scale));
  c.height = Math.max(1, Math.round(v.videoHeight * scale));
  c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
  var id = rec.st.id;
  c.toBlob(function (blob) {
    if (!blob || blob.size > cfg.shotMaxBytes || id !== rec.st.id || !rec.st.recording) return;
    recEnqueue(function () {
      return recUpload("/api/recordings/" + encodeURIComponent(id) + "/shot", blob, "image/jpeg")
        .then(function () { rec.st.shots += 1; });
    });
  }, "image/jpeg", cfg.shotQuality);
}

function recStartShots(cfg) {
  var md = navigator.mediaDevices;
  if (!md || !md.getDisplayMedia) {
    rec.st.note = "snapshots are not available in this browser";
    return Promise.resolve();
  }
  return md.getDisplayMedia({video: {frameRate: 1}, audio: false}).then(function (stream) {
    rec.stream = stream;
    var v = document.createElement("video");
    v.muted = true;
    v.srcObject = stream;
    rec.video = v;
    var p = v.play();
    if (p && p.catch) p.catch(function () { /* frames may still arrive */ });
    stream.getTracks().forEach(function (t) {
      t.addEventListener("ended", function () {
        if (rec.stream === stream) { rec.st.note = "screen sharing ended; snapshots stopped"; recStopMedia(); recNotify(); }
      });
    });
    rec.timers.push(setInterval(function () { recTakeShot(cfg); }, cfg.shotEverySec * 1000));
  }, function () {
    rec.st.note = "screen capture declined; recording without snapshots";
  });
}

function recStartAudio(cfg) {
  if (!cfg.audio) return true;
  var dest = engine.recDest;
  var mime = pickMime();
  if (!dest || !mime) {
    rec.st.note = "audio recording is not available in this browser";
    return false;
  }
  rec.mime = mime;
  var mr = new MediaRecorder(dest.stream, {mimeType: mime, audioBitsPerSecond: cfg.audioBitrate});
  rec.mr = mr;
  var id = rec.st.id;
  mr.ondataavailable = function (ev) {
    var blob = ev.data;
    if (!blob || !blob.size || id !== rec.st.id) return;
    recEnqueue(function () {
      return recUpload("/api/recordings/" + encodeURIComponent(id) + "/audio", blob, blob.type || mime);
    });
  };
  mr.start(cfg.chunkSec * 1000);
  return true;
}

function recStart(opts) {
  opts = opts || {};
  if (rec.st.recording || rec.st.starting) return Promise.resolve(recState());
  rec.st.starting = true;
  rec.st.error = "";
  rec.st.note = "";
  rec.st.stopReason = "";
  recNotify();
  var fail = function (code) {
    rec.st.starting = false;
    rec.st.error = code;
    recNotify();
    return recState();
  };
  return recFetchJson("/api/recordings/config").then(function (res) {
    if (!res.ok) return fail(recErrCode(res));
    var cfg = res.body.config || res.body;
    if (cfg.audio) {
      if (!engine.enabled) {
        var reduced = !!opts.reducedMotion;
        if (!play_allowed(reduced, true)) return fail("audio_blocked");
        if (!engine.start()) return fail("audio_unavailable");
      }
    }
    return recFetchJson("/api/recordings/start", {method: "POST", headers: {"Content-Type": "application/json"},
                                                    body: JSON.stringify({label: opts.label || ""})}).then(function (sres) {
      if (!sres.ok) return fail(recErrCode(sres));
      var meta = sres.body.recording || sres.body;
      rec.st.id = meta.id;
      rec.st.config = cfg;
      rec.st.bytes = 0;
      rec.st.shots = 0;
      rec.st.startedAt = Date.now();
      rec.st.recording = true;
      rec.st.starting = false;
      rec.queue = Promise.resolve();
      try { recStartAudio(cfg); } catch (err) { rec.st.note = "audio recording failed to start"; }
      rec.timers.push(setInterval(function () {
        if ((Date.now() - rec.st.startedAt) / 1000 >= cfg.maxDurationSec) recStopLocal("max_duration", true);
        else recNotify();
      }, 1000));
      var shots = opts.shots === undefined ? cfg.shots : !!opts.shots;
      var after = shots ? recStartShots(cfg) : Promise.resolve();
      return after.then(function () { recNotify(); return recState(); });
    });
  }).catch(function () { return fail("network"); });
}

function recStop() {
  return recStopLocal("user", true).then(recState);
}


window.metatrackStudio = {
  play_allowed: play_allowed,
  play: play,
  apply: function (snap) { engine.applyMix(snap); },
  setEpisode: function (id) { engine.setEpisode(id); },
  enabled: function () { return engine.enabled; },
  SCALE_IDS: Object.keys(SCALES),
  EPISODE_IDS: Object.keys(EPISODES),
  failedCount: 0,
  recorder: {start: recStart, stop: recStop, state: recState,
             get onchange() { return rec.onchange; },
             set onchange(fn) { rec.onchange = fn; }}
};
