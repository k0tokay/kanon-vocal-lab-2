"""The speaker's anatomy through the 13 parameters of VTL's GUI (`AnatomyParams`).

VTL builds an anatomy from the 13 parameters by stretching its reference
speaker (`setFor`). That anatomy is not the speaker's own: the speakers here
were made otherwise (scaled as a whole, edited by hand), and building theirs
from their own 13 values changes almost every value of the file.

So a change of the parameters is applied as a difference:

    file' = file + (anatomy(new values) - anatomy(old values))

Values that do not depend on the changed parameters stay as written, byte for
byte, and the parameters read back from the result are the new values (VTL's
reading, `getFrom`, is affine in the file's values). The shapes are not
adapted: they keep their values.

Addresses written: ("anatomy", element..., attribute) and
("tract_param", name, "min" | "max" | "neutral").
"""

from __future__ import annotations

from . import xmltree
from .ops import Context, operator
from .speaker import Speaker, format_like

# The editor's order and groups (VTL's names; README: 声道ワークスペース).
GROUPS = [
    ("mouth", ["W0", "H5", "H4", "H3"]),
    ("palate", ["H2", "D0", "W1", "W2"]),
    ("pharynx", ["H0", "A0"]),
    ("larynx", ["H1", "W4", "W3"]),
]


def _backend():
    from .vtl import backend
    return backend()


def params(sp: Speaker) -> dict:
    """{"names", "values", "min", "max"} of the speaker (lists)."""
    p = _backend().anatomy_params(sp)
    return {k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in p.items()}


def _walk(e: xmltree.Element, path: tuple = ()):
    """(address, element) of every element under <anatomy>; params by name."""
    for c in e.elements():
        if c.tag == "param":
            yield ("tract_param", c.get("name")), c
        else:
            a = path + (c.tag,)
            yield ("anatomy",) + a, c
            yield from _walk(c, a)


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _shift(file_text: str, a0: str, a1: str):
    """The file's value moved by a1 - a0: a number, or a list of numbers ("points")."""
    x0, x1, f = _number(a0), _number(a1), _number(file_text)
    if x0 is not None and x1 is not None and f is not None:
        return f + (x1 - x0)
    t0, t1, tf = a0.split(), a1.split(), file_text.split()
    if len(t0) != len(t1) or len(t0) != len(tf):
        return a1  # a list of another length: VTL's own
    out = []
    for p, q, r in zip(t0, t1, tf):
        out.append(format_like(r, float(r) + float(q) - float(p)) if p != q else r)
    lead = file_text[: len(file_text) - len(file_text.lstrip())]
    trail = file_text[len(file_text.rstrip()):]
    return lead + " ".join(out) + trail


def differences(sp: Speaker, old: str, new: str) -> list[tuple[tuple, object]]:
    """(address, value) of the speaker's anatomy moved by new - old (two <anatomy> texts)."""
    e0 = dict(_walk(xmltree.parse(old).root))
    out = []
    for addr, e1 in _walk(xmltree.parse(new).root):
        e = e0.get(addr)
        if e is None:
            continue
        for a in e1.attrs:
            v0, v1 = e.get(a.name), a.value
            if v0 is None or v0 == v1 or a.name in ("index", "name"):
                continue
            full = addr + (a.name,)
            try:
                cur = sp.get(full)
            except (KeyError, AttributeError):
                continue  # not in this file
            value = _shift(str(cur) if not isinstance(cur, str) else cur, v0, v1)
            out.append((full, value))
    return out


@operator("anatomy.set_params", "Set anatomy parameters")
def anatomy_set_params(ctx: Context, speaker: str, values: dict | None = None,
                       param: str | None = None, value: float | None = None) -> dict:
    """Set some of the 13 anatomy parameters (`values` = {"H0": 5.2, ...}, or one as
    `param` and `value`); the others keep theirs.
    The anatomy of the file moves by the difference VTL's `setFor` gives (see the module).
    Returns all 13 as VTL clipped them."""
    sp = ctx.speaker(speaker)
    b = _backend()
    info = b.anatomy_params(sp)
    names = info["names"]
    cur = info["values"]
    values = dict(values or {})
    if param is not None:
        values[param] = value
    new = cur.copy()
    for k, v in values.items():
        if k not in names:
            raise KeyError(f"no anatomy parameter {k!r}")
        i = names.index(k)
        new[i] = min(max(float(v), info["min"][i]), info["max"][i])
    old_xml, old_c = b.anatomy_for(sp, cur)
    new_xml, new_c = b.anatomy_for(sp, new)
    for addr, value in differences(sp, old_xml, new_xml):
        ctx.set(speaker, addr, value)
    return {n: float(cur[i] + new_c[i] - old_c[i]) for i, n in enumerate(names)}


def saved_speaker(project, speaker_id: str) -> Speaker:
    """A copy of the speaker with its anatomy as last saved (for the dotted outline)."""
    sp = project.speakers[speaker_id]
    copy = Speaker(sp.text(), sp.path)
    for addr, v in project.edited(speaker_id).items():
        if addr[0] in ("anatomy", "tract_param"):
            copy.set(addr, v)
    return copy


def anatomy_edited(project, speaker_id: str) -> bool:
    return any(a[0] in ("anatomy", "tract_param") for a in project.edited(speaker_id))
