"use client";

export type SoundKind = "toggle" | "step" | "commit" | "approve";

const SOUND_STORAGE_KEY = "sir-asmr-sound";

let audioCtx: AudioContext | null = null;
let noiseBuffer: AudioBuffer | null = null;

function getContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctx) return null;
  if (!audioCtx) {
    try {
      audioCtx = new Ctx();
    } catch {
      return null;
    }
  }
  if (audioCtx.state === "suspended") {
    void audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

function getNoiseBuffer(ctx: AudioContext): AudioBuffer {
  if (noiseBuffer && noiseBuffer.sampleRate === ctx.sampleRate) return noiseBuffer;
  const len = Math.floor(ctx.sampleRate * 0.045);
  const buf = ctx.createBuffer(1, len, ctx.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < len; i++) {
    // Exponentially damped white noise gives a soft ceramic switch transient
    data[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.24));
  }
  noiseBuffer = buf;
  return buf;
}

export function loadSoundEnabled(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const raw = window.localStorage.getItem(SOUND_STORAGE_KEY);
    if (raw === "off") return false;
    return true;
  } catch {
    return true;
  }
}

export function saveSoundEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(SOUND_STORAGE_KEY, enabled ? "on" : "off");
  } catch {
    // Ignore storage errors (private mode, restricted iframes)
  }
}

export function unlockAudio(): void {
  getContext();
}

function playFilteredTick(
  ctx: AudioContext,
  startAt: number,
  filterFreq: number,
  q: number,
  gainPeak: number,
  duration: number
): void {
  const src = ctx.createBufferSource();
  src.buffer = getNoiseBuffer(ctx);

  const filter = ctx.createBiquadFilter();
  filter.type = "bandpass";
  filter.frequency.setValueAtTime(filterFreq, startAt);
  filter.Q.setValueAtTime(q, startAt);

  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, startAt);
  gain.gain.linearRampToValueAtTime(gainPeak, startAt + 0.0025);
  gain.gain.exponentialRampToValueAtTime(0.0001, startAt + duration);

  src.connect(filter);
  filter.connect(gain);
  gain.connect(ctx.destination);

  src.start(startAt);
  src.stop(startAt + duration + 0.005);
}

function playSoftTone(
  ctx: AudioContext,
  startAt: number,
  freqStart: number,
  freqEnd: number,
  gainPeak: number,
  duration: number
): void {
  const osc = ctx.createOscillator();
  osc.type = "triangle";
  osc.frequency.setValueAtTime(freqStart, startAt);
  osc.frequency.exponentialRampToValueAtTime(freqEnd, startAt + duration);

  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, startAt);
  gain.gain.linearRampToValueAtTime(gainPeak, startAt + 0.004);
  gain.gain.exponentialRampToValueAtTime(0.0001, startAt + duration);

  osc.connect(gain);
  gain.connect(ctx.destination);

  osc.start(startAt);
  osc.stop(startAt + duration + 0.01);
}

/**
 * Plays a subtle, tactile phone-switch / soft mechanical tick on deliberate user actions.
 * Always safe no-op when muted or unsupported.
 */
export function playUiSound(kind: SoundKind, enabled: boolean, forcePlay = false): void {
  if (!enabled && !forcePlay) return;
  const ctx = getContext();
  if (!ctx || ctx.state === "closed") return;

  const t = ctx.currentTime + 0.002;
  try {
    if (kind === "toggle") {
      // Soft rocker switch: brief damped click + subtle lower body thud
      playFilteredTick(ctx, t, 2100, 2.4, 0.055, 0.022);
      playSoftTone(ctx, t, 260, 140, 0.028, 0.026);
      playFilteredTick(ctx, t + 0.036, 1550, 2.0, 0.025, 0.018);
    } else if (kind === "step") {
      // Delicate ceramic tick
      playFilteredTick(ctx, t, 2650, 3.0, 0.042, 0.018);
      playSoftTone(ctx, t, 420, 290, 0.016, 0.02);
    } else if (kind === "commit") {
      // Warm tactile mechanical press
      playFilteredTick(ctx, t, 1850, 2.2, 0.058, 0.024);
      playSoftTone(ctx, t, 310, 210, 0.032, 0.038);
    } else if (kind === "approve") {
      // Subtle muted two-note wooden confirmation
      playFilteredTick(ctx, t, 2200, 2.8, 0.036, 0.018);
      playSoftTone(ctx, t, 523.25, 523.25, 0.028, 0.085);
      playSoftTone(ctx, t + 0.068, 659.25, 659.25, 0.026, 0.12);
    }
  } catch {
    // Never interrupt UI interactions if audio fails
  }
}
