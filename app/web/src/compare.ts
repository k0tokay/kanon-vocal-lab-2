// The compare workspace outside its editors: what is chosen (view state, shared
// by the windows of this browser like speak.ts), the sounds and views of each
// condition and sentence (asked of the server one at a time, the chosen sentence
// first, and kept while their inputs are unchanged), and a player that switches
// between conditions without losing its place.
//
// Time: conditions of the same sentence have the same phonemes, maybe of other
// lengths (another speech rate). With "align by phonemes" everything is drawn
// and played on the time of the reference condition (the first one heard),
// each condition mapped onto it segment by segment.

import { useSyncExternalStore } from "react";
import { client, type Compare, type Condition } from "./store";

// ---------------------------------------------------------------------------
// View state

export interface CompareShared {
  compare: string | null;
  sentence: string | null;
  /** the condition ▶ plays (keys 1–9 choose among those heard) */
  cond: string | null;
  /** reference time of the playhead, and a range to play */
  time: number;
  range: [number, number] | null;
  solo: string[];
  mute: string[];
  align: boolean;
  /** play at matched loudness */
  loud: boolean;
}

const CHANNEL = "ui.compare";

function load(): CompareShared {
  const d: CompareShared = {
    compare: null, sentence: null, cond: null, time: 0, range: null, solo: [], mute: [], align: true, loud: true,
  };
  try {
    const v = JSON.parse(sessionStorage.getItem(CHANNEL) ?? "null");
    if (v && typeof v.time === "number") return { ...d, ...v };
  } catch { /* ignore */ }
  return d;
}

class CompareView {
  shared: CompareShared = load();
  version = 0;
  private listeners = new Set<() => void>();
  private chan: BroadcastChannel | null = null;

  constructor() {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = (this.chan = new BroadcastChannel(CHANNEL));
    ch.onmessage = (e) => {
      const m = e.data as { hello?: boolean; shared?: CompareShared };
      if (m.hello) { ch.postMessage({ shared: this.shared }); return; }
      if (m.shared) { this.shared = m.shared; this.changed(); }
    };
    ch.postMessage({ hello: true });
  }

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  changed() { this.version++; this.listeners.forEach((f) => f()); }

  set(p: Partial<CompareShared>) {
    this.shared = { ...this.shared, ...p };
    try { sessionStorage.setItem(CHANNEL, JSON.stringify(this.shared)); } catch { /* ignore */ }
    this.chan?.postMessage({ shared: this.shared });
    this.changed();
  }
}

export const compareView = new CompareView();

// ---------------------------------------------------------------------------
// What the editors share: the compare, the sentence, the conditions heard

export interface CompareState {
  cid: string | null;
  cmp: Compare | null;
  sid: string | null;
  /** conditions heard: the soloed ones, or all but the muted */
  active: Condition[];
  /** the condition ▶ plays */
  cond: Condition | null;
  /** the blind round of this sentence not yet revealed, if any */
  blind: Compare["rounds"][number] | null;
}

export function compareState(): CompareState {
  const v = compareView.shared;
  const cs = client.project?.compares ?? {};
  const cid = v.compare && cs[v.compare] ? v.compare : Object.keys(cs)[0] ?? null;
  const cmp = cid ? cs[cid] : null;
  if (!cmp) return { cid: null, cmp: null, sid: null, active: [], cond: null, blind: null };
  const sid = v.sentence && cmp.sentences.some((s) => s.id === v.sentence) ? v.sentence : cmp.sentences[0]?.id ?? null;
  const ids = cmp.conditions.map((c) => c.id);
  const solo = v.solo.filter((x) => ids.includes(x));
  const active = cmp.conditions.filter((c) => (solo.length ? solo.includes(c.id) : !v.mute.includes(c.id)));
  const blind = cmp.rounds.find((r) => r.sentence === sid && !r.revealed) ?? null;
  const cond = cmp.conditions.find((c) => c.id === v.cond) ?? active[0] ?? cmp.conditions[0] ?? null;
  return { cid, cmp, sid, active, cond, blind };
}

/** Re-render with the view state, the project and the sounds. */
export function useCompare(): CompareState {
  useSyncExternalStore(compareView.subscribe, () => compareView.version);
  useSyncExternalStore(client.subscribe, () => client.version);
  useSyncExternalStore(sounds.subscribe, () => sounds.version);
  useSyncExternalStore(cmpPlayer.subscribe, () => cmpPlayer.version);
  return compareState();
}

