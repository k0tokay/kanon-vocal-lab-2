import { useEffect, useRef, useState } from "react";
import type { T } from "../i18n";
import { client } from "../store";

export type WavFile = { path: string; duration: number; rate: number; rms_db: number | null; peak_db: number | null; clipped: number };
type WavResult = { ok: true; files: WavFile[] } | { ok: false; reason: "exists" | "protected"; paths: string[] };

/** What to write: a talk (one sentence, or all with `all`) or an open score with a speaker. */
export type WavSource = { talk: string; sentence: string } | { score: string; speaker: string };

/** "Export WAV": a path, the scope (a talk: this sentence or all, one file each), the
 *  rate and the level; a second step confirms overwriting files that exist. The
 *  samples are not normalized (app_core/export.py). */
export function WavDialog({ t, source, initial, all: allFirst = false, onDone, onClose }: {
  t: T; source: WavSource; initial: (all: boolean) => string; all?: boolean;
  onDone: (files: WavFile[]) => void; onClose: () => void;
}) {
  const talk = "talk" in source;
  const [all, setAll] = useState(talk && allFirst);
  const [path, setPath] = useState(() => initial(talk && allFirst));
  const [rate, setRate] = useState("48000");
  const [gain, setGain] = useState("vtl");
  const [problem, setProblem] = useState<WavResult & { ok: false } | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const el = input.current!;
    el.focus();
    el.setSelectionRange(0, el.value.replace(/\.wav$/i, "").length);
  }, []);

  const submit = async (overwrite: boolean) => {
    setBusy(true);
    try {
      const req = talk && all ? { talk: source.talk } : source;
      const r = await client.request<WavResult>("export_wav", { ...req, path: path.trim(), rate, gain, overwrite });
      if (r.ok) onDone(r.files); else setProblem(r);
    } catch (e) {
      client.report(e as Error);
    } finally {
      setBusy(false);
    }
  };
  const exists = problem?.reason === "exists";
  const shown = (ps: string[]) => ps.length > 3 ? [...ps.slice(0, 3), "…"].join("\n") : ps.join("\n");

  return (
    <div className="scrim" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form className="dialog" role="dialog" aria-modal="true" aria-label={t("wav.title")}
        onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}
        onSubmit={(e) => { e.preventDefault(); if (!busy) void submit(exists); }}>
        <h2 className="clip">{t("wav.title")}</h2>
        {talk && (
          <label className="field">
            <span className="mono">{t("wav.scope")}</span>
            <select className="mono" value={all ? "all" : "one"}
              onChange={(e) => { const a = e.target.value === "all"; setAll(a); setPath(initial(a)); setProblem(null); }}>
              <option value="one">{t("wav.scope_one")}</option>
              <option value="all">{t("wav.scope_all")}</option>
            </select>
          </label>
        )}
        <label className="field">
          <span className="mono">{t(all ? "wav.path_all" : "wav.path")}</span>
          <input ref={input} className="mono" value={path} spellCheck={false}
            onChange={(e) => { setPath(e.target.value); setProblem(null); }} />
        </label>
        <div className="dialog-row">
          <label className="field">
            <span className="mono">{t("wav.rate")}</span>
            <select className="mono" value={rate} onChange={(e) => { setRate(e.target.value); setProblem(null); }}>
              <option value="48000">48 kHz · 16-bit</option>
              <option value="44100">44.1 kHz · 16-bit</option>
            </select>
          </label>
          <label className="field">
            <span className="mono">{t("wav.gain")}</span>
            <select className="mono" value={gain} onChange={(e) => { setGain(e.target.value); setProblem(null); }}>
              <option value="vtl">{t("wav.gain_vtl")}</option>
              <option value="played">{t("wav.gain_played")}</option>
            </select>
          </label>
        </div>
        <p className="msg">{t("wav.note")}</p>
        {problem && (
          <p className={"msg pre" + (exists ? "" : " err")}>
            {t(exists ? "wav.exists" : "wav.protected", { n: problem.paths.length })}{"\n"}{shown(problem.paths)}
          </p>
        )}
        <div className="actions">
          <button type="button" className="tbtn" onClick={onClose}>{t("save.cancel")}</button>
          <button type="submit" className="tbtn primary" disabled={busy || !path.trim()}>
            {busy ? t("wav.writing") : exists ? t("save.overwrite") : t("wav.ok")}
          </button>
        </div>
      </form>
    </div>
  );
}

/** The note after writing: one file with its length and level, or how many. */
export function wavNote(t: T, files: WavFile[]): string {
  if (files.length === 1) {
    const f = files[0];
    return t("wav.done_one", { path: f.path, s: f.duration.toFixed(2), rms: f.rms_db?.toFixed(1) ?? "−∞" });
  }
  const dir = files[0].path.replace(/[\\/][^\\/]*$/, "");
  return t("wav.done_many", { n: files.length, dir, s: files.reduce((a, f) => a + f.duration, 0).toFixed(2) });
}
