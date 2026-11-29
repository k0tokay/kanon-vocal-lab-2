"""Glottis control in the generation settings: off leaves the generated score as it
was (byte for byte); the lung pressure following the F0 (k = 1, 2 or pressure_k: the values
of tbcm_control.follow_pressure, the length kept); the registers of the TBCM (applied with the
TA ladder speaker, left out without it); the hook for controls; the settings' checks; and a
compare of one speaker under two settings."""

import shutil
import tempfile
import unittest
from pathlib import Path

from app_core import glottis_control as gc
from app_core import tbcm_control as tbcm
from app_core import speak, xmltree
from app_core.project import Project
from app_core.score import Score
from app_core.server import handle

from .common import KANON, SPEAKERS, needs_vtl

LADDER = SPEAKERS / "fulkhisa-kanon" / "fulkhisa-kanon-v1-4-1-register-ladder.speaker"

TEXT = "コーヒーを飲みながら、本を読むのが好きです。"


def sentence(**settings):
    s = speak.new_sentence("s1", TEXT)
    s["settings"] |= settings
    return s


def total(seq) -> float:
    return sum(g[2] for g in seq)


@needs_vtl
class ControlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = Project()
        p.open_speaker(KANON, "kanon")
        cls.sp = p.speakers["kanon"]
        cls.off = speak.GENERATOR.final(sentence(), cls.sp)[0]

    def score(self, **settings) -> Score:
        return Score(xmltree.parse(speak.GENERATOR.final(sentence(**settings), self.sp)[0]))

    def test_off_is_the_same_score(self):
        self.assertEqual(gc.apply(self.off, speak.settings_of(sentence())), self.off)
        # a sentence saved before these settings existed
        s = sentence()
        for k in ("pressure", "pressure_ref", "glottis"):
            del s["settings"][k]
        self.assertEqual(speak.GENERATOR.final(s, self.sp)[0], self.off)

    def test_pressure_follows_f0(self):
        base = Score(xmltree.parse(self.off))
        p0 = base.sequences["lung-pressure-gestures"]
        spread = {}
        for mode, k in (("f0", 1.0), ("f0sq", 2.0), ("f0k", 1.5)):
            sc = self.score(pressure=mode, pressure_ref=200.0, pressure_k=1.5)
            p = sc.sequences["lung-pressure-gestures"]
            self.assertGreater(len(p), len(p0))
            self.assertAlmostEqual(total(p), total(p0), places=4)
            for t in ("f0-gestures", "vowel-gestures", "glottal-shape-gestures"):
                self.assertEqual(sc.sequences[t], base.sequences[t])
            # the values are those of the TBCM session's function
            want = tbcm.follow_pressure(dict(base.sequences),
                                        tbcm.merged({"pressure": {"k": k, "ref_hz": 200.0}})["pressure"])
            want = want["lung-pressure-gestures"]
            self.assertEqual(len(p), len(want))
            for a, b in zip(p, want):
                self.assertAlmostEqual(float(a[0]), min(float(b[0]), 16000.0), delta=1e-3 * float(b[0]) + 1e-6)
            v = [float(g[0]) for g in p if float(g[0]) > 0]
            spread[mode] = max(v) / min(v)
        self.assertGreater(spread["f0sq"], spread["f0k"])
        self.assertGreater(spread["f0k"], spread["f0"])
        # f0k with k = 1 is f0
        self.assertEqual(speak.GENERATOR.final(sentence(pressure="f0k", pressure_k=1.0), self.sp)[0],
                         speak.GENERATOR.final(sentence(pressure="f0"), self.sp)[0])

    def test_hook(self):
        seen = []

        def mark(seqs: dict) -> dict:
            seen.append(seqs)
            f0 = seqs["f0-gestures"]
            g = f0[0]
            return dict(seqs) | {"f0-gestures": ((str(float(g[0]) + 1),) + tuple(g[1:]),) + tuple(f0[1:])}
        gc.register("test-mark", mark)
        self.addCleanup(gc.CONTROLS.pop, "test-mark")
        out = speak.GENERATOR.final(sentence(glottis="test-mark"), self.sp)[0]
        self.assertEqual(seen, [dict(Score(xmltree.parse(self.off)).sequences)])
        self.assertNotEqual(out, self.off)
        with self.assertRaises(ValueError):
            speak.check_setting("glottis", "nothing")

    def test_register_needs_the_ladder(self):
        """v1.4.1 has no modal-ta shapes: the register is left out, the pressure is not."""
        self.assertIn("chest-keep", gc.CONTROLS)
        self.assertEqual(gc.missing("chest-keep", self.sp.selected_glottis.shapes),
                         ["modal-ta500", "modal-ta550", "modal-ta600"])
        self.assertEqual(speak.GENERATOR.final(sentence(glottis="chest-keep"), self.sp)[0], self.off)
        both = self.score(glottis="chest-keep", pressure="f0k")
        self.assertEqual(both.sequences, self.score(pressure="f0k").sequences)


