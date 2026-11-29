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
                         {"f0": "learned", "rate": 1.0, "mean": None, "range": 1.0,
                          "pressure": "off", "pressure_ref": 220.0, "pressure_k": 1.5, "glottis": "none"})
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
