import unittest

from app_core import anatomy
from app_core.project import Project

from .common import JD2, KANON, needs_vtl, read_text


@needs_vtl
class AnatomyParams(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")
        self.p.open_speaker(JD2, "jd2")

    def values(self, sid):
        a = anatomy.params(self.p.speakers[sid])
        return dict(zip(a["names"], a["values"]))

    def test_thirteen(self):
        v = self.values("kanon")
        self.assertEqual(list(v), ["W0", "H5", "H4", "H3", "H2", "D0", "W1", "W2", "H0", "H1", "W4", "W3", "A0"])
        self.assertGreater(self.values("jd2")["H0"], v["H0"])  # the adult male has the longer pharynx

    def test_set_moves_only_what_depends_on_it(self):
        for sid in ("kanon", "jd2"):
            before = self.values(sid)
            r = self.p.call("anatomy.set_params", {"speaker": sid, "param": "H0", "value": before["H0"] + 0.5})
            after = self.values(sid)
            self.assertAlmostEqual(r["H0"], before["H0"] + 0.5, places=3)
            for k in before:  # read back: H0 moved, the others did not
                self.assertAlmostEqual(after[k], before[k] + (0.5 if k == "H0" else 0), places=2, msg=k)
            edited = self.p.edited(sid)
            self.assertTrue(edited)
            self.assertFalse(any(a[:2] == ("anatomy", "palate") for a in edited))  # the palate stays as written

    def test_undo_gives_the_file_back(self):
        self.p.call("anatomy.set_params", {"speaker": "kanon", "values": {"W1": 4.5, "H1": 3.0}})
        self.assertNotEqual(self.p.speakers["kanon"].text(), read_text(KANON))
        self.p.undo()
        self.assertEqual(self.p.speakers["kanon"].text(), read_text(KANON))

    def test_unknown_parameter(self):
        with self.assertRaises(KeyError):
            self.p.call("anatomy.set_params", {"speaker": "kanon", "param": "XX", "value": 1})

    def test_saved_speaker(self):
        self.p.call("anatomy.set_params", {"speaker": "kanon", "param": "H1", "value": 3.0})
        self.assertTrue(anatomy.anatomy_edited(self.p, "kanon"))
        self.assertEqual(anatomy.saved_speaker(self.p, "kanon").text(), read_text(KANON))


@needs_vtl
class SizeAndAge(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")

    def scale(self):
        return anatomy.scale_of(self.p.speakers["kanon"], anatomy.saved_all(self.p, "kanon"))

    def test_scale(self):
        sp = self.p.speakers["kanon"]
        before = float(sp.get(("anatomy", "pharynx", "upper_depth")))
        lips = float(sp.get(("anatomy", "lips", "width")))
        shape = sp.tract_shape("a")
        self.p.call("anatomy.set_scale", {"speaker": "kanon", "value": 1.1})
        self.assertAlmostEqual(self.scale(), 1.1, places=3)
        self.assertAlmostEqual(float(sp.get(("anatomy", "pharynx", "upper_depth"))), 1.1 * before, places=3)
        self.assertAlmostEqual(float(sp.get(("anatomy", "lips", "width"))), 1.1 * (lips - .4) + .4, places=3)
        self.assertEqual(sp.tract_shape("a"), shape)  # the shapes keep their values
        self.p.call("anatomy.set_scale", {"speaker": "kanon", "value": 1.2})  # against the saved one
        self.assertAlmostEqual(self.scale(), 1.2, places=3)
        self.p.call("anatomy.set_scale", {"speaker": "kanon", "value": 1.0})
        self.assertEqual(sp.text(), read_text(KANON))  # back to the saved values themselves
        self.p.undo()
        self.assertAlmostEqual(self.scale(), 1.2, places=3)

    def test_from_age(self):
        r = self.p.call("anatomy.from_age", {"speaker": "kanon", "years": 15, "male": False})
        want = dict(zip(anatomy.params(self.p.speakers["kanon"])["names"], anatomy.age_params(15, False)))
        for k, v in want.items():
            self.assertAlmostEqual(r[k], v, places=2, msg=k)
        self.assertGreater(anatomy.age_params(30, True)[8], anatomy.age_params(5, False)[8])  # H0 grows

    def test_file_values(self):
        self.p.call("anatomy.set_scale", {"speaker": "kanon", "value": 1.05})
        rows = anatomy.file_values(self.p.speakers["kanon"], anatomy.saved_all(self.p, "kanon"))
        by = {"/".join(r["path"]): r for r in rows}
        self.assertIn("upper_depth", by["pharynx"]["edited"])
        self.assertEqual(by["piriform_fossa"]["edited"], [])


@needs_vtl
class KeepShapes(unittest.TestCase):
    """shape_keep: the checks and the keeping of the shapes for an edited anatomy."""

    def setUp(self):
        from app_core import shape_keep
        self.sk = shape_keep
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")

    def test_as_is_and_vtl(self):
        r = self.sk.plan(self.p, "kanon", "as_is")
        self.assertEqual(r["shapes"], {})
        self.assertTrue(all(v["ok"] == "kept" for v in r["vowels"]))  # nothing edited: all kept
        self.assertTrue(all(c["ok"] == "kept" for c in r["consonants"]))
        self.p.call("anatomy.set_params", {"speaker": "kanon", "param": "H0", "value": 5.5})
        a = self.sk.plan(self.p, "kanon", "as_is")
        v = self.sk.plan(self.p, "kanon", "vtl")
        self.assertTrue(v["shapes"])
        self.assertLess(a["common_ratio"], 1)  # a longer pharynx: lower formants
        sp = self.p.speakers["kanon"]
        before = sp.text()
        self.p.call("anatomy.keep_shapes", {"speaker": "kanon", "mode": "vtl"})
        self.assertNotEqual(sp.text(), before)
        for n, x in v["shapes"].items():
            self.assertTrue(max(abs(p - q) for p, q in zip(sp.tract_shape(n), x)) < 1e-3, n)
        self.p.undo()  # one step
        self.assertEqual(sp.text(), before)

    def test_vtl_identity(self):
        """With the anatomy as saved, VTL's adaptation gives the shapes back."""
        r = self.sk.plan(self.p, "kanon", "vtl")
        self.assertEqual(r["shapes"], {})

    def test_similar_vowels(self):
        self.p.call("anatomy.set_scale", {"speaker": "kanon", "value": 1.1})
        r = self.sk.plan(self.p, "kanon", "similar", "vowels")
        x = self.p.speakers["kanon"].tract_shape("a")
        names = self.p.speakers["kanon"].tract_param_names
        y = r["shapes"]["a"]
        for p in ("TCX", "TBY", "LD"):
            i = names.index(p)
            self.assertAlmostEqual(y[i], 1.1 * x[i], places=4)
        self.assertTrue(all(n in ("a", "e", "i", "o", "u") or "-" not in n for n in r["shapes"]))
        self.assertAlmostEqual(r["common_ratio"], 1 / 1.1, delta=.04)