@needs_vtl
class RegisterTest(unittest.TestCase):
    """The ladder speaker: TA follows the F0 on the modal gestures."""

    @classmethod
    def setUpClass(cls):
        p = Project()
        p.open_speaker(LADDER, "ladder")
        cls.sp = p.speakers["ladder"]
        cls.project = p

    def test_chest_keep(self):
        self.assertEqual(gc.missing("chest-keep", self.sp.selected_glottis.shapes), [])
        self.assertEqual(self.project.to_json()["glottis_missing"]["chest-keep"], {})
        off = Score(xmltree.parse(speak.GENERATOR.final(sentence(mean=350.0), self.sp)[0]))
        on = Score(xmltree.parse(speak.GENERATOR.final(sentence(mean=350.0, glottis="chest-keep"), self.sp)[0]))
        names = {g[0] for g in on.sequences["glottal-shape-gestures"]}
        self.assertTrue(names & {"modal-ta500", "modal-ta550", "modal-ta600"}, names)
        self.assertLessEqual(names - {g[0] for g in off.sequences["glottal-shape-gestures"]},
                             {"modal-ta500", "modal-ta550", "modal-ta600"})
        self.assertAlmostEqual(total(on.sequences["glottal-shape-gestures"]),
                               total(off.sequences["glottal-shape-gestures"]), places=4)
        for t in ("f0-gestures", "lung-pressure-gestures", "vowel-gestures"):
            self.assertEqual(on.sequences[t], off.sequences[t])


class SettingsTest(unittest.TestCase):
    def test_checks(self):
        self.assertEqual(speak.check_setting("pressure", "f0sq"), "f0sq")
        self.assertEqual(speak.check_setting("pressure_ref", 9999), 600.0)
        self.assertEqual(speak.check_setting("pressure_k", 9), 3.0)
        with self.assertRaises(ValueError):
            speak.check_setting("pressure", "f0^3")
        with self.assertRaises(KeyError):
            speak.check_setting("loudness", 1)

    def test_talk_operation(self):
        p = Project()
        p.open_speaker(KANON, "kanon")
        t = p.new_talk(TEXT)
        sid = p.talks[t].order[0]
        p.call("talk.set_setting", {"talk": t, "sentence": sid, "key": "pressure", "value": "f0"})
        self.assertEqual(p.talks[t].sentences[sid]["settings"]["pressure"], "f0")
        p.undo()
        self.assertEqual(p.talks[t].sentences[sid]["settings"]["pressure"], "off")


@needs_vtl
class CompareSettingsTest(unittest.TestCase):
    """One speaker, two conditions that differ only in a glottis setting."""

    def test_same_speaker_two_settings(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        k = d / "kanon.speaker"
        shutil.copy(KANON, k)
        p = Project()
        p.open_speaker(k, "kanon")
        c = p.new_compare()
        p.call("compare.add_condition", {"compare": c, "speaker": "kanon", "settings": {"pressure": "f0sq"}})
        conds = p.compares[c].conditions
        self.assertEqual([x["speaker"] for x in conds], [conds[0]["speaker"]] * 2)
        self.assertEqual(conds[1]["settings"]["pressure"], "f0sq")
        req = {"compare": c, "sentence": "r1"}
        a = handle(p, {"kind": "compare_sound", **req, "condition": "A"})
        b = handle(p, {"kind": "compare_sound", **req, "condition": "B"})
        self.assertNotEqual(a["key"], b["key"])
        va = handle(p, {"kind": "compare_view", **req, "condition": "A"})
        vb = handle(p, {"kind": "compare_view", **req, "condition": "B"})
        self.assertEqual(va["segments"], vb["segments"])  # the same timing
        p.call("compare.set_condition", {"compare": c, "condition": "B", "key": "pressure", "value": "off"})
        self.assertEqual(handle(p, {"kind": "compare_sound", **req, "condition": "B"})["key"], a["key"])


if __name__ == "__main__":
    unittest.main()
