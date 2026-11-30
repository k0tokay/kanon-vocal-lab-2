"""The estimate framework: sources, the feature cache, the registry, proposals,
check and apply (one undo step), recording-derived saving. Model voices and
synthetic audio only: no recording is read."""

from __future__ import annotations

import copy
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from app_core import estimate as est
from app_core import speak
from app_core.compare_file import write_wav
from app_core.estimate import features as F
from app_core.estimate import iaif
from app_core.estimate.estimators import chestness
from app_core.estimate.sources import SOURCES
from app_core.project import Project, SaveRefused

from .common import KANON, needs_vtl

TEXT = "今日はいい天気ですね。"


class Registry(unittest.TestCase):
    def test_declared(self):
        ids = {e["id"]: e for e in est.listing()}
        self.assertEqual(set(ids), {"prosody", "register", "glottis_l2"})
        for e in ids.values():
            self.assertTrue(set(e["reads"]) <= set(F.NAMES))
            self.assertIn(e["mode"], est.MODES)
            for w in e["writes"]:
                self.assertIn(w["kind"], est.VALUE_KINDS)
        self.assertFalse(ids["glottis_l2"]["enabled"])
        self.assertTrue(ids["glottis_l2"]["why"])

    def test_disabled_does_not_run(self):
        with self.assertRaises(RuntimeError):
            est.run(Project(), "glottis_l2", {"kind": "audio", "path": "/nonexistent.wav"})

    def test_chestness(self):
        self.assertAlmostEqual(float(chestness(11.5)), 0.5)
        self.assertGreater(float(chestness(5.0)), 0.99)
        self.assertLess(float(chestness(18.0)), 0.01)
        self.assertTrue(np.isnan(chestness(np.nan)))


class Iaif(unittest.TestCase):
    def test_flow_track(self):
        sr, f = 16000, 150.0
        t = np.arange(int(0.6 * sr)) / sr
        x = sum(np.sin(2 * np.pi * k * f * t) / k ** 2 for k in range(1, 20))
        f0 = np.where((np.arange(120) > 10) & (np.arange(120) < 110), f, 0.0)
        out = iaif.flow_track(x, sr, f0, 0.005)
        h = out["h1h2"]
        self.assertTrue(np.all(np.isnan(h[:10])))
        self.assertGreater(np.sum(np.isfinite(h[20:100])), 70)
        self.assertEqual(len(out["flow"]), len(x))


