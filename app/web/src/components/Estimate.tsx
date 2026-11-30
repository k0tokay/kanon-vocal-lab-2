// Editors of the estimate workspace (README: 推定). Every estimator returns the
// same kind of proposal, so the sources, the estimator list, the timeline, the
// proposal table and the check are common; only the details editor may have a
// view of its own per estimator (DETAILS), with a generic one for the others.
//
// Conventions of a proposal's `view` the screen draws when they are there:
//   segments {names, t0, t1}     the source cut into the target's phonemes
//   points [[mora, t, hz, base]] F0 points on the F0 lane
//   tracks [{id, label, min, max, mid?, state?}]  frame tracks (view[id], one per view.step);
//                                view[state][i] == "unreliable": a hollow dot, no value
// and of a "labels" row: estimate [{t0, t1, <unit>, label}] drawn on the track named by its unit
// ("unknown": "—").

import { Fragment, useEffect, useState, type ReactNode } from "react";
import type { T } from "../i18n";
import { player, usePlayer } from "../player";
import { client, useClient } from "../store";
import {
  addedFiles, estimateData, estimateState as estimateStateNow, estimateView, setAddedFiles, specKey, useEstimate,
  type EstimateState, type EstimatorInfo, type Measures, type Proposal, type Row, type SourceSpec,
} from "../estimate";
import { useSize } from "./plots";

// ---------------------------------------------------------------------------
// helpers

function Empty({ t, text }: { t: T; text?: string }) {
  const c = useClient();
  return <div className="abody empty">{text ?? (c.project ? t("est.no_source") : t("loading"))}</div>;
}

const clip = (text: string) => <span className="mono clip" title={text}>{text}</span>;

export function fmt(v: unknown, digits?: number): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return "—";
  const a = Math.abs(v);
  return v.toFixed(digits ?? (a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3));
}

const median = (a: number[]) => {
  const b = a.filter((x) => Number.isFinite(x)).sort((x, y) => x - y);
  return b.length ? (b.length % 2 ? b[(b.length - 1) / 2] : (b[b.length / 2 - 1] + b[b.length / 2]) / 2) : NaN;
};

/** A translated string if the key exists, else the fallback (an estimator the screen
 *  does not know yet still shows the server's own words). */
const tr = (t: T, key: string, fallback: string) => { const s = t(key); return s === key ? fallback : s; };

export const estLabel = (t: T, e: { id: string; label: string }) => tr(t, `est.${e.id}`, e.label);
const kindLabel = (t: T, k: string) => tr(t, `est.kind.${k}`, k);
const rowLabel = (t: T, p: Proposal, r: Row) => tr(t, `est.${p.estimator}.row.${r.id}`, r.label);

/** "what -> where": the features it reads and the addresses it writes. */
function whatWhere(t: T, e: EstimatorInfo) {
  const own = t(`est.${e.id}.line`);
  if (own !== `est.${e.id}.line`) return own;
  const where = e.writes.map((w) => w.address ?? t("est.view_only"));
  return `${e.reads.join(" · ")} → ${[...new Set(where)].join(" · ")}`;
}

const isLabelItem = (x: unknown): x is Record<string, unknown> & { t0: number; t1: number; label: string } =>
  !!x && typeof x === "object" && "t0" in (x as object) && "label" in (x as object);

/** A value of a proposal row, shortly. */
function short(t: T, v: unknown, r: Row): string {
  if (v == null) return "—";
  if (typeof v === "number") return fmt(v) + (r.unit && r.kind === "static" ? " " + r.unit : "");
  if (Array.isArray(v)) {
    if (v.every(isLabelItem)) {
      const n: Record<string, number> = {};
      v.forEach((x) => { n[x.label] = (n[x.label] ?? 0) + 1; });
      return Object.entries(n).map(([k, c]) => `${k === "unknown" ? "—" : tr(t, "est.label." + k, k)} ${c}`).join(" · ");
    }
    return v.length ? t("est.points", { n: v.length }) : "—";
  }
  if (typeof v === "object") {
    const n = Object.keys(v as object).length;
    return n ? t("est.points", { n }) : "—";
  }
  return String(v);
}

function spread(v: unknown): string {
  if (typeof v === "number") return fmt(v);
  const vals = Array.isArray(v) ? v : v && typeof v === "object" ? Object.values(v as object) : [];
  const m = median(vals.filter((x): x is number => typeof x === "number"));
  return Number.isFinite(m) ? "~" + fmt(m) : "";
}

function sourceName(t: T, s: SourceSpec): string {
  if (s.kind === "audio") return s.path.split(/[\\/]/).pop() ?? s.path;
  if (s.kind === "jvs") return `${s.speaker} ${s.file}`;
  const se = client.project?.talks[s.talk]?.sentences[s.sentence];
  return t("est.model_of", { text: se?.text ?? s.sentence });
}

async function playKey(key: string, range?: [number, number] | null) {
  player.stop();
  await player.playUrl(`/api/score_wav?key=${key}`, range ? range[0] : 0, range ? range[1] : undefined);
}

