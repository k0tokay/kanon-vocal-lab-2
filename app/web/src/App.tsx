import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { EDITOR_IDS } from "./editors";
import { LOCALES, setLang, useT, type T } from "./i18n";
import { defaultLayout, leaves, loadLayout, newId, removeArea, saveLayout, setEditor, type Leaf, type Node } from "./layout";
import { articulation } from "./articulation";
import { player, usePlayer } from "./player";
import { client, useClient } from "./store";
import { WorkspaceProvider, useWorkspace } from "./workspace";
import { DEFAULT_WS, LAYERS, OLD_NAMES } from "./workspaces";
import { AreaView, LayoutProvider, NodeView } from "./components/Areas";
import { SaveDialog, refusalNote, suggestName } from "./components/SaveDialog";
import { WavDialog, wavNote } from "./components/WavDialog";
import { OpenScoreDialog, useScore } from "./components/Score";
import { playSentence, useTalk } from "./components/Speak";
import { speakView } from "./speak";
import { cmpPlayer, compareView, switchTo, togglePlay, useCompare } from "./compare";
import { estimateView, useEstimate } from "./estimate";
import { playSource } from "./components/Estimate";

const READY = new Set(["tract", "glottis", "articulation", "gesture", "speak", "estimate", "compare"]); // workspaces with editors so far

// A detached area is this page with ?editor=<kind> (and the workspace).
const query = new URLSearchParams(location.search);
const DETACHED = query.get("editor");
// `?w=` names the workspace; `?ws=` is the address before the names of 2026-11-29
// (its "tract" and "articulation" are now "articulation" and "gesture").
const OLD = query.get("ws");
const WORKSPACE = query.get("w") ?? (OLD ? OLD_NAMES[OLD] ?? OLD : DEFAULT_WS);
if (OLD !== null && !query.get("w")) {  // write the address in the new form
  query.delete("ws");
  query.set("w", WORKSPACE);
  history.replaceState(null, "", `${location.pathname}?${query}`);
}

// ---------------------------------------------------------------------------
// Theme (remembered per browser; other windows follow through the storage event)

function useTheme() {
  const [theme, setTheme] = useState<"light" | "dark">(
    document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("ui.theme", theme); } catch { /* ignore */ }
  }, [theme]);
  useEffect(() => {
    const f = (e: StorageEvent) => {
      if (e.key === "ui.theme" && (e.newValue === "light" || e.newValue === "dark")) setTheme(e.newValue);
      if (e.key === "ui.lang" && e.newValue) setLang(e.newValue);
    };
    window.addEventListener("storage", f);
    return () => window.removeEventListener("storage", f);
  }, []);
  return [theme, setTheme] as const;
}

// ---------------------------------------------------------------------------
// A short message in a floating layer

function useNote() {
  const [note, setNote] = useState<{ text: string; error: boolean } | null>(null);
  useEffect(() => {
    if (!note) return;
    const id = setTimeout(() => setNote(null), 3000);
    return () => clearTimeout(id);
  }, [note]);
  const show = useCallback((text: string, error = false) => setNote({ text, error }), []);
  return [note, show] as const;
}

// ---------------------------------------------------------------------------

