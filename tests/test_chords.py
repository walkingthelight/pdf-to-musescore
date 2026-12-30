"""Chord marks and hand work: `text` rewrites only chords it wrote itself, and nothing is left out of a score unsaid. Invented data only."""
import json
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_safety import SPEC, WorkFolder, p2m  # noqa: E402


def mark(m, text, staff="V"):
    return {"m": m, "staff": staff, "kind": "chord", "text": text}


class Chords(WorkFolder):
    def setUp(self):
        super().setUp()
        (self.w / "layout.json").write_text("[]", encoding="utf-8")
        (self.w / "xml_path.txt").write_text("unused", encoding="utf-8")
        self.page = [(1, 0, "C"), (2, 0, "F"), (3, 0, "G")]      # (page stack, offset, chord)
        for target, value in ((p2m, ("auto_spec", lambda *a: SPEC)), (p2m.text, ("chords_from_sheet", lambda *a: (list(self.page), [])))):
            patch = mock.patch.object(target, *value)
            patch.start()
            self.addCleanup(patch.stop)

    def project(self):
        return json.loads((self.w / "project.json").read_text(encoding="utf-8"))

    def set(self, **changes):
        (self.w / "project.json").write_text(json.dumps(dict(self.project(), **changes)), encoding="utf-8")

    def marks(self):
        return [(m["m"], m["text"]) for m in self.project()["marks"] if m["kind"] == "chord"]

    def edit(self, *marks):
        self.set(marks=[mark(*m) for m in marks])

    def text(self, *chords):
        return self.run_cmd("text", "tune", *(["--chords", chords[0]] if chords else []))

    def old_folder(self, *marks, **changes):
        """As a `text` run by an earlier version left it: chords, a switch, no record."""
        self.set(marks=[mark(*m) for m in marks], text={"lyrics": True, "chords": True}, **changes)

    def deliver(self):
        self.run_cmd("build", "tune")
        self.run_cmd("render", "tune")
        self.write_log()
        return self.run_cmd("deliver", "tune", "--as", "Tune")


PAGE = [(1, "C"), (2, "F"), (3, "G")]


class Untouched(Chords):
    def test_chords_nobody_edited_follow_the_switch_and_the_skips(self):
        self.text()
        self.assertEqual(self.marks(), PAGE)
        self.text("off")
        self.assertEqual(self.marks(), [])
        self.text("on")
        self.set(skip_stacks=[2])
        self.assertNotIn("WARNING", self.text())
        self.assertEqual(self.marks(), [(1, "C"), (2, "G")])

    def test_a_skip_change_is_not_delivered_before_text_has_run(self):
        self.text()
        self.set(skip_stacks=[2])
        with self.assertRaisesRegex(SystemExit, "may be off"):
            self.deliver()
        self.text()
        self.deliver()

    def test_an_old_folder_nobody_edited_is_taken_over(self):
        self.old_folder(*PAGE)
        self.assertNotIn("LEFT", self.text())
        self.text("off")
        self.assertEqual(self.marks(), [])


class Edited(Chords):
    def test_any_edit_leaves_every_chord_and_lists_the_differences(self):
        self.text()
        for edited in ([(1, "C"), (2, "Fm"), (3, "G")], PAGE + [(4, "Am")], PAGE[:2], [], PAGE + [(1, "C")]):
            self.edit(*edited)
            for chords in ((), ("off",), ("on",)):
                out = self.text(*chords)
                self.assertEqual(self.marks(), edited)
                self.assertIn("LEFT AS THEY ARE", out)
        self.edit((1, "C"), (2, "Fm"), (3, "G"))
        self.assertIn("m2: you have Fm; the page has F", self.text())
        self.assertEqual([m["text"] for m in json.loads((self.w / "chords_from_page.json").read_text(encoding="utf-8"))], ["C", "F", "G"])

    def test_replace_takes_the_page_after_copying_the_project(self):
        self.text()
        self.edit((2, "Fm"))
        self.text("replace")
        self.assertEqual(self.marks(), PAGE)
        kept = json.loads((self.w / "project.kept-1.json").read_text(encoding="utf-8"))
        self.assertEqual([m["text"] for m in kept["marks"]], ["Fm"])
        self.assertNotIn("LEFT", self.text())
        self.assertFalse((self.w / "chords_from_page.json").exists())

    def test_typed_chords_equal_to_the_page_stay_when_switched_off(self):
        self.text("off")
        self.edit(*PAGE)
        self.assertIn("LEFT", self.text("off"))
        self.assertEqual(self.marks(), PAGE)

    def test_moving_or_copying_a_chord_to_another_staff_stays(self):
        self.set(staves=[{"key": "V", "part": "P", "clef": "G"}, {"key": "W", "part": "P", "clef": "F"}])
        self.text()
        for edited in ([mark(1, "C", "W"), mark(2, "F"), mark(3, "G")], [mark(1, "C"), mark(1, "C", "W"), mark(2, "F"), mark(3, "G")]):
            self.set(marks=edited)
            self.assertIn("on W", self.text())
            self.assertEqual(self.project()["marks"], edited)

    def test_random_edits_are_never_changed_by_text(self):
        for seed in range(150):
            rng = random.Random(seed)
            self.set(marks=[], skip_stacks=[], chords_written=[], chords_skips=[])
            written = []
            for _ in range(5):
                if rng.random() < 0.5:
                    self.edit(*[(rng.randint(1, 4), rng.choice(("C", "F", "Am"))) for _ in range(rng.randint(0, 3))])
                before = self.marks()
                self.text(rng.choice(("on", "off")))
                if sorted(before) not in (sorted(written), PAGE):
                    self.assertEqual(self.marks(), before, seed)
                written = [(m["m"], m["text"]) for m in self.project()["chords_written"]]


