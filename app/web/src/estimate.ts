// The estimate workspace outside its editors (README: 推定).
//
// - View state (`estimateView.shared`): the chosen source, estimator and target
//   sentence, the time selection, the lane shown. Shared by the windows of this
//   browser like compare.ts; never in the undo history.
// - Data (`estimateData`): what the server measured and proposed, asked for once
//   and kept per window: the estimators (the server's registry), the sources'
//   sounds and features, proposals, checks. Proposals and checks are background
//   jobs: the server says when one is done ("estimate_job").
//
// The screen knows no estimator by name: the list, the "what -> where" line, the
// proposal rows and the check all come from the registry and the proposal.
// An estimator may have its own details editor (DETAILS in Estimate.tsx); the
// others get the generic one.

import { useSyncExternalStore } from "react";
import { client } from "./store";
import type { SoundView } from "./components/Score";

// ---------------------------------------------------------------------------
// Types of the server's answers

export interface EstimatorInfo {
  id: string; label: string; reads: string[]; optional: string[];
  writes: { address: string | null; kind: "static" | "series" | "labels" }[];
  mode: "immediate" | "background"; needs_target: boolean; enabled: boolean; why: string; note: string;
}

export type SourceSpec =
  | { kind: "audio"; path: string; recording: boolean }
  | { kind: "jvs"; speaker: string; set: string; file: string }
  | { kind: "model"; talk: string; sentence: string };

export interface SourceInfo {
  kind: string; key: string; name: string; duration: number; sampling_rate: number; recording: boolean;
  labels: [string, number, number][] | null; truth: boolean; sound: SoundView & { key: string };
}

export interface Segments { names: string[]; t0: number[]; t1: number[]; spread: number[] }

export interface Features {
  step: number;
  f0?: (number | null)[];
  level?: (number | null)[];
  flow?: { h1h2: (number | null)[]; f1: (number | null)[]; unreliable: boolean[] };
}

export interface Row {
  id: string; label: string; doc: string | null; address: string | null;
  kind: "static" | "series" | "labels"; unit: string;
  current: unknown; estimate: unknown; uncertainty: unknown; applicable: boolean; note?: string; depends?: string[];
}

export interface Proposal {
  id: string; estimator: string; label: string; source: Omit<SourceInfo, "sound">;
  source_spec: SourceSpec; target: Target | null; recording: boolean; rows: Row[];
  view: Record<string, any>;
}

export interface Measures {
  f0_rmse_st: number | null; f0_bias_st: number | null; voiced_frames: number; mel_distance_db: number;
  f0_rmse_truth_st?: number | null;
}
export interface Check {
  proposal: string; rows: string[]; before?: Measures; after?: Measures;
  truth?: Record<string, number | null>; sound?: SoundView & { key: string };
}

export interface FlowView {
  t0: number; t1: number; f0: number | null; f1: number | null; unreliable: number;
  flow: (number | null)[]; flow_step: number; spectrum?: { hz: number[]; db: number[] }; h1h2?: number;
}

export interface Target { talk: string; sentence: string }

// ---------------------------------------------------------------------------
// View state

export interface EstimateShared {
  source: SourceSpec | null;
  estimator: string | null;
  target: Target | null;
  /** the proposal row whose values the details show */
  row: string | null;
  time: number;
  range: [number, number] | null;
  jvsSpeaker: string | null;
}

const CHANNEL = "ui.estimate";

function load(): EstimateShared {
  const d: EstimateShared = {
    source: null, estimator: null, target: null, row: null, time: 0, range: null, jvsSpeaker: null,
  };
  try {
    const v = JSON.parse(sessionStorage.getItem(CHANNEL) ?? "null");
    if (v && typeof v.time === "number") return { ...d, ...v };
  } catch { /* ignore */ }
  return d;
}

class EstimateView {
  shared: EstimateShared = load();
  version = 0;
  private listeners = new Set<() => void>();
  private chan: BroadcastChannel | null = null;

  constructor() {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = (this.chan = new BroadcastChannel(CHANNEL));
    ch.onmessage = (e) => {
      const m = e.data as { hello?: boolean; shared?: EstimateShared };
      if (m.hello) { ch.postMessage({ shared: this.shared }); return; }
      if (m.shared) { this.shared = m.shared; this.changed(); }
    };
    ch.postMessage({ hello: true });
  }

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  changed() { this.version++; this.listeners.forEach((f) => f()); }

