// Editors of the compare workspace: the conditions (the chosen one's settings open
// under its row), the reference sentences, the time line (waveforms and F0 of every
// condition, aligned by phonemes), the blind test and the measurements.
//
// Everything a compare holds is changed by operations (compare.*: undo works);
// what is chosen, solo / mute and the playhead are view state (compare.ts).

import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import type { T } from "../i18n";
import {
  cmpPlayer, compareView, gainOf, itemOf, openSpeaker, playCondition, refView, shownOrder, sounds, speakerName,
  switchTo, useCompare, warp, type CompareState,
} from "../compare";
import { DEFAULT_RULES, RULE_SETS } from "../speak";
import { client, type AudioCondition, type Condition, type SpeakerCondition } from "../store";
import { ValueRow } from "./Params";
import { useSize } from "./plots";

function Empty({ t, text }: { t: T; text?: string }) {
  return <div className="abody empty">{text ?? (client.project ? t("cmp.none") : t("loading"))}</div>;
}

/** How a condition is drawn (line style and letter): by its place in the list, or
 *  in a blind round by its place in the round (the style would give it away). */
function styleIndex(st: CompareState, c: Condition) {
  return st.blind ? st.blind.order.indexOf(c.id) : st.cmp!.conditions.indexOf(c);
}
const label = (st: CompareState, c: Condition) => (st.blind ? `X${st.blind.order.indexOf(c.id) + 1}` : c.id);
const LineKey = ({ i }: { i: number }) => (
  <svg width={24} height={8} className="cm-key"><line className={`cm-l${i % 4}`} x1={0} x2={24} y1={4} y2={4} /></svg>
);

function settingsText(t: T, c: Condition, sentences: number) {
  if (c.kind === "audio") return t("cmp.audio_files", { n: Object.keys(c.files).length, of: sentences });
  const s = c.settings;
  const parts = [s.rules.replace(/^ja-/, "ja "), t(s.f0 === "learned" ? "speak.f0_learned_short" : "speak.f0_rule_short")];
  if (s.rate !== 1) parts.push(`${s.rate}×`);
  if (s.mean !== null) parts.push(`${Math.round(s.mean)} Hz`);
  if (s.range !== 1) parts.push(t("cmp.range_x", { x: s.range }));
  return parts.join(" · ");
}

const reportPlay = (t: T) => (ok: boolean | void) => {
  if (ok === false) client.report(new Error(t("cmp.not_made")));
};

// ---------------------------------------------------------------------------
// Conditions

export function CondListInfo() {
  const st = useCompare();
  return st.cmp ? <span className="mono">{st.cmp.conditions.length}</span> : null;
}

