// What the editors of the speak workspace share: the talk and sentence being
// edited, the selected phoneme, the playhead and a time range to play. View
// state: never in the undo history, never saved with the talk. It follows
// across the windows of this browser (BroadcastChannel), like articulation.ts.

import { useSyncExternalStore } from "react";

export interface SpeakShared {
  talk: string | null;
  sentence: string | null;
  sel: number | null; // segment index
  time: number;
  range: [number, number] | null;
  /** a drag of a sentence edit is going on: the sound waits for its end */
  dragging: boolean;
}

const CHANNEL = "ui.speak";

function load(): SpeakShared {
  const d: SpeakShared = { talk: null, sentence: null, sel: null, time: 0, range: null, dragging: false };
  try {
    const v = JSON.parse(sessionStorage.getItem(CHANNEL) ?? "null");
    if (v && typeof v.time === "number") return { ...d, ...v, dragging: false };
  } catch { /* ignore */ }
  return d;
}

type Message = { hello?: boolean; shared?: SpeakShared; go?: string };

class SpeakView {
  shared: SpeakShared = load();
  version = 0;
  private listeners = new Set<() => void>();
  private goers = new Set<(workspace: string) => void>();
  private chan: BroadcastChannel | null = null;

  constructor() {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = (this.chan = new BroadcastChannel(CHANNEL));
    ch.onmessage = (e) => {
      const m = e.data as Message;
      if (m.hello) { ch.postMessage({ shared: this.shared }); return; }
      if (m.shared) { this.shared = m.shared; this.changed(); }
      if (m.go) this.goers.forEach((f) => f(m.go!));
    };
    ch.postMessage({ hello: true });
  }

  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
  private changed() { this.version++; this.listeners.forEach((f) => f()); }

  set(p: Partial<SpeakShared>) {
    this.shared = { ...this.shared, ...p };
    try { sessionStorage.setItem(CHANNEL, JSON.stringify(this.shared)); } catch { /* ignore */ }
    this.chan?.postMessage({ shared: this.shared });
    this.changed();
  }

  /** Ask the main window (this one, and the others) to show a workspace. */
  go(workspace: string) {
    this.goers.forEach((f) => f(workspace));
    this.chan?.postMessage({ go: workspace });
  }
  onGo(f: (workspace: string) => void) { this.goers.add(f); return () => { this.goers.delete(f); }; }
}

export const speakView = new SpeakView();

export function useSpeakView(): SpeakView {
  useSyncExternalStore(speakView.subscribe, () => speakView.version);
  return speakView;
}

// ---------------------------------------------------------------------------
// Kana for the moras (OpenJTalk's consonant and vowel)

const ROWS: Record<string, string[]> = {
  "": ["ア", "イ", "ウ", "エ", "オ"], k: ["カ", "キ", "ク", "ケ", "コ"], g: ["ガ", "ギ", "グ", "ゲ", "ゴ"],
  s: ["サ", "スィ", "ス", "セ", "ソ"], z: ["ザ", "ズィ", "ズ", "ゼ", "ゾ"], t: ["タ", "ティ", "トゥ", "テ", "ト"],
  d: ["ダ", "ディ", "ドゥ", "デ", "ド"], n: ["ナ", "ニ", "ヌ", "ネ", "ノ"], h: ["ハ", "ヒ", "フ", "ヘ", "ホ"],
  b: ["バ", "ビ", "ブ", "ベ", "ボ"], p: ["パ", "ピ", "プ", "ペ", "ポ"], m: ["マ", "ミ", "ム", "メ", "モ"],
  y: ["ヤ", "イ", "ユ", "イェ", "ヨ"], r: ["ラ", "リ", "ル", "レ", "ロ"], w: ["ワ", "ウィ", "ウ", "ウェ", "ヲ"],
  f: ["ファ", "フィ", "フ", "フェ", "フォ"], v: ["ヴァ", "ヴィ", "ヴ", "ヴェ", "ヴォ"],
  ts: ["ツァ", "ツィ", "ツ", "ツェ", "ツォ"], ch: ["チャ", "チ", "チュ", "チェ", "チョ"],
  j: ["ジャ", "ジ", "ジュ", "ジェ", "ジョ"], sh: ["シャ", "シ", "シュ", "シェ", "ショ"],
  ky: ["キャ", "キ", "キュ", "キェ", "キョ"], gy: ["ギャ", "ギ", "ギュ", "ギェ", "ギョ"],
  ny: ["ニャ", "ニ", "ニュ", "ニェ", "ニョ"], hy: ["ヒャ", "ヒ", "ヒュ", "ヒェ", "ヒョ"],
  my: ["ミャ", "ミ", "ミュ", "ミェ", "ミョ"], ry: ["リャ", "リ", "リュ", "リェ", "リョ"],
  by: ["ビャ", "ビ", "ビュ", "ビェ", "ビョ"], py: ["ピャ", "ピ", "ピュ", "ピェ", "ピョ"],
  dy: ["デャ", "ディ", "デュ", "デェ", "デョ"], ty: ["テャ", "ティ", "テュ", "テェ", "テョ"],
};

/** The kana of a mora; a vowel alone after the same vowel is a long vowel (ー). */
export function kana(c: string, v: string, prevV: string | null): string {
  if (v === "N") return "ン";
  if (v === "cl") return "ッ";
  const lv = v.toLowerCase(), i = "aiueo".indexOf(lv);
  if (!c && prevV && prevV.toLowerCase() === lv) return "ー";
  return ROWS[c]?.[i] ?? c + lv;
}

/** The rule sets of the generation settings (speak.RULES), newest first: [value, i18n key]. */
export const RULE_SETS: [string, string][] = [["ja-1.2.0", "speak.rules_120"], ["ja-1.1.4", "speak.rules_114"]];
export const DEFAULT_RULES = "ja-1.2.0";