/** The conditions in the order they are shown and switched with 1–9: in a blind
 *  round, the round's (shuffled) order; else the listed order. */
export function shownOrder(st: CompareState): Condition[] {
  if (!st.cmp) return [];
  if (st.blind) return st.blind.order.map((id) => st.cmp!.conditions.find((c) => c.id === id)!).filter(Boolean);
  return st.active;
}

/** The name of a condition: its speaker's (the file's name without .speaker), or
 *  an audio-file condition's own. */
export const speakerName = (c: Condition) =>
  c.kind === "audio" ? c.name : c.speaker.split(/[\\/]/).pop()!.replace(/\.speaker$/, "");

/** The open speaker that is this condition's file, if any. */
export function openSpeaker(c: Condition): string | null {
  if (c.kind === "audio") return null;
  const sps = client.project?.speakers ?? {};
  const want = normPath(c.speaker);
  return Object.keys(sps).find((k) => sps[k].path && normPath(sps[k].path!) === want) ?? null;
}

/** An absolute path without "." and ".." (the server's paths may have them). */
function normPath(p: string) {
  const out: string[] = [];
  for (const part of p.split(/[\\/]+/)) {
    if (part === "..") out.pop();
    else if (part !== ".") out.push(part);
  }
  return out.join("/");
}

// ---------------------------------------------------------------------------
// Sounds and views of (condition, sentence)

export interface CmpView {
  error?: string;
  duration: number;
  speaker: string | null;
  name: string;
  segments: { name: string; t0: number; dur: number }[];
  f0: { step: number; voiced: number[]; curve: number[]; source: string };
  measure: { moras: number; rate: number; f0_mean?: number; f0_range?: number; f1_a?: number; f2_i?: number };
}
export interface CmpSound {
  key: string; duration: number; sampling_rate: number;
  envelope: { data: string; count: number; step: number };
  /** decoded, and its loudness (dB RMS of the part with sound) and peak */
  buffer?: AudioBuffer; loud?: number; peak?: number;
}

type Item = { view?: CmpView; sound?: CmpSound; error?: string };

/** What a (condition, sentence) sounds like depends on: the condition, the text, and
 *  the speaker's values when it is open (edits included). */
function inputKey(cid: string, cond: Condition, text: string) {
  const sp = openSpeaker(cond);
  return JSON.stringify([cid, cond, text, sp ? client.speakerRev.get(sp) ?? 0 : 0]);
}

class Sounds {
  version = 0;
  private items = new Map<string, Item>();
  private views: string[] = []; // queued input keys
  private synth: string[] = [];
  private payload = new Map<string, Record<string, string>>();
  private busy = { view: false, synth: false };
  private listeners = new Set<() => void>();
  ctx: AudioContext | null = null;

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  private changed() { this.version++; this.listeners.forEach((f) => f()); }

  private key(cid: string, cond: Condition, sentence: string, text: string) {
    const k = inputKey(cid, cond, text);
    this.payload.set(k, { compare: cid, condition: cond.id, sentence });
    return k;
  }

  get(cid: string, cond: Condition, sentence: string, text: string): Item {
    return this.items.get(this.key(cid, cond, sentence, text)) ?? {};
  }

  /** Ask for views and sounds; `first` goes before what is queued. */
  want(cid: string, pairs: [Condition, string, string][], first = false) {
    if (client.dragging) return; // a drag goes on (in any window): once at its end
    const ks = pairs.map(([c, s, text]) => this.key(cid, c, s, text));
    const add = (q: string[], k: string) => {
      const i = q.indexOf(k);
      if (i >= 0) q.splice(i, 1);
      if (first) q.unshift(k); else q.push(k);
    };
    for (const k of (first ? [...ks].reverse() : ks)) {
      const it = this.items.get(k);
      if (!it?.view && !it?.error) add(this.views, k);
      if (!it?.sound && !it?.error) add(this.synth, k);
    }
    void this.run("view");
    void this.run("synth");
  }

  made(cid: string, cmp: Compare) {
    let n = 0;
    for (const c of cmp.conditions) for (const s of cmp.sentences) if (this.get(cid, c, s.id, s.text).sound) n++;
    return n;
  }
  pending() { return this.synth.length; }

