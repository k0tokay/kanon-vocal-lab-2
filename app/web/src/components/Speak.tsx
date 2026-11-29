// Editors of the speak workspace: the list of sentences, the chosen sentence
// (accent phrases, phoneme lengths and pitch on one time line), how it is
// generated, and the layers it is made in.
//
// The server makes everything from the sentence's input (speak.py); the
// screen only shows the intermediate layer it sends (talk_view) and sends
// edits as operations (talk.*), so each can be undone and a drag is one step.

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useHeld, useLatestFresh } from "../compute";
import type { T } from "../i18n";
import { player, usePlayer } from "../player";
import { kana, speakView, useSpeakView } from "../speak";
import { articulation } from "../articulation";
import { client, useClient, type GlottisSettings, type Sentence, type Talk } from "../store";
import { ValueRow } from "./Params";
import { useSize } from "./plots";
import type { SoundView } from "./Score";

// ---------------------------------------------------------------------------
// Data

export interface TalkView {
  error?: string;
  duration: number;
  moras: { c: string; v: string; phrase: number; breath: number; t0: number; t1: number }[];
  pauses: { kind: string; t0: number; t1: number }[];
  breaths: number[];
  phrases: { start: number; type: number; orig: number | null }[];
  segments: { name: string; t0: number; dur: number; tag: string }[];
  f0: {
    source: "learned" | "rule"; why: string; step: number; voiced: number[];
    curve: number[]; base: number[]; rule: number[];
    points: { mora: number; t: number; hz: number; base: number }[];
  };
  edited: { accent: boolean; lengths: number[]; pitch: number[] };
  overrides: {
    count: number; applied: number[]; detached: number[];
    items: { seq: string; start: [number, string, number]; end: [number, string, number]; values: string[] }[];
  };
  model: string;
}

/** The talk and the sentence being edited (the first talk, the chosen sentence or the first). */
export function useTalk(): { tid: string | null; talk: Talk | null; sid: string | null; sentence: Sentence | null } {
  const c = useClient();
  const v = useSpeakView();
  const talks = c.project?.talks ?? {};
  const tid = v.shared.talk && talks[v.shared.talk] ? v.shared.talk : Object.keys(talks)[0] ?? null;
  const talk = tid ? talks[tid] : null;
  const sid = talk && v.shared.sentence && talk.sentences[v.shared.sentence] ? v.shared.sentence : talk?.order[0] ?? null;
  return { tid, talk, sid, sentence: talk && sid ? talk.sentences[sid] : null };
}

/** A request about a sentence depends on it and on the speakers (any change: the server caches). */
function deps(tid: string | null, sid: string | null) {
  return tid && sid ? { talk: tid, sentence: sid, rev: client.version } : null;
}

export function useTalkView(): [TalkView | null, boolean] {
  const { tid, sid } = useTalk();
  const c = useClient();
  // a drag of a speaker's values (in any window) does not make the sentence again at every move
  return useLatestFresh<TalkView>("talk_view", useHeld(deps(tid, sid), c.speakerDragging(), sameSentence));
}
const sameSentence = (a: { talk: string; sentence: string }, b: { talk: string; sentence: string }) =>
  a.talk === b.talk && a.sentence === b.sentence;

/** The sound of the sentence. During a drag it is not asked for (each would be a synthesis):
 *  the request stays the one from before the drag, and the new one goes once at its end. */
function useSentenceSound(): [SoundView | null, boolean] {
  const { tid, sid } = useTalk();
  const [v] = useTalkView();
  const sv = useSpeakView();
  useClient();
  const last = useRef<Record<string, unknown> | null>(null);
  const want = v && !v.error ? deps(tid, sid) : null;
  const same = last.current && want && last.current.talk === want.talk && last.current.sentence === want.sentence;
  const dragging = sv.shared.dragging || client.dragging;
  if (!dragging || !same) last.current = want;
  const [r, fresh] = useLatestFresh<SoundView>("score_sound", last.current);
  return [r, fresh && !dragging];
}

/** Play a sentence as it is now (from `start` to `end` when given). */
export async function playSentence(talk: string, sentence: string, start = 0, end?: number) {
  const v = await client.request<{ key: string }>("score_sound", { talk, sentence });
  speakView.set({ talk, sentence });
  await player.playUrl(`/api/score_wav?key=${v.key}`, start, end);
}

/** Open the sentence's score in the articulation workspace (its edits come back as overrides). */
export async function openInArticulation(talk: string, sentence: string) {
  await client.request<string>("open_talk_score", { talk, sentence });
  articulation.set({ time: 0, range: null, sel: null });
  speakView.go("gesture");
}

let dragCounter = 0;
const newDrag = (what: string) => `speak/${what}/${++dragCounter}`;

