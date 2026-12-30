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
import unroll  # noqa: E402

SPEC = "m1 V v1: C4/48\nm2 V v1: D4/48\nm3 V v1: E4/48\nm4 V v1: C4/48\n"


PNG_END = b"IEND\xae\x42\x60\x82"


def fake_musescore(cmd, **kw):
    """Stands in for the MuseScore command line: writes a .mscz that carries its input, or one page image."""
    out, src = Path(cmd[cmd.index("-o") + 1]), Path(cmd[-1])
    if out.suffix == ".png":
        out.with_name(out.stem + "-1.png").write_bytes(b"png of " + src.name.encode() + PNG_END)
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


def flag_bar_two(name, glyphs=True, tag=""):
    return {2: ["pitch: invented mismatch"]}


class PartialOutput(WorkFolder):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(p2m, "do_check", flag_bar_two)
        patch.start()
        self.addCleanup(patch.stop)

    def kept(self, name):
        return [f.read_bytes() for f in sorted(self.w.glob(name))]

    def test_park_leaves_the_finished_score_and_change_log(self):
        self.finish()
        before = self.mscz.read_bytes(), (self.w / "out.musicxml").read_bytes()
        out = self.run_cmd("park", "tune")
        self.assertEqual((self.mscz.read_bytes(), (self.w / "out.musicxml").read_bytes()), before)
        self.assertEqual((self.w / "changelog.md").read_text(encoding="utf-8"), "I read every bar.\n")
        self.assertIn("Tune.partial.mscz", out)
        self.assertIn("SKIPPED", zipfile.ZipFile(self.w / "Tune.partial.mscz").read("score.mscx").decode())
        self.assertIn("partial conversion", (self.w / "changelog.partial.md").read_text(encoding="utf-8"))

    def test_spent_budget_leaves_the_finished_score_and_change_log(self):
        self.finish()
        before = self.mscz.read_bytes()
        status = json.loads((self.w / "status.json").read_text(encoding="utf-8"))
        status["rounds"] = 99
        (self.w / "status.json").write_text(json.dumps(status), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "BUDGET SPENT"):
            self.run_cmd("render", "tune")
        self.assertEqual(self.mscz.read_bytes(), before)
        self.assertEqual((self.w / "changelog.md").read_text(encoding="utf-8"), "I read every bar.\n")
        self.assertTrue((self.w / "Tune.partial.mscz").exists())

    def test_a_finished_score_is_still_the_one_delivered_after_park(self):
        self.finish()
        self.run_cmd("park", "tune")
        self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertEqual((self.scores / "Tune.mscz").read_bytes(), self.mscz.read_bytes())

    def test_a_parked_score_with_nothing_finished_delivers_the_partial(self):
        self.run_cmd("build", "tune")
        out = self.run_cmd("park", "tune") + self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertIn("partial", out)
        self.assertEqual((self.scores / "Tune.mscz").read_bytes(), (self.w / "Tune.partial.mscz").read_bytes())
        self.assertIn("partial conversion", (self.scores / "Tune change log.md").read_text(encoding="utf-8"))

    def test_partial_is_not_delivered_after_a_later_full_build(self):
        self.run_cmd("build", "tune")
        self.run_cmd("park", "tune")
        self.run_cmd("resume", "tune")
        self.correct()
        later = (self.w / "out.partial.musicxml").stat().st_mtime + 5
        self.run_cmd("build", "tune")
        os.utime(self.w / "out.musicxml", (later, later))
        with self.assertRaisesRegex(SystemExit, "full build has been run since"):
            self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_rendering_a_blanked_build_does_not_take_the_finished_name(self):
        self.finish()
        before = self.mscz.read_bytes()
        self.run_cmd("park", "tune")
        self.run_cmd("build", "tune", "--force")            # project.json still lists the skipped bar
        self.run_cmd("render", "tune", "--force")
        self.assertEqual(self.mscz.read_bytes(), before)

    def test_a_run_of_skipped_bars_also_reads_as_partial(self):
        for first, last in ((2, 2), (2, 3)):
            self.assertTrue(p2m.partial.is_partial(f"<words>{p2m.partial.label(first, last, 'x')}</words>"))

    def test_render_keeps_a_copy_of_a_hand_edit(self):
        self.finish()
        self.mscz.write_bytes(b"edited by hand in MuseScore")
        (self.w / "Tune.mss").write_text("my style", encoding="utf-8")
        out = self.run_cmd("render", "tune")
        self.assertIn("Tune.kept-1.mscz", out)
        self.assertEqual(self.kept("Tune.kept-*.mscz"), [b"edited by hand in MuseScore"])
        self.assertEqual(self.kept("Tune.kept-*.mss"), [b"my style"])

    def test_render_of_its_own_output_keeps_no_copies(self):
        self.finish()
        self.run_cmd("render", "tune")
        self.assertEqual(self.kept("*.kept-*"), [])

    def test_a_second_partial_keeps_an_edited_partial_log_and_score(self):
        self.run_cmd("build", "tune")
        self.run_cmd("partial", "tune")
        (self.w / "changelog.partial.md").write_text("my notes", encoding="utf-8")
        (self.w / "Tune.partial.mscz").write_bytes(b"my edit")
        self.run_cmd("partial", "tune")
        self.assertEqual(self.kept("changelog.partial.kept-*.md"), [b"my notes"])
        self.assertEqual(self.kept("Tune.partial.kept-*.mscz"), [b"my edit"])

    def test_a_current_score_without_a_log_is_not_swapped_for_the_partial(self):
        self.run_cmd("build", "tune")
        self.run_cmd("render", "tune")
        self.run_cmd("park", "tune")
        with self.assertRaisesRegex(SystemExit, "changelog.md"):
            self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertEqual(list(self.scores.iterdir()), [])
        self.run_cmd("deliver", "tune", "--as", "Tune", "--partial")
        self.assertEqual((self.scores / "Tune.mscz").read_bytes(), (self.w / "Tune.partial.mscz").read_bytes())

    def test_an_old_partial_is_not_delivered_after_a_run_that_wrote_none(self):
        self.run_cmd("build", "tune")
        with mock.patch.object(p2m, "do_check", lambda name, glyphs=True, tag="": {}):
            self.run_cmd("partial", "tune")
            self.run_cmd("partial", "tune", "--skip", "1-4=invented")
        with self.assertRaisesRegex(SystemExit, "wrote no score"):
            self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_refusals_about_the_partial_say_to_run_partial(self):
        self.run_cmd("build", "tune")
        self.run_cmd("render", "tune")
        with self.assertRaisesRegex(SystemExit, "run `partial tune` first"):
            self.run_cmd("deliver", "tune", "--as", "Tune", "--partial")
        with self.assertRaises(SystemExit) as stop:
            self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertNotIn("--partial", str(stop.exception))
        with mock.patch.object(p2m, "do_check", lambda name, glyphs=True, tag="": {}):
            self.run_cmd("partial", "tune")
            self.run_cmd("partial", "tune", "--skip", "1-4=invented")
        with self.assertRaisesRegex(SystemExit, "Run `partial tune` again"):
            self.run_cmd("deliver", "tune", "--as", "Tune", "--partial")

    def test_an_old_partial_is_not_delivered_after_a_run_that_crashed(self):
        self.run_cmd("build", "tune")
        real = p2m.do_build
        calls = []

        def second_build_fails(name, tag=""):
            calls.append(1)
            if len(calls) == 2:
                raise ValueError("invented failure")
            return real(name, tag)

        with mock.patch.object(p2m, "do_check", lambda name, glyphs=True, tag="": {}):
            self.run_cmd("partial", "tune")
            with mock.patch.object(p2m, "do_build", second_build_fails), self.assertRaises(ValueError):
                self.run_cmd("partial", "tune", "--skip", "2=invented")
        with self.assertRaisesRegex(SystemExit, "did not finish"):
            self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_a_too_small_report_leaves_the_change_log(self):
        self.finish()
        self.run_cmd("partial", "tune", "--skip", "1-4=invented")
        self.assertEqual((self.w / "changelog.md").read_text(encoding="utf-8"), "I read every bar.\n")
        self.assertIn("no score written", (self.w / "changelog.partial.md").read_text(encoding="utf-8"))


