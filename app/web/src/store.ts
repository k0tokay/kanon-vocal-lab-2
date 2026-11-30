// The screen's copy of the server's data. The server holds the data; this
// file only mirrors it: it applies the change events the server broadcasts
// and sends requests (operations, undo, computations) over the WebSocket.

import { useSyncExternalStore } from "react";

export type Address = (string | number)[];

export interface TractParamInfo { index: number; name: string; min: number; max: number; neutral: number }
export interface GlottisParamInfo {
  index: number; name: string; abbr: string; unit: string; min: number; max: number; default: number;
}
export interface GlottisModel {
  type: string; selected: boolean;
  static: (GlottisParamInfo & { value: number })[];
  control: GlottisParamInfo[];
  shapes: Record<string, number[]>;
}
export interface Speaker {
  path: string | null;
  /** the <anatomy> element as a tree (not kept up to date in place: `anatomyRev` counts its changes) */
  anatomy: unknown;
  tract: { params: TractParamInfo[]; shapes: Record<string, number[]> };
  glottis: { selected: string; models: GlottisModel[] };
  modified: boolean;
  edited: { address: Address; saved: unknown }[];
  /** status marks other than "todo"; what: ["tract_shape", shape] | ["glottis_shape", model, shape] | ["glottis_model", model] */
  status: { what: Address; level: Level }[];
}
/** How far a shape or a glottis model is worked out: 未整備 / 調整中 / 整備済み. */
export type Level = "todo" | "wip" | "done";
export const LEVELS: Level[] = ["todo", "wip", "done"];
export interface HistoryState {
  can_undo: boolean; can_redo: boolean; undo_label: string | null; redo_label: string | null; open: string | null;
}
/** A gesture: [value, slope, duration_s, time_constant_s, neutral (0 | 1)]. The value is a
 *  shape name, or a number written as text ("0.040000") in the number sequences. */
export type Gesture = [string, number, number, number, number];
export interface SequenceInfo {
  type: string; unit: string; nominal: boolean; min: number; max: number;
  min_slope: number; max_slope: number; min_tau: number; max_tau: number;
}
/** A gestural score (`.ges`): eight sequences of gestures, each one after another. */
export interface Score {
  path: string | null;
  duration: number;
  sequences: { type: string; gestures: Gesture[] }[];
  info: SequenceInfo[];
  modified: boolean;
  edited: { address: Address; saved: unknown }[];
  /** [talk, sentence] when the score was opened from a sentence (its edits go back to it) */
  link: [string, string] | null;
}
export interface TalkSettings {
  rules: string; f0: "learned" | "rule"; rate: number; mean: number | null; range: number;
  devoice: "keep" | "drop"; palatal_i: boolean;
}
/** An articulation edit kept with a sentence, anchored to segments: [index, name, fraction]. */
export interface Override { seq: string; segs: string[]; start: [number, string, number]; gestures: unknown[][] }
/** A sentence's input: the text and the edits (differences from what is generated). */
export interface Sentence {
  id: string; text: string; speaker: string | null; settings: TalkSettings;
  accent: { sig: string; phrases: [number, number][] } | null;
  lengths: Record<string, number>; pitch: Record<string, number>; overrides: Override[];
}
/** Sentences to speak (`.talk.json`). */
export interface Talk { path: string | null; order: string[]; sentences: Record<string, Sentence>; modified: boolean }
/** A condition of a compare: a speaker file and generation settings. */
/** What a compare compares: a speaker file spoken with settings, or an audio file
 *  per sentence (played and measured, never synthesized). */
export type Condition = SpeakerCondition | AudioCondition;
export interface SpeakerCondition {
  id: string; kind?: undefined; speaker: string;
  settings: { rules: string; f0: "learned" | "rule"; rate: number; mean: number | null; range: number };
}
export interface AudioCondition { id: string; kind: "audio"; name: string; files: Record<string, string> }
export interface RefSentence { id: string; group: "read" | "talk"; text: string }
/** A blind round: the conditions of one sentence in a shuffled order, scored 1–5. */
export interface Round {
  id: string; sentence: string; order: string[]; scores: Record<string, number>;
  comments: Record<string, string>; revealed: boolean; time: string;
}
/** Conditions heard side by side on a reference set (`.compare.json`). */
export interface Compare {
  path: string | null; sentences: RefSentence[]; conditions: Condition[]; rounds: Round[]; modified: boolean;
}
export interface Project {
  speakers: Record<string, Speaker>; scores: Record<string, Score>; talks: Record<string, Talk>;
  compares: Record<string, Compare>; history: HistoryState;
  /** documents that received values from the user's own recordings (id -> from what):
   *  their files are not overwritten; they are saved under a new name */
  derived?: Record<string, string>;
}