/** A pointer drag that sends at most one operation per frame and closes its undo step at the end. */
function startDrag(e: React.PointerEvent, what: string, onMove: (ev: PointerEvent) => Record<string, unknown> | null,
  op: string, base: Record<string, unknown>, onEnd?: () => void) {
  e.preventDefault();
  e.stopPropagation();
  const id = newDrag(what);
  speakView.set({ dragging: true });
  let frame = 0, latest: Record<string, unknown> | null = null, sent = Promise.resolve<unknown>(null);
  const send = () => { frame = 0; if (latest) { const a = latest; sent = client.op(op, { ...base, ...a }, id); } };
  const move = (ev: PointerEvent) => {
    latest = onMove(ev);
    if (!frame) frame = requestAnimationFrame(send);
  };
  const up = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    if (frame) { cancelAnimationFrame(frame); send(); }
    void sent.then(() => client.endDrag(id)).finally(() => { speakView.set({ dragging: false }); onEnd?.(); });
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
}

function Empty({ t, text }: { t: T; text?: string }) {
  const c = useClient();
  return <div className="abody empty">{text ?? (c.project ? t("speak.no_talk") : t("loading"))}</div>;
}

// ---------------------------------------------------------------------------
// The sentence list

export function TalkListInfo({ t }: { t: T }) {
  const { talk } = useTalk();
  if (!talk) return null;
  return (
    <>
      <span className="mono clip">{t("speak.n_sentences", { n: talk.order.length })}</span>
      <button className="tbtn mono" title={t("wav.all_title")}
        onClick={() => window.dispatchEvent(new CustomEvent("wav-export", { detail: { all: true } }))}>{t("wav.all")}</button>
    </>
  );
}