  set(p: Partial<EstimateShared>) {
    this.shared = { ...this.shared, ...p };
    try { sessionStorage.setItem(CHANNEL, JSON.stringify(this.shared)); } catch { /* ignore */ }
    this.chan?.postMessage({ shared: this.shared });
    this.changed();
  }
}

export const estimateView = new EstimateView();

// ---------------------------------------------------------------------------
// Recordings added by path (per browser; only the paths: the files are read, never copied)

const FILES = "ui.estimate.files";

export function addedFiles(): { path: string; recording: boolean }[] {
  try { return JSON.parse(localStorage.getItem(FILES) ?? "[]"); } catch { return []; }
}
export function setAddedFiles(v: { path: string; recording: boolean }[]) {
  try { localStorage.setItem(FILES, JSON.stringify(v)); } catch { /* ignore */ }
  estimateView.changed();
}

// ---------------------------------------------------------------------------
// Data

export const specKey = (s: SourceSpec) => JSON.stringify(s);
const runKey = (e: string, s: SourceSpec, tg: Target | null) => JSON.stringify([e, s, tg]);

export type Loaded<V> = { status: "loading" } | { status: "done"; value: V } | { status: "error"; error: string };

class EstimateData {
  version = 0;
  estimators: EstimatorInfo[] | null = null;
  jvs: { speakers: string[] } | null | "none" = null;
  utterances = new Map<string, string[]>();
  sources = new Map<string, Loaded<SourceInfo>>();
  features = new Map<string, Loaded<Features>>();
  /** the last proposal per (estimator, source, target) */
  runs = new Map<string, Loaded<Proposal>>();
  checks = new Map<string, Loaded<Check>>();
  flows = new Map<string, Loaded<FlowView>>();
  /** rows ticked per proposal (default: all applicable rows) */
  ticked = new Map<string, Set<string>>();
  applied = new Map<string, { rows: string[]; derived: boolean }>();
  private listeners = new Set<() => void>();
  private jobs = new Map<string, (r: { status: string; result?: any; error?: string }) => void>();

  constructor() {
    client.events.add((ev) => {
      if (ev.type === "estimate_job" && this.jobs.has(ev.job)) void this.finish(ev.job);
    });
  }

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  changed() { this.version++; this.listeners.forEach((f) => f()); }

  private async finish(job: string) {
    const done = this.jobs.get(job);
    if (!done) return;
    this.jobs.delete(job);
    try { done(await client.request("estimate_job", { job })); } catch (e) { done({ status: "error", error: (e as Error).message }); }
  }

  /** A background job: resolves when the server says it is done. */
  private job(kind: string, payload: Record<string, unknown>): Promise<any> {
    return client.request<{ job: string; proposal?: any }>(kind, payload).then((r) => {
      if (!r.job) return r;
      return new Promise((resolve, reject) => {
        this.jobs.set(r.job, (j) => (j.status === "done" ? resolve(j.result) : reject(new Error(j.error))));
        // done before we listened: ask once
        void client.request("estimate_job", { job: r.job }).then((j) => { if (j.status !== "running") void this.finish(r.job); });
      });
    });
  }

  private load<V>(m: Map<string, Loaded<V>>, k: string, make: () => Promise<V>): Loaded<V> {
    if (m.has(k)) return m.get(k)!;
    if (client.status !== "open") return { status: "loading" };  // asked again once connected
    m.set(k, { status: "loading" });
    make().then((value) => m.set(k, { status: "done", value }), (e: Error) => m.set(k, { status: "error", error: e.message }))
      .finally(() => this.changed());
    return m.get(k)!;
  }

  wantEstimators() {
    if (this.estimators || client.status !== "open") return;
    this.estimators = [];
    client.request<{ estimators: EstimatorInfo[] }>("estimators").then((r) => { this.estimators = r.estimators; this.changed(); },
      () => { this.estimators = null; });
  }

  wantJvs() {
    if (this.jvs !== null || client.status !== "open") return;
    this.jvs = { speakers: [] };
    client.request<{ speakers: string[] }>("jvs").then((r) => { this.jvs = { speakers: r.speakers }; this.changed(); },
      () => { this.jvs = "none"; this.changed(); });
  }

  wantUtterances(speaker: string) {
    if (this.utterances.has(speaker) || client.status !== "open") return;
    this.utterances.set(speaker, []);
    client.request<{ utterances: string[] }>("jvs", { speaker })
      .then((r) => { this.utterances.set(speaker, r.utterances); this.changed(); });
  }