/** ▶ in the status bar and Space: the source (its selected stretch). */
export function playSource(onError: (m: string) => void) {
  const st = estimateStateNow();
  if (player.status !== "idle") { player.stop(); return; }
  if (st.info?.status !== "done") return;
  playKey(st.info.value.sound.key, st.v.range).catch((e: Error) => onError(e.message));
}

// ---------------------------------------------------------------------------
// Sources

export function SourcesInfo({ t }: { t: T }) {
  const st = useEstimate();
  if (!st.source) return null;
  const d = st.info?.status === "done" ? ` · ${st.info.value.duration.toFixed(1)} s` : "";
  return clip(sourceName(t, st.source) + d);
}

export function Sources({ t }: { t: T }) {
  const c = useClient();
  const st = useEstimate();
  const v = st.v;
  const [adding, setAdding] = useState(false);
  useEffect(() => { estimateData.wantJvs(); });
  const jvs = estimateData.jvs;
  const spk = v.jvsSpeaker ?? (jvs && jvs !== "none" ? jvs.speakers[0] : null) ?? null;
  useEffect(() => { if (spk) estimateData.wantUtterances(spk); }, [spk]);
  const sel = st.source ? specKey(st.source) : null;
  const pick = (s: SourceSpec) => estimateView.set({ source: s, range: null, time: 0, row: null });
  const item = (s: SourceSpec, name: string, right: ReactNode, extra?: ReactNode) => (
    <div key={specKey(s)} className={"est-item" + (sel === specKey(s) ? " sel" : "")}>
      <button className="pick" onClick={() => pick(s)} title={name}>
        <span className="clip mono">{name}</span><span className="mono r">{right}</span>
      </button>
      {extra}
    </div>
  );
  const files = addedFiles();
  const talks = Object.entries(c.project?.talks ?? {});
  return (
    <div className="abody est-list">
      <div className="group">
        <h3>{t("est.recordings")}</h3>
        {files.map((f) => item({ kind: "audio", path: f.path, recording: f.recording },
          f.path.split(/[\\/]/).pop() ?? f.path, f.recording ? t("est.own") : "",
          <button className="hbtn" title={t("est.remove")}
            onClick={() => setAddedFiles(files.filter((x) => x.path !== f.path))}>×</button>))}
        {adding ? <AddFile t={t} onDone={(f) => {
          setAdding(false);
          if (!f) return;
          setAddedFiles([...files.filter((x) => x.path !== f.path), f]);
          pick({ kind: "audio", path: f.path, recording: f.recording });
        }} /> : <button className="tbtn addrow" onClick={() => setAdding(true)}>+ {t("est.add_file")}</button>}
        <p className="est-note">{t("est.recordings_note")}</p>
      </div>
      <div className="group">
        <h3>{t("est.jvs")}</h3>
        {jvs === "none" ? <p className="est-note">{t("est.jvs_none")}</p> : <>
          <div className="est-ctl">
            <select value={spk ?? ""} onChange={(e) => estimateView.set({ jvsSpeaker: e.target.value })}>
              {(jvs?.speakers ?? []).map((s) => <option key={s}>{s}</option>)}
            </select>
          </div>
          <div className="est-scroll">
            {spk && (estimateData.utterances.get(spk) ?? []).map((u) => {
              const [set, file] = u.split("/");
              return item({ kind: "jvs", speaker: spk, set, file }, file, set === "parallel100" ? "" : set);
            })}
          </div>
          <p className="est-note">{t("est.jvs_note")}</p>
        </>}
      </div>
      <div className="group">
        <h3>{t("est.model")}</h3>
        {talks.flatMap(([tid, tk]) => tk.order.map((sid) =>
          item({ kind: "model", talk: tid, sentence: sid }, tk.sentences[sid]?.text || sid,
            tk.sentences[sid]?.speaker ?? "")))}
        {!talks.length && <p className="est-note">{t("est.model_none")}</p>}
        <p className="est-note">{t("est.model_note")}</p>
      </div>
    </div>
  );
}

function AddFile({ t, onDone }: { t: T; onDone: (f: { path: string; recording: boolean } | null) => void }) {
  const [path, setPath] = useState("");
  const [own, setOwn] = useState(true);
  return (
    <form className="est-add" onSubmit={(e) => { e.preventDefault(); onDone(path.trim() ? { path: path.trim(), recording: own } : null); }}
      onKeyDown={(e) => { if (e.key === "Escape") onDone(null); }}>
      <input autoFocus className="mono" placeholder={t("est.path_placeholder")} value={path} spellCheck={false}
        onChange={(e) => setPath(e.target.value)} />
      <label className="est-tick"><input type="checkbox" checked={own} onChange={(e) => setOwn(e.target.checked)} />
        {t("est.own_recording")}</label>
      <span className="est-ctl">
        <button type="button" className="tbtn" onClick={() => onDone(null)}>{t("save.cancel")}</button>
        <button type="submit" className="tbtn primary" disabled={!path.trim()}>{t("est.add")}</button>
      </span>
    </form>
  );
}

