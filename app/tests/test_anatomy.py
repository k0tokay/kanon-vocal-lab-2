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