def no_output(cmd, **kw):
    return subprocess.CompletedProcess(cmd, 1, b"", b"boom")


def cut_short(cmd, **kw):
    Path(cmd[cmd.index("-o") + 1]).write_bytes(b"PK\x03\x04 half a file")
    return subprocess.CompletedProcess(cmd, 1, b"", b"boom")


class MuseScoreFails(WorkFolder):
    def setUp(self):
        super().setUp()
        self.finish()
        self.old = self.mscz.read_bytes()
        self.correct()
        self.run_cmd("build", "tune")

    def broken(self, fake):
        patch = mock.patch("subprocess.run", fake)
        patch.start()
        self.addCleanup(patch.stop)

    def assert_old_score_and_nothing_left_over(self):
        self.assertEqual(self.mscz.read_bytes(), self.old)
        self.assertEqual([f.name for f in self.w.iterdir() if f.name.startswith("tmp")], [])

    def test_render_that_writes_nothing_is_an_error(self):
        self.broken(no_output)
        with self.assertRaisesRegex(SystemExit, "MuseScore"):
            self.run_cmd("render", "tune")
        self.assert_old_score_and_nothing_left_over()

    def test_render_that_writes_half_a_file_is_an_error(self):
        self.broken(cut_short)
        with self.assertRaisesRegex(SystemExit, "MuseScore"):
            self.run_cmd("render", "tune")
        self.assert_old_score_and_nothing_left_over()

    def test_failed_page_images_are_an_error(self):
        self.broken(lambda cmd, **kw: (no_output if cmd[cmd.index("-o") + 1].endswith(".png") else fake_musescore)(cmd, **kw))
        with self.assertRaisesRegex(SystemExit, "page image"):
            self.run_cmd("render", "tune")

    def test_pages_cut_short_keep_the_old_set(self):
        (self.w / "render-2.png").write_bytes(b"old page two")

        def crash_after_page_one(cmd, **kw):
            done = fake_musescore(cmd, **kw)
            return subprocess.CompletedProcess(cmd, 139, b"", b"") if cmd[cmd.index("-o") + 1].endswith(".png") else done

        def half_a_page(cmd, **kw):
            if not cmd[cmd.index("-o") + 1].endswith(".png"):
                return fake_musescore(cmd, **kw)
            out = Path(cmd[cmd.index("-o") + 1])
            out.with_name(out.stem + "-1.png").write_bytes(b"\x89PNG half")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        for fake in (crash_after_page_one, half_a_page):
            with mock.patch("subprocess.run", fake), self.assertRaisesRegex(SystemExit, "page image"):
                self.run_cmd("render", "tune")
            self.assertEqual((self.w / "render-2.png").read_bytes(), b"old page two")

    def test_park_says_the_partial_was_written_when_only_the_pages_failed(self):
        self.broken(lambda cmd, **kw: (no_output if cmd[cmd.index("-o") + 1].endswith(".png") else fake_musescore)(cmd, **kw))
        with mock.patch.object(p2m, "do_check", flag_bar_two), self.assertRaisesRegex(SystemExit, "Partial score written"):
            self.run_cmd("park", "tune")

    def test_park_and_partial_report_the_failure(self):
        self.broken(no_output)
        with mock.patch.object(p2m, "do_check", flag_bar_two):
            for cmd in ("park", "partial"):
                with self.assertRaisesRegex(SystemExit, "MuseScore"):
                    self.run_cmd(cmd, "tune")
        self.assert_old_score_and_nothing_left_over()


