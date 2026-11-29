"""Operations on compares (`compare.*`): conditions, the reference sentences and
blind rounds. Each sets one whole list of the compare (see `compare.Compare`).

- `compare.add_condition` (a speaker, or a folder of audio files), `.delete_condition`,
  `.set_condition` (a setting or the speaker; of an audio-file condition, its name or folder);
- `compare.add_sentence`, `.delete_sentence`, `.set_sentence_text`;
- `compare.start_round` (a blind round on a sentence: the order is shuffled here,
  so undo and redo bring back the same order), `.score`, `.comment`, `.reveal`,
  `.delete_round`.
"""

from __future__ import annotations

import time
from pathlib import Path

from . import compare as cm
from . import speak
from .ops import Context, operator


def _list(ctx: Context, doc: str, kind: str) -> list:
    return ctx.get(doc, (kind,))


def _cond_path(ctx: Context, speaker: str) -> str:
    """An open speaker's id, or a speaker file -> the file's absolute path."""
    sp = ctx.project.speakers.get(speaker)
    if sp is not None:
        if not sp.path:
            raise ValueError(f"the speaker {speaker!r} has no file")
        return str(Path(sp.path).resolve())
    p = Path(speaker).expanduser().resolve()
    if not p.is_file() or p.suffix != ".speaker":
        raise KeyError(f"no open speaker or .speaker file {speaker!r}")
    return str(p)


@operator("compare.add_condition", "Add condition")
def add_condition(ctx: Context, compare: str, speaker: str | None = None, settings: dict | None = None,
                  audio: str | None = None, name: str | None = None) -> str:
    """A condition: `speaker` (an open speaker's id or a `.speaker` file) with the
    default settings and `settings` over them; or `audio`, a folder of audio files
    (`<sentence id>.wav`), named `name` (else the folder's name). Returns its id
    (the next free letter)."""
    cmp = ctx.project.compares[compare]
    cid = cmp.free_condition_id()
    if audio is not None:
        c = {"id": cid, "kind": "audio", "name": str(name or Path(audio).expanduser().resolve().name),
             "files": _audio(cmp, audio)}
    elif speaker is not None:
        c = cm.new_condition(cid, _cond_path(ctx, speaker))
        for k, v in (settings or {}).items():
            c["settings"][k] = _setting(k, v)
    else:
        raise ValueError("give a speaker or a folder of audio files")
    ctx.set(compare, ("conditions",), _list(ctx, compare, "conditions") + [c])
    return cid


def _audio(cmp: cm.Compare, folder: str) -> dict[str, str]:
    files = cm.audio_files(folder, [s["id"] for s in cmp.sentences])
    if not files:
        raise ValueError(f"no <sentence id>.wav in {folder} (e.g. r1.wav)")
    return files


@operator("compare.delete_condition", "Delete condition")
def delete_condition(ctx: Context, compare: str, condition: str) -> None:
    conds = _list(ctx, compare, "conditions")
    if not any(c["id"] == condition for c in conds):
        raise KeyError(f"no condition {condition!r}")
    ctx.set(compare, ("conditions",), [c for c in conds if c["id"] != condition])


def _setting(key: str, value):
    if key not in cm.COND_SETTINGS:
        raise KeyError(f"no setting {key!r}")
    if key == "rules":
        if value not in speak.RULES:
            raise ValueError(f"no rules {value!r}")
        return value
    if key == "f0":
        if value not in ("learned", "rule"):
            raise ValueError(f"F0 is 'learned' or 'rule', not {value!r}")
        return value
    if key == "mean" and value is None:
        return None
    lo, hi = speak.SETTING_RANGES[key]
    return round(min(max(float(value), lo), hi), 4)


@operator("compare.set_condition", "Set condition")
def set_condition(ctx: Context, compare: str, condition: str, key: str, value) -> object:
    """One setting of a condition (rules, f0, rate, mean, range), or its speaker ("speaker":
    an open speaker's id or a `.speaker` file). Of an audio-file condition: "name",
    or "folder" (its files read again from a folder)."""
    conds = _list(ctx, compare, "conditions")
    c = next((x for x in conds if x["id"] == condition), None)
    if c is None:
        raise KeyError(f"no condition {condition!r}")
    if cm.is_audio(c):
        if key == "name":
            value = c["name"] = str(value).strip() or c["id"]
        elif key == "folder":
            c["files"] = _audio(ctx.project.compares[compare], str(value))
            value = str(Path(str(value)).expanduser().resolve())
        else:
            raise KeyError(f"an audio-file condition has a name and a folder, not {key!r}")
    elif key == "speaker":
        value = c["speaker"] = _cond_path(ctx, str(value))
    else:
        value = c["settings"][key] = _setting(key, value)
    ctx.set(compare, ("conditions",), conds)
    return value