export function App() {
  const c = useClient();
  const [t, lang] = useT();
  const [theme, setTheme] = useTheme();
  const [note, show] = useNote();

  useEffect(() => {
    const f = (m: string) => show(t("note.error", { message: m }), true);
    c.errors.add(f);
    return () => { c.errors.delete(f); };
  }, [c, t, show]);

  const [ws, setWs] = useState(READY.has(WORKSPACE) ? WORKSPACE : DEFAULT_WS);
  const go = (w: string) => {
    if (w === ws) return;
    if (!READY.has(w)) { show(t("note.not_yet", { what: t("ws." + w) })); return; }
    setWs(w);
    // the address names the workspace (no reload: the data and the selection stay)
    history.replaceState(null, "", w === DEFAULT_WS ? location.pathname : `?w=${encodeURIComponent(w)}`);
  };
  useEffect(() => { if (!DETACHED && c.app) document.title = c.app; }, [c.app]);
  // "Open in Articulation" (from this window or a detached one) switches the workspace
  const goRef = useRef(go);
  goRef.current = go;
  useEffect(() => (DETACHED ? undefined : speakView.onGo((w) => goRef.current(w))), []);

  const noteView = note && <div className={"note" + (note.error ? " err" : "")} role="status">{note.text}</div>;

  if (DETACHED) return <Detached t={t} editor={DETACHED} onNote={show} note={noteView} />;

  return (
    <WorkspaceProvider>
      <div className="app-grid">
        <header className="top">
          <span className="app" title={c.app}>{c.app || " "}</span>
          <nav className="tabs">
            {LAYERS.map((l) => (
              <div key={l.id} className="tgroup" role="group" aria-label={t("layer." + l.id)}>
                <span className="tlayer mono clip" title={t("layer." + l.id + ".title")}>{t("layer." + l.id)}</span>
                {l.workspaces.map((w) => (
                  <button key={w} className="tab" aria-selected={w === ws}
                    title={t("ws." + w)} onClick={() => go(w)}>
                    {t("ws." + w)}
                  </button>
                ))}
              </div>
            ))}
          </nav>
          <div className="toggles">
            <span>
              {LOCALES.map((l, i) => (
                <span key={l.code}>
                  {i > 0 && <span className="sep"> / </span>}
                  <button className="toggle" aria-pressed={l.code === lang} onClick={() => setLang(l.code)}>{l.name}</button>
                </span>
              ))}
            </span>
            <span>
              {(["light", "dark"] as const).map((m, i) => (
                <span key={m}>
                  {i > 0 && <span className="sep"> / </span>}
                  <button className="toggle" aria-pressed={m === theme} onClick={() => setTheme(m)}>{t("theme." + m)}</button>
                </span>
              ))}
            </span>
          </div>
        </header>
        <Layout key={ws} workspace={ws} t={t} onNote={show} />
        <Commands t={t} onNote={show} workspace={ws} />
      </div>
      {noteView}
    </WorkspaceProvider>
  );
}

function Layout({ workspace, t, onNote }: { workspace: string; t: T; onNote: (s: string, e?: boolean) => void }) {
  const [root, setRoot] = useState<Node>(() => loadLayout(workspace, EDITOR_IDS));
  useEffect(() => saveLayout(workspace, root), [workspace, root]);
  const actions = {
    root,
    workspace,
    set: setRoot,
    reset: () => setRoot(defaultLayout(workspace)),
    setEditor: (a: Leaf, editor: string) => setRoot((r) => setEditor(r, a.id, editor)),
    detach: (a: Leaf, rect: DOMRect) => {
      const url = `${location.pathname}?w=${encodeURIComponent(workspace)}&editor=${encodeURIComponent(a.editor)}`;
      const w = window.open(url, `area-${newId()}`,
        `popup,width=${Math.round(Math.max(rect.width, 320))},height=${Math.round(Math.max(rect.height, 240))}`);
      if (!w) { onNote(t("note.popup_blocked"), true); return; }
      // The area moves to the new window; the last area of the workspace stays.
      if (leaves(root).length > 1) setRoot((r) => removeArea(r, a.id));
    },
  };
  return (
    <LayoutProvider value={actions}>
      <main className="main"><NodeView node={root} t={t} onNote={onNote} /></main>
    </LayoutProvider>
  );
}

