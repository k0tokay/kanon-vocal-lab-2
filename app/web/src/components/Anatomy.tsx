// The editors of the vocal tract workspace (the speaker's anatomy):
// - anatomy: the size as a whole (k), the 13 parameters from an age and sex, the 13
//   anatomy parameters of VTL's GUI (AnatomyParams), and the file's own values.
//   Moving one moves the speaker's anatomy (app_core/anatomy.py); the shapes keep
//   their values until "keep" writes new ones.
// - keep: how the shapes are kept for the edited anatomy (VTL's adaptation / similar
//   x k + constrictions / formants), checked on the server, applied in one step.
// - effect: what the edited anatomy does to the shapes, against the saved speaker.

import { Fragment, useEffect, useState } from "react";
import { useAnatomyView, type ConsRow, type KeepMode, type KeepTarget, type Ok } from "../anatomy";
import { useLatest } from "../compute";
import type { T } from "../i18n";
import { client, useClient } from "../store";
import { useWorkspace } from "../workspace";
import { ValueRow } from "./Params";

interface AnatomyParams {
  names: string[]; values: number[]; min: number[]; max: number[];
  groups: [string, string[]][];
  /** the values as last saved, when the anatomy has edits */
  saved: number[] | null;
  scale: number;
  scale_range: [number, number];
}

export function useAnatomyParams(speaker: string | null) {
  const c = useClient();
  const rev = speaker ? c.anatomyRev.get(speaker) ?? 0 : 0;
  return useLatest<AnatomyParams>("anatomy_params", speaker ? { speaker, rev } : null);
}

const UNIT: Record<string, string> = { A0: "°" };

export function AnatomyInfo() {
  const w = useWorkspace();
  return w.speaker ? <span className="mono clip" title={w.speaker}>{w.speaker}</span> : null;
}

export function AnatomyEditor({ t }: { t: T }) {
  const w = useWorkspace();
  const a = useAnatomyParams(w.speaker);
  if (!w.speaker || !a) return <div className="abody empty">{t("loading")}</div>;
  const at = (n: string) => a.names.indexOf(n);
  return (
    <div className="params">
      <div className="group">
        <h3>{t("anat.size")}</h3>
        <ValueRow wide label={t("anat.scale") + " [×]"} title={t("anat.scale_title")}
          min={a.scale_range[0]} max={a.scale_range[1]} value={Number(a.scale.toFixed(4))}
          edited={Math.abs(a.scale - 1) > 5e-4} op="anatomy.set_scale" args={{ speaker: w.speaker }} />
        <p className="hint">{t("anat.scale_note")}</p>
      </div>
      <AgeRows t={t} speaker={w.speaker} a={a} />
      {a.groups.map(([g, names]) => (
        <div className="group" key={g}>
          <h3>{t("anat.group." + g)}</h3>
          {names.filter((n) => at(n) >= 0).map((n) => {
            const i = at(n);
            const edited = !!a.saved && Math.abs(a.saved[i] - a.values[i]) > 5e-4;
            return (
              <ValueRow key={n} wide label={`${n} ${t("anat." + n)}`}
                title={`${n} · ${t("anat." + n)} [${UNIT[n] ?? "cm"}]` + (edited ? ` · ${t("anat.saved")} ${a.saved![i].toFixed(3)}` : "")}
                min={a.min[i]} max={a.max[i]} value={a.values[i]} edited={edited}
                op="anatomy.set_params" args={{ speaker: w.speaker, param: n }} />
            );
          })}
        </div>
      ))}
      <p className="hint">{t("anat.note")}</p>
      <FileValues t={t} speaker={w.speaker} />
    </div>
  );
}

/** From an age and sex (VTL's calcFromAge): the 13 values it gives, and a button
 *  that sets them. */
function AgeRows({ t, speaker, a }: { t: T; speaker: string; a: AnatomyParams }) {
  const [years, setYears] = useState(15);
  const [male, setMale] = useState(false);
  const age = useLatest<{ values: number[] }>("anatomy_age", { years, male });
  const diff = age ? a.names.filter((_, i) => Math.abs(age.values[i] - a.values[i]) > 5e-3) : [];
  return (
    <div className="group">
      <h3>{t("anat.age")}</h3>
      <div className="param wide">
        <span className="mono clip">{t("anat.years")}</span>
        <input className="an-num mono" type="number" min={1} max={40} step={0.5} value={years} aria-label={t("anat.years")}
          onChange={(e) => { const v = Number(e.target.value); if (Number.isFinite(v) && v >= 1) setYears(v); }} />
        <select className="pick mono an-sex" value={male ? "m" : "f"} aria-label={t("anat.sex")}
          onChange={(e) => setMale(e.target.value === "m")}>
          <option value="f">{t("anat.female")}</option>
          <option value="m">{t("anat.male")}</option>
        </select>
      </div>
      <div className="an-cmds">
        <button className="tbtn framed" disabled={!age || diff.length === 0}
          title={age ? a.names.map((n, i) => `${n} ${a.values[i].toFixed(2)} → ${age.values[i].toFixed(2)}`).join("\n") : ""}
          onClick={() => void client.op("anatomy.from_age", { speaker, years, male })}>
          {t("anat.move_to_age")}
        </button>
        <span className="mono clip an-dim">{age ? t("anat.age_changes").replace("{n}", String(diff.length)) : ""}</span>
      </div>
    </div>
  );
}

