// What the editors of the vocal tract workspace share: how the shapes are to be kept
// when the anatomy changes (mode, target) and the checks the server made
// (`anatomy_keep`, app_core/shape_keep.py). View state: never in the undo history.
// A check takes from a second ("as it is", VTL's adaptation) to about a minute (fits):
// it is asked once per speaker state, and both editors read the same answer.

import { useSyncExternalStore } from "react";
import { client } from "./store";

export type KeepMode = "as_is" | "vtl" | "similar" | "formants";
export type KeepTarget = "all" | "vowels" | "consonants";
export type Ok = "kept" | "off" | "lost";

export interface Closure { area: number; rel: number; closed: boolean; margin: number }
export interface VowelRow { name: string; before: number[]; after: number[]; ratio?: number; ok: Ok; formants?: boolean }
export interface ConsRow {
  name: string; ok: Ok; before?: Closure; after?: Closure; lips?: [number, number]; lips_fit?: boolean;
  refit_mm?: number; failed?: boolean;
}
export interface KeepResult {
  mode: KeepMode; target: KeepTarget; scale: number; common_ratio: number;
  vowels: VowelRow[]; consonants: ConsRow[]; changed: string[]; edited_shapes: string[];
}
interface Entry { result: KeepResult | null; pending: boolean; error: string | null; started: number }

class AnatomyView {
  mode: KeepMode = "similar";
  target: KeepTarget = "all";
  /** the mode whose result the effect editor shows (after "Check"; else as it is) */
  shown: KeepMode = "as_is";
  version = 0;
  private entries = new Map<string, Entry>();
  private listeners = new Set<() => void>();

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  private changed() { this.version++; this.listeners.forEach((f) => f()); }

  set(p: Partial<Pick<AnatomyView, "mode" | "target" | "shown">>) { Object.assign(this, p); this.changed(); }

  /** The state of the speaker a check depends on: its anatomy and its shapes. */
  static state(speaker: string) {
    return `${client.anatomyRev.get(speaker) ?? 0}:${client.speakerRev.get(speaker) ?? 0}`;
  }

  key(speaker: string, mode: KeepMode, target: KeepTarget) {
    return [speaker, AnatomyView.state(speaker), mode, mode === "as_is" ? "all" : target].join("\0");
  }

  entry(speaker: string, mode: KeepMode, target: KeepTarget): Entry | null {
    return this.entries.get(this.key(speaker, mode, target)) ?? null;
  }

  /** Ask the server, unless asked already for this speaker state. */
  ensure(speaker: string, mode: KeepMode, target: KeepTarget) {
    const k = this.key(speaker, mode, target);
    if (this.entries.has(k)) return;
    const e: Entry = { result: null, pending: true, error: null, started: Date.now() };
    this.entries.set(k, e);
    while (this.entries.size > 24) this.entries.delete(this.entries.keys().next().value!);
    this.changed();
    client.request<KeepResult>("anatomy_keep", { speaker, mode, target: mode === "as_is" ? "all" : target })
      .then((r) => { e.result = r; }, (err: Error) => { e.error = String(err?.message ?? err); })
      .finally(() => { e.pending = false; this.changed(); });
  }
}

export const anatomyView = new AnatomyView();

export function useAnatomyView() {
  useSyncExternalStore(anatomyView.subscribe, () => anatomyView.version);
  return anatomyView;
}