function Detached({ t, editor, onNote, note }: { t: T; editor: string; onNote: (s: string, e?: boolean) => void; note: ReactNode }) {
  const [area, setArea] = useState<Leaf>({ type: "area", id: "detached", editor: EDITOR_IDS.has(editor) ? editor : "tract" });
  useEffect(() => { document.title = t("ed." + area.editor); }, [t, area.editor]);
  const actions = {
    root: null,
    workspace: WORKSPACE,
    set: () => {},
    reset: () => {},
    detach: () => {},
    setEditor: (_: Leaf, e: string) => {
      setArea((a) => ({ ...a, editor: e }));
      history.replaceState(null, "", `?w=${encodeURIComponent(WORKSPACE)}&editor=${encodeURIComponent(e)}`);
    },
  };
  return (
    <WorkspaceProvider>
      <LayoutProvider value={actions}>
        <div className="detached"><AreaView area={area} t={t} onNote={onNote} /></div>
        <Commands t={t} onNote={onNote} bar={false} workspace={WORKSPACE} />
      </LayoutProvider>
      {note}
    </WorkspaceProvider>
  );
}

// ---------------------------------------------------------------------------
// Commands of a window: play / stop, save / save as, undo / redo, from the
// status bar and the keyboard. A detached window has the keys but no bar.

