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

    def ran_before(self):
        """As a folder looks after a `text` run by the version that kept no record."""
        project = self.project()
        project["text"] = {"lyrics": True, "chords": True}
        (self.w / "project.json").write_text(json.dumps(project), encoding="utf-8")

    def test_hand_chords_survive_in_a_folder_from_before_the_record(self):
        self.ran_before()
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
        self.ran_before()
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


def mark(m, text):
    return {"m": m, "staff": "V", "kind": "chord", "text": text}


class Sheet:
    """A project whose chords go through `text` runs, on and off, with hand edits in between."""

    def __init__(self, *page, **project):
        self.project, self.page = {"marks": [], **project}, [mark(*p) for p in page]
        self.on = project.pop("on", False)     # True: an earlier run had chords on

    def run(self, on=True):
        self.project["marks"], _ = p2m.text.keep_hand_chords(self.project, list(self.page), enabled=on, was_on=self.on)
        self.on = on
        return self.chords()

    def chords(self):
        return sorted((m["m"], m["text"]) for m in self.project["marks"])

    def add(self, m, text):
        self.project["marks"].append(mark(m, text))

    def delete(self, m, text):
        self.project["marks"].remove(mark(m, text))

    def change(self, m, old, new):
        self.delete(m, old)
        self.add(m, new)


class ChordRecord(unittest.TestCase):
    def test_a_page_chord_you_also_typed_is_not_doubled(self):
        s = Sheet((1, "C"))
        s.run()
        s.run(on=False)
        s.add(1, "C")
        self.assertEqual(s.run(), [(1, "C")])

    def test_the_page_catching_up_with_your_correction_does_not_double_it(self):
        s = Sheet((2, "F"))
        s.run()
        s.change(2, "F", "Fm")
        s.page = [mark(2, "Fm")]
        self.assertEqual([s.run(), s.run()], [[(2, "Fm")]] * 2)

    def test_removed_typed_again_and_removed_again_stays_removed(self):
        s = Sheet((1, "C"), (2, "F"))
        s.run()
        s.delete(2, "F")
        s.run(on=False)
        s.add(2, "F")
        self.assertEqual(s.run(), [(1, "C"), (2, "F")])
        s.delete(2, "F")
        self.assertEqual(s.run(), [(1, "C")])

    def test_the_chord_beside_a_correction_survives_off_and_on(self):
        s = Sheet((1, "C"), (1, "G"))
        s.run()
        s.change(1, "G", "G7")
        s.run()
        s.run(on=False)
        self.assertEqual([s.run(), s.run()], [[(1, "C"), (1, "G7")]] * 2)

    def test_an_old_folder_with_chords_off_marks_nothing_removed(self):
        s = Sheet((1, "C"), (2, "F"), on=False)
        s.add(4, "Am")
        s.run(on=False)
        self.assertEqual(s.run(), [(1, "C"), (2, "F"), (4, "Am")])

    def test_a_page_chord_that_never_got_in_is_not_counted_as_removed(self):
        s = Sheet()
        s.run()
        s.add(1, "Am")
        s.page = [mark(1, "A")]
        s.run()
        self.assertEqual(s.run(), [(1, "Am")])
        s.delete(1, "Am")
        self.assertEqual(s.run(), [(1, "A")])

    def test_an_old_folder_with_every_chord_deleted_stays_empty(self):
        s = Sheet((1, "C"), (2, "F"), on=True)
        self.assertEqual([s.run(), s.run()], [[], []])

    def test_skipping_a_bar_later_keeps_the_record_on_the_same_bars(self):
        s = Sheet((1, "Am"), (3, "C"), (4, "C"))
        s.run()
        s.delete(3, "C")
        s.add(4, "G")
        s.run()
        s.project["skip_stacks"] = [2]
        s.page = [mark(1, "Am"), mark(2, "C"), mark(3, "C")]
        self.assertEqual(s.run(), [(1, "Am"), (3, "C"), (3, "G")])
        s.project["skip_stacks"] = []
        s.page = [mark(1, "Am"), mark(3, "C"), mark(4, "C")]
        self.assertEqual(s.run(), [(1, "Am"), (4, "C"), (4, "G")])

    def test_your_chord_on_a_skipped_bar_comes_back_with_the_bar(self):
        s = Sheet()
        s.run()
        s.add(3, "G")
        s.run()
        s.project["skip_stacks"] = [3]
        self.assertEqual([s.run(), s.run()], [[], []])
        s.project["skip_stacks"] = []
        self.assertEqual(s.run(), [(3, "G")])

    def test_renaming_the_staff_does_not_bring_back_a_deleted_chord(self):
        s = Sheet((1, "C"), (2, "F"))
        s.run()
        s.delete(2, "F")
        s.run()
        for m in s.project["marks"] + s.page:
            m["staff"] = "S"
        self.assertEqual(s.run(), [(1, "C")])

    def test_random_edits_and_runs_never_lose_double_or_revive(self):
        import random
        texts = ("C", "F", "G", "Am")
        for seed in range(3000):
            rng = random.Random(seed)
            s = Sheet(*{(rng.randint(1, 3), rng.choice(texts)) for _ in range(rng.randint(0, 4))})
            yours, gone = set(), set()                  # chords typed by hand, and chords deleted by hand
            s.run()
            for _ in range(8):
                have = s.chords()
                if have and rng.random() < 0.3:
                    one = rng.choice(have)
                    s.delete(*one)
                    yours.discard(one)
                    gone.add(one)
                elif rng.random() < 0.3:
                    one = (rng.randint(1, 3), rng.choice(texts))
                    if one not in have:
                        s.add(*one)
                        yours.add(one)
                        gone.discard(one)
                got = s.run(on=rng.random() < 0.7)
                self.assertEqual(len(got), len(set(got)), seed)
                self.assertLessEqual(yours, set(got), seed)
                self.assertFalse(gone & set(got), seed)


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
