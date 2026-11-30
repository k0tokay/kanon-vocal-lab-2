"""The project: the data the server holds, its one undo history, and listeners.

It holds documents of four kinds, each under an id: speakers (`.speaker`),
one gestural score (`.ges`), talks (`.talk.json`, sentences to speak) and
compares (`.compare.json`, conditions heard side by side). All
are edited through operations, share the one history, and are saved with the
same rules. Tracks, clips and works come later.

A score opened from a talk's sentence ("open in articulation") is *linked* to
it: an edit of the score is kept in the sentence as overrides (in the same undo
step), and a change of the sentence makes the score again.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from . import operators  # noqa: F401  (registers the operations)
from .names import APP_ID
from .ops import OPERATORS, Change, Context, History, OpsNamespace, Step
from . import speak
from . import talk_ops  # noqa: F401  (registers the talk operations)
from . import compare as cm
from . import compare_ops  # noqa: F401  (registers the compare operations)
from .score import Score
from .speaker import STATUS_LEVELS, Speaker

Listener = Callable[[dict], None]


def meta_path(speaker_path: Path) -> Path:
    """`foo.speaker` -> `foo.meta.json` (version notes and the operation log).
    A score `foo.ges` has `foo.ges.meta.json`, so a score and a speaker of the
    same name in one folder do not share it."""
    if speaker_path.suffix == ".ges":
        return speaker_path.with_name(speaker_path.name + ".meta.json")
    return speaker_path.with_name(speaker_path.stem + ".meta.json")


# Files the server never overwrites: the user's hand-made speakers and those
# derived from recordings. They are saved under another name instead.
PROTECTED = re.compile(r"manual-edit|intuition|(^|[-_.])rec([-_.]|$)|recording", re.IGNORECASE)
# A released version of a speaker (`speakers/.../*-vX-Y-Z.speaker`) is not
# overwritten either: a change becomes a new version (save as).
VERSIONED = re.compile(r"-v\d+-\d+-\d+\.speaker$")


class SaveRefused(Exception):
    """A save the server will not do. `reason`: "protected" | "versioned" | "exists" |
    "derived" (a document that received values from a recording: never written
    over an existing file; save it under a new name)."""

    def __init__(self, reason: str, path: Path):
        super().__init__(f"{reason}: {path}")
        self.reason = reason
        self.path = path


def save_refusal(target: Path, current: Path | None, overwrite: bool) -> str | None:
    """Why writing `target` is refused, or None. `current` is the speaker's own file."""
    target = target.resolve()
    if not target.exists():
        return None
    if PROTECTED.search(target.stem):
        return "protected"
    if VERSIONED.search(target.name) and "speakers" in target.parts:
        return "versioned"
    same = current is not None and current.resolve() == target
    if not same and not overwrite:
        return "exists"
    return None