export function TalkList({ t }: { t: T }) {
  const { tid, talk, sid } = useTalk();
  const c = useClient();
  const p = usePlayer();
  const [drop, setDrop] = useState<{ from: string; to: number } | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  if (!tid || !talk) return <Empty t={t} />;

  const play = (s: string) => {
    if (p.status !== "idle") { player.stop(); return; }
    playSentence(tid, s).catch((e: Error) => client.report(e));
  };
  const grab = (e: React.PointerEvent, s: string) => {
    e.preventDefault();
    const rows = () => [...(listRef.current?.querySelectorAll<HTMLElement>("[data-row]") ?? [])];
    const target = (y: number) => {
      const rs = rows();
      const k = rs.findIndex((r) => { const b = r.getBoundingClientRect(); return y < b.top + b.height / 2; });
      return k < 0 ? rs.length : k;
    };
    let to = talk.order.indexOf(s);
    setDrop({ from: s, to });
    const move = (ev: PointerEvent) => { to = target(ev.clientY); setDrop({ from: s, to }); };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      setDrop(null);
      const from = talk.order.indexOf(s);
      const index = to > from ? to - 1 : to; // the place among the others
      if (index !== from) void client.op("talk.move_sentence", { talk: tid, sentence: s, index });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <div className="abody sp-list" ref={listRef}>
      {talk.order.map((id, i) => {
        const s = talk.sentences[id];
        const edited = !!(s.accent || Object.keys(s.lengths).length || Object.keys(s.pitch).length || s.overrides.length);
        return (
          <div key={id} data-row className={"sp-row" + (id === sid ? " sel" : "") + (drop && drop.to === i && drop.from !== id ? " drop-before" : "")}
            onClick={() => speakView.set({ talk: tid, sentence: id, sel: null, range: null, time: 0 })}>
            <span className="grip" title={t("speak.grip")} onPointerDown={(e) => grab(e, id)}>⋮⋮</span>
            <span className="num">{String(i + 1).padStart(2, "0")}</span>
            <span className="txt">
              <span className="tx" title={s.text}>{s.text || <span className="none">{t("speak.empty_text")}</span>}</span>
              <span className="mono clip sp" title={s.speaker ?? t("speak.first_speaker")}>
                {edited && <span className="mark" title={t("speak.has_edits")}>● </span>}
                {s.speaker ?? Object.keys(c.project?.speakers ?? {})[0] ?? "—"}
              </span>
            </span>
            <span className="acts">
              <button className="tbtn icon" title={t("speak.play_sentence")} aria-label={t("speak.play_sentence")}
                onClick={(e) => { e.stopPropagation(); play(id); }}>▶</button>
              <button className="tbtn icon" title={t("speak.delete")} aria-label={t("speak.delete")} disabled={talk.order.length <= 1}
                onClick={(e) => { e.stopPropagation(); void client.op("talk.delete_sentence", { talk: tid, sentence: id }); }}>×</button>
            </span>
          </div>
        );
      })}
      <div data-row className={"sp-add" + (drop && drop.to === talk.order.length ? " drop-before" : "")}>
        <button className="tbtn" onClick={() => void client.request<string>("op", {
          op: "talk.add_sentence", args: { talk: tid, text: "", after: talk.order[talk.order.length - 1] },
        }).then((id) => speakView.set({ talk: tid, sentence: id, sel: null, range: null, time: 0 }))
          .catch((e: Error) => client.report(e))}>+ {t("speak.add")}</button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// The sentence editor

export function SentenceInfo({ t }: { t: T }) {
  const { tid, sid } = useTalk();
  const [v] = useTalkView();
  return (
    <>
      {v && !v.error && <span className="mono clip">{t("speak.info", {
        m: v.moras.length, p: v.phrases.length, d: v.duration.toFixed(2),
      })}</span>}
      {tid && sid && (
        <button className="hbtn keep" title={t("speak.open_art_title")}
          onClick={() => openInArticulation(tid, sid).catch((e: Error) => client.report(e))}>{t("speak.open_art")} ▸</button>
      )}
    </>
  );
}

const LAB = 112;
const H = { ruler: 24, sound: 48, accent: 72, ph: 40, f0: 168 };

export function SentenceEditor({ t }: { t: T }) {
  const { tid, sid, sentence } = useTalk();
  const [v, fresh] = useTalkView();
  const [sound] = useSentenceSound();
  const sv = useSpeakView();
  const p = usePlayer();
  const [ref, size] = useSize<HTMLDivElement>();
  const [text, setText] = useState<string | null>(null);
  // a drag shows its value at once; the server's answer replaces it
  const [local, setLocal] = useState<{ kind: "edge"; index: number; time: number } | { kind: "kp"; mora: number; hz: number } | null>(null);
  const scale = useRef<{ key: string; lo: number; hi: number } | null>(null);
  useEffect(() => setText(null), [sid]);
  // one element throughout, so its size is followed from the start
  return <div className="abody sp-sent" ref={ref}>{body()}</div>;

  function body(): ReactNode {
  if (!tid || !sid || !sentence) return <Empty t={t} />;

  const commitText = () => {
    if (text === null) return;
    const x = text.trim();
    setText(null);
    if (x !== sentence.text) void client.op("talk.set_text", { talk: tid, sentence: sid, text: x });
  };
  const base = { talk: tid, sentence: sid };
  const textLine = (
    <div className="sp-text">
      <input value={text ?? sentence.text} placeholder={t("speak.type_text")} aria-label={t("speak.text")}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") commitText(); if (e.key === "Escape") setText(null); }}
        onBlur={commitText} />
    </div>
  );
  if (!v) return <>{textLine}<div className="empty">{t("loading")}</div></>;
  if (v.error) return <>{textLine}<div className="empty">{t("speak.nothing_to_say")}</div></>;

  const dur = v.duration;
  const pxs = Math.max(150, (size.w - LAB - 16) / dur);
  const W = Math.ceil(dur * pxs) + 8;
  const X = (s: number) => s * pxs;
  const time = sv.shared.sentence === sid || sv.shared.sentence === null ? sv.shared.time : 0;
  const range = sv.shared.range;
  const head = p.status === "playing" ? p.position : time;

  // moras: kana, devoiced; the pause before a mora (no cut there)
  let prevV: string | null = null;
  const moras = v.moras.map((m, i) => {
    const after = i > 0 && v.pauses.some((q) => Math.abs(q.t0 - v.moras[i - 1].t1) < 1e-6);
    if (after) prevV = null;
    const k = kana(m.c, m.v, prevV);
    prevV = m.v;
    return { ...m, kana: k, dev: m.v !== m.v.toLowerCase() && m.v !== "N" };
  });
  const breaths = new Set(v.breaths);

  // -- ruler: click sets the playhead, a drag selects a range -----------------
  const rulerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const at = (x: number) => Math.min(dur, Math.max(0, (x - box.left) / pxs));
    const x0 = e.clientX, t0 = at(x0);
    let dragged = false;
    const move = (ev: PointerEvent) => {
      if (Math.abs(ev.clientX - x0) < 3 && !dragged) return;
      dragged = true;
      const t1 = at(ev.clientX);
      speakView.set({ sentence: sid, range: [Math.min(t0, t1), Math.max(t0, t1)] });
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!dragged) speakView.set({ sentence: sid, time: t0, range: null });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const steps = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1];
  const major = steps.find((s) => s * pxs >= 64) ?? 1, minor = steps.find((s) => s * pxs >= 8) ?? 0.1;
  const ticks: ReactNode[] = [];
  for (let i = 0; i * minor <= dur + 1e-9; i++) {
    const x = X(i * minor), isMajor = Math.abs((i * minor) / major - Math.round((i * minor) / major)) < 1e-6;
    ticks.push(<line key={"l" + i} className={"tick" + (isMajor ? "" : " minor")} x1={x} x2={x} y1={isMajor ? 10 : 16} y2={24} />);
    if (isMajor) ticks.push(<text key={"t" + i} x={x + 4} y={14}>{(i * minor).toFixed(major < 0.1 ? 2 : 1)}</text>);
  }

  // -- sound --------------------------------------------------------------------
  let wave: ReactNode = null;
  if (sound) {
    const s = atob(sound.envelope.data), env = new Int8Array(s.length);
    for (let i = 0; i < s.length; i++) env[i] = s.charCodeAt(i) << 24 >> 24;
    const { step, count } = sound.envelope;
    const per = Math.max(1, Math.floor(1 / (step * pxs)));
    let top = "", bot = "";
    const m = H.sound / 2 - 2;
    for (let i = 0; i < count; i += per) {
      let lo = 0, hi = 0;
      for (let j = i; j < Math.min(count, i + per); j++) { lo = Math.min(lo, env[2 * j]); hi = Math.max(hi, env[2 * j + 1]); }
      const x = (i * step * pxs).toFixed(1);
      top += `${x},${(H.sound / 2 - (hi / 127) * m).toFixed(1)} `;
      bot = `${x},${(H.sound / 2 - (lo / 127) * m).toFixed(1)} ` + bot;
    }
    wave = <polygon className="wave" points={top + bot} />;
  }

  // -- accent: phrases, high/low line, nucleus; click a mora or between two ------
  const yH = 14, yL = 30, my = 40, mh = 26;
  const acc: ReactNode[] = [];
  v.phrases.forEach((ph, q) => {
    const end = q + 1 < v.phrases.length ? v.phrases[q + 1].start : moras.length;
    const n = end - ph.start;
    const x0 = X(moras[ph.start].t0), x1 = X(moras[end - 1].t1);
    const ed = ph.orig !== ph.type;
    const label = ph.type === 0 ? t("speak.heiban") : t("speak.type", { n: ph.type });
    acc.push(<path key={"b" + q} className="phr" d={`M${x0 + 1} ${my + mh + 2} V${my + mh + 5} H${x1 - 1} V${my + mh + 2}`} />);
    acc.push(<text key={"y" + q} className={"ptype" + (ed ? " edited" : "")} x={x0 + 2} y={10}>
      <title>{label}{ed ? " · " + t("speak.was", { what: ph.orig === 0 ? t("speak.heiban") : t("speak.type", { n: ph.orig ?? "?" }) }) : ""}</title>
      {x1 - x0 > 64 ? label : String(ph.type)}</text>);
    let d = "";
    for (let k = 1; k <= n; k++) {
      const m = moras[ph.start + k - 1];
      const high = k === 1 ? ph.type === 1 || n === 1 : ph.type === 0 || k <= ph.type;
      d += (k > 1 ? "L" : "M") + `${(X(m.t0) + X(m.t1)) / 2} ${high ? yH : yL} `;
    }
    acc.push(<path key={"h" + q} className={"hl" + (ed ? " edited" : "")} d={d} />);
    if (ph.type > 0) {
      const x = X(moras[ph.start + ph.type - 1].t1);
      acc.push(<path key={"n" + q} className={"nuc" + (ed ? " edited" : "")} d={`M${x - 5} ${yH - 6} h10 l-5 8 z`} />);
    }
  });
  const phraseOf = (i: number) => {
    let q = 0;
    while (q + 1 < v.phrases.length && v.phrases[q + 1].start <= i) q++;
    return v.phrases[q];
  };
  moras.forEach((m, i) => {
    const x0 = X(m.t0) + 1, x1 = X(m.t1) - 1;
    const ph = phraseOf(i), k = i - ph.start + 1;
    acc.push(
      <g key={"m" + i} className={"mora" + (m.dev ? " dev" : "")}
        onClick={() => void client.op("talk.set_accent", { ...base, phrase: ph.start, type: ph.type === k ? 0 : k })}>
        <title>{t("speak.mora_tip", { kana: m.kana, k })}</title>
        <rect x={x0} y={my} width={Math.max(1, x1 - x0)} height={mh} />
        {x1 - x0 > 10 && <text x={(x0 + x1) / 2} y={my + 18}>{m.kana}</text>}
      </g>,
    );
    if (i > 0 && !breaths.has(i)) {
      const x = X(m.t0), on = v.phrases.some((q) => q.start === i);
      acc.push(
        <g key={"c" + i} className={"cut" + (on ? " on" : "")}
          onClick={() => void client.op("talk.toggle_cut", { ...base, mora: i })}>
          <title>{t(on ? "speak.join" : "speak.split")}</title>
          <rect x={x - 4} y={my - 4} width={8} height={mh + 8} />
          <line x1={x} x2={x} y1={my - 2} y2={my + mh + 2} />
        </g>,
      );
    }
  });

  // -- phonemes: one block per segment; drag the right edge ----------------------
  const segs = v.segments.map((s, i) => {
    if (local?.kind !== "edge") return s;
    if (i === local.index) return { ...s, dur: local.time - s.t0 };
    if (i === local.index + 1) return { ...s, t0: local.time, dur: s.t0 + s.dur - local.time };
    return s;
  });
  const editedLen = new Set(v.edited.lengths);
  const edges: ReactNode[] = [];
  const phs: ReactNode[] = segs.map((s, i) => {
    const x0 = X(s.t0), w = Math.max(1, X(s.t0 + s.dur) - x0);
    const vowel = /^[aiueoM]$/.test(s.name), pause = !s.name;
    const sel = i === sv.shared.sel && sv.shared.sentence === sid;
    const cls = "ph" + (vowel ? " v" : "") + (pause ? " pause" : "") + (s.tag === "devoiced" ? " dev" : "")
      + (sel ? " sel" : "") + (editedLen.has(i) ? " edited" : "");
    // the edges over all blocks, so the next block does not cover half of one
    if (segs[i + 1]) edges.push(
      <g key={"e" + i} className={"ph" + (sel ? " sel" : "")}>
        <rect className="edge" x={x0 + w - 4} y={2} width={7} height={H.ph - 4}
          onPointerDown={(e) => {
            const box = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
            const lo = v.segments[i].t0 + 0.005, hi = v.segments[i + 1].t0 + v.segments[i + 1].dur - 0.005;
            speakView.set({ sentence: sid, sel: i });
            startDrag(e, "edge", (ev) => {
              const tm = Math.min(hi, Math.max(lo, (ev.clientX - box.left) / pxs));
              setLocal({ kind: "edge", index: i, time: tm });
              return { index: i, time: Math.round(tm * 1e5) / 1e5 };
            }, "talk.set_boundary", base, () => setLocal(null));
          }}>
          <title>{t("speak.ph_hint")}</title>
        </rect>
      </g>,
    );
    return (
      <g key={i} className={cls} onPointerDown={() => speakView.set({ sentence: sid, sel: i })}>
        <title>{`${s.name || t("speak.pause")} · ${(s.dur * 1000).toFixed(0)} ms`}</title>
        <rect x={x0 + 0.5} y={2} width={Math.max(0, w - 1)} height={H.ph - 4} />
        {w > 12 && !pause && <text x={x0 + w / 2} y={17}>{s.name}</text>}
        {w > 22 && !pause && <text className="ms" x={x0 + w / 2} y={32}>{Math.round(s.dur * 1000)}</text>}
      </g>
    );
  });
  phs.push(...edges);

  // -- pitch: the generated curve with the edits; drag a point up or down ---------
  const voicedVals = v.f0.curve.filter((_, i) => v.f0.voiced[i]).concat(v.f0.points.map((q) => q.hz));
  const ruleVals = v.f0.rule.filter((_, i) => v.f0.voiced[i]);
  const all = voicedVals.concat(ruleVals);
  const skey = `${tid}/${sid}`;
  if (!local || local.kind !== "kp" || !scale.current || scale.current.key !== skey) {
    // the scale holds still during a drag
    scale.current = { key: skey, lo: Math.min(...all) / 1.12, hi: Math.max(...all) * 1.12 };
  }
  const { lo, hi } = scale.current;
  const Y = (f: number) => 8 + (1 - Math.log(f / lo) / Math.log(hi / lo)) * (H.f0 - 24);
  const stPerPx = (12 * Math.log2(hi / lo)) / (H.f0 - 24);
  const f0: ReactNode[] = [];
  for (const g of [50, 75, 100, 150, 200, 250, 300, 400, 500, 600]) {
    if (g <= lo || g >= hi) continue;
    f0.push(<line key={"g" + g} className="grid" x1={0} x2={W} y1={Y(g)} y2={Y(g)} />);
    f0.push(<text key={"gt" + g} x={4} y={Y(g) - 2}>{g}</text>);
  }
  v.segments.forEach((s, i) => {
    if (!s.name || s.tag === "devoiced" || s.tag === "devoiced-onset")
      f0.push(<rect key={"u" + i} className="voiceless" x={X(s.t0)} y={H.f0 - 12} width={X(s.dur)} height={4} />);
  });
  const line = (vals: number[], voicedOnly: boolean) => {
    const parts: string[][] = [[]];
    vals.forEach((f, i) => {
      if (voicedOnly && !v.f0.voiced[i]) { if (parts[parts.length - 1].length) parts.push([]); return; }
      parts[parts.length - 1].push(`${X(i * v.f0.step).toFixed(1)},${Y(f).toFixed(1)}`);
    });
    return parts.filter((q) => q.length > 1).map((q) => q.join(" "));
  };
  line(v.f0.rule, true).forEach((pts, k) => f0.push(<polyline key={"r" + k} className="f0rule" points={pts} />));
  const editedPitch = new Set(v.edited.pitch);
  if (editedPitch.size) line(v.f0.base, true).forEach((pts, k) => f0.push(<polyline key={"b" + k} className="f0base" points={pts} />));
  line(v.f0.curve, true).forEach((pts, k) => f0.push(<polyline key={"c" + k} className="f0" points={pts} />));
  const pitch = sentence.pitch;
  v.f0.points.forEach((q) => {
    const m = moras[q.mora];
    const hz = local?.kind === "kp" && local.mora === q.mora ? local.hz : q.hz;
    const d = 12 * Math.log2(hz / q.base);
    f0.push(
      <circle key={"k" + q.mora} className={"kp" + (editedPitch.has(q.mora) ? " edited" : "")} cx={X(q.t)} cy={Y(hz)} r={5}
        onPointerDown={(e) => {
          const y0 = e.clientY;
          const key = Object.keys(pitch).find((k) => +k.split(":")[0] === q.mora);
          const d0 = key ? pitch[key] : 0;
          startDrag(e, "kp", (ev) => {
            const val = Math.round((d0 - (ev.clientY - y0) * stPerPx) * 10) / 10;
            setLocal({ kind: "kp", mora: q.mora, hz: q.base * Math.pow(2, val / 12) });
            return { mora: q.mora, value: val };
          }, "talk.set_pitch", base, () => setLocal(null));
        }}
        onDoubleClick={() => void client.op("talk.set_pitch", { ...base, mora: q.mora, value: 0 })}>
        <title>{`${m?.kana ?? ""} ${hz.toFixed(0)} Hz` + (Math.abs(d) >= 0.05 ? ` (${d > 0 ? "+" : ""}${d.toFixed(1)} st)` : "")}</title>
      </circle>,
    );
  });

  const over = (h: number) => (
    <>
      {range && <rect className="sp-range" x={X(range[0])} y={0} width={X(range[1] - range[0])} height={h} />}
      <line className="sp-head" x1={X(head)} x2={X(head)} y1={0} y2={h} />
    </>
  );
  const lane = (key: string, name: string, unit: string, h: number, body: ReactNode, title?: string, cls = "") => (
    <div className={"sp-lane " + cls} key={key}>
      <div className="sp-lab" style={{ height: h }}>
        <span className="n clip" title={title ?? name}>{name}</span>
        {unit && <span className="u clip">{unit}</span>}
      </div>
      <div className="sp-trk" style={{ height: h }} title={title}>
        <svg width={W} height={h} onPointerDown={key === "ruler" ? rulerDown : undefined}>{body}{key !== "ruler" && over(h)}</svg>
      </div>
    </div>
  );

  const ov = v.overrides;
  return (
    <>
      {textLine}
      {(v.f0.why || ov.count > 0) && (
        <div className="sp-banner">
          {v.f0.why && <span className="lost clip" title={v.f0.why}>{t("speak.f0_fallback", { why: v.f0.why })}</span>}
          {ov.count > 0 && (
            <span className="clip">
              <span className="dot">●</span> {t("speak.overrides", { a: ov.applied.length })}
              {ov.detached.length > 0 && <> · <span className="lost">{t("speak.detached", { n: ov.detached.length })}</span></>}
            </span>
          )}
        </div>
      )}
      <div className={"sp-lanes" + (fresh ? "" : " stale")}>
        <div className="sp-lanes-in" style={{ width: LAB + W }}>
          {lane("ruler", t("speak.lane_t"), "", H.ruler, <>
            {ticks}
            {range && <rect className="rangebar" x={X(range[0])} y={20} width={X(range[1] - range[0])} height={4} />}
            <path className="headmark" d={`M${X(head) - 5} 12 h10 l-5 8 z`} />
          </>, undefined, "ruler")}
          {lane("sound", t("speak.lane_sound"), "", H.sound, wave)}
          {lane("accent", t("speak.lane_accent"), t("speak.lane_accent_u"), H.accent, acc, t("speak.accent_hint"))}
          {lane("ph", t("speak.lane_ph"), t("speak.lane_ph_u"), H.ph, phs, t("speak.ph_hint"))}
          {lane("f0", t("speak.lane_f0"), "Hz", H.f0, f0,
            t(v.f0.source === "learned" ? "speak.f0_hint_learned" : "speak.f0_hint_rule"))}
        </div>
      </div>
    </>
  );
  }
}

// ---------------------------------------------------------------------------
// Generation settings

/** The glottis control rows of the generation settings, for a sentence (`talk.set_setting`)
 *  or a compare's condition (`compare.set_condition`): the lung pressure following the F0
 *  and the register (a control of `glottis_control`). A register the speaker has no shapes
 *  for is left out by the server; the row says so. */
export function GlottisRows({ t, st, set, op, args, speaker }: {
  t: T; st: GlottisSettings; set: (key: string, value: unknown) => void; op: string; args: Record<string, unknown>;
  speaker: string | null;
}) {
  const p = useClient().project;
  const controls = p?.glottis_controls ?? ["none"];
  const missing = speaker ? p?.glottis_missing?.[st.glottis]?.[speaker] ?? [] : [];
  const row = (label: string, key: "pressure" | "glottis", edited: boolean, options: [string, string][]) => (
    <div className={"param wide" + (edited ? " edited" : "")}>
      <span className="mono clip" title={label}>{label}</span>
      <select className="pick mono" value={st[key]} aria-label={label} onChange={(e) => set(key, e.target.value)}>
        {options.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select>
    </div>
  );
  return (
    <div className="group">
      <h3>{t("speak.glottis_control")}</h3>
      {row(t("speak.pressure"), "pressure", st.pressure !== "off",
        [["off", t("speak.off")], ["f0", t("speak.pressure_f0")], ["f0sq", t("speak.pressure_f0sq")], ["f0k", t("speak.pressure_f0k")]])}
      {st.pressure === "f0k" && (
        <ValueRow wide label={t("speak.pressure_k")} min={0.25} max={3} value={st.pressure_k ?? 1.5}
          edited={(st.pressure_k ?? 1.5) !== 1.5} op={op} args={{ ...args, key: "pressure_k" }} />
      )}
      {st.pressure !== "off" && (
        <ValueRow wide label={t("speak.pressure_ref") + " [Hz]"} min={80} max={600} value={st.pressure_ref}
          edited={st.pressure_ref !== 220} op={op} args={{ ...args, key: "pressure_ref" }} />
      )}
      {row(t("speak.glottis"), "glottis", st.glottis !== "none",
        controls.map((n) => [n, n === "none" ? t("speak.off") : n] as [string, string]))}
      {missing.length > 0 && (
        <p className="sp-note sp-warn" role="alert">
          {t("speak.register_missing", { speaker: speaker ?? "", shapes: missing.join(", ") })}
        </p>
      )}
      <p className="sp-note">{t("speak.glottis_note")}</p>
    </div>
  );
}

const DEFAULTS = { rules: "ja-1.1.4", f0: "learned", rate: 1, mean: null, range: 1, devoice: "keep", palatal_i: false };

export function GenSettingsInfo({ t }: { t: T }) {
  return <span className="mono clip">{t("speak.this_sentence")}</span>;
}

export function GenSettings({ t }: { t: T }) {
  const c = useClient();
  const { tid, sid, sentence } = useTalk();
  const [v] = useTalkView();
  if (!tid || !sid || !sentence) return <Empty t={t} />;
  const st = sentence.settings;
  const base = { talk: tid, sentence: sid };
  const set = (key: string, value: unknown) => void client.op("talk.set_setting", { ...base, key, value });
  const select = (label: string, key: keyof typeof DEFAULTS, options: [string, string][]) => (
    <div className={"param wide" + (st[key] !== DEFAULTS[key] ? " edited" : "")}>
      <span className="mono clip" title={label}>{label}</span>
      <select className="pick mono" value={String(st[key])} aria-label={label}
        onChange={(e) => set(key, key === "palatal_i" ? e.target.value === "true" : e.target.value)}>
        {options.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select>
    </div>
  );
  const speakers = Object.keys(c.project?.speakers ?? {});
  const unavailable = st.f0 === "learned" && v?.f0?.why;
  const n = (s: Sentence) => (s.accent ? 1 : 0);
  return (
    <div className="params">
      <div className="group">
        <div className={"param wide" + (sentence.speaker ? " edited" : "")}>
          <span className="mono clip">{t("speak.speaker")}</span>
          <select className="pick mono" value={sentence.speaker ?? ""} aria-label={t("speak.speaker")}
            onChange={(e) => void client.op("talk.set_speaker", { ...base, speaker: e.target.value || null })}>
            <option value="">{t("speak.first_speaker")}{speakers[0] ? ` (${speakers[0]})` : ""}</option>
            {speakers.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        {select(t("speak.rules"), "rules", [["ja-1.1.4", "ja v1.1.4 · timing=ja"]])}
        {select(t("speak.f0model"), "f0", [
          ["learned", t(unavailable ? "speak.f0_learned_missing" : "speak.f0_learned")],
          ["rule", t("speak.f0_rule")],
        ])}
        {select(t("speak.devoice"), "devoice", [["keep", t("speak.devoice_keep")], ["drop", t("speak.devoice_drop")]])}
        {select(t("speak.palatal"), "palatal_i", [["false", t("speak.off")], ["true", t("speak.on")]])}
      </div>
      <div className="group">
        <ValueRow wide label={t("speak.rate") + " [×]"} min={0.5} max={2} value={st.rate} edited={st.rate !== 1}
          op="talk.set_setting" args={{ ...base, key: "rate" }} />
        <ValueRow wide label={t("speak.mean") + " [Hz]"} min={100} max={400} value={st.mean ?? (v?.f0 ? geo(v) : 218)}
          edited={st.mean !== null} op="talk.set_setting" args={{ ...base, key: "mean" }} />
        <ValueRow wide label={t("speak.range") + " [×]"} min={0} max={2.5} value={st.range} edited={st.range !== 1}
          op="talk.set_setting" args={{ ...base, key: "range" }} />
        <div className="sp-cmds">
          <button className="tbtn" disabled={st.mean === null} onClick={() => set("mean", null)}>{t("speak.mean_auto")}</button>
        </div>
        <p className="sp-note">{t("speak.set_note")}</p>
      </div>
      <GlottisRows t={t} st={st} set={set} op="talk.set_setting" args={base}
        speaker={sentence.speaker ?? Object.keys(c.project?.speakers ?? {})[0] ?? null} />
      <div className="group">
        <h3>{t("speak.reset")}</h3>
        <div className="sp-cmds">
          <button className="tbtn" disabled={!n(sentence)} onClick={() => void client.op("talk.reset", { ...base, what: "accent" })}>{t("speak.r_accent")}</button>
          <button className="tbtn" disabled={!Object.keys(sentence.lengths).length} onClick={() => void client.op("talk.reset", { ...base, what: "lengths" })}>{t("speak.r_lengths")}</button>
          <button className="tbtn" disabled={!Object.keys(sentence.pitch).length} onClick={() => void client.op("talk.reset", { ...base, what: "pitch" })}>{t("speak.r_pitch")}</button>
          <button className="tbtn" disabled={!sentence.overrides.length} onClick={() => void client.op("talk.reset", { ...base, what: "overrides" })}>{t("speak.r_overrides")}</button>
          <button className="tbtn danger" onClick={() => void client.op("talk.reset", { ...base, what: "all" })}>{t("speak.r_all")}</button>
        </div>
      </div>
    </div>
  );
}

/** The mean F0 of the points (Hz, geometric), as the sentence has it now. */
function geo(v: TalkView) {
  const p = v.f0.points;
  return p.length ? Math.exp(p.reduce((a, q) => a + Math.log(q.base), 0) / p.length) : 218;
}

// ---------------------------------------------------------------------------
// The layers a sentence is made in

export function Layers({ t }: { t: T }) {
  const { tid, sid, talk, sentence } = useTalk();
  const [v] = useTalkView();
  if (!tid || !sid || !sentence || !talk) return <Empty t={t} />;
  const edits = (sentence.accent ? 1 : 0) + Object.keys(sentence.lengths).length + Object.keys(sentence.pitch).length;
  const file = talk.path?.split(/[\\/]/).pop();
  const ok = v && !v.error;
  const ov = ok ? v.overrides : null;
  const layer = (i: number, name: string, desc: string, state: ReactNode, warn = false) => (
    <div className="sp-layer" key={i}>
      <span className="i">{i}</span>
      <span>
        <span className="n">{name}</span>
        <span className="d">{desc}</span>
        <span className={"st" + (warn ? " warn" : "")}>{state}</span>
      </span>
    </div>
  );
  return (
    <div className="params">
      <div className="group">
        {layer(1, t("speak.l_input"), t("speak.l_input_d"),
          t("speak.l_input_s", { n: edits, file: file ?? t("speak.untitled") }) + (talk.modified ? " · " + t("speak.unsaved") : ""))}
        {layer(2, t("speak.l_inter"), t("speak.l_inter_d"), ok
          ? t("speak.l_inter_s", { m: v.moras.length, p: v.phrases.length, s: v.segments.length,
            f0: t(v.f0.source === "learned" ? "speak.f0_learned_short" : "speak.f0_rule_short") })
          : "—", !!v?.f0?.why)}
        {layer(3, t("speak.l_score"), t("speak.l_score_d"), ok ? t("speak.l_score_s", { d: v.duration.toFixed(2) }) : "—")}
        {layer(4, t("speak.l_over"), t("speak.l_over_d"), ov
          ? t("speak.l_over_s", { a: ov.applied.length, d: ov.detached.length }) : "—", !!ov?.detached.length)}
        {ov && ov.items.length > 0 && (
          <div className="sp-ovs">
            {ov.items.map((o, k) => (
              <div key={k} className={"sp-ov" + (ov.detached.includes(k) ? " lost" : "")}>
                <span className="mono clip" title={o.values.join(", ")}>
                  {t("score.lane." + o.seq)} · /{o.start[1] || "_"}/#{o.start[0]}–/{o.end[1] || "_"}/#{o.end[0]}
                  {ov.detached.includes(k) ? " · " + t("speak.detached_one") : ""}
                </span>
                <button className="tbtn" title={t("speak.drop_title")}
                  onClick={() => void client.op("talk.drop_override", { talk: tid, sentence: sid, index: k })}>{t("speak.drop")}</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