// ---------------------------------------------------------------------------
// Estimators (the registry), the target sentence, run

export function EstimatorsInfo({ t }: { t: T }) {
  return <span className="mono clip">{t("est.what_where")}</span>;
}

export function Estimators({ t }: { t: T }) {
  const c = useClient();
  const st = useEstimate();
  const talks = Object.entries(c.project?.talks ?? {});
  const run = st.run;
  const can = !!st.est?.enabled && !!st.source && (!st.est.needs_target || !!st.target) && run?.status !== "loading";
  return (
    <div className="abody est-list">
      {st.estimators.map((e) => (
        <div key={e.id} className={"est-item est" + (st.est?.id === e.id ? " sel" : "") + (e.enabled ? "" : " off")}>
          <button className="pick" onClick={() => estimateView.set({ estimator: e.id, row: null })}
            title={e.enabled ? e.note : e.why}>
            <span className="clip">{estLabel(t, e)}</span>
            <span className="mono r">{e.enabled ? [...new Set(e.writes.map((w) => kindLabel(t, w.kind)))].join(" + ")
              : t("est.not_ready")}</span>
          </button>
          <p className="est-note sub">{whatWhere(t, e)}</p>
        </div>
      ))}
      <div className="group est-target">
        <h3>{t("est.target")}</h3>
        <div className="est-ctl">
          <select value={st.target ? JSON.stringify(st.target) : ""}
            onChange={(e) => estimateView.set({ target: e.target.value ? JSON.parse(e.target.value) : null, row: null })}>
            <option value="">{t("est.no_target")}</option>
            {talks.flatMap(([tid, tk]) => tk.order.map((sid) => (
              <option key={tid + sid} value={JSON.stringify({ talk: tid, sentence: sid })}>
                {(tk.path?.split(/[\\/]/).pop() ?? tid) + " · " + (tk.sentences[sid]?.text || sid)}
              </option>)))}
          </select>
        </div>
        <p className="est-note">{st.est?.needs_target ? t("est.target_needed") : t("est.target_optional")}</p>
        <div className="est-ctl">
          <button className="tbtn primary" disabled={!can}
            onClick={() => st.est && st.source && estimateData.start(st.est.id, st.source, st.target)}>
            {run?.status === "loading" ? t("est.running") : t("est.run")}
          </button>
          {!st.source && <span className="mono">{t("est.choose_source")}</span>}
          {st.est && !st.est.enabled && <span className="mono">{st.est.why}</span>}
        </div>
        {run?.status === "error" && <p className="est-note err">{run.error}</p>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Timeline

const LAB = 112;
const H = { ruler: 24, wave: 64, ph: 24, f0: 120, level: 48, track: 96 };

export function TimeInfo({ t }: { t: T }) {
  const st = useEstimate();
  const r = st.v.range;
  return r ? clip(t("est.selection", { a: r[0].toFixed(2), b: r[1].toFixed(2) })) : null;
}

export function Time({ t }: { t: T }) {
  const st = useEstimate();
  const p = usePlayer();
  const [ref, size] = useSize<HTMLDivElement>();
  return <div className="abody sp-sent est-time" ref={ref}>{body()}</div>;

  function body(): ReactNode {
    if (!st.source) return <Empty t={t} />;
    if (st.info?.status === "error") return <Empty t={t} text={st.info.error} />;
    if (st.info?.status !== "done") return <Empty t={t} text={t("est.reading")} />;
    const info = st.info.value;
    const feat = st.features?.status === "done" ? st.features.value : null;
    const view = st.proposal?.view ?? {};
    const dur = info.duration;
    const pxs = Math.max(60, (size.w - LAB - 16) / dur);
    const W = Math.ceil(dur * pxs) + 8;
    const X = (s: number) => s * pxs;
    const v = st.v;
    const head = p.status === "playing" ? p.position : v.time;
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
        estimateView.set({ range: [Math.min(t0, t1), Math.max(t0, t1)] });
      };
      const up = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        if (!dragged) { player.stop(); estimateView.set({ time: t0, range: null }); }
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    };
    const steps = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2];
    const major = steps.find((s) => s * pxs >= 64) ?? 2, minor = steps.find((s) => s * pxs >= 8) ?? 0.5;
    const ticks: ReactNode[] = [];
    for (let i = 0; i * minor <= dur + 1e-9; i++) {
      const x = X(i * minor), isMajor = Math.abs((i * minor) / major - Math.round((i * minor) / major)) < 1e-6;
      ticks.push(<line key={"l" + i} className={"tick" + (isMajor ? "" : " minor")} x1={x} x2={x} y1={isMajor ? 10 : 16} y2={24} />);
      if (isMajor) ticks.push(<text key={"t" + i} x={x + 4} y={14}>{(i * minor).toFixed(major < 0.1 ? 2 : 1)}</text>);
    }

    // the sound
    const s = atob(info.sound.envelope.data), env = new Int8Array(s.length);
    for (let i = 0; i < s.length; i++) env[i] = s.charCodeAt(i) << 24 >> 24;
    const { step, count } = info.sound.envelope;
    let top = "", bot = "";
    for (let px = 0; px < W - 8; px += 1) {
      const a = Math.floor(px / pxs / step), b = Math.max(a + 1, Math.floor((px + 1) / pxs / step));
      let lo = 0, hi = 0;
      for (let j = a; j < Math.min(count, b); j++) { lo = Math.min(lo, env[2 * j]); hi = Math.max(hi, env[2 * j + 1]); }
      top += `${px},${(H.wave / 2 - (hi / 127) * (H.wave / 2 - 2)).toFixed(1)} `;
      bot = `${px},${(H.wave / 2 - (lo / 127) * (H.wave / 2 - 2)).toFixed(1)} ` + bot;
    }

    // phonemes: the proposal's alignment, and the corpus labels when there are any
    const seg = view.segments as { names: string[]; t0: number[]; t1: number[] } | undefined;
    const phLane = (items: [string, number, number][]) => items.map(([name, a, b], i) => {
      const x0 = X(a), w = Math.max(1, X(b - a));
      const vowel = /^[aiueoAIUEO]$/.test(name), pause = !name || name === "pau" || name === "sil";
      return (
        <g key={i} className={"ph" + (vowel ? " v" : "") + (pause ? " pause" : "")}>
          <title>{`${name || t("speak.pause")} · ${((b - a) * 1000).toFixed(0)} ms`}</title>
          <rect x={x0 + 0.5} y={2} width={Math.max(0, w - 1)} height={H.ph - 4} />
          {w > 12 && !pause && <text x={x0 + w / 2} y={16}>{name}</text>}
        </g>
      );
    });

    // F0 [Hz, log]
    const f0 = (feat?.f0 ?? []).map((x) => x ?? 0);
    const pts = (view.points as [number, number, number, number][] | undefined) ?? [];
    const vals = [...f0.filter((x) => x > 0), ...pts.map((q) => q[2])];
    const lo = (vals.length ? Math.min(...vals) : 100) / 1.1, hi = (vals.length ? Math.max(...vals) : 400) * 1.1;
    const Yf = (f: number) => 8 + (1 - Math.log(f / lo) / Math.log(hi / lo)) * (H.f0 - 16);
    const f0Body: ReactNode[] = [];
    for (const g of [50, 75, 100, 150, 200, 250, 300, 400, 500, 600, 800]) {
      if (g <= lo || g >= hi) continue;
      f0Body.push(<line key={"g" + g} className="grid" x1={0} x2={W} y1={Yf(g)} y2={Yf(g)} />);
      f0Body.push(<text key={"gt" + g} x={4} y={Yf(g) - 2}>{g}</text>);
    }
    if (feat) {
      const fs = feat.step, parts: string[][] = [[]];
      for (let px = 0; px < W - 8; px += 2) {
        const i = Math.round(px / pxs / fs);
        if (!(f0[i] > 0)) { if (parts[parts.length - 1].length) parts.push([]); continue; }
        parts[parts.length - 1].push(`${px},${Yf(f0[i]).toFixed(1)}`);
      }
      parts.filter((q) => q.length > 1).forEach((q, k) => f0Body.push(<polyline key={"f" + k} className="est-line" points={q.join(" ")} />));
    }
    pts.forEach(([k, tt, hz]) => f0Body.push(<circle key={"p" + k} className="est-dot e" cx={X(tt)} cy={Yf(hz)} r={3}>
      <title>{`${fmt(hz)} Hz`}</title></circle>));

    // level [dB re the loudest frame]
    const lvl = (feat?.level ?? []).map((x) => x ?? -60);
    const Yl = (d: number) => 4 + (-Math.max(-60, d) / 60) * (H.level - 8);
    let lvlPts = "";
    if (feat) for (let px = 0; px < W - 8; px += 2) {
      const i = Math.round(px / pxs / feat.step);
      if (i < lvl.length) lvlPts += `${px},${Yl(lvl[i]).toFixed(1)} `;
    }

    // tracks the proposal declares, with the labels rows drawn on them
    const tracks = ((view.tracks as { id: string; label: string; min: number; max: number; mid?: number; state?: string }[]) ?? [])
      .map((tk) => {
        const vs = (view[tk.id] as (number | null)[]) ?? [];
        const stt = tk.state ? (view[tk.state] as string[]) : null;
        const ts = (view.step as number) ?? 0.005;
        const Y = (x: number) => 6 + (1 - (x - tk.min) / (tk.max - tk.min)) * (H.track - 22);
        const strip = H.track - 6;
        const out: ReactNode[] = [];
        if (tk.mid != null) out.push(<line key="mid" className="grid" x1={0} x2={W} y1={Y(tk.mid)} y2={Y(tk.mid)} />);
        out.push(<line key="strip" className="grid" x1={0} x2={W} y1={strip - 6} y2={strip - 6} />);
        out.push(<text key="lmax" x={4} y={Y(tk.max) + 10}>{tk.max}</text>, <text key="lmin" x={4} y={Y(tk.min) - 2}>{tk.min}</text>);
        let last = -9;
        vs.forEach((x, i) => {
          const px = X(i * ts);
          if (px - last < 2) return;
          if (stt?.[i] === "unreliable") { last = px; out.push(<circle key={i} className="est-dot hollow" cx={px} cy={strip} r={2} />); return; }
          if (x == null) return;
          last = px;
          out.push(<circle key={i} className="est-dot" cx={px} cy={Y(x)} r={1.5} />);
        });
        for (const r of st.proposal?.rows ?? []) {
          if (r.kind !== "labels" || r.unit !== tk.id || !Array.isArray(r.estimate)) continue;
          r.estimate.filter(isLabelItem).forEach((it, k) => {
            const val = it[tk.id] as number | null;
            const x0 = X(it.t0), x1 = X(it.t1);
            out.push(val == null
              ? <text key={"u" + k} className="est-unknown" x={(x0 + x1) / 2} y={Y((tk.min + tk.max) / 2)}>—</text>
              : <line key={"v" + k} className="est-median" x1={x0} x2={x1} y1={Y(val)} y2={Y(val)} />);
          });
        }
        return { tk, body: out };
      });

    const over = (h: number) => (
      <>
        {range && <rect className="sp-range" x={X(range[0])} y={0} width={X(range[1] - range[0])} height={h} />}
        <line className="sp-head" x1={X(head)} x2={X(head)} y1={0} y2={h} />
      </>
    );
    const lane = (key: string, name: ReactNode, unit: string, h: number, body: ReactNode, cls = "") => (
      <div className={"sp-lane " + cls} key={key}>
        <div className="sp-lab" style={{ height: h }}>
          <span className="n clip">{name}</span>
          {unit && <span className="u clip">{unit}</span>}
        </div>
        <div className="sp-trk" style={{ height: h }}>
          <svg width={W} height={h} onPointerDown={key === "ruler" ? rulerDown : undefined}>{body}{key !== "ruler" && over(h)}</svg>
        </div>
      </div>
    );
    return (
      <div className="sp-lanes">
        <div className="sp-lanes-in" style={{ width: LAB + W }}>
          {lane("ruler", t("speak.lane_t"), "", H.ruler, <>
            {ticks}
            {range && <rect className="rangebar" x={X(range[0])} y={20} width={X(range[1] - range[0])} height={4} />}
            <path className="headmark" d={`M${X(head) - 5} 12 h10 l-5 8 z`} />
          </>, "ruler")}
          {lane("wave", t("est.lane_wave"), info.recording ? t("est.own") : "", H.wave, <polygon className="wave" points={top + bot} />)}
          {seg && lane("ph", `${t("est.lane_ph")} · ${t("est.aligned")}`, "", H.ph,
            phLane(seg.names.map((n, i) => [n, seg.t0[i], seg.t1[i]] as [string, number, number])))}
          {info.labels && lane("lab", `${t("est.lane_ph")} · ${t("est.corpus")}`, "", H.ph, phLane(info.labels))}
          {lane("f0", "F0", "Hz", H.f0, feat ? f0Body : <text x={4} y={20}>{t("est.measuring")}</text>)}
          {lane("level", t("est.lane_level"), "dB", H.level, <polyline className="est-line" points={lvlPts} />)}
          {tracks.map(({ tk, body }) => lane("tk" + tk.id, tr(t, "est.track." + tk.id, tk.label),
            tk.state ? t("est.hollow") : "", H.track, body))}
        </div>
      </div>
    );
  }
}