class OldFolders(Chords):
    def test_every_chord_deleted_stays_deleted(self):
        self.old_folder()
        for _ in range(2):
            self.assertIn("LEFT", self.text())
            self.assertEqual(self.marks(), [])

    def test_a_skip_added_before_the_first_run_moves_nothing_and_blocks_delivery(self):
        self.old_folder((1, "C"), (2, "F"), (3, "G"), skip_stacks=[1])
        out = self.text()
        self.assertEqual(self.marks(), PAGE)
        self.assertIn("may be off", out)
        with self.assertRaisesRegex(SystemExit, "may be off"):
            self.deliver()
        self.text("confirm")
        self.assertEqual(self.marks(), PAGE)
        self.deliver()

    def test_a_skip_removed_before_the_first_run_is_pointed_out(self):
        self.old_folder((1, "F"), (2, "G"))
        self.assertIn("their bar numbers are off", self.text())
        self.assertEqual(self.marks(), [(1, "F"), (2, "G")])
        with self.assertRaisesRegex(SystemExit, "may be off"):
            self.deliver()
        self.text("confirm")
        self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_switched_off_earlier_says_there_are_none(self):
        self.set(text={"lyrics": True, "chords": False})
        out = self.text("off")
        self.assertIn("has none", out)
        self.assertNotIn("not switched off", out)


class UnreadablePage(Chords):
    def lose_the_page(self):
        patch = mock.patch.object(p2m.text, "chords_from_sheet", mock.Mock(side_effect=FileNotFoundError("invented")))
        patch.start()
        self.addCleanup(patch.stop)

    def test_switching_off_still_works_for_chords_nobody_edited(self):
        self.text()
        self.lose_the_page()
        self.text("off")
        self.assertEqual(self.marks(), [])

    def test_it_records_nothing_and_leaves_hand_work(self):
        self.old_folder()
        self.lose_the_page()
        self.assertIn("could not be read", self.text("off"))
        self.assertNotIn("chords_written", self.project())
        self.assertFalse((self.w / "chords_from_page.json").exists())


    def test_confirm_counts_even_when_the_page_cannot_be_read(self):
        self.text()
        self.edit((1, "Am"))
        self.text("off")
        self.set(skip_stacks=[4])
        self.lose_the_page()
        self.assertIn("may be off", self.text())
        self.assertNotIn("may be off", self.text("confirm"))
        self.deliver()


    def test_confirm_with_chords_on_and_an_unreadable_page_keeps_every_chord(self):
        for edited in (True, False):
            self.set(marks=[], skip_stacks=[], chords_written=[], chords_skips=[])
            self.text()
            if edited:
                self.edit((1, "Am"))
            before = self.marks()
            self.set(skip_stacks=[4])
            with mock.patch.object(p2m.text, "chords_from_sheet", mock.Mock(side_effect=FileNotFoundError("invented"))):
                out = self.text("confirm")
            self.assertNotIn("may be off", out)
            self.assertIn(p2m.CHECK_CHORDS, out)
            self.assertIn(p2m.CHECK_CHORDS, (self.w / "text_report.md").read_text(encoding="utf-8"))
            self.assertEqual(self.marks(), before)
            self.assertEqual(self.project()["chords_skips"], [4])


class CheckWarning(Chords):
    def test_text_says_to_check_the_chords_on_screen_and_in_the_report(self):
        for edit in (False, True):
            if edit:
                self.edit((1, "Am"))
            self.assertIn(p2m.CHECK_CHORDS, self.text())
            self.assertIn(p2m.CHECK_CHORDS, (self.w / "text_report.md").read_text(encoding="utf-8"))

    def test_not_when_chords_are_off(self):
        self.assertNotIn(p2m.CHECK_CHORDS, self.text("off"))