function Commands({ t, onNote, workspace, bar = true }: {
  t: T; onNote: (s: string, e?: boolean) => void; workspace: string; bar?: boolean;
}) {
  const c = useClient();
  const w = useWorkspace();
  const p = usePlayer();
  const [dialog, setDialog] = useState<string | null>(null); // initial path of "save as"
  const [opening, setOpening] = useState(false);
  const [wav, setWav] = useState<{ all: boolean } | null>(null); // "export WAV" (all: every sentence of the talk)
  const sp = w.speaker ? c.project?.speakers[w.speaker] : undefined;
  // in the articulation workspace the document is the score, and ▶ plays it
  const score = useScore();
  const art = workspace === "gesture";
  // in the speak workspace it is the talk, and ▶ plays the chosen sentence
  const talk = useTalk();
  const spk = workspace === "speak";
  // in the compare workspace it is the compare, and ▶ plays the chosen condition
  const cs = useCompare();
  const cmp = workspace === "compare";
  // in the estimate workspace it is the target sentence's talk (it receives the values), and ▶ plays the source
  const es = useEstimate();
  const est = workspace === "estimate";
  const etalk = est && es.target ? c.project?.talks[es.target.talk] ?? null : null;
  const doc = art ? score?.id ?? null : spk ? talk.tid : cmp ? cs.cid : est && etalk ? es.target!.talk : w.speaker;
  const docPath = art ? score?.score.path ?? null : spk ? talk.talk?.path ?? null : cmp ? cs.cmp?.path ?? null
    : est && etalk ? etalk.path : sp?.path ?? null;
  const isTalk = spk || (est && !!etalk);

  const playScore = async () => {
    if (!score || !w.speaker) return;
    const r = articulation.shared.range;
    const v = await client.request<{ key: string }>("score_sound", { score: score.id, speaker: w.speaker });
    await player.playUrl(`/api/score_wav?key=${v.key}`, r ? r[0] : 0, r ? r[1] : undefined);
  };
  const play = () => {
    if (cmp) {
      player.stop();
      const r = togglePlay();
      if (r) void r.then((ok) => { if (!ok) onNote(t("cmp.not_made"), true); });
      return;
    }
    if (est) { playSource((m) => onNote(t("note.play_failed", { message: m }), true)); return; }
    if (p.status !== "idle") { player.stop(); return; }
    if (art) {
      playScore().catch((e: Error) => onNote(t("note.play_failed", { message: e.message }), true));
      return;
    }
    if (spk) {
      if (!talk.tid || !talk.sid) return;
      const r = speakView.shared.range;
      playSentence(talk.tid, talk.sid, r ? r[0] : 0, r ? r[1] : undefined)
        .catch((e: Error) => onNote(t("note.play_failed", { message: e.message }), true));
      return;
    }
    if (!w.speaker || !w.shape || !sp) return;
    // the values on screen now, edits included; in the glottis workspace with the chosen glottis shape
    const g = workspace === "glottis" ? w.gshape ?? undefined : undefined;
    player.play(w.speaker, [...sp.tract.shapes[w.shape]], 1.0, g)
      .catch((e: Error) => onNote(t("note.play_failed", { message: e.message }), true));
  };
  const saveAs = () => {
    if (doc) setDialog(suggestName(docPath, doc, art ? ".ges" : isTalk ? ".talk.json" : cmp ? ".compare.json" : ".speaker"));
  };
  const save = async () => {
    if (!doc) return;
    try {
      const r = await c.save(doc);
      if (r.ok) { onNote(t("note.saved", { path: r.path })); return; }
      onNote(refusalNote(t, r as typeof r & { ok: false }), true);
      saveAs();
    } catch (e) { c.report(e as Error); }
  };

  // keys: Space plays / stops, Cmd/Ctrl+S saves, +Shift saves as, Cmd/Ctrl+Z undoes
  const latest = useRef({ play, save, saveAs, cmp });  // the handlers of this render
  latest.current = { play, save, saveAs, cmp };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target instanceof Element ? e.target : document.body;
      const typing = !!el.closest("input, textarea, [contenteditable]");
      if (el.closest(".dialog")) return;
      const mod = e.metaKey || e.ctrlKey;
      const k = e.key.toLowerCase();
      if (mod && k === "s") {
        e.preventDefault();
        void (e.shiftKey ? latest.current.saveAs() : latest.current.save());
      } else if (mod && k === "z" && !typing) {
        e.preventDefault();
        void (e.shiftKey ? client.redo() : client.undo());
      } else if (e.key === " " && !mod && !typing && !e.repeat) {
        e.preventDefault(); // also keeps a focused button from being clicked
        latest.current.play();
      } else if (latest.current.cmp && !mod && !typing && /^[1-9]$/.test(e.key)) {
        e.preventDefault(); // the n-th condition shown (a blind round: X1, X2, ...)
        switchTo(Number(e.key) - 1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // While a score plays, the playhead follows it (the other windows through the channel).
  useEffect(() => {
    if (bar && art && p.status === "playing") articulation.set({ time: p.position });
    if (bar && spk && p.status === "playing") speakView.set({ time: p.position });
  }, [bar, art, spk, p.status, p.position]);
  useEffect(() => {
    if (!bar) return;
    const f = () => setOpening(true);
    window.addEventListener("score-open", f);
    return () => window.removeEventListener("score-open", f);
  }, [bar]);
  useEffect(() => {
    if (!bar) return;
    const f = (e: Event) => setWav({ all: !!(e as CustomEvent<{ all?: boolean }>).detail?.all });
    window.addEventListener("wav-export", f);
    return () => window.removeEventListener("wav-export", f);
  }, [bar]);

  // Closing the main window with unsaved values asks first.
  useEffect(() => {
    if (!bar) return;
    const f = (e: BeforeUnloadEvent) => {
      if (client.editedCount() > 0 || Object.values(client.project?.talks ?? {}).some((x) => x.modified)
        || Object.values(client.project?.compares ?? {}).some((x) => x.modified)) e.preventDefault();
    };
    window.addEventListener("beforeunload", f);
    return () => window.removeEventListener("beforeunload", f);
  }, [bar]);

  const dialogView = dialog !== null && doc && (
    <SaveDialog t={t} speaker={doc} initial={dialog} onClose={() => setDialog(null)}
      onDone={(path) => { setDialog(null); onNote(t("note.saved", { path })); }} />
  );
  const openView = opening && (
    <OpenScoreDialog t={t} onClose={() => setOpening(false)}
      onDone={() => { setOpening(false); articulation.set({ time: 0, range: null, sel: null }); }} />
  );
  // "Export WAV": the sentence (or all of them) in the speak workspace, the score in articulation
  const stem = (docPath?.split(/[\\/]/).pop() ?? doc ?? "sound").replace(/(\.talk\.json|\.ges)$/, "");
  const wavSource = spk && talk.tid && talk.sid ? { talk: talk.tid, sentence: talk.sid }
    : art && score && w.speaker ? { score: score.id, speaker: w.speaker } : null;
  const wavName = (all: boolean) => {
    if (!spk || all) return stem + ".wav";
    const i = talk.talk && talk.sid ? talk.talk.order.indexOf(talk.sid) + 1 : 1;
    return `${stem}-${String(i).padStart(2, "0")}.wav`;
  };
  const wavView = wav && wavSource && (
    <WavDialog t={t} source={wavSource} all={wav.all} initial={wavName} onClose={() => setWav(null)}
      onDone={(files) => { setWav(null); onNote(wavNote(t, files)); }} />
  );
  if (!bar) return dialogView || null;

  const h = c.project?.history;
  const n = c.editedCount();
  const status = (n ? t("status.unsaved", { n }) : t("status.saved"))
    + (w.speaker ? " · " + t("status.speaker", { name: w.speaker }) : "")
    + (art && score ? " · " + t("status.score", { name: score.score.path?.split(/[\\/]/).pop() ?? score.id }) : "")
    + (spk && talk.tid ? " · " + t("status.talk", { name: (talk.talk?.path?.split(/[\\/]/).pop() ?? talk.tid) + (talk.talk?.modified ? " *" : "") }) : "")
    + (doc && c.project?.derived?.[doc] ? " · " + t("status.derived") : "")
    + (est && etalk ? " · " + t("status.talk", { name: (etalk.path?.split(/[\\/]/).pop() ?? es.target!.talk) + (etalk.modified ? " *" : "") }) : "")
    + (cmp && cs.cid ? " · " + t("status.compare", { name: (cs.cmp?.path?.split(/[\\/]/).pop() ?? cs.cid) + (cs.cmp?.modified ? " *" : "") }) : "");
  const range = art ? articulation.shared.range : spk ? speakView.shared.range : cmp ? compareView.shared.range
    : est ? estimateView.shared.range : null;
  const playing = cmp ? cmpPlayer.playing !== null : p.status !== "idle";
  const position = cmp ? (cmpPlayer.playing ? cmpPlayer.position : compareView.shared.time) : p.position;
  return (
    <footer className="status">
      <button className="tbtn icon" onClick={play} disabled={art ? !score || !w.speaker : spk ? !talk.sid : cmp ? !cs.cond : est ? es.info?.status !== "done" : !w.shape} aria-pressed={playing}
        title={playing ? t("stop") : t(range ? "play_range" : "play")} aria-label={playing ? t("stop") : t("play")}>{playing ? "■" : "▶"}</button>
      <span className="mono">{position.toFixed(3)} s</span>
      {cmp && cs.cond && <span className="mono clip">{cs.blind ? `X${cs.blind.order.indexOf(cs.cond.id) + 1}` : cs.cond.id}</span>}
      {range && <span className="mono clip st-range">{t("status.range", { a: range[0].toFixed(3), b: range[1].toFixed(3) })}</span>}
      <button className="tbtn" disabled={!h?.can_undo} onClick={() => void c.undo()}
        title={h?.undo_label ? t("undo.what", { label: h.undo_label }) : undefined}>{t("undo")}</button>
      <button className="tbtn" disabled={!h?.can_redo} onClick={() => void c.redo()}
        title={h?.redo_label ? t("redo.what", { label: h.redo_label }) : undefined}>{t("redo")}</button>
      <button className="tbtn" disabled={!doc} onClick={() => void save()} title={t("save")}>{t("save")}</button>
      <button className="tbtn long" disabled={!doc} onClick={saveAs} title={t("save_as")}>{t("save_as")}</button>
      {art && <button className="tbtn long" onClick={() => setOpening(true)} title={t("score.open_title")}>{t("score.open")}…</button>}
      {(art || spk) && <button className="tbtn long" disabled={!wavSource} onClick={() => setWav({ all: false })}
        title={t("wav.export_title")}>{t("wav.export")}</button>}
      <span className="grow" />
      {c.status !== "open" ? (
        <span className={"mono clip" + (c.status === "closed" ? " err" : "")}>
          {t(c.status === "connecting" ? "status.connecting" : "status.disconnected")}
        </span>
      ) : (
        <span className="mono clip" title={status}>{status}</span>
      )}
      {dialogView}
      {openView}
      {wavView}
    </footer>
  );
}