@operator("compare.add_sentence", "Add reference sentence")
def add_sentence(ctx: Context, compare: str, text: str, group: str = "read") -> str:
    if group not in cm.GROUPS:
        raise ValueError(f"group is one of {cm.GROUPS}, not {group!r}")
    text = text.strip()
    if not text:
        raise ValueError("a sentence needs a text")
    cmp = ctx.project.compares[compare]
    sid = cmp.free_sentence_id(group)
    sents = _list(ctx, compare, "sentences")
    same = [i for i, s in enumerate(sents) if s["group"] == group]
    last = same[-1] if same else len(sents) - 1
    sents.insert(last + 1, {"id": sid, "group": group, "text": text})
    ctx.set(compare, ("sentences",), sents)
    return sid


@operator("compare.delete_sentence", "Delete reference sentence")
def delete_sentence(ctx: Context, compare: str, sentence: str) -> None:
    sents = _list(ctx, compare, "sentences")
    if not any(s["id"] == sentence for s in sents):
        raise KeyError(f"no sentence {sentence!r}")
    if len(sents) <= 1:
        raise ValueError("the last sentence stays")
    ctx.set(compare, ("sentences",), [s for s in sents if s["id"] != sentence])


@operator("compare.set_sentence_text", "Set reference sentence")
def set_sentence_text(ctx: Context, compare: str, sentence: str, text: str) -> None:
    text = text.strip()
    if not text:
        raise ValueError("a sentence needs a text")
    sents = _list(ctx, compare, "sentences")
    s = next((x for x in sents if x["id"] == sentence), None)
    if s is None:
        raise KeyError(f"no sentence {sentence!r}")
    s["text"] = text
    ctx.set(compare, ("sentences",), sents)


def _round(rounds: list, rid: str) -> dict:
    r = next((x for x in rounds if x["id"] == rid), None)
    if r is None:
        raise KeyError(f"no round {rid!r}")
    return r


@operator("compare.start_round", "Start blind round")
def start_round(ctx: Context, compare: str, sentence: str, conditions: list[str] | None = None) -> str:
    """A blind round on `sentence` with `conditions` (all without) in a shuffled
    order. A round of the same sentence not yet revealed is replaced."""
    cmp = ctx.project.compares[compare]
    cmp.sentence(sentence)
    ids = [c["id"] for c in cmp.conditions]
    if conditions is not None:
        ids = [i for i in ids if i in set(conditions)]
    if len(ids) < 2:
        raise ValueError("a blind round needs two conditions or more")
    rounds = [r for r in _list(ctx, compare, "rounds") if r["revealed"] or r["sentence"] != sentence]
    n = max([int(r["id"][1:]) for r in rounds if r["id"][1:].isdigit()] + [0]) + 1
    rid = f"r{n}"
    rounds.append({"id": rid, "sentence": sentence, "order": cm.shuffled(ids),
                   "scores": {}, "comments": {}, "revealed": False,
                   "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    ctx.set(compare, ("rounds",), rounds)
    return rid


@operator("compare.score", "Score")
def score(ctx: Context, compare: str, round: str, condition: str, value: int | None) -> None:  # noqa: A002
    """A score 1 (far) – 5 (as intended); None removes it."""
    rounds = _list(ctx, compare, "rounds")
    r = _round(rounds, round)
    if condition not in r["order"]:
        raise KeyError(f"no condition {condition!r} in this round")
    if value is None:
        r["scores"].pop(condition, None)
    elif int(value) in cm.SCORES:
        r["scores"][condition] = int(value)
    else:
        raise ValueError("a score is 1 to 5")
    ctx.set(compare, ("rounds",), rounds)


@operator("compare.comment", "Comment")
def comment(ctx: Context, compare: str, round: str, condition: str, text: str) -> None:  # noqa: A002
    rounds = _list(ctx, compare, "rounds")
    r = _round(rounds, round)
    if condition not in r["order"]:
        raise KeyError(f"no condition {condition!r} in this round")
    if text.strip():
        r["comments"][condition] = text.strip()
    else:
        r["comments"].pop(condition, None)
    ctx.set(compare, ("rounds",), rounds)


@operator("compare.reveal", "Reveal")
def reveal(ctx: Context, compare: str, round: str) -> None:  # noqa: A002
    rounds = _list(ctx, compare, "rounds")
    _round(rounds, round)["revealed"] = True
    ctx.set(compare, ("rounds",), rounds)


@operator("compare.delete_round", "Delete round")
def delete_round(ctx: Context, compare: str, round: str) -> None:  # noqa: A002
    rounds = _list(ctx, compare, "rounds")
    _round(rounds, round)
    ctx.set(compare, ("rounds",), [r for r in rounds if r["id"] != round])