export function CondList({ t }: { t: T }) {
  const st = useCompare();
  const v = compareView.shared;
  const [adding, setAdding] = useState(false);
  if (!st.cmp || !st.cid) return <Empty t={t} />;
  const { cmp, cid } = st;
  const res = results(st);
  const toggle = (k: "solo" | "mute", id: string) =>
    compareView.set({ [k]: v[k].includes(id) ? v[k].filter((x) => x !== id) : [...v[k], id] });
  return (
    <div className="abody cm-list">
      <CompareFile t={t} cid={cid} />
      <div className="cm-set">
        <button className="cm-row-set" aria-pressed={v.loud} onClick={() => compareView.set({ loud: !v.loud })}>
          <span>{t("cmp.loudness")}</span><span className="mono clip">{t(v.loud ? "cmp.loud_on" : "cmp.loud_off")}</span>
        </button>
        <button className="cm-row-set" aria-pressed={v.align} onClick={() => compareView.set({ align: !v.align })}>
          <span>{t("cmp.time")}</span><span className="mono clip">{t(v.align ? "cmp.align_on" : "cmp.align_off")}</span>
        </button>
      </div>
      {(st.blind ? shownOrder(st) : cmp.conditions).map((c) => {
        const r = res[c.id];
        const playing = cmpPlayer.playing === c.id;
        const sel = st.cond?.id === c.id;
        return (
          <Fragment key={c.id}>
          <div className={"cm-cond" + (sel ? " sel" : "")}
            onClick={() => (cmpPlayer.playing ? void playCondition(c.id) : compareView.set({ cond: c.id }))}>
            <span className="k">{label(st, c)}</span>
            <span className="sw">{!st.blind && <LineKey i={styleIndex(st, c)} />}</span>
            <span className="txt">
              <span className="t clip" title={c.kind === "audio" ? undefined : c.speaker}>
                {st.blind ? t("cmp.hidden") : speakerName(c)}{openSpeaker(c) && !st.blind ? <span className="live" title={t("cmp.live")}> ●</span> : null}
              </span>
              <span className="mono clip d">
                {st.blind ? "—" : settingsText(t, c, cmp.sentences.length)}
                {!st.blind && r?.n ? " · " + t("cmp.mean_score", { m: r.mean!.toFixed(1), n: r.n }) : ""}
              </span>
            </span>
            <span className="acts" onClick={(e) => e.stopPropagation()}>
              <button className="hbtn" aria-pressed={v.solo.includes(c.id)} title={t("cmp.solo")} onClick={() => toggle("solo", c.id)}>S</button>
              <button className="hbtn" aria-pressed={v.mute.includes(c.id)} title={t("cmp.mute")} onClick={() => toggle("mute", c.id)}>M</button>
              <button className="hbtn" aria-pressed={playing} title={t("cmp.play_cond")}
                onClick={() => (playing ? cmpPlayer.stop() : void playCondition(c.id).then(reportPlay(t)))}>{playing ? "■" : "▶"}</button>
            </span>
          </div>
          {sel && !st.blind && <CondDetail t={t} st={st} cid={cid} c={c} />}
          </Fragment>
        );
      })}
      {adding ? <AddCondition t={t} cid={cid} onDone={() => setAdding(false)} /> : (
        <button className="tbtn cm-add" onClick={() => setAdding(true)}>+ {t("cmp.add_cond")}</button>
      )}
    </div>
  );
}

function AddCondition({ t, cid, onDone }: { t: T; cid: string; onDone: () => void }) {
  const speakers = Object.keys(client.project?.speakers ?? {});
  const [path, setPath] = useState("");
  // a .speaker file is a speaker; anything else, a folder of <sentence id>.wav
  const add = (speaker: string) => client.request<string>("op", {
    op: "compare.add_condition",
    args: { compare: cid, ...(speakers.includes(speaker) || /\.speaker$/.test(speaker) ? { speaker } : { audio: speaker }) },
  })
    .then((id) => { compareView.set({ cond: id }); onDone(); })
    .catch((e: Error) => client.report(e));
  return (
    <div className="cm-adding">
      {speakers.map((s) => <button key={s} className="tbtn framed clip" onClick={() => void add(s)}>{s}</button>)}
      <input className="mono" value={path} placeholder={t("cmp.path")} aria-label={t("cmp.path")}
        onChange={(e) => setPath(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && path.trim()) void add(path.trim()); if (e.key === "Escape") onDone(); }} />
      <button className="tbtn framed" onClick={onDone}>{t("save.cancel")}</button>
    </div>
  );
}

/** Per condition: the mean of its scores in revealed rounds, and how many. */
function results(st: CompareState) {
  const out: Record<string, { n: number; mean: number | null }> = {};
  for (const c of st.cmp?.conditions ?? []) {
    const vals = (st.cmp?.rounds ?? []).filter((r) => r.revealed && r.scores[c.id]).map((r) => r.scores[c.id]);
    out[c.id] = { n: vals.length, mean: vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null };
  }
  return out;
}

// ---------------------------------------------------------------------------
// The reference sentences

export function SentListInfo({ t }: { t: T }) {
  const st = useCompare();
  if (!st.cmp || !st.cid) return null;
  const n = st.cmp.conditions.length * st.cmp.sentences.length;
  return <span className="mono clip">{t("cmp.made", { a: sounds.made(st.cid, st.cmp), n })}</span>;
}