class SkipsAfterEdits(Chords):
    def test_text_and_build_warn_and_deliver_waits_for_confirm_or_replace(self):
        self.text()
        self.edit((1, "C"), (2, "Fm"))
        self.set(skip_stacks=[1])
        self.assertIn("may be off", self.text())
        self.assertIn("may be off", self.run_cmd("build", "tune"))
        with self.assertRaisesRegex(SystemExit, "may be off"):
            self.deliver()
        self.assertEqual(list(self.scores.iterdir()), [])
        self.text("replace")
        self.assertEqual(self.marks(), [(1, "F"), (2, "G")])
        self.deliver()


class NothingLeftOutUnsaid(Chords):
    def test_build_and_deliver_name_each_chord_the_score_lacks(self):
        self.set(marks=[mark(1, "C", "Voice"), mark(5, "D"), mark(2, "N.C."), mark(2, "f#m"), mark(3, " G")])
        out = self.run_cmd("build", "tune")
        for said in ("5 chord(s) are NOT in the score", "no staff 'Voice'", "bars 1 to 4", "'N.C.'", "'f#m'", "' G'"):
            self.assertIn(said, out)
        self.assertIn("NOT in the score", self.deliver())

    def test_a_chord_past_the_end_after_a_skip_is_named_and_kept_in_the_project(self):
        self.text()
        self.edit((4, "Am"))
        self.set(skip_stacks=[1])
        self.assertIn("m4 Am", self.run_cmd("build", "tune"))
        self.assertEqual(self.marks(), [(4, "Am")])

    def test_a_chord_on_a_blanked_bar_is_named(self):
        self.set(marks=[mark(2, "Am")], skipped={"2": "invented"})
        self.assertIn("m2 Am (that bar is blanked", self.run_cmd("build", "tune"))

    def test_new_automatic_lyric_fixes_need_a_build(self):
        self.finish()
        (self.w / "lyric_fixes_auto.txt").write_text("m1 L1 n1: La,\n", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "lyric_fixes_auto.txt changed"):
            self.run_cmd("deliver", "tune", "--as", "Tune")

    def test_odd_hand_typed_values_do_not_crash_build(self):
        self.set(marks=[dict(mark(1, "C"), offset=None), mark(1, "F"), mark("2", "G")])
        self.assertIn("not a whole number", self.run_cmd("build", "tune"))

    def test_odd_bar_numbers(self):
        no_bar = {"staff": "V", "kind": "chord", "text": "D"}
        self.set(marks=[mark(1, "C"), mark(2.0, "F"), mark("3", "G"), no_bar])
        out = self.run_cmd("build", "tune")
        self.assertIn("2 chord(s) are NOT in the score", out)         # "3" and the one with no bar; 2.0 is bar 2
        self.set(marks=[mark(1, "C"), mark("3", "G")], skip_stacks=[4])
        self.text("confirm")

    def test_a_fraction_of_a_bar_is_named(self):
        self.set(marks=[mark(2.5, "F")])
        self.assertIn("not a whole number", self.run_cmd("build", "tune"))

    def test_another_kind_of_mark_with_no_bar_still_stops_the_build(self):
        self.set(marks=[{"staff": "V", "kind": "words", "text": "invented"}])
        with self.assertRaises(KeyError):
            self.run_cmd("build", "tune")

    def test_comparing_with_the_pdf_copes_with_a_chord_with_no_bar(self):
        p2m.text.compare_text({}, [{"kind": "chord", "text": "C"}], {}, ["V"], lambda n: n, 1, False, True)

    def test_deliver_names_what_that_build_left_out(self):
        self.set(marks=[mark(2, "Am")], skipped={"2": "invented"})
        self.finish()
        project = self.project()
        del project["skipped"]
        (self.w / "project.json").write_text(json.dumps(project), encoding="utf-8")
        self.run_cmd("build", "tune")
        self.run_cmd("render", "tune")
        self.assertNotIn("NOT in the score", self.run_cmd("deliver", "tune", "--as", "Tune"))

    def test_a_build_with_no_record_is_not_delivered(self):
        self.finish()
        (self.w / "written.json").unlink()
        self.set(marks=[mark(1, "C")], chords_skips=[])
        self.assertIn("no record of what the last build was made from", self.run_cmd("render", "tune"))
        with self.assertRaisesRegex(SystemExit, "no record"):
            self.run_cmd("deliver", "tune", "--as", "Tune")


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


if __name__ == "__main__":
    unittest.main()
