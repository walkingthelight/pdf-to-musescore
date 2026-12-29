"""Hand corrections: chord marks survive `p2m.py text`, and corrections that were never built are reported. Invented data only."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_safety import SPEC, WorkFolder, p2m  # noqa: E402

READ = [(1, 0, "C"), (2, 0, "F"), (3, 0, "G")]          # what "the page" says: (bar, offset, chord)


class HandChords(WorkFolder):
    def setUp(self):
        super().setUp()
        (self.w / "layout.json").write_text("[]", encoding="utf-8")
        (self.w / "xml_path.txt").write_text("unused", encoding="utf-8")
        for target, value in ((p2m, ("auto_spec", lambda *a: SPEC)), (p2m.text, ("chords_from_sheet", lambda *a: (list(READ), [])))):
            patch = mock.patch.object(target, *value)
            patch.start()
            self.addCleanup(patch.stop)

    def project(self):
        return json.loads((self.w / "project.json").read_text(encoding="utf-8"))

    def chords(self):
        return sorted((m["m"], m["text"]) for m in self.project()["marks"] if m["kind"] == "chord")

    def edit_marks(self, change):
        project = self.project()
        project["marks"] = change(project["marks"])
        (self.w / "project.json").write_text(json.dumps(project), encoding="utf-8")

    def correct_chords(self):
        """Bar 2 corrected to Fm, a chord added in bar 4, the one in bar 3 removed."""
        self.edit_marks(lambda marks: [dict(m, text="Fm") if m["m"] == 2 else m for m in marks if m["m"] != 3]
                        + [{"m": 4, "staff": "V", "kind": "chord", "text": "Am"}])

    def test_hand_chords_survive_and_conflicts_are_listed(self):
        self.run_cmd("text", "tune")
        self.assertEqual(self.chords(), [(1, "C"), (2, "F"), (3, "G")])
        self.correct_chords()
        for _ in range(2):
            out = self.run_cmd("text", "tune")
            self.assertEqual(self.chords(), [(1, "C"), (2, "Fm"), (4, "Am")])
        self.assertIn("m2: yours Fm, the page reads F", out)
        self.assertIn("m4: yours Am, the page reads no chord", out)
        self.assertIn("m2: yours Fm", (self.w / "text_report.md").read_text(encoding="utf-8"))

    def test_hand_chords_survive_in_a_folder_from_before_the_record(self):
        self.edit_marks(lambda marks: [{"m": 1, "staff": "V", "kind": "chord", "text": "C"}, {"m": 2, "staff": "V", "kind": "chord", "text": "Fm"}])
        self.run_cmd("text", "tune")
        self.assertEqual(self.chords(), [(1, "C"), (2, "Fm")])

    def test_turning_chords_off_and_on_keeps_hand_work(self):
        self.run_cmd("text", "tune")
        self.correct_chords()
        self.run_cmd("text", "tune", "--chords", "off")
        self.assertEqual(self.chords(), [(2, "Fm"), (4, "Am")])
        self.run_cmd("text", "tune", "--chords", "on")
        self.assertEqual(self.chords(), [(1, "C"), (2, "Fm"), (4, "Am")])

    def test_chords_off_in_a_folder_from_before_the_record(self):
        self.edit_marks(lambda marks: [{"m": m, "staff": "V", "kind": "chord", "text": t} for m, t in ((1, "C"), (2, "Fm"))])
        out = self.run_cmd("text", "tune", "--chords", "off")
        self.assertEqual(self.chords(), [(2, "Fm")])                    # only the hand correction stays
        self.assertIn("1 chord(s) you added", out)
        self.run_cmd("text", "tune", "--chords", "on")
        self.assertEqual(self.chords(), [(1, "C"), (2, "Fm")])          # bar 3 stays removed

    def test_correcting_one_of_two_chords_at_a_spot_keeps_the_other(self):
        two = [(1, 0, "C"), (1, 0, "G")]
        with mock.patch.object(p2m.text, "chords_from_sheet", lambda *a: (list(two), [])):
            self.run_cmd("text", "tune")
            self.edit_marks(lambda marks: [dict(m, text="G7") if m["text"] == "G" else m for m in marks])
            for _ in range(3):
                self.run_cmd("text", "tune")
                self.assertEqual(self.chords(), [(1, "C"), (1, "G7")])

    def test_conflicts_use_the_pdf_text_layer_when_there_is_one(self):
        project = self.project()
        project["font"] = "Doremi"
        (self.w / "project.json").write_text(json.dumps(project), encoding="utf-8")
        with mock.patch.object(p2m.text, "pdf_text", lambda *a: {2: {"chords": ["Fm"], "lyrics": ""}, 4: {"chords": ["A7"], "lyrics": ""}}):
            self.run_cmd("text", "tune")
            self.correct_chords()
            out = self.run_cmd("text", "tune")
        self.assertNotIn("m2: yours", out)
        self.assertIn("m4: yours Am, the page reads A7", out)


class NeverBuilt(WorkFolder):
    def test_render_warns_and_deliver_refuses(self):
        self.finish()
        self.correct()
        self.assertIn("overrides.txt changed since the last build", self.run_cmd("render", "tune"))
        with self.assertRaisesRegex(SystemExit, "overrides.txt.*build"):
            self.run_cmd("deliver", "tune", "--as", "Tune")
        self.assertEqual(list(self.scores.iterdir()), [])
        self.run_cmd("build", "tune")
        self.assertNotIn("since the last build", self.run_cmd("render", "tune"))
        self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_comments_alone_are_not_corrections(self):
        self.finish()
        (self.w / "overrides.txt").write_text("# a note to myself\n\n", encoding="utf-8")
        self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_a_corrected_chord_in_project_json_counts_too(self):
        self.finish()
        project = json.loads((self.w / "project.json").read_text(encoding="utf-8"))
        project["marks"] = [{"m": 1, "staff": "V", "kind": "chord", "text": "C"}]
        (self.w / "project.json").write_text(json.dumps(project), encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "project.json.*build"):
            self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_a_build_from_before_the_record_goes_by_file_times(self):
        self.finish()
        (self.w / "written.json").unlink()
        self.correct()
        later = (self.w / "out.musicxml").stat().st_mtime + 5
        os.utime(self.w / "overrides.txt", (later, later))
        self.assertIn("overrides.txt changed since the last build", self.run_cmd("render", "tune"))


if __name__ == "__main__":
    unittest.main()