export type SaveResult = { ok: true; path: string } | { ok: false; reason: "protected" | "versioned" | "exists" | "derived"; path: string };

interface Change { speaker: string; address: Address; value: unknown; edited: boolean; saved: unknown }

type Status = "connecting" | "open" | "closed";

const key = (speaker: string, address: Address) => speaker + "\u0000" + JSON.stringify(address);

class Client {
  project: Project | null = null;
  app = "";
  status: Status = "connecting";
  /** speaker+address -> value at the last save, for values that differ from it */
  edited = new Map<string, unknown>();
  version = 0;
  errors = new Set<(message: string) => void>();
  /** Listeners of the server's events other than changes (e.g. "estimate_job"). */
  events = new Set<(event: any) => void>();

  private ws: WebSocket | null = null;
  private nextId = 1;
  private pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
  private listeners = new Set<() => void>();

  connect() {
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    this.ws = ws;
    ws.onopen = () => this.setStatus("open");
    ws.onmessage = (m) => this.receive(JSON.parse(m.data));
    ws.onclose = () => {
      this.setStatus("closed");
      for (const p of this.pending.values()) p.reject(new Error("connection closed"));
      this.pending.clear();
      setTimeout(() => this.connect(), 1000);
    };
  }

  private setStatus(s: Status) { this.status = s; this.changed(); }