export function SentList({ t }: { t: T }) {
  const st = useCompare();
  const [text, setText] = useState<string | null>(null);
  const [adding, setAdding] = useState<"read" | "talk" | null>(null);
  useEffect(() => setText(null), [st.sid]);
  if (!st.cmp || !st.cid) return <Empty t={t} />;
  const { cmp, cid } = st;
  const select = (id: string) => { cmpPlayer.stop(); compareView.set({ sentence: id, time: 0, range: null }); };
  return (
    <div className="abody cm-sents">
      {(["read", "talk"] as const).map((g) => (
        <div key={g}>
          <h3 className="cm-gh">{t("cmp.group_" + g)}</h3>
          {cmp.sentences.filter((s) => s.group === g).map((s) => {
            const sel = s.id === st.sid;
            const made = cmp.conditions.filter((c) => sounds.get(cid, c, s.id, s.text).sound).length;
            const rounds = cmp.rounds.filter((r) => r.sentence === s.id && r.revealed).length;
            const open = cmp.rounds.some((r) => r.sentence === s.id && !r.revealed);
            return (
              <div key={s.id} className={"cm-sent" + (sel ? " sel" : "")} onClick={() => !sel && select(s.id)}>
                <span className="num mono">{s.id}</span>
                {sel ? (
                  <input value={text ?? s.text} aria-label={t("speak.text")}
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                      if (e.key === "Escape") setText(null);
                    }}
                    onBlur={() => {
                      if (text !== null && text.trim() && text.trim() !== s.text)
                        void client.op("compare.set_sentence_text", { compare: cid, sentence: s.id, text });
                      setText(null);
                    }} />
                ) : <span className="tx clip" title={s.text}>{s.text}</span>}
                <span className="mono st" title={t("cmp.sent_state")}>
                  {open ? "? " : ""}{rounds ? `✓${rounds} ` : ""}{made}/{cmp.conditions.length}
                </span>
                {sel && cmp.sentences.length > 1 && (
                  <button className="tbtn icon" title={t("cmp.delete_sent")} aria-label={t("cmp.delete_sent")}
                    onClick={(e) => { e.stopPropagation(); void client.op("compare.delete_sentence", { compare: cid, sentence: s.id }); }}>×</button>
                )}
              </div>
            );
          })}
          {adding === g ? (
            <div className="cm-sent adding">
              <input autoFocus placeholder={t("speak.type_text")} aria-label={t("speak.text")}
                onKeyDown={(e) => {
                  const v = (e.target as HTMLInputElement).value.trim();
                  if (e.key === "Enter" && v) {
                    void client.request<string>("op", { op: "compare.add_sentence", args: { compare: cid, text: v, group: g } })
                      .then((id) => select(id)).catch((er: Error) => client.report(er));
                    setAdding(null);
                  }
                  if (e.key === "Escape") setAdding(null);
                }} onBlur={() => setAdding(null)} />
            </div>
          ) : <button className="tbtn cm-add" onClick={() => setAdding(g)}>+ {t("cmp.add_sent")}</button>}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// The time line

export function TimeLineInfo({ t }: { t: T }) {
  const st = useCompare();
  if (!st.cmp || !st.cid) return null;
  const i = st.cmp.sentences.findIndex((s) => s.id === st.sid);
  const s = st.cmp.sentences[i];
  const all = () => sounds.want(st.cid!, st.cmp!.conditions.flatMap((c) => st.cmp!.sentences.map((x) => [c, x.id, x.text] as [Condition, string, string])));
  return (
    <>
      {s && <span className="mono clip" title={s.text}>{t("cmp.sent_of", { i: i + 1, n: st.cmp.sentences.length })} · {s.text}</span>}
      <button className="hbtn keep" title={t("cmp.make_all_title")} onClick={all}>
        {sounds.pending() ? t("cmp.making", { n: sounds.pending() }) : t("cmp.make_all")}
      </button>
    </>
  );
}

const LAB = 112;
const H = { ruler: 24, ph: 24, wave: 48, f0: 168 };

export function TimeLine({ t }: { t: T }) {
  const st = useCompare();
  const [ref, size] = useSize<HTMLDivElement>();
  const shown = shownOrder(st);
  const sent = st.cmp?.sentences.find((s) => s.id === st.sid);
  // the chosen sentence's views and sounds come first
  useEffect(() => {
    if (st.cid && sent) sounds.want(st.cid, shown.map((c) => [c, sent.id, sent.text] as [Condition, string, string]), true);
  });
  return <div className="abody sp-sent cm-time" ref={ref}>{body()}</div>;

  function body(): ReactNode {
    if (!st.cmp || !st.cid || !sent) return <Empty t={t} />;
    if (!shown.length) return <Empty t={t} text={t("cmp.none_heard")} />;
    const rv = refView(st);
    if (!rv) return <div className="empty">{t("loading")}</div>;
    if (rv.error) return <div className="empty">{t("speak.nothing_to_say")}</div>;
    const v = compareView.shared;
    const dur = rv.duration;
    const pxs = Math.max(120, (size.w - LAB - 16) / dur);
    const W = Math.ceil(dur * pxs) + 8;
    const X = (s: number) => s * pxs;
    const head = cmpPlayer.playing ? cmpPlayer.position : v.time;
    const range = v.range;

    const rulerDown = (e: React.PointerEvent<SVGSVGElement>) => {
      const box = e.currentTarget.getBoundingClientRect();
      const at = (x: number) => Math.min(dur, Math.max(0, (x - box.left) / pxs));
      const x0 = e.clientX, t0 = at(x0);
      let dragged = false;
      const move = (ev: PointerEvent) => {
        if (Math.abs(ev.clientX - x0) < 3 && !dragged) return;
        dragged = true;
        const t1 = at(ev.clientX);
        compareView.set({ range: [Math.min(t0, t1), Math.max(t0, t1)] });
      };
      const up = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        if (!dragged) { cmpPlayer.stop(); compareView.set({ time: t0, range: null }); }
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
    const phs = rv.segments.map((s, i) => {
      const x0 = X(s.t0), w = Math.max(1, X(s.dur));
      const vowel = /^[aiueoM]$/.test(s.name), pause = !s.name;
      return (
        <g key={i} className={"ph" + (vowel ? " v" : "") + (pause ? " pause" : "")}>
          <title>{`${s.name || t("speak.pause")} · ${(s.dur * 1000).toFixed(0)} ms`}</title>
          <rect x={x0 + 0.5} y={2} width={Math.max(0, w - 1)} height={H.ph - 4} />
          {w > 12 && !pause && <text x={x0 + w / 2} y={16}>{s.name}</text>}
        </g>
      );
    });

    const rows = shown.map((c) => {
      const it = itemOf(st, c);
      const w = warp(rv, it.view, v.align);
      let body: ReactNode = it.error ? <text x={4} y={28} className="err">{it.error}</text> : null;
      const snd = it.sound;
      if (snd) {
        const s = atob(snd.envelope.data), env = new Int8Array(s.length);
        for (let i = 0; i < s.length; i++) env[i] = s.charCodeAt(i) << 24 >> 24;
        const { step, count } = snd.envelope;
        // drawn at matched loudness when it is played so: what is heard is what is seen
        const peak = (snd.peak ?? 1) * gainOf(snd, v.loud);
        const m = (H.wave / 2 - 2) * Math.min(1, peak);
        let top = "", bot = "";
        for (let px = 0; px < W - 8; px += 1) {
          const a = Math.floor(w.to(px / pxs) / step), b = Math.max(a + 1, Math.floor(w.to((px + 1) / pxs) / step));
          let lo = 0, hi = 0;
          for (let j = Math.max(0, a); j < Math.min(count, b); j++) { lo = Math.min(lo, env[2 * j]); hi = Math.max(hi, env[2 * j + 1]); }
          top += `${px},${(H.wave / 2 - (hi / 127) * m).toFixed(1)} `;
          bot = `${px},${(H.wave / 2 - (lo / 127) * m).toFixed(1)} ` + bot;
        }
        body = <polygon className={"wave" + (cmpPlayer.playing === c.id ? " on" : "")} points={top + bot} />;
      } else if (!it.error) body = <text x={4} y={28}>{t("cmp.making_one")}</text>;
      const name = st.blind ? label(st, c) : `${c.id} · ${speakerName(c)}`;
      return { c, name, sub: st.blind ? "" : settingsText(t, c, st.cmp!.sentences.length), body };
    });

    // F0 of every condition on the reference time
    const views = shown.map((c) => itemOf(st, c).view).filter((x): x is NonNullable<typeof x> => !!x && !x.error);
    const vals = views.flatMap((x) => x.f0.curve.filter((_, i) => x.f0.voiced[i] && x.f0.curve[i] > 0));
    const lo = (vals.length ? Math.min(...vals) : 150) / 1.1, hi = (vals.length ? Math.max(...vals) : 300) * 1.1;
    const Y = (f: number) => 8 + (1 - Math.log(f / lo) / Math.log(hi / lo)) * (H.f0 - 16);
    const f0: ReactNode[] = [];
    for (const g of [50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 600]) {
      if (g <= lo || g >= hi) continue;
      f0.push(<line key={"g" + g} className="grid" x1={0} x2={W} y1={Y(g)} y2={Y(g)} />);
      f0.push(<text key={"gt" + g} x={4} y={Y(g) - 2}>{g}</text>);
    }
    shown.forEach((c) => {
      const x = itemOf(st, c).view;
      if (!x || x.error) return;
      const w = warp(rv, x, v.align);
      const parts: string[][] = [[]];
      for (let px = 0; px < W - 8; px += 2) {
        const i = Math.round(w.to(px / pxs) / x.f0.step);
        if (i < 0 || i >= x.f0.curve.length || !x.f0.voiced[i]) { if (parts[parts.length - 1].length) parts.push([]); continue; }
        parts[parts.length - 1].push(`${px},${Y(x.f0.curve[i]).toFixed(1)}`);
      }
      parts.filter((q) => q.length > 1).forEach((q, k) =>
        f0.push(<polyline key={c.id + k} className={`cm-f0 cm-l${styleIndex(st, c) % 4}` + (st.cond?.id === c.id ? " sel" : "")} points={q.join(" ")} />));
    });

    const over = (h: number) => (
      <>
        {range && <rect className="sp-range" x={X(range[0])} y={0} width={X(range[1] - range[0])} height={h} />}
        <line className="sp-head" x1={X(head)} x2={X(head)} y1={0} y2={h} />
      </>
    );
    const lane = (key: string, name: ReactNode, unit: string, h: number, body: ReactNode, cls = "", onClick?: () => void) => (
      <div className={"sp-lane " + cls} key={key}>
        <div className="sp-lab" style={{ height: h }} onClick={onClick}>
          <span className="n clip">{name}</span>
          {unit && <span className="u clip">{unit}</span>}
        </div>
        <div className="sp-trk" style={{ height: h }}>
          <svg width={W} height={h} onPointerDown={key === "ruler" ? rulerDown : undefined}>{body}{key !== "ruler" && over(h)}</svg>
        </div>
      </div>
    );
    return (
      <>
        <div className="sp-lanes">
          <div className="sp-lanes-in" style={{ width: LAB + W }}>
            {lane("ruler", t("speak.lane_t"), "", H.ruler, <>
              {ticks}
              {range && <rect className="rangebar" x={X(range[0])} y={20} width={X(range[1] - range[0])} height={4} />}
              <path className="headmark" d={`M${X(head) - 5} 12 h10 l-5 8 z`} />
            </>, "ruler")}
            {lane("ph", t("speak.lane_ph"), "", H.ph, phs)}
            {rows.map((r) => lane("w" + r.c.id, <><LineKey i={styleIndex(st, r.c)} /> {r.name}</>, r.sub, H.wave, r.body,
              "cm-wave" + (st.cond?.id === r.c.id ? " sel" : ""),
              () => (cmpPlayer.playing ? void playCondition(r.c.id) : compareView.set({ cond: r.c.id }))))}
            {lane("f0", t("speak.lane_f0"), "Hz", H.f0, f0)}
          </div>
        </div>
        <p className="cm-hint">{t("cmp.hint")}</p>
      </>
    );
  }
}

// ---------------------------------------------------------------------------
// The blind test

export function BlindInfo({ t }: { t: T }) {
  const st = useCompare();
  if (!st.cmp) return null;
  const done = st.cmp.rounds.filter((r) => r.revealed).length;
  return <span className="mono clip">{t("cmp.rounds_done", { n: done })}</span>;
}

export function Blind({ t }: { t: T }) {
  const st = useCompare();
  if (!st.cmp || !st.cid || !st.sid) return <Empty t={t} />;
  const { cmp, cid, sid } = st;
  const start = (sentence: string) =>
    client.request("op", { op: "compare.start_round", args: { compare: cid, sentence, conditions: st.active.map((c) => c.id) } })
      .catch((e: Error) => client.report(e));
  const next = () => {
    const i = cmp.sentences.findIndex((s) => s.id === sid);
    const n = cmp.sentences[(i + 1) % cmp.sentences.length].id;
    cmpPlayer.stop();
    compareView.set({ sentence: n, time: 0, range: null });
    void start(n);
  };
  const r = st.blind ?? [...cmp.rounds].reverse().find((x) => x.sentence === sid) ?? null;
  if (!r) {
    return (
      <div className="abody cm-blind">
        <p className="mono">{t("cmp.blind_intro")}</p>
        <div className="cm-cmds">
          <button className="tbtn primary" disabled={st.active.length < 2} onClick={() => void start(sid)}>{t("cmp.start")}</button>
        </div>
      </div>
    );
  }
  const base = { compare: cid, round: r.id };
  const scored = r.order.filter((c) => r.scores[c]).length;
  return (
    <div className="abody cm-blind">
      <p className="mono">{t(r.revealed ? "cmp.revealed" : "cmp.blind_hint")}</p>
      <div className="items">
        {r.order.map((id, k) => {
          const c = cmp.conditions.find((x) => x.id === id);
          const playing = cmpPlayer.playing === id;
          return (
            <div key={id} className={"item" + (playing ? " playing" : "")}>
              <button className="x" title={t("cmp.play_cond")} aria-pressed={playing}
                onClick={() => (playing ? cmpPlayer.stop() : void playCondition(id).then(reportPlay(t)))}>
                X{k + 1} {playing ? "■" : "▶"}
              </button>
              <span className="score">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button key={n} aria-pressed={r.scores[id] === n} title={t("cmp.score_" + n)}
                    onClick={() => void client.op("compare.score", { ...base, condition: id, value: r.scores[id] === n ? null : n })}>{n}</button>
                ))}
              </span>
              {r.revealed && c && <span className="who mono clip">= {c.id} · {speakerName(c)}</span>}
              <Comment key={r.id + id} value={r.comments[id] ?? ""} placeholder={t("cmp.comment")}
                onCommit={(text) => void client.op("compare.comment", { ...base, condition: id, text })} />
            </div>
          );
        })}
      </div>
      <div className="cm-cmds">
        {!r.revealed && <button className="tbtn primary" onClick={() => void client.op("compare.reveal", base)}
          title={scored < r.order.length ? t("cmp.reveal_partial") : undefined}>{t("cmp.reveal")}</button>}
        {r.revealed && <button className="tbtn" disabled={st.active.length < 2} onClick={() => void start(sid)}>{t("cmp.again")}</button>}
        <button className="tbtn" disabled={st.active.length < 2} onClick={next}>{t("cmp.next")} ▸</button>
        <span className="mono clip">{t("cmp.saved_to")}</span>
      </div>
    </div>
  );
}

function Comment({ value, placeholder, onCommit }: { value: string; placeholder: string; onCommit: (s: string) => void }) {
  const [text, setText] = useState<string | null>(null);
  const commit = () => { if (text !== null && text.trim() !== value) onCommit(text); setText(null); };
  return (
    <input className="cmt" value={text ?? value} placeholder={placeholder} aria-label={placeholder}
      onChange={(e) => setText(e.target.value)} onBlur={commit}
      onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "Escape") setText(null); }} />
  );
}

