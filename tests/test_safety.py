"""Delivery and overwrite safety of p2m.py and unroll.py, on a tiny invented score. MuseScore is faked: no PDFs, Audiveris or MuseScore needed.

Run:  python3 -m unittest tests.test_safety -v     (from the repo root)
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import p2m  # noqa: E402
import paths  # noqa: E402

SPEC = "m1 V v1: C4/48\nm2 V v1: D4/48\nm3 V v1: E4/48\nm4 V v1: C4/48\n"


def fake_musescore(cmd, **kw):
    """Stands in for the MuseScore command line: writes a .mscz that carries its input, or one page image."""
    out, src = Path(cmd[cmd.index("-o") + 1]), Path(cmd[-1])
    if out.suffix == ".png":
        out.with_name(out.stem + "-1.png").write_bytes(b"png of " + src.name.encode())
    else:
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("score.mscx", "<museScore><![CDATA[" + src.read_text(encoding="utf-8") + "]]></museScore>")
    return subprocess.CompletedProcess(cmd, 0, b"", b"")


class WorkFolder(unittest.TestCase):
    musescore = staticmethod(fake_musescore)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, value in (("PDF_TO_MUSESCORE", root / "work"), ("MY_SCORES", root / "scores")):
            patch = mock.patch.object(paths, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch("subprocess.run", self.musescore)
        patch.start()
        self.addCleanup(patch.stop)
        self.w, self.scores = root / "work" / "tune", root / "scores"
        self.w.mkdir(parents=True)
        self.scores.mkdir()
        project = {"title": "Tune", "U": 12, "nmeas": 4, "skip_stacks": [], "piano_staves": 0, "parts": [{"id": "P", "name": "Voice"}],
                   "staves": [{"key": "V", "part": "P", "clef": "G"}], "time": [[1, [4, 4]]], "key": [[1, 0]], "marks": []}
        (self.w / "project.json").write_text(json.dumps(project), encoding="utf-8")
        (self.w / "spec_auto.txt").write_text(SPEC, encoding="utf-8")
        (self.w / "overrides.txt").write_text("", encoding="utf-8")
        self.mscz = self.w / "Tune.mscz"

    def run_cmd(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            p2m.main(list(argv))
        return out.getvalue()

    def correct(self, line="m2 V v1: G4/48\n"):
        (self.w / "overrides.txt").write_text(line, encoding="utf-8")

    def write_log(self, text="I read every bar.\n"):
        (self.w / "changelog.md").write_text(text, encoding="utf-8")

    def finish(self):
        self.run_cmd("build", "tune")
        self.run_cmd("render", "tune")
        self.write_log()


class Deliver(WorkFolder):
    def test_delivers_a_current_render(self):
        self.finish()
        self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertEqual((self.scores / "Tune.mscz").read_bytes(), self.mscz.read_bytes())

    def test_refuses_a_render_older_than_the_build(self):
        self.finish()
        self.correct()
        self.run_cmd("build", "tune")
        with self.assertRaisesRegex(SystemExit, "render"):
            self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertEqual(list(self.scores.iterdir()), [])

    def test_force_does_not_deliver_a_stale_render(self):
        self.finish()
        self.correct()
        self.run_cmd("build", "tune")
        with self.assertRaisesRegex(SystemExit, "render"):
            self.run_cmd("deliver", "tune", "--as", "Tune", "--force")

    def test_refuses_a_score_with_no_record_of_its_build(self):
        self.run_cmd("build", "tune")
        self.mscz.write_bytes(b"an older tool made this")
        self.write_log()
        with self.assertRaisesRegex(SystemExit, "render"):
            self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_delivers_a_hand_edit_of_the_current_render(self):
        self.finish()
        self.mscz.write_bytes(b"edited by hand in MuseScore")
        out = self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertIn("changed since render", out)
        self.assertEqual((self.scores / "Tune.mscz").read_bytes(), b"edited by hand in MuseScore")

    def test_never_replaces_a_delivered_change_log(self):
        self.finish()
        (self.scores / "Tune change log.md").write_text("mine", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "already exists"):
            self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertEqual((self.scores / "Tune change log.md").read_text(encoding="utf-8"), "mine")


if __name__ == "__main__":
    unittest.main()