class Project:
    def __init__(self):
        self.speakers: dict[str, Speaker] = {}
        self.scores: dict[str, Score] = {}  # one at a time for now
        self.talks: dict[str, speak.Talk] = {}
        self.compares: dict[str, cm.Compare] = {}
        self.links: dict[str, tuple[str, str]] = {}  # score id -> (talk id, sentence id)
        self.history = History()
        self.ops = OpsNamespace(self)
        self._listeners: list[Listener] = []
        self._unsaved_log: dict[str, list[dict]] = {}
        # Per speaker: address -> value at the last save (or open), for every
        # address changed since. An address is "edited" while its value differs.
        self._saved: dict[str, dict[tuple, Any]] = {}
        # Documents that received values estimated from the user's own recordings
        # (doc id -> what from). Not undone with the values: once derived, derived.
        self.derived: dict[str, str] = {}

    # -- documents ----------------------------------------------------------

    def doc(self, doc_id: str) -> Speaker | Score | speak.Talk | cm.Compare:
        """A speaker, a score, a talk or a compare by its id (ids are unique across all)."""
        if doc_id in self.speakers:
            return self.speakers[doc_id]
        if doc_id in self.scores:
            return self.scores[doc_id]
        if doc_id in self.talks:
            return self.talks[doc_id]
        if doc_id in self.compares:
            return self.compares[doc_id]
        raise KeyError(f"no speaker, score, talk or compare {doc_id!r}")

    def _taken(self, doc_id: str) -> bool:
        return (doc_id in self.speakers or doc_id in self.scores or doc_id in self.talks
                or doc_id in self.compares)

    def _free_id(self, base: str) -> str:
        sid, k = base, 2
        while self._taken(sid):
            sid, k = f"{base}-{k}", k + 1
        return sid

    def _add_doc(self, table: dict, doc_id: str, doc) -> None:
        if self._taken(doc_id):
            raise KeyError(f"id {doc_id!r} is already in use")
        table[doc_id] = doc
        self._unsaved_log[doc_id] = []
        self._saved[doc_id] = {}

    def open_score(self, path: str | Path, score_id: str | None = None, *, discard: bool = False) -> str:
        """Load a `.ges` file in place of the open score. Opening is not an undoable
        operation; the history steps of the score it replaces are dropped. With
        unsaved changes in that score it is refused unless `discard`."""
        sc = Score.load(path)
        self._replace_score(discard)
        sid = score_id or self._free_id(Path(path).stem)
        if self._taken(sid):
            raise KeyError(f"id {sid!r} is already in use")
        self._add_doc(self.scores, sid, sc)
        self._emit({"type": "score_opened", "score": sid})
        return sid

    def _replace_score(self, discard: bool) -> None:
        """Close the open score before another opens (refused with unsaved changes;
        a linked score has none of its own: they are in its sentence)."""
        for old in list(self.scores):
            if old not in self.links and self.is_modified(old) and not discard:
                raise ValueError(f"the score {old!r} has unsaved changes")
        self._commit_open()
        for old in list(self.scores):
            self._forget(old)

    def _forget(self, doc_id: str) -> None:
        """Drop a document and every history step that changed it. The steps of a
        linked score keep what they did to its sentence."""
        self.scores.pop(doc_id, None)
        linked = self.links.pop(doc_id, None) is not None
        self._unsaved_log.pop(doc_id, None)
        self._saved.pop(doc_id, None)
        h = self.history
        if h.open is not None and doc_id in h.open.speakers:
            h.open = None
        if linked:
            for steps in (h.done, h.undone):
                for st in steps:
                    st.changes = [c for c in st.changes if c.speaker != doc_id]
        h.done = [s for s in h.done if doc_id not in s.speakers and s.changes]
        h.undone = [s for s in h.undone if doc_id not in s.speakers and s.changes]

    # -- talks ----------------------------------------------------------------

    def open_talk(self, path: str | Path, talk_id: str | None = None) -> str:
        """Load a `.talk.json`. Opening is not an undoable operation."""
        tk = speak.Talk.load(path)
        tid = talk_id or self._free_id(Path(path).name.removesuffix(".talk.json"))
        self._add_doc(self.talks, tid, tk)
        self._emit({"type": "talk_opened", "talk": tid})
        return tid

    def new_talk(self, text: str = "", talk_id: str | None = None) -> str:
        """An untitled talk with one sentence (it gets a file at its first save)."""
        tk = speak.Talk()
        sid = tk.free_id()
        tk.sentences[sid] = speak.new_sentence(sid, text)
        tk.order = [sid]
        tid = talk_id or self._free_id("untitled")
        self._add_doc(self.talks, tid, tk)
        self._emit({"type": "talk_opened", "talk": tid})
        return tid

    # -- compares ---------------------------------------------------------------

    def open_compare(self, path: str | Path, compare_id: str | None = None) -> str:
        """Load a `.compare.json`. Opening is not an undoable operation."""
        c = cm.Compare.load(path)
        cid = compare_id or self._free_id(Path(path).name.removesuffix(".compare.json"))
        self._add_doc(self.compares, cid, c)
        self._emit({"type": "compare_opened", "compare": cid})
        return cid

    def new_compare(self, compare_id: str | None = None) -> str:
        """An untitled compare: the reference set, and each open speaker as a condition."""
        c = cm.Compare()
        for sp in self.speakers.values():
            if sp.path:
                c.conditions.append(cm.new_condition(c.free_condition_id(), Path(sp.path).resolve()))
        cid = compare_id or self._free_id("untitled-compare")
        self._add_doc(self.compares, cid, c)
        self._emit({"type": "compare_opened", "compare": cid})
        return cid

    def _record_compare(self, cmp: cm.Compare, out: Path) -> list[str]:
        """Write to each compared speaker's `.meta.json` what it scored on this set
        (one entry per compare file and condition, replaced at each save). Protected
        speakers (hand-made, from recordings) are left alone. Returns the files written."""
        written = []
        res = cmp.results()
        for c in cmp.conditions:
            if cm.is_audio(c):
                continue
            r = res.get(c["id"])
            p = Path(c["speaker"])
            if not r or not r["n"] or PROTECTED.search(p.name) or not p.is_file():
                continue
            mp = meta_path(p)
            meta: dict = {}
            if mp.exists():
                try:
                    meta = json.loads(mp.read_text(encoding="utf-8"))
                except ValueError:
                    continue  # not ours to repair
            meta.setdefault("app", APP_ID)
            open_id = next((k for k, sp in self.speakers.items()
                            if sp.path and Path(sp.path).resolve() == p.resolve()), None)
            entry = {
                "time": _iso(time.time()), "compare": str(out), "condition": c["id"],
                "settings": c["settings"], "sha256": cm.file_sha256(p),
                "unsaved_edits": bool(open_id and self.is_modified(open_id)),
                "sentences": len(cmp.sentences), "rounds": r["n"], "mean": r["mean"],
                "by_sentence": r["by_sentence"],
            }
            entries = [e for e in meta.get("compares", [])
                       if not (e.get("compare") == str(out) and e.get("condition") == c["id"])]
            meta["compares"] = entries + [entry]
            mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written.append(str(mp))
        return written

    def sentence_speaker(self, sentence: dict) -> Speaker:
        sid = sentence.get("speaker")
        if sid in self.speakers:
            return self.speakers[sid]
        if not self.speakers:
            raise KeyError("no speaker is open")
        return next(iter(self.speakers.values()))

    def sentence(self, talk_id: str, sentence_id: str) -> dict:
        tk = self.talks[talk_id]
        if sentence_id not in tk.sentences:
            raise KeyError(f"no sentence {sentence_id!r}")
        return tk.sentences[sentence_id]

    def talk_score(self, talk_id: str, sentence_id: str):
        """(score text, generated, applied, detached) of a sentence."""
        s = self.sentence(talk_id, sentence_id)
        return speak.GENERATOR.final(s, self.sentence_speaker(s))

    def open_talk_score(self, talk_id: str, sentence_id: str, *, discard: bool = False) -> str:
        """Open the score of a sentence in place of the open score, linked to it."""
        text, _, _, _ = self.talk_score(talk_id, sentence_id)
        sc = Score(speak.xmltree.parse(text))
        self._replace_score(discard)
        sid = self._free_id(f"{talk_id}-{sentence_id}")
        self._add_doc(self.scores, sid, sc)
        self.links[sid] = (talk_id, sentence_id)
        self._emit({"type": "score_opened", "score": sid})
        return sid

    def _linked_score(self, talk_id: str, sentence_id: str) -> str | None:
        return next((k for k, v in self.links.items() if v == (talk_id, sentence_id)), None)

    def _sync_links(self, changes: list[Change], record: Callable[[Change], None] | None,
                    regenerate: bool = True) -> list[Change]:
        """Keep linked scores and their sentences together after `changes`:

        - the score changed (and not its sentence): its edits become the sentence's
          overrides (recorded with `record`, so they are in the same undo step);
        - the sentence changed (and not the score): the score is made again (unless not
          `regenerate`: during a drag it is made once, at its end). This is not
          recorded: undo and redo bring the sentence back and the score follows.

        Returns the changes it made."""
        out: list[Change] = []
        touched = {c.speaker for c in changes}
        sentences = {(c.speaker, c.address[1]) for c in changes
                     if c.speaker in self.talks and c.address[0] == "sentence"}
        for sc_id, (tid, sid) in list(self.links.items()):
            sc = self.scores.get(sc_id)
            tk = self.talks.get(tid)
            if sc is None or tk is None or sid not in tk.sentences:
                continue
            s = tk.sentences[sid]
            if sc_id in touched and (tid, sid) not in sentences:
                g = speak.GENERATOR.generate(s, self.sentence_speaker(s))
                segs = g.inter.segments
                kept = [ov for ov in s.get("overrides") or [] if not speak.mappable(ov, segs)]
                new = dict(s, overrides=speak.derive(g.base, sc.sequences, segs) + kept)
                if new["overrides"] != s.get("overrides"):
                    old = tk.get(("sentence", sid))
                    c = Change(tid, ("sentence", sid), old, tk.set(("sentence", sid), new))
                    if record:
                        record(c)
                    out.append(c)
            elif regenerate and (tid, sid) in sentences and sc_id not in touched:
                text, _, _, _ = self.talk_score(tid, sid)
                fresh = Score(speak.xmltree.parse(text))
                for t, gs in fresh.sequences.items():
                    if gs != sc.sequences[t]:
                        old = sc.sequences[t]
                        out.append(Change(sc_id, ("sequence", t), old, sc.set(("sequence", t), gs)))
        return out

    # -- speakers -----------------------------------------------------------

    def open_speaker(self, path: str | Path, speaker_id: str | None = None) -> str:
        """Load a `.speaker` file. Opening is not an undoable operation."""
        sp = Speaker.load(path)
        sp.status = read_status(Path(path))
        sid = speaker_id or Path(path).stem
        if self._taken(sid):
            raise KeyError(f"speaker id {sid!r} is already in use")
        self._add_doc(self.speakers, sid, sp)
        self._emit({"type": "speaker_opened", "speaker": sid})
        return sid

    def is_modified(self, speaker_id: str) -> bool:
        return bool(self._unsaved_log[speaker_id])

    def save_speaker(self, speaker_id: str, path: str | Path | None = None, *,
                     overwrite: bool = False) -> Path:
        """Write the `.speaker` and add this save, with the operations since the
        last save, to the `.meta.json` next to it. Saving is not an undo step.

        Without `path` the speaker's own file is written. Raises `SaveRefused`
        for protected and versioned files, and for another existing file
        unless `overwrite`."""
        sp = self.doc(speaker_id)
        target = self.resolve_path(speaker_id, path)
        why = save_refusal(target, sp.path, overwrite)
        if why is None and speaker_id in self.derived and target.exists():
            why = "derived"
        if why:
            raise SaveRefused(why, target)
        self._commit_open()
        out = sp.save(target)
        mp = meta_path(out)
        meta: dict = {}
        if mp.exists():
            meta = json.loads(mp.read_text(encoding="utf-8"))
        meta.setdefault("app", APP_ID)
        if speaker_id in self.derived:
            meta["recording_derived"] = self.derived[speaker_id]
        if isinstance(sp, Speaker):
            meta["status"] = sp.status_json()  # the marks as they are now (not a log)
        meta.setdefault("saves", []).append({
            "time": _iso(time.time()),
            "file": out.name,
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "operations": self._unsaved_log[speaker_id],
        })
        mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._unsaved_log[speaker_id] = []
        self._saved[speaker_id] = {}
        if isinstance(sp, cm.Compare):
            self._record_compare(sp, out)
        kind = ("speaker" if isinstance(sp, Speaker) else "score" if isinstance(sp, Score)
                else "compare" if isinstance(sp, cm.Compare) else "talk")
        self._emit({"type": f"{kind}_saved",
                    "speaker": speaker_id, "path": str(out)})
        return out

    def save_score(self, score_id: str, path: str | Path | None = None, *, overwrite: bool = False) -> Path:
        """Write the `.ges` (same rules as `save_speaker`; the log goes to `foo.ges.meta.json`)."""
        if score_id not in self.scores:
            raise KeyError(f"no score {score_id!r}")
        return self.save_speaker(score_id, path, overwrite=overwrite)

    def mark_derived(self, doc_id: str, what: str) -> None:
        """`doc_id` received values estimated from the user's own recording (`what`):
        from now on it is saved only to a new file."""
        self.doc(doc_id)
        if doc_id not in self.derived:
            self.derived[doc_id] = what
            self._emit({"type": "derived", "doc": doc_id, "from": what})

    def resolve_path(self, speaker_id: str, path: str | Path | None) -> Path:
        """The file a save writes: relative paths are taken from the speaker's
        folder, `~` is expanded and `.speaker` (`.ges` for a score, `.talk.json` for
        a talk) is added when missing."""
        sp = self.doc(speaker_id)
        suffix = (".speaker" if isinstance(sp, Speaker) else ".ges" if isinstance(sp, Score)
                  else ".compare.json" if isinstance(sp, cm.Compare) else ".talk.json")
        if path is None or str(path).strip() == "":
            if sp.path is None:
                raise ValueError("no path to save to")
            return Path(sp.path)
        p = Path(str(path).strip()).expanduser()
        if not p.is_absolute():
            p = (Path(sp.path).parent if sp.path else Path.cwd()) / p
        if not p.name.endswith(suffix):
            if suffix.endswith(".json"):  # foo, foo.talk, foo.json -> foo.talk.json
                stem = p.name.removesuffix(".json").removesuffix(suffix.removesuffix(".json"))
                p = p.with_name(stem + suffix)
            else:
                p = p.with_name(p.name + suffix)
        return p

    # -- listeners ------------------------------------------------------------

    def subscribe(self, fn: Listener) -> Callable[[], None]:
        """Call `fn(event)` after every change. Returns a function that unsubscribes."""
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn)

    def _emit(self, event: dict) -> None:
        event["history"] = self.history.state()
        for fn in list(self._listeners):
            fn(event)

    def edited(self, speaker_id: str) -> dict[tuple, Any]:
        """Addresses whose value differs from the last save -> the saved value."""
        sp = self.doc(speaker_id)
        out = {}
        for a, v in self._saved[speaker_id].items():
            try:
                now = sp.get(a)
            except KeyError:  # a value of a shape that is not there now: the shape counts
                continue
            if _differs(a, now, v):
                out[a] = v
        return out

    def _changes_json(self, changes: list[Change], use_old: bool = False) -> list[dict]:
        out = []
        for c in changes:
            saved = self._saved[c.speaker].setdefault(c.address, c.new if use_old else c.old)
            value = c.old if use_old else c.new
            d = c.to_json(value)
            d["edited"] = _differs(c.address, value, saved)
            d["saved"] = saved
            out.append(d)
        return out

    # -- operations -----------------------------------------------------------

    def call(self, name: str, args: dict | None = None, *, drag: Any = None) -> Any:
        """Run an operation. With `drag`, consecutive calls with the same key are
        one undo step until `end_drag(key)`."""
        op = OPERATORS[name]
        args = dict(args or {})
        h = self.history
        if h.open is not None and h.open.key is not None and isinstance(h.open.key, _Group):
            step = h.open  # inside a group: everything joins it
        elif drag is not None and h.open is not None and h.open.key == ("drag", drag):
            step = h.open
        else:
            self._commit_open()
            step = Step(op.label, key=("drag", drag) if drag is not None else None)
            h.open = step

        mine: list[Change] = []
        ctx = Context(self, mine.append)
        try:
            result = op.fn(ctx, **args)
        except Exception:
            for c in reversed(mine):  # leave the data as it was
                self.doc(c.speaker).set(c.address, c.old)
            if not step.changes and not step.calls:
                h.open = None
            raise
        dragging = step.key == ("drag", drag) and drag is not None
        try:
            # while a drag goes on, a sentence's linked score is not made again at every
            # move: once, when the drag ends (VTL makes a score in tens of ms)
            synced = self._sync_links(mine, mine.append, regenerate=not dragging)
        except Exception:  # noqa: BLE001  (a sentence that does not generate: leave it)
            synced = []
        for c in mine:
            step.add(Change(c.speaker, c.address, c.old, c.new))
        mine += [c for c in synced if c not in mine]
        step.calls.append({"op": name, "args": args})
        if step.key is None:
            self._commit_open()
        if mine:
            self._emit({"type": "changed", "source": "do", "op": name,
                        "changes": self._changes_json(mine)})
        return result

    def end_drag(self, drag: Any) -> None:
        h = self.history
        if h.open is not None and h.open.key == ("drag", drag):
            step = h.open
            self._commit_open()
            changes = self._changes_json(self._resync(step.changes))
            self._emit({"type": "changed", "source": "drag_end", "changes": changes} if changes else {"type": "history"})

    @contextlib.contextmanager
    def group(self, label: str):
        """Everything inside is one undo step (bulk edits, scripts)."""
        h = self.history
        if h.open is not None and isinstance(h.open.key, _Group):
            yield  # nested groups join the outer one
            return
        self._commit_open()
        token = _Group()
        h.open = Step(label, key=token)
        try:
            yield
        finally:
            if h.open is not None and h.open.key is token:
                self._commit_open()
                self._emit({"type": "history"})

    def _commit_open(self) -> None:
        h = self.history
        step, h.open = h.open, None
        if step is None or not step.changes:
            return
        step.key = None
        h.done.append(step)
        h.undone.clear()
        self._log(step, "do")

    def _log(self, step: Step, action: str) -> None:
        entry = {"time": _iso(time.time()), "action": action, "label": step.label}
        if action == "do":
            entry["calls"] = step.calls
        for sid in step.speakers:
            self._unsaved_log[sid].append(entry)

    # -- undo -------------------------------------------------------------------

    def undo(self) -> bool:
        self._commit_open()
        h = self.history
        if not h.done:
            return False
        step = h.done.pop()
        for c in reversed(step.changes):
            self.doc(c.speaker).set(c.address, c.old)
        h.undone.append(step)
        self._log(step, "undo")
        changes = self._changes_json(list(reversed(step.changes)), use_old=True)
        changes += self._changes_json(self._resync(step.changes))
        self._emit({"type": "changed", "source": "undo", "label": step.label, "changes": changes})
        return True

    def redo(self) -> bool:
        self._commit_open()
        h = self.history
        if not h.undone:
            return False
        step = h.undone.pop()
        for c in step.changes:
            self.doc(c.speaker).set(c.address, c.new)
        h.done.append(step)
        self._log(step, "redo")
        changes = self._changes_json(step.changes) + self._changes_json(self._resync(step.changes))
        self._emit({"type": "changed", "source": "redo", "label": step.label, "changes": changes})
        return True

    def _resync(self, changes: list[Change]) -> list[Change]:
        """After undo or redo: a linked score follows its sentence (never the other way)."""
        if not any(c.speaker in self.talks for c in changes):
            return []
        try:
            return [c for c in self._sync_links(changes, None) if c.speaker in self.scores]
        except Exception:  # noqa: BLE001
            return []

    # -- for the screen -----------------------------------------------------------

    def to_json(self) -> dict:
        return {
            "speakers": {sid: sp.to_json() | {
                "modified": self.is_modified(sid),
                "edited": [{"address": list(a), "saved": v} for a, v in self.edited(sid).items()],
            } for sid, sp in self.speakers.items()},
            "scores": {sid: sc.to_json() | {
                "modified": self.is_modified(sid),
                "edited": [{"address": list(a), "saved": v} for a, v in self.edited(sid).items()],
                "link": list(self.links[sid]) if sid in self.links else None,
            } for sid, sc in self.scores.items()},
            "talks": {tid: tk.to_json() | {
                "modified": self.is_modified(tid),
            } for tid, tk in self.talks.items()},
            "compares": {cid: c.to_json() | {
                "modified": self.is_modified(cid),
            } for cid, c in self.compares.items()},
            "derived": dict(self.derived),
            "history": self.history.state(),
            "operations": {n: {"label": o.label, "doc": o.doc} for n, o in OPERATORS.items()},
        }


def _differs(address: tuple, a: Any, b: Any) -> bool:
    """Whether two values of `address` differ. A whole shape counts only as being
    there or not: its values are addresses of their own, and moving (when its
    siblings are added or removed) is not a change of its own."""
    if address[0].endswith("_def"):
        return (a is None) != (b is None)
    return a != b


def read_status(speaker_path: Path) -> dict[tuple, str]:
    """The status marks kept in the speaker's `.meta.json` (none when it has none)."""
    mp = meta_path(speaker_path)
    if not mp.exists():
        return {}
    try:
        meta = json.loads(mp.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return {tuple(e["what"]): e["level"] for e in meta.get("status", [])
            if e.get("level") in STATUS_LEVELS and e.get("level") != "todo"}


class _Group:
    """Identity token of an open `Project.group`."""


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(t))
