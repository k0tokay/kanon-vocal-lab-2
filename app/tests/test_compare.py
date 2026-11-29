"""Comparing: the compare document and its operations (each one undo step, undo
gives the same lists back), blind rounds (shuffled, the same order on redo, only
revealed rounds count), the file round trip with relative speaker paths, the
record in each speaker's `.meta.json`, protected speakers left alone, and the
sounds and views of a condition (an open speaker with its edits, a file as it is)."""

import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from app_core import compare as cm
from app_core.project import Project, meta_path
from app_core.server import SCORE, handle

from .common import JD2, KANON, needs_vtl


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.kanon = self.dir / "kanon.speaker"
        shutil.copy(KANON, self.kanon)
        self.jd2 = self.dir / "jd2.speaker"
        shutil.copy(JD2, self.jd2)
        self.p = Project()
        self.p.open_speaker(self.kanon, "kanon")
        self.p.open_speaker(self.jd2, "jd2")
        self.c = self.p.new_compare()
        self.cmp = self.p.compares[self.c]

    def test_new_compare_has_the_reference_set_and_the_open_speakers(self):
        self.assertEqual([s["group"] for s in self.cmp.sentences], ["read"] * 5 + ["talk"] * 5)
        self.assertEqual([c["id"] for c in self.cmp.conditions], ["A", "B"])
        self.assertEqual(Path(self.cmp.conditions[0]["speaker"]), self.kanon.resolve())
        self.assertEqual(self.cmp.conditions[0]["settings"],
                         {"rules": "ja-1.2.0", "f0": "learned", "rate": 1.0, "mean": None, "range": 1.0})
        self.assertIn(self.c, self.p.to_json()["compares"])

    def test_conditions_are_operations(self):
        before = self.cmp.get(("conditions",))
        cid = self.p.call("compare.add_condition", {"compare": self.c, "speaker": "kanon",
                                                    "settings": {"mean": 240}})
        self.assertEqual(cid, "C")
        self.assertEqual(self.cmp.condition("C")["settings"]["mean"], 240.0)
        self.p.call("compare.set_condition", {"compare": self.c, "condition": "C", "key": "rate", "value": 9})
        self.assertEqual(self.cmp.condition("C")["settings"]["rate"], 2.0)  # clamped
        self.p.call("compare.set_condition", {"compare": self.c, "condition": "C", "key": "speaker",
                                              "value": str(self.jd2)})
        self.assertEqual(Path(self.cmp.condition("C")["speaker"]), self.jd2.resolve())
        with self.assertRaises(KeyError):
            self.p.call("compare.set_condition", {"compare": self.c, "condition": "C", "key": "speaker",
                                                  "value": str(self.dir / "none.speaker")})
        self.p.call("compare.delete_condition", {"compare": self.c, "condition": "A"})
        self.assertEqual([c["id"] for c in self.cmp.conditions], ["B", "C"])
        for _ in range(4):
            self.p.undo()
        self.assertEqual(self.cmp.get(("conditions",)), before)

    def test_sentences(self):
        sid = self.p.call("compare.add_sentence", {"compare": self.c, "text": "さようなら。", "group": "read"})
        self.assertEqual(sid, "r6")
        self.assertEqual([s["id"] for s in self.cmp.sentences][5], "r6")  # after the read ones
        self.p.call("compare.set_sentence_text", {"compare": self.c, "sentence": "r6", "text": " またね。 "})
        self.assertEqual(self.cmp.sentence("r6")["text"], "またね。")
        with self.assertRaises(ValueError):
            self.p.call("compare.set_sentence_text", {"compare": self.c, "sentence": "r6", "text": " "})
        self.p.call("compare.delete_sentence", {"compare": self.c, "sentence": "r6"})
        self.assertEqual(len(self.cmp.sentences), 10)

    def test_blind_round(self):
        self.p.call("compare.add_condition", {"compare": self.c, "speaker": "kanon", "settings": {"rate": 1.2}})
        rid = self.p.call("compare.start_round", {"compare": self.c, "sentence": "r1"})
        r = self.cmp.rounds[-1]
        self.assertEqual(r["id"], rid)
        self.assertEqual(sorted(r["order"]), ["A", "B", "C"])
        self.assertNotEqual(r["order"], ["A", "B", "C"])  # never in the listed order
        order = list(r["order"])
        self.p.undo()
        self.assertEqual(self.cmp.rounds, [])
        self.p.redo()
        self.assertEqual(self.cmp.rounds[-1]["order"], order)  # the same order again
        for cid, v in zip(order, (5, 3, 1)):
            self.p.call("compare.score", {"compare": self.c, "round": rid, "condition": cid, "value": v})
        self.p.call("compare.comment", {"compare": self.c, "round": rid, "condition": order[0], "text": "近い"})
        with self.assertRaises(ValueError):
            self.p.call("compare.score", {"compare": self.c, "round": rid, "condition": "A", "value": 6})
        self.assertEqual(self.cmp.results()["A"]["n"], 0)  # not revealed yet
        self.p.call("compare.reveal", {"compare": self.c, "round": rid})
        res = self.cmp.results()
        self.assertEqual(res[order[0]]["mean"], 5)
        self.assertEqual(res[order[2]]["by_sentence"], {"r1": [1]})
        # a new round of the same sentence keeps the revealed one
        self.p.call("compare.start_round", {"compare": self.c, "sentence": "r1", "conditions": ["A", "B"]})
        self.assertEqual(len(self.cmp.rounds), 2)
        self.assertEqual(sorted(self.cmp.rounds[-1]["order"]), ["A", "B"])
        with self.assertRaises(ValueError):
            self.p.call("compare.start_round", {"compare": self.c, "sentence": "r1", "conditions": ["A"]})

    def test_shuffled(self):
        rng = random.Random(1)
        for n in range(2, 6):
            ids = list("ABCDE"[:n])
            for _ in range(20):
                out = cm.shuffled(ids, rng)
                self.assertEqual(sorted(out), ids)
                self.assertNotEqual(out, ids)
        self.assertEqual(cm.shuffled(["A"]), ["A"])

    def test_save_open_and_the_speakers_meta(self):
        rid = self.p.call("compare.start_round", {"compare": self.c, "sentence": "t2"})
        for cid, v in (("A", 4), ("B", 2)):
            self.p.call("compare.score", {"compare": self.c, "round": rid, "condition": cid, "value": v})
        self.p.call("compare.reveal", {"compare": self.c, "round": rid})
        (self.dir / "sub").mkdir()
        out = self.p.save_speaker(self.c, str(self.dir / "sub" / "checks"))
        self.assertEqual(out.name, "checks.compare.json")
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["kind"], "compare")
        self.assertEqual(data["conditions"][0]["speaker"], "../kanon.speaker")  # relative to the file
        self.assertTrue(meta_path(out).exists())  # the compare's own log
        meta = json.loads(meta_path(self.kanon).read_text(encoding="utf-8"))
        (e,) = meta["compares"]
        self.assertEqual((e["condition"], e["mean"], e["rounds"], e["by_sentence"]), ("A", 4, 1, {"t2": [4]}))
        self.assertEqual(e["sha256"], cm.file_sha256(self.kanon))
        # saving again replaces the entry (one per compare file and condition)
        self.p.call("compare.score", {"compare": self.c, "round": rid, "condition": "A", "value": 5})
        self.p.save_speaker(self.c)
        meta = json.loads(meta_path(self.kanon).read_text(encoding="utf-8"))
        self.assertEqual([x["mean"] for x in meta["compares"]], [5])
        # opened again: the same lists, absolute speaker paths
        q = Project()
        cid = q.open_compare(out)
        self.assertEqual(cid, "checks")
        self.assertEqual(q.compares[cid].conditions, self.cmp.conditions)
        self.assertEqual(q.compares[cid].rounds, self.cmp.rounds)

    def test_protected_speaker_meta_is_left_alone(self):
        rec = self.dir / "kanon-manual-edit.speaker"
        shutil.copy(KANON, rec)
        self.p.call("compare.set_condition", {"compare": self.c, "condition": "B", "key": "speaker", "value": str(rec)})
        rid = self.p.call("compare.start_round", {"compare": self.c, "sentence": "r1"})
        self.p.call("compare.score", {"compare": self.c, "round": rid, "condition": "B", "value": 3})
        self.p.call("compare.reveal", {"compare": self.c, "round": rid})
        self.p.save_speaker(self.c, str(self.dir / "x"))
        self.assertFalse(meta_path(rec).exists())


