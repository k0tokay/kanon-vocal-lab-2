"""WAV export: refusals (protected names and folders, the JVS corpus, existing files
without `overwrite`, nothing written then), the path rules, and the sounds written:
48 kHz 16-bit mono, the length and level of the synthesis (not normalized), one file
per sentence for a whole talk, and an open score."""

import shutil
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from app_core import export
from app_core.project import Project
from app_core.server import handle

from .common import KANON, REPO, needs_vtl


def read(p: Path) -> tuple[np.ndarray, int, int]:
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32767
        return x, w.getframerate(), w.getsampwidth()


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")
        self.t = self.p.new_talk("こんにちは。")

    def test_refusals(self):
        for name in ("kanon-manual-edit.wav", "my-intuition.wav", "take-rec-1.wav", "recording/a.wav",
                     "jvs_ver1/x.wav"):
            p = self.dir / name
            self.assertEqual(export.refusal(p), "protected", name)
            r = handle(self.p, {"kind": "export_wav", "talk": self.t, "path": str(p)})
            self.assertEqual((r["ok"], r["reason"]), (False, "protected"))
            self.assertFalse(p.exists())
        self.assertIsNone(export.refusal(self.dir / "kanon-v1.wav"))

    def test_paths(self):
        self.assertEqual(export.resolve(self.p, self.t, str(self.dir / "a")), self.dir / "a.wav")
        self.assertEqual(export.resolve(self.p, self.t, str(self.dir / "a.WAV")).name, "a.WAV")
        with self.assertRaises(ValueError):
            export.resolve(self.p, self.t, " ")
        with self.assertRaises(ValueError):
            handle(self.p, {"kind": "export_wav", "talk": self.t, "path": str(self.dir / "a"), "rate": "22050"})

    def test_all_sentences_names(self):
        self.p.call("talk.add_sentence", {"talk": self.t, "text": "さようなら。"})
        self.p.call("talk.add_sentence", {"talk": self.t, "text": ""})  # nothing to speak: left out
        ts = export.targets(self.p, {"talk": self.t, "path": str(self.dir / "take")})
        self.assertEqual([p.name for _, p in ts], ["take-01.wav", "take-02.wav"])


@needs_vtl
class ExportTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")
        self.t = self.p.new_talk("コーヒーを飲みながら、本を読むのが好きです。")

    def test_sentence(self):
        out = self.dir / "s"
        one = {"kind": "export_wav", "talk": self.t, "sentence": self.p.talks[self.t].order[0]}
        r = handle(self.p, one | {"path": str(out)})
        self.assertTrue(r["ok"])
        (f,) = r["files"]
        x, sr, width = read(Path(f["path"]))
        self.assertEqual((sr, width), (48000, 2))
        self.assertAlmostEqual(len(x) / sr, f["duration"], places=3)
        self.assertGreater(f["duration"], 2.0)
        rms = 20 * np.log10(np.sqrt(np.mean(x ** 2)))
        self.assertAlmostEqual(rms, f["rms_db"], delta=0.05)
        self.assertLess(f["peak_db"], 0.0)  # VTL's level, not raised to full scale
        self.assertEqual(f["clipped"], 0)
        # "played": the app's level, 2x (+6 dB); 44.1 kHz
        r2 = handle(self.p, one | {"path": str(out), "gain": "played", "rate": "44100"})
        self.assertEqual((r2["ok"], r2["reason"]), (False, "exists"))
        r2 = handle(self.p, one | {"path": str(out), "gain": "played", "rate": "44100", "overwrite": True})
        g = r2["files"][0]
        self.assertAlmostEqual(g["rms_db"] - f["rms_db"], 6.02, delta=0.1)
        self.assertEqual(g["rate"], 44100)
        self.assertAlmostEqual(g["duration"], f["duration"], delta=0.001)

    def test_whole_talk_and_score(self):
        self.p.call("talk.add_sentence", {"talk": self.t, "text": "じゃあ、また明日ね。"})
        r = handle(self.p, {"kind": "export_wav", "talk": self.t, "path": str(self.dir / "all")})
        self.assertEqual([Path(f["path"]).name for f in r["files"]], ["all-01.wav", "all-02.wav"])
        self.assertGreater(r["files"][0]["duration"], r["files"][1]["duration"])
        sid = self.p.open_score(REPO / "API" / "example2-input.ges")
        self.p.open_speaker(REPO / "speakers" / "JD2.speaker", "jd2")
        r = handle(self.p, {"kind": "export_wav", "score": sid, "speaker": "jd2", "path": str(self.dir / "ges")})
        f = r["files"][0]
        self.assertAlmostEqual(f["duration"], read(Path(f["path"]))[0].size / 48000, places=3)
        self.assertIsNotNone(f["rms_db"])


if __name__ == "__main__":
    unittest.main()