  source(s: SourceSpec) {
    return this.load(this.sources, specKey(s), () => client.request<SourceInfo>("estimate_source", { source: s }));
  }

  feature(s: SourceSpec) {
    return this.load(this.features, specKey(s),
      () => client.request<Features>("estimate_features", { source: s, names: ["f0", "level", "flow"] }));
  }

  flow(s: SourceSpec, t0: number, t1: number) {
    return this.load(this.flows, JSON.stringify([s, t0.toFixed(3), t1.toFixed(3)]),
      () => client.request<FlowView>("estimate_flow", { source: s, t0, t1 }));
  }

  run(estimator: string, s: SourceSpec, target: Target | null): Loaded<Proposal> | undefined {
    return this.runs.get(runKey(estimator, s, target));
  }

  start(estimator: string, s: SourceSpec, target: Target | null) {
    const k = runKey(estimator, s, target);
    this.runs.set(k, { status: "loading" });
    this.changed();
    this.job("estimate_run", { estimator, source: s, ...(target ? { target } : {}) })
      .then((r: { proposal: Proposal }) => {
        this.runs.set(k, { status: "done", value: r.proposal });
        this.ticked.set(r.proposal.id, new Set(r.proposal.rows.filter((x) => x.applicable && x.address).map((x) => x.id)));
      }, (e: Error) => this.runs.set(k, { status: "error", error: e.message }))
      .finally(() => this.changed());
  }

  tickedRows(p: Proposal) { return [...(this.ticked.get(p.id) ?? [])]; }
  tick(p: Proposal, row: string, on: boolean) {
    const s = new Set(this.ticked.get(p.id) ?? []);
    if (on) s.add(row); else s.delete(row);
    this.ticked.set(p.id, s);
    this.changed();
  }

  checkKey(p: Proposal) { return JSON.stringify([p.id, this.tickedRows(p).sort()]); }
  check(p: Proposal) { return this.checks.get(this.checkKey(p)); }
  startCheck(p: Proposal) {
    const k = this.checkKey(p);
    this.checks.set(k, { status: "loading" });
    this.changed();
    this.job("estimate_check", { proposal: p.id, rows: this.tickedRows(p) })
      .then((r: Check) => this.checks.set(k, { status: "done", value: r }),
        (e: Error) => this.checks.set(k, { status: "error", error: e.message }))
      .finally(() => this.changed());
  }

  async apply(p: Proposal) {
    const rows = this.tickedRows(p);
    const r = await client.request<{ applied: string[]; docs: string[]; recording_derived: boolean }>(
      "estimate_apply", { proposal: p.id, rows });
    this.applied.set(p.id, { rows: r.applied, derived: r.recording_derived });
    this.changed();
    return r;
  }
}

export const estimateData = new EstimateData();

// ---------------------------------------------------------------------------
// What the editors share

export interface EstimateState {
  v: EstimateShared;
  estimators: EstimatorInfo[];
  est: EstimatorInfo | null;
  source: SourceSpec | null;
  info: Loaded<SourceInfo> | null;
  features: Loaded<Features> | null;
  target: Target | null;
  run: Loaded<Proposal> | null;
  proposal: Proposal | null;
}

/** The target sentence: the chosen one if it is still there, else none. */
function validTarget(tg: Target | null): Target | null {
  const tk = tg && client.project?.talks[tg.talk];
  return tk && tk.sentences[tg.sentence] ? tg : null;
}

export function estimateState(): EstimateState {
  const v = estimateView.shared;
  estimateData.wantEstimators();
  const estimators = estimateData.estimators ?? [];
  const est = estimators.find((e) => e.id === v.estimator) ?? estimators.find((e) => e.enabled) ?? null;
  let source = v.source;
  if (source?.kind === "model" && !validTarget({ talk: source.talk, sentence: source.sentence })) source = null;
  const target = validTarget(v.target);
  const info = source ? estimateData.source(source) : null;
  const features = source ? estimateData.feature(source) : null;
  const run = est && source ? estimateData.run(est.id, source, est.needs_target || target ? target : null) ?? null : null;
  const proposal = run?.status === "done" ? run.value : null;
  return { v, estimators, est, source, info, features, target, run, proposal };
}

export function useEstimate(): EstimateState {
  useSyncExternalStore(estimateView.subscribe, () => estimateView.version);
  useSyncExternalStore(estimateData.subscribe, () => estimateData.version);
  useSyncExternalStore(client.subscribe, () => client.version);
  return estimateState();
}