@needs_vtl
class CompareSoundTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.kanon = self.dir / "kanon.speaker"
        shutil.copy(KANON, self.kanon)
        self.p = Project()
        self.p.open_speaker(self.kanon, "kanon")
        self.c = self.p.new_compare()
        self.p.call("compare.add_condition", {"compare": self.c, "speaker": str(JD2), "settings": {"rate": 1.25}})

    def test_view_and_sound(self):
        req = {"compare": self.c, "sentence": "t5"}
        a = handle(self.p, {"kind": "compare_view", **req, "condition": "A"})
        b = handle(self.p, {"kind": "compare_view", **req, "condition": "B"})
        self.assertEqual(a["speaker"], "kanon")  # the open speaker
        self.assertIsNone(b["speaker"])  # JD2 is read from its file
        self.assertEqual([s["name"] for s in a["segments"]], [s["name"] for s in b["segments"]])
        self.assertLess(b["duration"], a["duration"])  # faster
        self.assertGreater(b["measure"]["rate"], a["measure"]["rate"])
        for k in ("f0_mean", "f0_range", "f1_a", "f2_i", "moras"):
            self.assertIn(k, a["measure"])
        s = handle(self.p, {"kind": "compare_sound", **req, "condition": "A"})
        self.assertNotIn("spectrogram", s)
        self.assertGreater(s["envelope"]["count"], 0)
        self.assertIsNotNone(SCORE.wav(s["key"]))
        # an edit of the open speaker is heard: another sound
        self.p.call("tract.set_param", {"speaker": "kanon", "shape": "a", "param": "TCX", "value": 0.3})
        s2 = handle(self.p, {"kind": "compare_sound", **req, "condition": "A"})
        self.assertNotEqual(s2["key"], s["key"])
        # the same condition asked again is not synthesized again
        self.assertEqual(handle(self.p, {"kind": "compare_sound", **req, "condition": "A"})["key"], s2["key"])