class SetInput(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.t = self.p.new_talk(TEXT)
        self.s = self.p.talks[self.t].order[0]

    def test_one_step(self):
        self.p.call("talk.set_input", {"talk": self.t, "sentence": self.s, "lengths": {"0:": 0.2, "1:k": 0.05},
                                       "pitch": {"2:wa": 2.0, "3:i": 0.0}, "settings": {"mean": 999}})
        s = self.p.sentence(self.t, self.s)
        self.assertEqual(s["lengths"], {"0:": 0.2, "1:k": 0.05})
        self.assertEqual(s["pitch"], {"2:wa": 2.0})  # 0 is no edit
        self.assertEqual(s["settings"]["mean"], speak.SETTING_RANGES["mean"][1])  # clamped
        self.assertEqual(len(self.p.history.done), 1)
        self.p.undo()
        s = self.p.sentence(self.t, self.s)
        self.assertEqual((s["lengths"], s["pitch"], s["settings"]["mean"]), ({}, {}, None))

    def test_refuses_bad_values(self):
        for args in ({"lengths": {"x:a": 1}}, {"pitch": {"1:": 1}}, {"settings": {"nope": 1}}):
            with self.assertRaises((ValueError, KeyError)):
                self.p.call("talk.set_input", {"talk": self.t, "sentence": self.s} | args)
        self.assertEqual(self.p.history.done, [])


@needs_vtl
class ModelVoice(unittest.TestCase):
    """A model voice with known lengths and pitch, estimated back onto a plain sentence."""

    @classmethod
    def setUpClass(cls):
        cls.p = Project()
        cls.p.open_speaker(KANON, "kanon")
        cls.t = cls.p.new_talk(TEXT)
        cls.s = cls.p.talks[cls.t].order[0]
        m = copy.deepcopy(cls.p.sentence(cls.t, cls.s))
        inter = speak.intermediate(m)
        m["lengths"] = {f"{i}:{x.name}": round(x.duration * 1.25, 6) for i, x in enumerate(inter.segments)}
        m["pitch"] = {"2:wa": 3.0, "5:ki": -2.0}
        m["settings"] = dict(m["settings"]) | {"mean": 250.0}
        cls.model = m
        cls.src = {"kind": "model", "speaker": "kanon", "sentence": m}
        cls.target = {"talk": cls.t, "sentence": cls.s}
        cls.prop = est.run(cls.p, "prosody", cls.src, cls.target)

    def test_truth_kept(self):
        src = SOURCES.get(self.p, self.src)
        self.assertEqual(src.kind, "model")
        self.assertFalse(src.recording)
        self.assertEqual(len(src.truth["flow"]), len(src.x))
        self.assertEqual([n for n, _, _ in src.truth["segments"]], self.prop["view"]["segments"]["names"])

    def test_rows(self):
        rows = {r["id"]: r for r in self.prop["rows"]}
        self.assertEqual(set(rows), {"mean", "lengths", "pitch"})
        self.assertEqual(rows["mean"]["kind"], "static")
        self.assertEqual(rows["lengths"]["kind"], "series")
        for r in rows.values():
            self.assertIn("current", r)
            self.assertIn("uncertainty", r)
            self.assertTrue(r["address"].startswith(f"talk:{self.t}/sentence:{self.s}/"))
        self.assertAlmostEqual(rows["mean"]["estimate"], 250.0, delta=20.0)
        self.assertEqual(len(rows["lengths"]["estimate"]), len(self.model["lengths"]))

    def test_round_trip(self):
        c = est.check(self.p, self.prop["id"])
        tr = c["truth"]
        self.assertLess(tr["boundary_rmse_ms"], 30.0)
        self.assertLess(tr["mora_f0_rmse_st"], 1.0)
        self.assertLess(c["after"]["mel_distance_db"], c["before"]["mel_distance_db"])
        self.assertLess(c["after"]["f0_rmse_truth_st"], c["before"]["f0_rmse_truth_st"])
        x, sr = c["sound"]
        self.assertGreater(len(x) / sr, 1.0)

    def test_apply_is_one_step(self):
        before = copy.deepcopy(self.p.sentence(self.t, self.s))
        n = len(self.p.history.done)
        r = est.apply(self.p, self.prop["id"], ["lengths", "pitch"])
        self.assertEqual(r["applied"], ["lengths", "pitch"])
        self.assertFalse(r["recording_derived"])
        self.assertEqual(len(self.p.history.done), n + 1)
        s = self.p.sentence(self.t, self.s)
        rows = {x["id"]: x for x in self.prop["rows"]}
        self.assertEqual(s["lengths"], rows["lengths"]["estimate"])
        self.assertEqual(s["settings"]["mean"], before["settings"]["mean"])  # not ticked
        self.p.undo()
        self.assertEqual(self.p.sentence(self.t, self.s), before)
        self.p.redo()
        self.assertEqual(self.p.sentence(self.t, self.s)["lengths"], rows["lengths"]["estimate"])
        self.p.undo()
        self.assertNotIn(self.t, self.p.derived)

    def test_register(self):
        pr = est.run(self.p, "register", self.src, self.target)
        (row,) = pr["rows"]
        self.assertEqual(row["kind"], "labels")
        self.assertIsNone(row["address"])
        self.assertFalse(row["applicable"])
        self.assertTrue(row["estimate"])
        for v in row["estimate"]:
            self.assertIn(v["label"], ("chest", "falsetto", "unknown"))
            if v["label"] == "unknown":
                self.assertIsNone(v["c"])
                self.assertGreater(v["unreliable"], 0)
            else:
                self.assertEqual(v["label"] == "chest", v["c"] >= 0.5)
        with self.assertRaises(ValueError):
            est.apply(self.p, pr["id"])
        tr = est.check(self.p, pr["id"])["truth"]
        self.assertGreater(tr["frames"], 100)
        self.assertIsNotNone(tr["c_mae"])
        no_target = est.run(self.p, "register", self.src)
        self.assertIn("chest_share", no_target["rows"][0]["estimate"])

    def test_cache(self):
        src = SOURCES.get(self.p, self.src)
        self.assertIs(SOURCES.get(self.p, self.src), src)  # read once
        f0 = F.f0(src)
        self.assertIs(F.f0(src), f0)
        sentence = self.p.sentence(self.t, self.s)
        seg = F.segments(src, sentence, self.p.speakers["kanon"])
        self.assertIs(F.segments(src, sentence, self.p.speakers["kanon"]), seg)
        other = copy.deepcopy(sentence)
        other["settings"] = dict(other["settings"]) | {"rate": 1.3}  # another reference: another entry
        self.assertIsNot(F.segments(src, other, self.p.speakers["kanon"]), seg)
        n = len(self.p.history.done)
        est.run(self.p, "prosody", self.src, self.target)
        self.assertEqual(len(self.p.history.done), n)  # features and proposals are not history


@needs_vtl
@needs_vtl
class Mask(unittest.TestCase):
    """The inverse filter fails where 2 F0 nears F1: held /i/ at 200 Hz is masked
    (unreliable, no c, the vowels unknown), held /a/ at 200 Hz is kept."""

    @classmethod
    def setUpClass(cls):
        cls.p = Project()
        cls.p.open_speaker(KANON, "kanon")
        cls.out = {}
        for v, text in (("i", "いいいいい"), ("a", "あああああ")):
            t = cls.p.new_talk(text)
            s = cls.p.talks[t].order[0]
            cls.p.call("talk.set_input", {"talk": t, "sentence": s, "settings": {"mean": 200.0}})
            src = {"kind": "model", "speaker": "kanon", "talk": t, "sentence": s}
            cls.out[v] = est.run(cls.p, "register", src, {"talk": t, "sentence": s})

    def share(self, v):
        st = self.out[v]["view"]["state"]
        voiced = [x for x in st if x != "unvoiced"]
        return sum(x == "unreliable" for x in voiced) / len(voiced)

    def test_i_masked(self):
        self.assertGreater(self.share("i"), 0.8)
        view = self.out["i"]["view"]
        for c, st in zip(view["c"], view["state"]):
            if st == "unreliable":
                self.assertIsNone(c)  # not falsetto: no c at all
        labels = [v["label"] for v in self.out["i"]["rows"][0]["estimate"]]
        self.assertGreaterEqual(labels.count("unknown"), len(labels) // 2)

    def test_a_kept(self):
        self.assertLess(self.share("a"), 0.2)
        labels = [v["label"] for v in self.out["a"]["rows"][0]["estimate"]]
        self.assertNotIn("unknown", labels)


class AudioFiles(unittest.TestCase):
    """An audio file counts as the user's recording: what it gives makes the talk recording-derived.
    The file here is a model voice written as a WAV (no real recording)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")
        self.t = self.p.new_talk(TEXT)
        self.s = self.p.talks[self.t].order[0]
        m = copy.deepcopy(self.p.sentence(self.t, self.s))
        m["settings"] = dict(m["settings"]) | {"rate": 0.85}
        src = SOURCES.get(self.p, {"kind": "model", "speaker": "kanon", "sentence": m})
        self.wav = write_wav(self.dir / "voice.wav", src.x * 2, src.sr)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_recording_derived(self):
        talk_path = self.p.save_speaker(self.t, self.dir / "talk.talk.json")
        pr = est.run(self.p, "prosody", {"kind": "audio", "path": str(self.wav)},
                     {"talk": self.t, "sentence": self.s})
        self.assertTrue(pr["recording"])
        self.assertFalse(SOURCES.get(self.p, {"kind": "audio", "path": str(self.wav)}).truth)
        r = est.apply(self.p, pr["id"])
        self.assertTrue(r["recording_derived"])
        self.assertIn(self.t, self.p.derived)
        with self.assertRaises(SaveRefused) as cm:
            self.p.save_speaker(self.t)
        self.assertEqual(cm.exception.reason, "derived")
        with self.assertRaises(SaveRefused):
            self.p.save_speaker(self.t, talk_path, overwrite=True)
        out = self.p.save_speaker(self.t, self.dir / "talk-rec.talk.json")
        self.assertTrue(out.exists())
        self.p.undo()
        self.assertIn(self.t, self.p.derived)  # once derived, derived

    @unittest.skipUnless(shutil.which("ffmpeg"), "no ffmpeg")
    def test_m4a(self):
        m4a = self.dir / "voice.m4a"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(self.wav), str(m4a)], check=True)
        a = SOURCES.get(self.p, {"kind": "audio", "path": str(self.wav)})
        b = SOURCES.get(self.p, {"kind": "audio", "path": str(m4a)})
        self.assertAlmostEqual(a.duration, b.duration, delta=0.06)
        self.assertGreater(np.sum(F.f0(b) > 0), 100)


class Jvs(unittest.TestCase):
    """Reading only (the corpus and its numbers stay out of git)."""

    def test_utterance(self):
        from app_core.estimate import sources as S
        if not (S.jvs_npz() / "meta.json").exists():
            self.skipTest(f"no JVS at {S.jvs_npz()}")
        src = SOURCES.get(Project(), {"kind": "jvs", "speaker": "jvs002", "set": "parallel100",
                                      "file": "VOICEACTRESS100_001"})
        self.assertEqual((src.kind, src.recording, src.sr), ("jvs", False, 16000))
        self.assertGreater(src.duration, 1.0)
        self.assertIn("parallel100/VOICEACTRESS100_001", S.jvs_utterances("jvs002"))


@needs_vtl
class Server(unittest.TestCase):
    def test_job(self):
        from app_core.server import handle
        p = Project()
        p.open_speaker(KANON, "kanon")
        t = p.new_talk(TEXT)
        s = p.talks[t].order[0]
        reg = handle(p, {"kind": "estimators"})
        self.assertIn("prosody", {e["id"] for e in reg["estimators"]})
        src = {"kind": "model", "speaker": "kanon", "talk": t, "sentence": s}
        info = handle(p, {"kind": "estimate_source", "source": src})
        self.assertTrue(info["truth"])
        self.assertIn("key", info["sound"])
        feats = handle(p, {"kind": "estimate_features", "source": src, "names": ["f0", "level", "flow"]})
        self.assertGreater(sum(v is not None and v > 0 for v in feats["f0"]), 100)
        self.assertEqual(len(feats["flow"]["h1h2"]), len(feats["f0"]))
        self.assertEqual(len(feats["flow"]["unreliable"]), len(feats["f0"]))
        self.assertEqual(len(feats["flow"]["f1"]), len(feats["f0"]))
        fl = handle(p, {"kind": "estimate_flow", "source": src, "t0": 0.3, "t1": 0.6})
        self.assertGreater(fl["f0"], 50)
        self.assertGreater(len(fl["flow"]), 10)
        self.assertLessEqual(len(fl["flow"]), 700)
        self.assertEqual(len(fl["spectrum"]["hz"]), len(fl["spectrum"]["db"]))
        events = []
        est.JOBS.notify = events.append
        try:
            job = handle(p, {"kind": "estimate_run", "estimator": "prosody", "source": src,
                             "target": {"talk": t, "sentence": s}})["job"]
            r = self._wait(handle, p, job)
            pid = r["result"]["proposal"]["id"]
            job = handle(p, {"kind": "estimate_check", "proposal": pid})["job"]
            c = self._wait(handle, p, job)["result"]
            self.assertIn("key", c["sound"])
            self.assertIn("after", c)
            out = handle(p, {"kind": "estimate_apply", "proposal": pid, "rows": ["pitch"]})
            self.assertEqual(out["applied"], ["pitch"])
            self.assertTrue(any(e["type"] == "estimate_job" for e in events))
        finally:
            est.JOBS.notify = lambda ev: None

    @staticmethod
    def _wait(handle, p, job, limit=60.0):
        t0 = time.time()
        while time.time() - t0 < limit:
            r = handle(p, {"kind": "estimate_job", "job": job})
            if r["status"] != "running":
                if r["status"] == "error":
                    raise AssertionError(r["error"])
                return r
            time.sleep(0.05)
        raise AssertionError("job did not finish")


if __name__ == "__main__":
    unittest.main()
