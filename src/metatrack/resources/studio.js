"use strict";

function play_allowed(reducedMotion, gestured) {
  return !reducedMotion && gestured;
}

var SCALE_IDS = [
  "major", "minor", "dorian", "lydian", "mixolydian", "harmonic_minor",
  "pentatonic_major", "pentatonic_minor", "hirajoshi", "in_sen", "yo", "gong",
  "pelog", "hijaz", "maqam_bayati", "maqam_rast", "double_harmonic",
  "hungarian_minor", "enigmatic", "prometheus", "whole_tone", "octatonic"
];

var EPISODE_IDS = [
  "magnetosphere", "glass_minimal", "asmr_bubbles", "tron_1977", "zen_garden", "desert_oud"
];

var lastFailed = 0;

function play(reducedMotion) {
  if (!play_allowed(reducedMotion, true)) return;
  var Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return;
  var ctx = new Ctx();
  var osc = ctx.createOscillator();
  var gain = ctx.createGain();
  gain.gain.value = 0.04;
  osc.frequency.value = 220;
  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start();
  osc.stop(ctx.currentTime + 0.18);
  var failed = window.metatrackStudio && window.metatrackStudio.failedCount;
  if (typeof failed === "number" && failed > lastFailed) {
    lastFailed = failed;
  }
}

window.metatrackStudio = {
  play_allowed: play_allowed,
  play: play,
  SCALE_IDS: SCALE_IDS,
  EPISODE_IDS: EPISODE_IDS,
  failedCount: 0
};