  private changed() {
    this.version++;
    this.listeners.forEach((f) => f());
  }

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };

  private receive(msg: any) {
    if (msg.type === "reply") {
      const p = this.pending.get(msg.id);
      this.pending.delete(msg.id);
      if (!p) return;
      if ("error" in msg) p.reject(new Error(msg.error));
      else p.resolve(msg.result);
      return;
    }
    if (msg.type === "hello") {
      this.app = msg.app;
      this.setProject(msg.project);
      return;
    }
    if (msg.history && this.project) this.project.history = msg.history;
    if (msg.type === "derived" && this.project) (this.project.derived ??= {})[msg.doc] = msg.from;
    if (msg.type && msg.type !== "changed") this.events.forEach((f) => f(msg));
    // a drag goes on (in any window) while the history has an open step
    if (msg.history?.open && msg.type === "changed")
      for (const c of msg.changes as Change[]) this.dragDocs.add(c.speaker);
    else if (msg.history && !msg.history.open) this.dragDocs.clear();
    if (msg.type === "changed") {
      let needFull = false;
      for (const c of msg.changes as Change[]) needFull = !this.apply(c) || needFull;
      if (needFull) { void this.refresh(); return; }
    } else if (["speaker_saved", "speaker_opened", "score_saved", "score_opened", "talk_saved", "talk_opened",
      "compare_saved", "compare_opened"].includes(msg.type)) {
      void this.refresh();
      return;
    }
    this.changed();
  }

  private setProject(p: Project) {
    this.project = p;
    p.scores ??= {};
    p.talks ??= {};
    p.compares ??= {};
    // a speaker's revision changes only when its values do (a reload after a save keeps them)
    for (const [id, sp] of Object.entries(p.speakers)) {
      const sig = JSON.stringify([sp.tract, sp.glottis]);
      if (this.speakerSig.get(id) !== sig) {
        this.speakerSig.set(id, sig);
        this.speakerRev.set(id, (this.speakerRev.get(id) ?? 0) + 1);
      }
    }
    for (const [id, sp] of Object.entries(p.speakers)) {
      const sig = JSON.stringify([sp.anatomy, sp.tract.params]);
      if (this.anatomySig.get(id) !== sig) {
        this.anatomySig.set(id, sig);
        this.anatomyRev.set(id, (this.anatomyRev.get(id) ?? 0) + 1);
      }
    }
    for (const id of Object.keys(p.talks)) this.talkRev.set(id, (this.talkRev.get(id) ?? 0) + 1);
    this.edited.clear();
    for (const [sid, d] of [...Object.entries(p.speakers), ...Object.entries(p.scores)])
      for (const e of d.edited) this.edited.set(key(sid, e.address), e.saved);
    for (const id of Object.keys(p.scores)) this.scoreRev.set(id, (this.scoreRev.get(id) ?? 0) + 1);
    this.changed();
  }

  /** A number that changes whenever the score `id` changes (for requests that depend on it). */
  scoreRev = new Map<string, number>();
  /** The same for talks; and for each sentence ("talk\0sentence"). */
  talkRev = new Map<string, number>();
  sentenceRev = new Map<string, number>();
  /** The same for a speaker's anatomy (and the ranges of its parameters): VTL results
   *  for a shape depend on it. */
  anatomyRev = new Map<string, number>();
  private anatomySig = new Map<string, string>();
  /** The same for speakers (an edit changes how a compare's condition sounds). */
  speakerRev = new Map<string, number>();
  private speakerSig = new Map<string, string>();

  async refresh() { this.setProject(await this.request("project")); }

  /** Apply one change in place. False if this kind of address needs a full reload. */
  private apply(c: Change): boolean {
    const cmp = this.project?.compares[c.speaker];
    if (cmp) {
      const k = c.address[0];
      if (k !== "sentences" && k !== "conditions" && k !== "rounds") return false;
      (cmp as unknown as Record<string, unknown>)[k] = c.value;
      cmp.modified = true;
      return true;
    }
    const tk = this.project?.talks[c.speaker];
    if (tk) {
      const bump = (m: Map<string, number>, k: string) => m.set(k, (m.get(k) ?? 0) + 1);
      tk.modified = true;
      if (c.address[0] === "order") tk.order = c.value as string[];
      else if (c.address[0] === "sentence") {
        const sid = c.address[1] as string;
        if (c.value == null) delete tk.sentences[sid];
        else tk.sentences[sid] = c.value as Sentence;
        bump(this.sentenceRev, c.speaker + "\u0000" + sid);
      } else return false;
      bump(this.talkRev, c.speaker);
      return true;
    }
    const sc = this.project?.scores[c.speaker];
    if (sc) {
      const k = key(c.speaker, c.address);
      if (c.edited) this.edited.set(k, c.saved); else this.edited.delete(k);
      const seq = sc.sequences.find((q) => q.type === c.address[1]);
      if (c.address[0] !== "sequence" || !seq) return false;
      seq.gestures = c.value as Gesture[];
      sc.duration = Math.max(...sc.sequences.map((q) => q.gestures.reduce((a, g) => a + g[2], 0)));
      this.scoreRev.set(c.speaker, (this.scoreRev.get(c.speaker) ?? 0) + 1);
      return true;
    }
    const sp = this.project?.speakers[c.speaker];
    if (!sp) return false;
    this.speakerRev.set(c.speaker, (this.speakerRev.get(c.speaker) ?? 0) + 1);
    this.speakerSig.delete(c.speaker); // changed in place: the next reload compares afresh
    const k = key(c.speaker, c.address);
    if (c.edited) this.edited.set(k, c.saved); else this.edited.delete(k);
    const [kind] = c.address;
    if (kind === "tract_shape") {
      const [, shape, param] = c.address;
      const i = sp.tract.params.findIndex((p) => p.name === param);
      const values = sp.tract.shapes[shape as string];
      if (i < 0 || !values) return false;
      values[i] = c.value as number;
      return true;
    }
    if (kind === "anatomy") {
      this.anatomyRev.set(c.speaker, (this.anatomyRev.get(c.speaker) ?? 0) + 1);
      return true;
    }
    if (kind === "tract_param") {
      const [, name, field] = c.address;
      const p = sp.tract.params.find((q) => q.name === name) as unknown as Record<string, number> | undefined;
      if (!p || !(field as string in p)) return false;
      p[field as string] = c.value as number;
      this.anatomyRev.set(c.speaker, (this.anatomyRev.get(c.speaker) ?? 0) + 1);
      return true;
    }
    if (kind === "status") {
      const what = JSON.stringify(c.address.slice(1));
      sp.status = sp.status.filter((e) => JSON.stringify(e.what) !== what);
      if (c.value !== "todo") sp.status.push({ what: c.address.slice(1), level: c.value as Level });
      return true;
    }
    if (kind === "glottis_selected") {
      sp.glottis.selected = c.value as string;
      for (const m of sp.glottis.models) m.selected = m.type === c.value;
      return true;
    }
    if (kind === "glottis_static") {
      const [, model, abbr] = c.address;
      const p = sp.glottis.models.find((m) => m.type === model)?.static.find((q) => q.abbr === abbr);
      if (!p) return false;
      p.value = c.value as number;
      return true;
    }
    if (kind === "glottis_shape") {
      const [, model, shape, index] = c.address;
      const values = sp.glottis.models.find((m) => m.type === model)?.shapes[shape as string];
      if (!values) return false;
      values[index as number] = c.value as number;
      return true;
    }
    return false;
  }

  statusOf(speaker: string, what: Address): Level {
    const w = JSON.stringify(what);
    return this.project?.speakers[speaker]?.status.find((e) => JSON.stringify(e.what) === w)?.level ?? "todo";
  }

  isEdited(speaker: string, address: Address) { return this.edited.has(key(speaker, address)); }
  savedValue(speaker: string, address: Address) { return this.edited.get(key(speaker, address)); }
  editedCount() { return this.edited.size; }
  editedAddresses(speaker: string): Address[] {
    const p = speaker + "\u0000";
    return [...this.edited.keys()].filter((k) => k.startsWith(p)).map((k) => JSON.parse(k.slice(p.length)));
  }

  request<R = any>(kind: string, payload: Record<string, unknown> = {}): Promise<R> {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error("not connected"));
    const id = this.nextId++;
    return new Promise<R>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, kind, ...payload }));
    });
  }

  /** Run an operation; errors are reported to `errors` listeners. */
  op(op: string, args: Record<string, unknown>, drag?: string) {
    if (drag && !this.drags.has(drag)) { this.drags.add(drag); this.changed(); }
    return this.request("op", { op, args, ...(drag ? { drag } : {}) }).catch((e) => this.report(e));
  }
  endDrag(drag: string) {
    return this.request("drag_end", { drag }).catch((e) => this.report(e))
      .finally(() => { if (this.drags.delete(drag)) this.changed(); });
  }
  /** Drags of this window still going on (a slider, a boundary, a point): work that each
   *  move would start again, such as a synthesis, waits for their end. */
  drags = new Set<string>();
  /** Documents (speakers, scores, talks) a drag in any window is changing now: the server's
   *  history has an open step. Cleared when the step closes (the drag's end). */
  dragDocs = new Set<string>();
  /** A drag goes on, in this window or another: a synthesis waits for its end. */
  get dragging() { return this.drags.size > 0 || this.dragDocs.size > 0; }
  /** A drag is changing a speaker's values: what is computed from a score with that
   *  speaker (sound, curves, the tract at the playhead) waits for its end. */
  speakerDragging(speaker?: string | null) {
    const sps = this.project?.speakers ?? {};
    return speaker ? this.dragDocs.has(speaker) : [...this.dragDocs].some((d) => d in sps);
  }
  undo() { return this.request("undo").catch((e) => this.report(e)); }
  redo() { return this.request("redo").catch((e) => this.report(e)); }

  sentenceVersion(talk: string, sentence: string) { return this.sentenceRev.get(talk + "\u0000" + sentence) ?? 0; }

  /** Save a speaker, the score or a talk `doc` (to its own file, or to `path`). Refusals come back as a result. */
  save(doc: string, path?: string, overwrite = false) {
    return this.request<SaveResult>("save", { speaker: doc, ...(path ? { path } : {}), overwrite });
  }

  /** Open a gestural score in place of the open one (`discard`: drop its unsaved changes). */
  openScore(path: string, discard = false) {
    return this.request<string>("open_score", { path, discard });
  }

  report(e: Error) { this.errors.forEach((f) => f(e.message)); }
}

export const client = new Client();
client.connect();

/** Re-render on every change of the mirrored data. */
export function useClient(): Client {
  useSyncExternalStore(client.subscribe, () => client.version);
  return client;
}