if __name__ == "__main__":
    unittest.main()


def _tone(f0: float, dur: float = 0.8, sr: int = 16000):
    """A voiced-like sound: a pulse train through a decaying resonance, with 0.2 s of silence each side."""
    import numpy as np
    t = np.arange(int(dur * sr)) / sr
    x = np.sign(np.sin(2 * np.pi * f0 * t)) * 0.3 + 0.1 * np.sin(2 * np.pi * 3 * f0 * t)
    z = np.zeros(int(0.2 * sr))
    return np.concatenate([z, x, z]), sr


class AudioConditionTest(unittest.TestCase):
    """Audio-file conditions: written by `compare_file.write_compare` (relative paths),
    opened, measured from the sound, played from the file, added from a folder."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.kanon = self.dir / "kanon.speaker"
        shutil.copy(KANON, self.kanon)

    def write(self):
        from app_core.compare_file import write_compare
        rec = self.dir / "rec"
        rec.mkdir()
        from app_core.compare_file import write_wav
        write_wav(rec / "a.wav", *_tone(200))
        return write_compare(self.dir / "exp" / "listen.compare.json",
                             ["あいうえお。", ("talk", "かきくけこ。")],
                             [{"speaker": self.kanon, "settings": {"rate": 1.2}},
                              {"name": "recording", "files": [rec / "a.wav"]},
                              {"name": "output", "audio": {"t1": _tone(300)}}])

    def test_write_and_open(self):
        f = self.write()
        data = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual([s["id"] for s in data["sentences"]], ["r1", "t1"])
        a, b, c = data["conditions"]
        self.assertEqual((a["id"], a["speaker"]), ("A", "../kanon.speaker"))
        self.assertEqual((b["kind"], b["name"], b["files"]), ("audio", "recording", {"r1": "../rec/a.wav"}))
        self.assertEqual(c["files"], {"t1": "listen.audio/C/t1.wav"})
        self.assertTrue((f.parent / c["files"]["t1"]).is_file())
        cmp = cm.Compare.load(f)
        self.assertEqual(cmp.condition("B")["files"]["r1"], str((self.dir / "rec" / "a.wav").resolve()))
        self.assertEqual(cmp.condition("A")["settings"]["rate"], 1.2)
        self.assertEqual(json.loads(cmp.text())["conditions"][1:], data["conditions"][1:])  # round trip

    def test_standalone_import(self):
        import subprocess
        import sys
        app = Path(__file__).resolve().parents[1]
        out = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                              "import app_core.compare_file; print(sorted(m for m in sys.modules if m.startswith('app_core')))",
                              str(app)], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.strip(), "['app_core', 'app_core.compare_file']")

    def test_view_sound_and_ops(self):
        p = Project()
        c = p.open_compare(self.write())
        view = handle(p, {"kind": "compare_view", "compare": c, "condition": "B", "sentence": "r1"})
        self.assertEqual(view["segments"], [])
        self.assertAlmostEqual(view["duration"], 1.2, places=2)
        self.assertAlmostEqual(view["measure"]["f0_mean"], 200, delta=5)
        self.assertGreater(view["measure"]["rate"], 4)  # 5 moras over 0.8 s
        self.assertIn("error", handle(p, {"kind": "compare_view", "compare": c, "condition": "B", "sentence": "t1"}))
        s = handle(p, {"kind": "compare_sound", "compare": c, "condition": "C", "sentence": "t1"})
        self.assertEqual(s["sampling_rate"], 16000)
        self.assertTrue(SCORE.wav(s["key"]).startswith(b"RIFF"))
        # from a folder of <sentence id>.wav
        cid = p.call("compare.add_condition", {"compare": c, "audio": str(self.dir / "exp" / "listen.audio" / "C")})
        cond = p.compares[c].condition(cid)
        self.assertEqual((cond["name"], list(cond["files"])), ("C", ["t1"]))
        p.call("compare.set_condition", {"compare": c, "condition": cid, "key": "name", "value": "again"})
        self.assertEqual(p.compares[c].condition(cid)["name"], "again")
        with self.assertRaises(KeyError):
            p.call("compare.set_condition", {"compare": c, "condition": cid, "key": "rate", "value": 1.5})
        with self.assertRaises(ValueError):
            p.call("compare.add_condition", {"compare": c, "audio": str(self.dir)})  # no r1.wav or t1.wav
        p.undo()
        p.undo()
        self.assertEqual([x["id"] for x in p.compares[c].conditions], ["A", "B", "C"])


class CompareRules(unittest.TestCase):
    """ja-1.1.4 and ja-1.2.0 of the same speaker side by side; a compare saved before
    ja-1.2.0 (version 1, no rules) keeps ja-1.1.4."""

    def test_rules(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        sp = d / "kanon.speaker"
        shutil.copy(KANON, sp)
        old = d / "old.compare.json"
        old.write_text(json.dumps({"kind": "compare", "version": 1, "sentences": [{"id": "r1", "group": "read",
                       "text": "本を読む。"}], "conditions": [{"id": "A", "speaker": "kanon.speaker", "settings": {}}]}))
        self.assertEqual(cm.Compare.load(old).condition("A")["settings"]["rules"], "ja-1.1.4")
        p = Project()
        c = p.open_compare(old)
        cid = p.call("compare.add_condition", {"compare": c, "speaker": str(sp), "settings": {"rules": "ja-1.2.0"}})
        with self.assertRaises(ValueError):
            p.call("compare.set_condition", {"compare": c, "condition": cid, "key": "rules", "value": "ja-9"})
        views = [handle(p, {"kind": "compare_view", "compare": c, "condition": x, "sentence": "r1"}) for x in ("A", cid)]
        names = [[s["name"] for s in v["segments"]] for v in views]
        self.assertIn("N", names[0])   # 本を: a velar ん
        self.assertNotIn("N", names[1])  # a nasal vowel
        self.assertEqual(json.loads(p.compares[c].text())["conditions"][1]["settings"]["rules"], "ja-1.2.0")