  private async run(which: "view" | "synth") {
    if (this.busy[which]) return;
    this.busy[which] = true;
    const q = which === "view" ? this.views : this.synth;
    try {
      while (q.length) {
        const k = q.shift()!;
        const it = this.items.get(k) ?? {};
        if (which === "view" ? it.view || it.error : it.sound || it.error) continue;
        const p = this.payload.get(k)!;
        if (!this.current(k, p)) continue; // its inputs changed since it was asked for
        try {
          if (which === "view") {
            const v = await client.request<CmpView>("compare_view", p);
            this.set(k, v.error ? { error: v.error } : { view: v });
          } else {
            const s = await client.request<CmpSound>("compare_sound", p);
            await this.decode(s);
            this.set(k, { sound: s });
          }
        } catch (e) {
          if ((e as Error).message === "not connected" || (e as Error).message === "connection closed") break;
          this.set(k, { error: (e as Error).message });
        }
      }
    } finally {
      this.busy[which] = false;
    }
  }

  private current(k: string, p: Record<string, string>) {
    const cmp = client.project?.compares[p.compare];
    const c = cmp?.conditions.find((x) => x.id === p.condition);
    const s = cmp?.sentences.find((x) => x.id === p.sentence);
    return !!c && !!s && inputKey(p.compare, c, s.text) === k;
  }

  private set(k: string, p: Item) {
    this.items.set(k, { ...this.items.get(k), ...p });
    if (this.items.size > 400) this.items.delete(this.items.keys().next().value!);
    this.changed();
  }