// ---------------------------------------------------------------------------
// Measurements

export function MeasureInfo() {
  return <span className="mono clip">Hz · st · mora/s · dB</span>;
}

export function Measure({ t }: { t: T }) {
  const st = useCompare();
  if (!st.cmp || !st.cid) return <Empty t={t} />;
  if (st.blind) return <Empty t={t} text={t("cmp.measure_hidden")} />;
  const res = results(st);
  const f = (x: number | undefined, d = 0) => (x === undefined ? "—" : x.toFixed(d));
  return (
    <div className="abody cm-measure">
      <table>
        <thead>
          <tr>
            <th />
            <th title={t("cmp.m_f0_title")}>{t("cmp.m_f0")}</th>
            <th title={t("cmp.m_range_title")}>{t("cmp.m_range")}</th>
            <th>F1 /a/</th>
            <th>F2 /i/</th>
            <th>{t("cmp.m_rate")}</th>
            <th title={t("cmp.m_loud_title")}>{t("cmp.m_loud")}</th>
            <th title={t("cmp.m_score_title")}>{t("cmp.m_score")}</th>
          </tr>
        </thead>
        <tbody>
          {st.cmp.conditions.map((c) => {
            const it = itemOf(st, c);
            const m = it.view?.measure;
            return (
              <tr key={c.id} className={st.cond?.id === c.id ? "sel" : ""}>
                <td><LineKey i={styleIndex(st, c)} /> {c.id}</td>
                <td>{f(m?.f0_mean)}</td>
                <td>{f(m?.f0_range, 1)}</td>
                <td>{f(m?.f1_a)}</td>
                <td>{f(m?.f2_i)}</td>
                <td>{f(m?.rate, 1)}</td>
                <td>{f(it.sound?.loud, 1)}</td>
                <td>{res[c.id]?.mean != null ? `${res[c.id].mean!.toFixed(1)} (${res[c.id].n})` : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="cm-hint">{t("cmp.m_note")}</p>
    </div>
  );
}

export function CondSettingsInfo() {
  const st = useCompare();
  return st.cond && !st.blind ? <span className="mono clip">{st.cond.id}</span> : null;
}

/** The settings of the chosen condition, under its row in the list. */
function CondDetail({ t, st, cid, c }: { t: T; st: CompareState; cid: string; c: Condition }) {
  return c.kind === "audio" ? <AudioDetail t={t} st={st} cid={cid} c={c} /> : <SpeakerDetail t={t} st={st} cid={cid} c={c} />;
}

function SpeakerDetail({ t, st, cid, c }: { t: T; st: CompareState; cid: string; c: SpeakerCondition }) {
  const [path, setPath] = useState<string | null>(null);
  const pathRef = useRef<HTMLInputElement>(null);
  const base = { compare: cid, condition: c.id };
  const s = c.settings;
  const set = (key: string, value: unknown) => void client.op("compare.set_condition", { ...base, key, value });
  const speakers = client.project?.speakers ?? {};
  const open = openSpeaker(c);
  const mean = itemOf(st, c).view?.measure.f0_mean ?? 218;
  return (
    <div className="params cm-detail" onClick={(e) => e.stopPropagation()}>
      <div className="group">
        <div className="param wide">
          <span className="mono clip">{t("speak.speaker")}</span>
          <select className="pick mono" value={open ?? ""} aria-label={t("speak.speaker")}
            onChange={(e) => { if (e.target.value) set("speaker", e.target.value); }}>
            {!open && <option value="">{speakerName(c)} ({t("cmp.file")})</option>}
            {Object.keys(speakers).map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </div>
        <div className="param wide">
          <span className="mono clip">{t("cmp.file")}</span>
          <input ref={pathRef} className="v mono cm-path" value={path ?? c.speaker} title={c.speaker} aria-label={t("cmp.path")}
            onChange={(e) => setPath(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") pathRef.current?.blur(); if (e.key === "Escape") setPath(null); }}
            onBlur={() => { if (path !== null && path.trim() && path.trim() !== c.speaker) set("speaker", path.trim()); setPath(null); }} />
        </div>
        <p className="sp-note">{t(open ? "cmp.live_note" : "cmp.file_note")}</p>
      </div>
      <div className="group">
        <div className={"param wide" + (s.rules !== DEFAULT_RULES ? " edited" : "")}>
          <span className="mono clip">{t("speak.rules")}</span>
          <select className="pick mono" value={s.rules} aria-label={t("speak.rules")} onChange={(e) => set("rules", e.target.value)}>
            {RULE_SETS.map(([v, k]) => <option key={v} value={v}>{t(k)}</option>)}
          </select>
        </div>
        <div className={"param wide" + (s.f0 !== "learned" ? " edited" : "")}>
          <span className="mono clip">{t("speak.f0model")}</span>
          <select className="pick mono" value={s.f0} aria-label={t("speak.f0model")} onChange={(e) => set("f0", e.target.value)}>
            <option value="learned">{t("speak.f0_learned")}</option>
            <option value="rule">{t("speak.f0_rule")}</option>
          </select>
        </div>
        <ValueRow wide label={t("speak.rate") + " [×]"} min={0.5} max={2} value={s.rate} edited={s.rate !== 1}
          op="compare.set_condition" args={{ ...base, key: "rate" }} />
        <ValueRow wide label={t("speak.mean") + " [Hz]"} min={100} max={400} value={s.mean ?? mean}
          edited={s.mean !== null} op="compare.set_condition" args={{ ...base, key: "mean" }} />
        <ValueRow wide label={t("speak.range") + " [×]"} min={0} max={2.5} value={s.range} edited={s.range !== 1}
          op="compare.set_condition" args={{ ...base, key: "range" }} />
        <div className="sp-cmds">
          <button className="tbtn" disabled={s.mean === null} onClick={() => set("mean", null)}>{t("speak.mean_auto")}</button>
        </div>
      </div>
      <div className="group">
        <div className="sp-cmds">
          <button className="tbtn danger" onClick={() => void client.op("compare.delete_condition", base)}>{t("cmp.delete_cond")}</button>
        </div>
      </div>
    </div>
  );
}

/** An audio-file condition: its name, its folder, and which sentences have a file. */
function AudioDetail({ t, st, cid, c }: { t: T; st: CompareState; cid: string; c: AudioCondition }) {
  const base = { compare: cid, condition: c.id };
  const set = (key: string, value: unknown) => void client.op("compare.set_condition", { ...base, key, value });
  const files = Object.values(c.files);
  const folder = files.length ? files[0].replace(/[\\/][^\\/]*$/, "") : "";
  return (
    <div className="params cm-detail" onClick={(e) => e.stopPropagation()}>
      <div className="group">
        <TextRow label={t("cmp.name")} value={c.name} onCommit={(v) => set("name", v)} />
        <TextRow label={t("cmp.folder")} value={folder} onCommit={(v) => set("folder", v)} />
        <p className="sp-note">{t("cmp.audio_note")}</p>
      </div>
      <div className="group cm-files">
        {st.cmp!.sentences.map((s) => (
          <div key={s.id} className="param wide" title={c.files[s.id]}>
            <span className="mono clip">{s.id}</span>
            <span className={"mono clip" + (c.files[s.id] ? "" : " missing")}>
              {c.files[s.id] ? c.files[s.id].split(/[\\/]/).pop() : t("cmp.no_file")}
            </span>
          </div>
        ))}
      </div>
      <div className="group">
        <div className="sp-cmds">
          <button className="tbtn danger" onClick={() => void client.op("compare.delete_condition", base)}>{t("cmp.delete_cond")}</button>
        </div>
      </div>
    </div>
  );
}

function TextRow({ label, value, onCommit }: { label: string; value: string; onCommit: (v: string) => void }) {
  const [text, setText] = useState<string | null>(null);
  const ref = useRef<HTMLInputElement>(null);
  return (
    <div className="param wide">
      <span className="mono clip">{label}</span>
      <input ref={ref} className="v mono cm-path" value={text ?? value} title={value} aria-label={label}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter") ref.current?.blur(); if (e.key === "Escape") setText(null); }}
        onBlur={() => { if (text !== null && text.trim() && text.trim() !== value) onCommit(text.trim()); setText(null); }} />
    </div>
  );
}

/** Which compare the workspace shows (when several are open), and opening a
 *  `.compare.json` (one an experiment wrote, say). */
function CompareFile({ t, cid }: { t: T; cid: string }) {
  const [path, setPath] = useState<string | null>(null);
  const cs = client.project?.compares ?? {};
  const open = () => {
    const p = path?.trim();
    if (!p) { setPath(null); return; }
    client.request<string>("open_compare", { path: p })
      .then((id) => { compareView.set({ compare: id, sentence: null, cond: null, solo: [], mute: [] }); setPath(null); })
      .catch((e: Error) => client.report(e));
  };
  return (
    <div className="cm-file">
      {path === null ? (
        <>
          <select className="pick mono" value={cid} aria-label={t("cmp.compare")} title={cs[cid]?.path ?? undefined}
            onChange={(e) => compareView.set({ compare: e.target.value, sentence: null, cond: null, solo: [], mute: [] })}>
            {Object.keys(cs).map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
          <button className="tbtn framed" onClick={() => setPath("")}>{t("cmp.open")}</button>
        </>
      ) : (
        <input className="mono" autoFocus value={path} placeholder={t("cmp.open_path")} aria-label={t("cmp.open_path")}
          onChange={(e) => setPath(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") open(); if (e.key === "Escape") setPath(null); }}
          onBlur={() => { if (!path.trim()) setPath(null); }} />
      )}
    </div>
  );
}

export { switchTo };