interface FileRow { path: string[]; values: [string, string][]; edited?: string[] }

function FileValues({ t, speaker }: { t: T; speaker: string }) {
  const c = useClient();
  const [open, setOpen] = useState(false);
  const rev = c.anatomyRev.get(speaker) ?? 0;
  const f = useLatest<{ rows: FileRow[] }>("anatomy_file", open ? { speaker, rev } : null);
  return (
    <div className="group">
      <h3><button className="hbtn an-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "▾" : "▸"} {t("anat.file")}</button></h3>
      {!open && <p className="an-dim">{t("anat.file_note")}</p>}
      {open && !f && <p className="an-dim">{t("loading")}</p>}
      {open && f && (
        <div className="an-file">
          {f.rows.map((r) => (
            <div key={r.path.join("/")} className="an-frow">
              <span className="mono clip an-path" title={r.path.join(" / ")}>{r.path.join(" / ")}</span>
              <span className="mono an-vals">
                {r.values.map(([n, v]) => (
                  <span key={n} className={r.edited?.includes(n) ? "an-ed" : ""} title={`${n} = ${v}`}>{n}={v} </span>
                ))}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------- keep

const MODES: KeepMode[] = ["vtl", "similar", "formants"];
const TARGETS: KeepTarget[] = ["all", "vowels", "consonants"];
const MARK: Record<Ok, string> = { kept: "✓", off: "△", lost: "✕" };

export function KeepInfo({ t }: { t: T }) {
  const w = useWorkspace();
  return w.anatomyEdited ? <span className="mono clip an-dim">{t("anat.keep_one_step")}</span> : null;
}

export function KeepEditor({ t }: { t: T }) {
  const w = useWorkspace();
  const v = useAnatomyView();
  const [, tick] = useState(0);
  const sp = w.speaker;
  const e = sp ? v.entry(sp, v.mode, v.target) : null;
  useEffect(() => { // the elapsed time of a long check
    if (!e?.pending) return;
    const id = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(id);
  }, [e?.pending]);
  if (!sp) return <div className="abody empty">{t("loading")}</div>;
  const r = e?.result;
  const check = () => { v.ensure(sp, v.mode, v.target); v.set({ shown: v.mode }); };
  const apply = () => {
    if (!r) return;
    void client.op("anatomy.keep_shapes", { speaker: sp, mode: v.mode, target: v.target });
    v.set({ shown: "as_is" });
  };
  const rows: { name: string; ok: Ok }[] = r ? [...r.vowels, ...r.consonants] : [];
  return (
    <div className="params">
      <div className="group">
        <div className="an-modes" role="radiogroup" aria-label={t("anat.keep")}>
          {MODES.map((m) => (
            <button key={m} className="hbtn" role="radio" aria-checked={v.mode === m} aria-pressed={v.mode === m}
              onClick={() => v.set({ mode: m })}>{t("anat.mode." + m)}</button>
          ))}
        </div>
        <p className="hint">{t("anat.mode_note." + v.mode)}</p>
        <div className="param wide">
          <span className="mono clip">{t("anat.target")}</span>
          <select className="pick mono" value={v.target} aria-label={t("anat.target")}
            onChange={(ev) => v.set({ target: ev.target.value as KeepTarget })}>
            {TARGETS.map((x) => <option key={x} value={x}>
              {t("anat.target." + x)}{x === "all" ? ` (${w.shapeNames.length})` : ""}</option>)}
          </select>
        </div>
        <div className="an-cmds">
          <button className="tbtn framed" disabled={!!e?.pending || !!r} onClick={check}>{t("anat.check")}</button>
          <button className="tbtn framed primary" disabled={!r || r.changed.length === 0} onClick={apply}>{t("anat.apply")}</button>
          <span className="mono clip an-dim">
            {e?.pending ? t("anat.checking").replace("{s}", String(Math.round((Date.now() - e.started) / 1000)))
              : e?.error ? e.error
              : r ? t("anat.would_change").replace("{n}", String(r.changed.length)) + (r.scale !== 1 ? ` · k ${r.scale.toFixed(3)}` : "")
              : t("anat.not_checked")}
          </span>
        </div>
        {r && r.edited_shapes.length > 0 && (
          <p className="hint an-warn">{t("anat.replaces_edits").replace("{n}", String(r.edited_shapes.length))}</p>
        )}
        {r && (
          <div className="an-marks">
            {rows.map((x) => (
              <button key={x.name} className={"hbtn an-mark " + x.ok} aria-pressed={w.shape === x.name}
                title={`${x.name} · ${t("anat.ok." + x.ok)}`} onClick={() => w.setShape(x.name)}>
                {MARK[x.ok]} <span className="clip">{short(x.name)}</span>
              </button>
            ))}
          </div>
        )}
        <p className="hint">{t("anat.keep_note")}</p>
      </div>
    </div>
  );
}

/** A short name of a shape: "tt-alveolar-fricative(i)" -> "alveolar-fric(i)". */
function short(name: string) {
  return name.replace(/^(tt|tb|ll)-/, "").replace("fricative", "fric").replace("closure", "clos").replace("approximant", "appr");
}

// ---------------------------------------------------------------------------- effect

export function EffectInfo({ t }: { t: T }) {
  const w = useWorkspace();
  const v = useAnatomyView();
  const shown = w.speaker && v.shown !== "as_is" && v.entry(w.speaker, v.shown, v.target)?.result ? v.shown : "as_is";
  return <span className="mono clip an-dim">{t("anat.mode." + shown)} · {t("anat.now_after")}</span>;
}

export function EffectEditor({ t }: { t: T }) {
  const w = useWorkspace();
  const c = useClient();
  const v = useAnatomyView();
  const sp = w.speaker;
  const shownEntry = sp && v.shown !== "as_is" ? v.entry(sp, v.shown, v.target) : null;
  const useShown = !!shownEntry?.result;
  const held = sp ? c.speakerDragging(sp) : false;
  useEffect(() => {
    if (sp && !useShown && !held) v.ensure(sp, "as_is", "all");
  });
  if (!sp) return <div className="abody empty">{t("loading")}</div>;
  const e = useShown ? shownEntry : v.entry(sp, "as_is", "all");
  const r = e?.result;
  if (!r) return <div className="abody empty">{e?.error ?? t("anat.measuring")}</div>;
  const hz = (x: number | undefined) => (x === undefined ? "—" : Math.round(x).toString());
  const pick = (n: string) => w.setShape(n);
  return (
    <div className="cm-measure an-effect">
      <table>
        <thead>
          <tr><th>{t("anat.vowels_f")}</th><th>F1</th><th>F2</th><th>F3</th><th>{t("anat.ratio")}</th><th /></tr>
        </thead>
        <tbody>
          {r.vowels.map((x) => (
            <tr key={x.name} className={w.shape === x.name ? "sel" : ""} onClick={() => pick(x.name)}>
              <td>{x.name}</td>
              {[0, 1, 2].map((i) => <td key={i}>{hz(x.before[i])}→{hz(x.after[i])}</td>)}
              <td>{x.ratio ? x.ratio.toFixed(3) : "—"}</td>
              <td className={"an-ok " + x.ok} title={t("anat.ok." + x.ok)}>{MARK[x.ok]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <table>
        <thead>
          <tr><th>{t("anat.consonants_m")}</th><th>{t("anat.closed")}</th><th>{t("anat.place")}</th>
            <th>{t("anat.margin")}</th><th /><th /></tr>
        </thead>
        <tbody>
          {r.consonants.map((x) => <ConsTr key={x.name} t={t} x={x} sel={w.shape === x.name} onPick={pick} />)}
        </tbody>
      </table>
      <p className="cm-hint hint">
        {t("anat.effect_note").replace("{r}", r.common_ratio.toFixed(3))}
      </p>
    </div>
  );
}

function ConsTr({ t, x, sel, onPick }: { t: T; x: ConsRow; sel: boolean; onPick: (n: string) => void }) {
  const b = x.before, a = x.after;
  const note = x.lips_fit ? t("anat.lips_back")
    : x.refit_mm ? t("anat.refit").replace("{mm}", x.refit_mm.toFixed(1))
    : x.failed ? t("anat.refit_failed") : "";
  return (
    <tr className={sel ? "sel" : ""} onClick={() => onPick(x.name)} title={x.name}>
      <td><span className="clip">{short(x.name)}</span></td>
      {b && a ? (
        <Fragment>
          <td>{b.closed ? "●" : "○"}→{a.closed ? "●" : "○"}</td>
          <td>{b.rel.toFixed(2)}→{a.rel.toFixed(2)}</td>
          <td>{b.margin.toFixed(2)}→{a.margin.toFixed(2)}</td>
        </Fragment>
      ) : (
        <Fragment>
          <td colSpan={2}>{t("anat.lip_area")}</td>
          <td>{Array.isArray(x.lips) ? `${x.lips[0].toFixed(2)}→${x.lips[1].toFixed(2)}` : "—"}</td>
        </Fragment>
      )}
      <td className="an-dim">{note}</td>
      <td className={"an-ok " + x.ok} title={t("anat.ok." + x.ok)}>{MARK[x.ok]}</td>
    </tr>
  );
}