class BatchFailure(WorkFolder):
    def test_batch_exits_with_an_error_when_a_partial_cannot_be_written(self):
        def init(ns):
            (self.w / "triage.json").write_text(json.dumps({"verdict": "skip", "reasons": ["invented"]}), encoding="utf-8")
            p2m.budget.start(self.w)
        with mock.patch.object(p2m, "cmd_init", init), mock.patch.object(p2m, "do_check", flag_bar_two), mock.patch("subprocess.run", no_output):
            with self.assertRaisesRegex(SystemExit, "tune"):
                self.run_cmd("batch", "tune.pdf")


class Unroll(WorkFolder):
    def setUp(self):
        super().setUp()
        self.src, self.out = self.w / "in.musicxml", self.w / "out.mscz"
        self.src.write_text('<score-partwise><part id="P"><measure number="1"><barline location="right"><repeat direction="backward"/>'
                            '</barline></measure></part></score-partwise>', encoding="utf-8")
        self.out.write_bytes(b"old unrolled score")

    def unroll_it(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return unroll.main([str(self.src), str(self.out)])

    def test_failure_leaves_the_old_output_and_is_an_error(self):
        for fake in (no_output, cut_short):
            with mock.patch("subprocess.run", fake), self.assertRaisesRegex(SystemExit, "MuseScore"):
                self.unroll_it()
            self.assertEqual(self.out.read_bytes(), b"old unrolled score")

    def test_a_cut_short_musicxml_output_is_an_error_too(self):
        def half_xml(cmd, **kw):
            Path(cmd[cmd.index("-o") + 1]).write_bytes(b"<score-partwise><part>")
            return subprocess.CompletedProcess(cmd, 139, b"", b"")

        self.out = self.w / "out.musicxml"
        with mock.patch("subprocess.run", half_xml), self.assertRaisesRegex(SystemExit, "MuseScore"):
            self.unroll_it()
        self.assertFalse(self.out.exists())

    def test_success_keeps_a_copy_of_what_it_replaces(self):
        self.assertEqual(self.unroll_it(), 0)
        self.assertTrue(zipfile.is_zipfile(self.out))
        self.assertEqual((self.w / "out.kept-1.mscz").read_bytes(), b"old unrolled score")


if __name__ == "__main__":
    unittest.main()