  private async decode(s: CmpSound) {
    const ctx = (this.ctx ??= new AudioContext());
    const r = await fetch(`/api/score_wav?key=${s.key}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const buf = await ctx.decodeAudioData(await r.arrayBuffer());
    const x = buf.getChannelData(0);
    // loudness: the mean power of the 20 ms blocks within 30 dB of the loudest one
    const n = Math.max(1, Math.round(buf.sampleRate * 0.02));
    const blocks: number[] = [];
    let peak = 0;
    for (let i = 0; i + n <= x.length; i += n) {
      let e = 0;
      for (let j = i; j < i + n; j++) { e += x[j] * x[j]; peak = Math.max(peak, Math.abs(x[j])); }
      blocks.push(e / n);
    }
    const top = Math.max(...blocks, 1e-12);
    const on = blocks.filter((b) => b > top * 1e-3);
    s.buffer = buf;
    s.peak = peak;
    s.loud = 10 * Math.log10(on.reduce((a, b) => a + b, 0) / Math.max(1, on.length) + 1e-12);
  }
}

export const sounds = new Sounds();

// ---------------------------------------------------------------------------
// Time: each condition mapped onto the reference condition's time

export type Warp = { to: (refT: number) => number; from: (t: number) => number; dur: number };

const identity = (dur: number): Warp => ({ to: (x) => x, from: (x) => x, dur });

/** Piecewise linear through the segment boundaries (the same phonemes in both),
 *  else a plain stretch to the reference's length. */
export function warp(ref: CmpView | undefined, v: CmpView | undefined, align: boolean): Warp {
  if (!v) return identity(ref?.duration ?? 0);
  if (!ref || !align || ref === v) return identity(v.duration);
  const same = ref.segments.length === v.segments.length && ref.segments.every((s, i) => s.name === v.segments[i].name);
  const a = same ? [...ref.segments.map((s) => s.t0), ref.duration] : [0, ref.duration];
  const b = same ? [...v.segments.map((s) => s.t0), v.duration] : [0, v.duration];
  const interp = (xs: number[], ys: number[]) => (x: number) => {
    if (x <= xs[0]) return ys[0] + (x - xs[0]);
    let k = 0;
    while (k < xs.length - 2 && x > xs[k + 1]) k++;
    const d = xs[k + 1] - xs[k];
    return d > 0 ? ys[k] + ((x - xs[k]) / d) * (ys[k + 1] - ys[k]) : ys[k];
  };
  return { to: interp(a, b), from: interp(b, a), dur: ref.duration };
}

// ---------------------------------------------------------------------------
// Playing: one condition at a time; switching keeps the place (reference time)

const TARGET_DB = -24;

export function gainOf(s: CmpSound | undefined, loud: boolean) {
  if (!loud || s?.loud === undefined) return 1;
  let g = Math.pow(10, (TARGET_DB - s.loud) / 20);
  if (s.peak) g = Math.min(g, 0.99 / s.peak);
  return Math.min(Math.max(g, 0.05), 20);
}

class CmpPlayer {
  playing: string | null = null; // the condition heard
  /** reference time of what is heard */
  position = 0;
  version = 0;
  private src: AudioBufferSourceNode | null = null;
  private raf = 0;
  private listeners = new Set<() => void>();
  private end = 0;

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  private changed() { this.version++; this.listeners.forEach((f) => f()); }

  /** Play `cond`'s sound from reference time `from` to `to` (both mapped with `w`). */
  async play(cond: string, s: CmpSound, w: Warp, from: number, to: number | null, gain: number) {
    const ctx = (sounds.ctx ??= new AudioContext());
    if (ctx.state === "suspended") await ctx.resume();
    if (!s.buffer) return;
    this.halt();
    const a = Math.min(Math.max(0, w.to(from)), s.buffer.duration);
    const b = Math.min(to === null ? s.buffer.duration : w.to(to), s.buffer.duration);
    const src = ctx.createBufferSource();
    src.buffer = s.buffer;
    const g = ctx.createGain();
    g.gain.value = gain;
    src.connect(g).connect(ctx.destination);
    src.onended = () => { if (this.src === src) this.stop(); };
    this.src = src;
    this.playing = cond;
    this.end = to ?? w.dur;
    const started = ctx.currentTime - a;
    src.start(0, a, Math.max(0.01, b - a));
    const tick = () => {
      if (this.src !== src) return;
      this.position = Math.min(w.from(ctx.currentTime - started), this.end);
      this.changed();
      this.raf = requestAnimationFrame(tick);
    };
    this.position = from;
    this.changed();
    this.raf = requestAnimationFrame(tick);
  }

  private halt() {
    cancelAnimationFrame(this.raf);
    const src = this.src;
    this.src = null;
    if (src) { try { src.stop(); } catch { /* ended */ } }
  }

  stop() {
    this.halt();
    if (this.playing !== null) {
      compareView.set({ time: this.position });
      this.playing = null;
      this.changed();
    }
  }

  /** where a switch goes on from, and to */
  span() { return { at: this.position, end: this.end }; }
}

export const cmpPlayer = new CmpPlayer();
(window as unknown as { __cmp: unknown }).__cmp = { sounds, cmpPlayer, compareView };

// ---------------------------------------------------------------------------
// Commands shared by the editors, the status bar and the keys

/** The view and sound of a condition on the chosen sentence. */
export function itemOf(st: CompareState, c: Condition) {
  const s = st.cmp?.sentences.find((x) => x.id === st.sid);
  return st.cid && s ? sounds.get(st.cid, c, s.id, s.text) : {};
}

/** The reference condition's view: the first one shown. */
export function refView(st: CompareState): CmpView | undefined {
  const c = shownOrder(st)[0] ?? st.cond;
  return c ? itemOf(st, c).view : undefined;
}

/** Play a condition from the playhead (or on from where the one heard is, when one
 *  is playing: a switch). False when its sound is not made yet (it is asked for first). */
export async function playCondition(id: string): Promise<boolean> {
  const st = compareState();
  const c = st.cmp?.conditions.find((x) => x.id === id);
  const sent = st.cmp?.sentences.find((x) => x.id === st.sid);
  if (!st.cid || !c || !sent) return false;
  compareView.set({ cond: id });
  const it = itemOf(st, c);
  if (!it.sound?.buffer) {
    sounds.want(st.cid, [[c, sent.id, sent.text]], true);
    return false;
  }
  const w = warp(refView(st), it.view, compareView.shared.align);
  const r = compareView.shared.range;
  let from: number, to: number | null;
  if (cmpPlayer.playing) ({ at: from, end: to } = cmpPlayer.span());
  else {
    from = r ? r[0] : compareView.shared.time;
    to = r ? r[1] : null;
    if (from >= (to ?? w.dur) - 0.01) from = r ? r[0] : 0;
  }
  await cmpPlayer.play(id, it.sound, w, from, to, gainOf(it.sound, compareView.shared.loud));
  return true;
}

export function togglePlay(): Promise<boolean> | void {
  if (cmpPlayer.playing) { cmpPlayer.stop(); return; }
  const st = compareState();
  if (st.cond) return playCondition(st.cond.id);
}

/** Key 1–9: the n-th condition shown; while playing, the switch keeps the place. */
export function switchTo(n: number) {
  const c = shownOrder(compareState())[n];
  if (!c) return;
  if (cmpPlayer.playing) void playCondition(c.id);
  else compareView.set({ cond: c.id });
}