// ---------------------------------------------------------------------------
// Proposal

export function RowsInfo({ t }: { t: T }) {
  return <span className="mono clip">{t("est.nothing_until")}</span>;
}

export function Rows({ t }: { t: T }) {
  const st = useEstimate();
  const p = st.proposal;
  if (!st.est) return <Empty t={t} />;
  if (st.run?.status === "loading") return <Empty t={t} text={t("est.running")} />;
  if (!p) return <Empty t={t} text={t("est.no_proposal")} />;
  const ticked = new Set(estimateData.tickedRows(p));
  const focus = st.v.row ?? p.rows[0]?.id;
  return (
    <div className="abody est-list">
      <table className="est-table rows">
        <thead><tr><th /><th>{t("est.address")}</th><th>{t("est.now")}</th><th>{t("est.estimate")}</th><th>±</th></tr></thead>
        <tbody>
          {p.rows.map((r) => {
            const can = r.applicable && !!r.address;
            return (
              <tr key={r.id} className={(ticked.has(r.id) ? "on" : "") + (focus === r.id ? " focus" : "")}
                onClick={() => estimateView.set({ row: r.id })}>
                <td onClick={(e) => e.stopPropagation()}>
                  {can ? <input type="checkbox" checked={ticked.has(r.id)} aria-label={rowLabel(t, p, r)}
                    onChange={(e) => estimateData.tick(p, r.id, e.target.checked)} /> : <span title={t("est.view_only")}>·</span>}
                </td>
                <td className="clip" title={r.address ?? t("est.view_only")}>
                  {rowLabel(t, p, r)}<span className="addr">{r.address ? r.address.split("/").pop() : t("est.view_only")}</span>
                </td>
                <td>{short(t, r.current, r)}</td>
                <td className="e">{short(t, r.estimate, r)}</td>
                <td>{spread(r.uncertainty)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="est-note">{t("est.rows_note")}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Check and apply

export function CheckInfo({ t }: { t: T }) {
  return <span className="mono clip">{t("est.one_step")}</span>;
}

export function CheckApply({ t }: { t: T }) {
  const c = useClient();
  const st = useEstimate();
  const p = st.proposal;
  const [busy, setBusy] = useState(false);
  if (!p) return <Empty t={t} text={t("est.no_proposal")} />;
  const chk = estimateData.check(p);
  const res = chk?.status === "done" ? chk.value : null;
  const rows = estimateData.tickedRows(p);
  const applied = estimateData.applied.get(p.id);
  const err = (m: string) => c.report(new Error(m));
  const speakNow = async () => {
    if (!p.target) return;
    const v = await client.request<{ key: string }>("score_sound", { ...p.target });
    await playKey(v.key);
  };
  const m = (k: "before" | "after", f: keyof Measures) => fmt(res?.[k]?.[f]);
  const derivedDocs = Object.keys(c.project?.derived ?? {});
  return (
    <div className="abody est-list est-check">
      <div className="est-ctl">
        <button className="tbtn" disabled={st.info?.status !== "done"}
          onClick={() => st.info?.status === "done" && playKey(st.info.value.sound.key, st.v.range).catch((e: Error) => err(e.message))}>
          ▶ {t("est.play_source")}</button>
        <button className="tbtn" disabled={!p.target} onClick={() => speakNow().catch((e: Error) => err(e.message))}>
          ▶ {t("est.play_now")}</button>
        <button className="tbtn" disabled={!res?.sound} onClick={() => res?.sound && playKey(res.sound.key).catch((e: Error) => err(e.message))}>
          ▶ {t("est.play_proposal")}</button>
      </div>
      <div className="est-ctl">
        <button className="tbtn" disabled={chk?.status === "loading"} onClick={() => estimateData.startCheck(p)}>
          {chk?.status === "loading" ? t("est.checking") : t("est.check")}</button>
        {chk?.status === "error" && <span className="err mono clip">{chk.error}</span>}
      </div>
      {res && (res.before || res.truth) && (
        <div className="est-kv">
          <span className="h" /><span className="h">{t("est.now")}</span><span className="h">{t("est.proposal")}</span>
          {res.before && <>
            <span>{t("est.m.f0_rmse")}</span><span>{m("before", "f0_rmse_st")}</span><span className="e">{m("after", "f0_rmse_st")}</span>
            <span>{t("est.m.mel")}</span><span>{m("before", "mel_distance_db")}</span><span className="e">{m("after", "mel_distance_db")}</span>
            {res.before.f0_rmse_truth_st !== undefined && <>
              <span>{t("est.m.f0_truth")}</span><span>{m("before", "f0_rmse_truth_st")}</span><span className="e">{m("after", "f0_rmse_truth_st")}</span>
            </>}
          </>}
          {res.truth && Object.entries(res.truth).map(([k, x]) => (
            <Fragment key={k}><span>{tr(t, "est.truth." + k, k)}</span><span /><span className="e">{fmt(x)}</span></Fragment>
          ))}
        </div>
      )}
      {res?.truth && <p className="est-note">{t("est.truth_note")}</p>}
      <div className="est-ctl">
        <button className="tbtn primary" disabled={busy || !rows.length} onClick={() => {
          setBusy(true);
          estimateData.apply(p).catch((e: Error) => c.report(e)).finally(() => setBusy(false));
        }}>{t("est.apply", { n: rows.length })}</button>
        {applied && <span className="mono clip">{t(applied.derived ? "est.applied_derived" : "est.applied",
          { rows: applied.rows.join(", ") })}</span>}
      </div>
      <p className="est-note">{p.recording ? t("est.derived_note") : t("est.not_recording")}</p>
      {derivedDocs.length > 0 && <p className="est-note warn">{t("est.derived_docs", { docs: derivedDocs.join(", ") })}</p>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Details: per estimator when it has its own, else the values of the chosen row

export function DetailInfo({ t }: { t: T }) {
  const st = useEstimate();
  if (!st.est) return null;
  const r = st.v.range;
  return clip(estLabel(t, st.est) + (r ? " · " + t("est.selection", { a: r[0].toFixed(2), b: r[1].toFixed(2) }) : ""));
}

export function Detail({ t }: { t: T }) {
  const st = useEstimate();
  if (!st.est) return <Empty t={t} />;
  const Own = DETAILS[st.est.id];
  if (Own) return <Own t={t} st={st} />;
  return <RowValues t={t} st={st} />;
}

function RowValues({ t, st }: { t: T; st: EstimateState }) {
  const p = st.proposal;
  if (!p) return <Empty t={t} text={t("est.no_proposal")} />;
  const r = p.rows.find((x) => x.id === st.v.row) ?? p.rows.find((x) => x.kind !== "static") ?? p.rows[0];
  if (!r) return <Empty t={t} text={t("est.no_proposal")} />;
  let items: [string, unknown, unknown, unknown][] = [];
  if (Array.isArray(r.estimate)) {
    items = r.estimate.filter(isLabelItem).map((it, i) => [String(it.key ?? i),
      `${fmt(it.t0, 2)}–${fmt(it.t1, 2)} s`, it[r.unit] ?? "—", it.label === "unknown" ? "—" : tr(t, "est.label." + it.label, it.label)]);
  } else if (r.estimate && typeof r.estimate === "object") {
    const e = r.estimate as Record<string, number>, cur = (r.current ?? {}) as Record<string, number>;
    const u = (r.uncertainty ?? {}) as Record<string, number>;
    items = [...new Set([...Object.keys(cur), ...Object.keys(e)])].map((k) => [k, cur[k], e[k], u[k]]);
  } else items = [[rowLabel(t, p, r), r.current, r.estimate, r.uncertainty]];
  const labels = Array.isArray(r.estimate);
  return (
    <div className="abody est-list">
      <p className="est-note">{rowLabel(t, p, r)} · {r.unit}{r.note ? " · " + r.note : ""}</p>
      <table className="est-table">
        <thead><tr><th>{t("est.key")}</th><th>{labels ? t("est.span") : t("est.now")}</th>
          <th>{labels ? r.unit : t("est.estimate")}</th><th>{labels ? t("est.label") : "±"}</th></tr></thead>
        <tbody>{items.map(([k, a, b, c]) => (
          <tr key={k}><td className="clip">{k}</td><td>{typeof a === "string" ? a : fmt(a)}</td>
            <td className="e">{typeof b === "string" ? b : fmt(b)}</td><td>{typeof c === "string" ? c : fmt(c)}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/** The glottis's details: the flow of the selection, its derivative's spectrum,
 *  chestness over F0, and the measures. Used by the chest/falsetto labels (and the
 *  glottis L2 estimator when it comes). */
function GlottisDetail({ t, st }: { t: T; st: EstimateState }) {
  const p = st.proposal;
  const feat = st.features?.status === "done" ? st.features.value : null;
  const range = st.v.range;
  const fl = st.source && range ? estimateData.flow(st.source, range[0], range[1]) : null;
  if (!st.source) return <Empty t={t} />;
  if (!feat) return <Empty t={t} text={t("est.measuring")} />;
  const step = feat.step;
  const f0 = (feat.f0 ?? []).map((x) => x ?? 0);
  const view = p?.view ?? {};
  const c = (view.c as (number | null)[] | undefined) ?? [];
  const state = (view.state as string[] | undefined) ?? feat.flow?.unreliable.map((u, i) => (u ? "unreliable" : f0[i] > 0 ? "ok" : "unvoiced")) ?? [];
  const h = feat.flow?.h1h2 ?? [], f1 = feat.flow?.f1 ?? [];
  const inSel = (i: number) => !range || (i * step >= range[0] && i * step < range[1]);
  const measures = (sel: boolean) => {
    const idx = f0.map((_, i) => i).filter((i) => f0[i] > 0 && (!sel || inSel(i)));
    const ok = idx.filter((i) => state[i] !== "unreliable");
    return {
      f0: median(idx.map((i) => f0[i])), f1: median(idx.map((i) => f1[i] ?? NaN)),
      h1h2: median(ok.map((i) => h[i] ?? NaN)), c: median(ok.map((i) => c[i] ?? NaN)),
      ok: ok.length, bad: idx.length - ok.length,
    };
  };
  const all = measures(false), sel = range ? measures(true) : null;
  const labelEst = p?.rows.find((r) => r.kind === "labels")?.estimate;
  const items = Array.isArray(labelEst) ? labelEst.filter(isLabelItem) : [];

  // chestness over F0 (log axis)
  const W = 320, Hm = 200, voicedF = f0.filter((x) => x > 0);
  const flo = voicedF.length ? Math.min(...voicedF) / 1.05 : 100, fhi = voicedF.length ? Math.max(...voicedF) * 1.05 : 500;
  const mx = (f: number) => 30 + (Math.log(f / flo) / Math.log(fhi / flo)) * (W - 40);
  const my = (x: number) => 160 - x * 140;
  const map: ReactNode[] = [];
  for (const g of [100, 150, 200, 250, 300, 400, 500, 600]) {
    if (g <= flo || g >= fhi) continue;
    map.push(<line key={"g" + g} className="grid" x1={mx(g)} x2={mx(g)} y1={15} y2={160} />,
      <text key={"t" + g} x={mx(g) - 10} y={Hm - 4}>{g}</text>);
  }
  [0, 0.5, 1].forEach((x) => map.push(<text key={"y" + x} x={4} y={my(x) + 4}>{x}</text>));
  map.push(<line key="half" className="grid dash" x1={30} x2={W - 10} y1={my(0.5)} y2={my(0.5)} />,
    <line key="strip" className="grid" x1={30} x2={W - 10} y1={176} y2={176} />,
    <text key="sl" x={W - 10} y={172} textAnchor="end">{t("est.unreliable")}</text>);
  f0.forEach((f, i) => {
    if (!(f > 0) || i % 2) return;
    if (state[i] === "unreliable") map.push(<circle key={i} className="est-dot hollow" cx={mx(f)} cy={182} r={2} />);
    else if (c[i] != null) map.push(<circle key={i} className={"est-dot" + (inSel(i) && range ? " in" : "")} cx={mx(f)} cy={my(c[i]!)} r={1.5} />);
  });
  items.forEach((it, k) => {
    const fs = f0.filter((_, i) => i * step >= it.t0 && i * step < it.t1 && f0[i] > 0);
    const cv = it.c as number | null;
    if (!fs.length || cv == null) return;
    map.push(<circle key={"v" + k} className="est-dot e" cx={mx(median(fs))} cy={my(cv)} r={4}><title>{`${it.key} ${fmt(cv)}`}</title></circle>);
  });

  const flowView = fl?.status === "done" ? fl.value : null;
  const line = (ys: (number | null)[], w: number, hgt: number) => {
    const v = ys.filter((y): y is number => y != null);
    if (!v.length) return "";
    const a = Math.min(...v), b = Math.max(...v) || 1;
    return ys.map((y, i) => (y == null ? "" : `${(i / Math.max(1, ys.length - 1)) * w},${(hgt - 6 - ((y - a) / (b - a || 1)) * (hgt - 12)).toFixed(1)}`)).join(" ");
  };
  const spec = flowView?.spectrum;
  const specPts = spec ? spec.hz.map((f, i) => `${(f / spec.hz[spec.hz.length - 1]) * 300},${(10 + (-Math.max(-60, spec.db[i]) / 60) * 100).toFixed(1)}`).join(" ") : "";

  return (
    <div className="abody est-detail">
      <div>
        <p className="sh">{t("est.flow_periods")}</p>
        {!range ? <p className="est-note">{t("est.select_hint")}</p> : fl?.status === "loading" ? <p className="est-note">{t("est.measuring")}</p>
          : flowView ? <svg className="est-plot" viewBox="0 0 300 120"><polyline className="est-line" points={line(flowView.flow, 300, 120)} /></svg> : null}
        <p className="sh">{t("est.flow_spectrum")}</p>
        {spec && flowView?.f0 && <svg className="est-plot" viewBox="0 0 300 120">
          <polyline className="est-line" points={specPts} />
          {[1, 2].map((k) => <line key={k} className="grid dash" x1={(k * flowView.f0!) / spec.hz[spec.hz.length - 1] * 300}
            x2={(k * flowView.f0!) / spec.hz[spec.hz.length - 1] * 300} y1={0} y2={110} />)}
          <text x={(flowView.f0 / spec.hz[spec.hz.length - 1]) * 300 + 2} y={118}>H1</text>
          <text x={(2 * flowView.f0 / spec.hz[spec.hz.length - 1]) * 300 + 2} y={118}>H2</text>
        </svg>}
      </div>
      <div>
        <p className="sh">{t("est.c_over_f0")}</p>
        {p ? <svg className="est-plot" viewBox={`0 0 ${W} ${Hm}`}>{map}</svg> : <p className="est-note">{t("est.no_proposal")}</p>}
      </div>
      <div>
        <p className="sh">{t("est.measures")}</p>
        <div className="est-kv">
          <span className="h" /><span className="h">{t("est.sel")}</span><span className="h">{t("est.whole")}</span>
          <span>F0 Hz</span><span>{fmt(sel?.f0)}</span><span>{fmt(all.f0)}</span>
          <span>F1 Hz</span><span>{fmt(sel?.f1)}</span><span>{fmt(all.f1)}</span>
          <span>{t("est.m.h1h2")}</span><span>{fmt(sel?.h1h2)}</span><span>{fmt(all.h1h2)}</span>
          <span className="e">{t("est.m.c")}</span><span className="e">{fmt(sel?.c)}</span><span className="e">{fmt(all.c)}</span>
          <span>{t("est.m.reliable")}</span><span>{sel ? `${sel.ok} / ${sel.ok + sel.bad}` : "—"}</span><span>{`${all.ok} / ${all.ok + all.bad}`}</span>
          <span>{t("est.m.b")}</span><span>—</span><span>—</span>
        </div>
        <p className="est-note">{t("est.glottis_note")}</p>
      </div>
    </div>
  );
}

/** Details editors of their own, by estimator id. Without one: the chosen row's values. */
const DETAILS: Record<string, (p: { t: T; st: EstimateState }) => ReactNode> = {
  register: GlottisDetail,
  glottis_l2: GlottisDetail,
};
