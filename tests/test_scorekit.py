"""scorekit: the grid, the score spec, the MusicXML builder and the checks (no PDFs, Audiveris or MuseScore needed).

Run:  python3 -m unittest discover -s tests -v     (from the repo root)
"""
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scorekit import budget, builder, checks, grid, lyrics, omr, review, spec, structure, text, triage  # noqa: E402

PROJECT = {"title": "T", "nmeas": 3, "parts": [{"id": "P1", "name": "Voice"}, {"id": "P2", "name": "Piano"}],
           "staves": [{"key": "V", "part": "P1", "clef": "G"}, {"key": "RH", "part": "P2", "clef": "G"}, {"key": "LH", "part": "P2", "clef": "F"}],
           "time": [[1, [4, 4]]], "key": [[1, 0]]}


def built(spec_text, project=PROJECT):
    sp = spec.read_lines(spec_text)
    tree = builder.build(project, sp)
    f = tempfile.NamedTemporaryFile(suffix=".xml", delete=False)
    f.close()
    tree.write(f.name, encoding="UTF-8", xml_declaration=True)
    return f.name


class Grid(unittest.TestCase):
    def test_note_types(self):
        self.assertEqual(grid.note_type(12), ("quarter", 0))
        self.assertEqual(grid.note_type(18), ("quarter", 1))
        self.assertEqual(grid.note_type(8, True), ("quarter", 0))          # quarter triplet
        self.assertEqual(grid.note_type(3), ("16th", 0))
        self.assertEqual(grid.note_type(3, U=48), ("64th", 0))
        with self.assertRaises(ValueError):
            grid.note_type(5)

    def test_rests_do_not_straddle_the_half_measure(self):
        self.assertEqual(grid.split_rest(36, 12), [12, 24])                # 3 beats starting on beat 2 -> beat 2, then a half
        self.assertEqual(grid.split_rest(48, 0), [48])
        self.assertEqual(sum(grid.split_rest(42, 6)), 42)

    def test_measure_units(self):
        self.assertEqual(grid.measure_units(3, 4), 36)
        self.assertEqual(grid.measure_units(2, 2), 48)


class Spec(unittest.TestCase):
    def test_round_trip(self):
        text = "C4+E4~/12( r/12 G4*/6t:la- D4/6t) f/6"
        self.assertEqual(spec.format_tokens(spec.parse_tokens(text)), text)

    def test_bad_token_is_named(self):
        with self.assertRaisesRegex(ValueError, "H4/12"):
            spec.parse_tokens("C4/12 H4/12")

    def test_overrides_replace_and_delete(self):
        sp = spec.read_lines("m1 V v1: C4/48\nm1 V v2: E4/48\nm2 V v1: D4/48\n")
        touched = spec.apply_overrides(sp, "m1 V v1: G4/24 G4/24\nm1 V v2: DELETE\n")
        self.assertEqual(sp[(1, "V")], {1: "G4/24 G4/24"})
        self.assertEqual(sp[(2, "V")], {1: "D4/48"})
        self.assertEqual(len(touched), 2)

    def test_overrides_reject_typos_before_building(self):
        with self.assertRaises(ValueError):
            spec.apply_overrides(spec.read_lines(""), "m1 V v1: C4/x\n")

    def test_unmatched_slurs_are_dropped_and_matched_kept(self):
        sp = spec.read_lines("m1 V v1: C4/24( D4/24\nm2 V v1: E4/24) F4/24(\nm3 V v1: G4/48\n")
        self.assertEqual(spec.sanitize_slurs(sp, 3, ["V"]), 1)             # the dangling '(' on F4
        self.assertIn("(", sp[(1, "V")][1])
        self.assertNotIn("(", sp[(2, "V")][1])

    def test_whole_measure_rest_and_total(self):
        self.assertEqual(spec.parse_tokens("R"), "R")
        self.assertEqual(spec.total(spec.parse_tokens("C4/12 r/12 D4/24")), 48)


class Builder(unittest.TestCase):
    TEXT = ("m1 V v1: C4/24 D4~/12 D4/12\nm1 RH v1: C5+E5/48\nm1 LH v1: C3/48\n"
            "m2 V v1: D4/24 r/24\nm2 RH v1: R\nm2 LH v1: R\n"
            "m3 V v1: r/8t E4/8t F4/8t G4/24\nm3 RH v1: R\nm3 LH v1: R\n")

    def test_clean_score_passes_structure_checks(self):
        self.assertEqual(checks.structure(built(self.TEXT)), [])

    def test_short_bar_and_dangling_tie_are_reported(self):
        problems = checks.structure(built(self.TEXT.replace("G4/24", "G4/12").replace("D4/24 r/24", "D4~/24 r/24")))
        self.assertTrue(any("bar is 36/48" in p for p in problems), problems)
        self.assertTrue(any("tie" in p for p in problems), problems)

    def test_final_bar_completing_a_pickup_is_not_a_problem(self):
        proj = dict(PROJECT, pickups=[1])
        spec_text = "".join(f"m{n} {s} v1: {t}\n" for n, t in ((1, "C4/12"), (2, "D4/48"), (3, "E4/36")) for s in ("V",)) + \
                    "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH"))
        self.assertEqual(checks.structure(built(spec_text, proj)), [])
        short = spec_text.replace("E4/36", "E4/24")                       # last bar too short for the pickup: still reported
        self.assertTrue(any("bar is 24/48" in p for p in checks.structure(built(short, proj))))

    def test_tie_across_bars_is_paired_automatically(self):
        text = "m1 V v1: C4/36 D4~/12\nm2 V v1: D4/48\nm3 V v1: R\n" + "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH"))
        root = ET.parse(built(text)).getroot()
        ties = [(m.get("number"), t.get("type")) for m in root.find("part").findall("measure") for t in m.iter("tie")]
        self.assertEqual(ties, [("1", "start"), ("2", "stop")])
        self.assertEqual(checks.structure(built(text)), [])

    def test_triplets_get_a_bracket_and_time_modification(self):
        root = ET.parse(built(self.TEXT)).getroot()
        m3 = root.find("part").findall("measure")[2]
        self.assertEqual(len(list(m3.iter("time-modification"))), 3)
        self.assertEqual([t.get("type") for t in m3.iter("tuplet")], ["start", "stop"])

    def test_meter_key_and_repeat_maps(self):
        project = dict(PROJECT, time=[[1, [4, 4]], [3, [3, 4]]], key=[[1, 0], [2, -3]],
                       barlines={"2": {"right": {"style": "light-heavy", "repeat": "backward"}}})
        text = ("m1 V v1: R\nm2 V v1: R\nm3 V v1: C4/36\n" + "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH")))
        root = ET.parse(built(text, project)).getroot()
        ms = root.find("part").findall("measure")
        self.assertEqual(ms[1].findtext("attributes/key/fifths"), "-3")
        self.assertEqual(ms[2].findtext("attributes/time/beats"), "3")
        self.assertEqual(ms[1].find("barline/repeat").get("direction"), "backward")
        self.assertEqual(checks.structure(built(text, project)), [])

    def test_dyad_measures_split_into_two_voices(self):
        project = dict(PROJECT, staves=[dict(PROJECT["staves"][0], dyad=[1])] + PROJECT["staves"][1:])
        text = "m1 V v1: C4+E4/48\n" + "".join(f"m{n} {s} v1: R\n" for n in (1,) for s in ("RH", "LH")) + "m2 V v1: R\nm3 V v1: R\n"
        root = ET.parse(built(text, project)).getroot()
        voices = {n.findtext("voice") for n in root.find("part").find("measure").findall("note")}
        self.assertEqual(voices, {"1", "2"})

    def test_double_sharp_and_double_flat_get_alter_two(self):
        text = "m1 V v1: F##3/24 Bbb3/24\nm2 V v1: R\nm3 V v1: R\n" + "".join(f"m{n} {s} v1: R\n" for n in (1, 2, 3) for s in ("RH", "LH"))
        self.assertEqual(spec.format_tokens(spec.parse_tokens("F##3/24 Bbb3/24")), "F##3/24 Bbb3/24")
        root = ET.parse(built(text)).getroot()
        alters = [n.findtext("pitch/alter") for n in root.find("part").find("measure").findall("note")]
        self.assertEqual(alters, ["2", "-2"])
        self.assertEqual(checks._pn(root.find("part").find("measure").find("note")), "F##3")

    def test_clef_octave_change_for_tenor_staff(self):
        project = dict(PROJECT, staves=[dict(PROJECT["staves"][0], clef="G8")] + PROJECT["staves"][1:])
        root = ET.parse(built("m1 V v1: R\n", project)).getroot()
        self.assertEqual(root.find("part").find("measure").findtext("attributes/clef/clef-octave-change"), "-1")


class Checks(unittest.TestCase):
    def test_staff_step_and_clef(self):
        # bottom line y=100, line gap 4: a head at y=100 sits on the bottom line, y=98 in the first space
        self.assertEqual(checks.staff_step(100, 100, 4), 0)
        self.assertEqual(checks.staff_step(98, 100, 4), 1)
        self.assertEqual(checks.name(checks.pitch_from_step(0, "T")), "E4")
        self.assertEqual(checks.name(checks.pitch_from_step(0, "B")), "G2")
        self.assertEqual(checks.name(checks.pitch_from_step(2, "T", g_octave=3)), "G3")   # tenor 8vb clef

    def test_key_defaults(self):
        self.assertEqual({k: v for k, v in checks.key_defaults(-3).items() if v}, {"E": -1, "A": -1, "B": -1})
        self.assertEqual({k: v for k, v in checks.key_defaults(2).items() if v}, {"F": 1, "C": 1})

    def test_compare_reports_pitch_and_spelling_differences_and_honours_skipped_stacks(self):
        pdf = {1: {"voc": [("C", 4, 0)]}, 2: {"voc": [("D", 4, 0)]}, 3: {"voc": [("E", 4, 0)]}}
        xml = {1: {"voc": [("C", 4, 0)]}, 2: {"voc": [("E", 4, 0)]}}
        self.assertEqual(checks.compare(pdf, xml, skip_stacks=[2], nmeas=2), [])                      # stack 2 was a phantom
        xml_sharp = {1: {"voc": [("C", 4, 1)]}}
        self.assertTrue(any("accidentals" in p for p in checks.compare({1: {"voc": [("C", 4, 0)]}}, xml_sharp, nmeas=1)))
        self.assertTrue(any("PDF only" in p for p in checks.compare({1: {"voc": [("C", 4, 0)]}}, {1: {"voc": [("D", 4, 0)]}}, nmeas=1)))


class Omr(unittest.TestCase):
    def test_roles_and_names(self):
        self.assertEqual(omr.staff_roles(4, 2), ["voc", "voc", "rh", "lh"])
        self.assertEqual(omr.staff_roles(3, 0), ["voc", "voc", "voc"])
        self.assertEqual(omr.default_staff_names(2), ["V2", "VOICE"])      # lowest vocal staff is the main VOICE
        self.assertEqual(omr.default_staff_names(1), ["VOICE"])
        self.assertEqual(omr.default_staff_names(0), [])                   # a piano-only system has no vocal staff


LAYOUT = [{"page": 1, "width_ratio": 1.0, "systems": [
    {"first_stack": 1, "stacks": [(0, 100)] * 4, "part_ids": [1], "part_staves": [[1]]},
    {"first_stack": 5, "stacks": [(0, 100)] * 4, "part_ids": [1], "part_staves": [[1]]},
    {"first_stack": 9, "stacks": [(0, 100)] * 4, "part_ids": [1], "part_staves": [[1]]}]}]


def xml_with_bars(totals, divisions=4):
    """One part, one voice, a measure per entry of `totals` (quarters); pitched unless the total is negative."""
    parts = ['<score-partwise><part id="P1">']
    for i, q in enumerate(totals, 1):
        attrs = f'<attributes><divisions>{divisions}</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef number="1"><sign>G</sign></clef></attributes>' if i == 1 else ""
        notes = f'<note><pitch><step>C</step><octave>4</octave></pitch><duration>{int(abs(q) * divisions)}</duration><voice>1</voice></note>'
        parts.append(f'<measure number="{i}">{attrs}{notes}</measure>')
    parts.append("</part></score-partwise>")
    f = tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False)
    f.write("".join(parts))
    f.close()
    return f.name


class Triage(unittest.TestCase):
    def test_clean_output_is_convert(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT)
        self.assertEqual(m["irregular"], 0)
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "convert")

    def test_many_bad_bars_skip_and_the_spot_check_is_reported(self):
        m = triage.analyze(xml_with_bars([3, 5, 4, 3, 5, 3, 4, 4, 3, 5, 3, 5]), LAYOUT)
        kind, reasons = triage.verdict({"kind": "vector"}, m)
        self.assertEqual(kind, "skip")
        self.assertTrue(any("first two systems" in r for r in reasons), reasons)
        self.assertEqual(m["spot_measures"], 8)

    def test_moderate_irregularity_is_risky_not_skip(self):
        m = triage.analyze(xml_with_bars([4, 4, 3, 4, 4, 4, 4, 4, 4, 4, 5, 4]), LAYOUT)
        self.assertAlmostEqual(m["irregular_frac"], 2 / 12, places=2)
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "risky")

    def test_missed_meter_change_is_recognised(self):
        # eight bars of 3 quarters in a 4/4 score: a meter change Audiveris did not see
        m = triage.analyze(xml_with_bars([4, 4, 3, 3, 3, 3, 3, 3, 3, 3, 4, 4]), LAYOUT)
        self.assertEqual(m["meter_runs"][0][:2], [3, 10])
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "skip")

    def test_low_resolution_scan_is_skipped_even_if_the_output_looks_clean(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT)
        kind, reasons = triage.verdict({"kind": "scan", "min_dpi": 72}, m)
        self.assertEqual(kind, "skip")
        self.assertIn("72 dpi", reasons[0])

    def test_scan_is_risky_because_pitches_cannot_be_machine_checked(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT)
        kind, reasons = triage.verdict({"kind": "scan", "min_dpi": 300}, m)
        self.assertEqual(kind, "risky")
        self.assertTrue(any("by eye" in r for r in reasons))

    def test_fatal_log_lines_skip(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT, "java.lang.Exception: Error in reaching step PAGE")
        self.assertEqual(triage.verdict({"kind": "vector"}, m)[0], "skip")

    def test_extra_movement_is_flagged_not_called_a_layout_mismatch(self):
        m = triage.analyze(xml_with_bars([4] * 12), LAYOUT, extra_xml=[xml_with_bars([4] * 6)])
        kind, reasons = triage.verdict({"kind": "vector"}, m)
        self.assertEqual(kind, "risky")
        self.assertTrue(any("2 movements" in r for r in reasons), reasons)

    def test_page_spec_ranges(self):
        self.assertEqual(triage.page_spec([2, 3, 4, 6, 8, 9]), "2-4,6,8-9")
        self.assertEqual(triage.page_spec([5]), "5")


class ReviewTests(unittest.TestCase):
    def test_columns_merge_displaced_heads(self):
        self.assertEqual(review.columns([10, 14, 40, 70, 73], 8), 3)
        self.assertEqual(review.columns([], 8), 0)

    def test_spec_onsets_ignore_rests_and_rest_voices(self):
        self.assertEqual(review.spec_onsets({1: "C4/12 r/12 D4+F4/24", 2: "R"}), {0, 24})

    def test_rhythm_flags_catch_a_missing_note(self):
        sp = spec.read_lines("m1 V v1: C4/12 D4/12 E4/24\n")
        pos = {1: [("voc", ("p", 0), x, 3, 6.0) for x in (10, 30, 50, 70)]}
        flags = review.rhythm_flags(sp, ["V"], {"V": "voc"}, lambda n: n, 1, pos, lambda it: 4.0)
        self.assertIn(1, flags)
        pos[1].pop()
        self.assertEqual(review.rhythm_flags(sp, ["V"], {"V": "voc"}, lambda n: n, 1, pos, lambda it: 4.0), {})

    def test_tuplet_flags_compare_numerals(self):
        sp = spec.read_lines("m1 V v1: C4/4t D4/4t E4/4t F4/12 r/12\n")
        self.assertEqual(review.spec_tuplet_groups(sp, ["V"], 1), 1)
        self.assertEqual(review.tuplet_flags(sp, ["V"], lambda n: n, 1, {1: 1}), {})
        self.assertIn(1, review.tuplet_flags(sp, ["V"], lambda n: n, 1, {1: 0}))

    def test_merge_and_review_pack(self):
        self.assertEqual(review.merge({1: ["a"]}, {1: ["b"], 2: ["c"]}), {1: ["a", "b"], 2: ["c"]})
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.html"
            review.write_review(p, "T", {2: ["x < y"]}, lambda n: ["m2 V v1: C4/48"], lambda n: None)
            text = p.read_text()
            self.assertIn("Measure 2", text)
            self.assertIn("x &lt; y", text)


class BudgetTests(unittest.TestCase):
    def test_evaluate_limits(self):
        st = {"started": 0, "rounds": 0}
        self.assertEqual(budget.evaluate(st, 50, 3, now=10 * 60), (False, ""))
        self.assertTrue(budget.evaluate(st, 50, 3, now=21 * 60)[0])
        self.assertTrue(budget.evaluate({"started": 0, "rounds": 6}, 50, 3, now=60)[0])
        self.assertTrue(budget.evaluate(st, 40, 11, now=60)[0])       # 27% of measures overridden
        self.assertFalse(budget.evaluate(st, 40, 10, now=60)[0])      # exactly 25%
        self.assertFalse(budget.evaluate({"started": 0, "rounds": 6, "extra_rounds": 3}, 50, 3, now=60)[0])

    def test_park_keeps_work_and_lists_open_measures(self):
        with tempfile.TemporaryDirectory() as d:
            st = budget.start(d, now=0)
            st["flagged"] = {"7": ["rhythm: x"]}
            budget.park(d, st, "time budget used", now=50 * 60)
            self.assertEqual(budget.load(d)["state"], "parked")
            self.assertIn("m7: rhythm: x", (Path(d) / "PARKED.md").read_text())
            budget.resume(d, budget.load(d), 30, 3)
            self.assertEqual(budget.load(d)["state"], "active")
            self.assertFalse((Path(d) / "PARKED.md").exists())

    def test_work_clock_ignores_idle_hours(self):
        with tempfile.TemporaryDirectory() as d:
            st = budget.start(d, now=0)
            for t in (60, 120):                                  # two commands a minute apart: 2 min of work
                st = budget.touch(d, st, now=t)
            self.assertAlmostEqual(budget.minutes_used(st, now=120), 2.0)
            st = budget.touch(d, st, now=120 + 18 * 3600)        # back after 18 hours: counts as the cap, not 1080 min
            self.assertAlmostEqual(st["work_s"] / 60, 2.0 + budget.IDLE_CAP / 60)
            self.assertFalse(budget.evaluate(st, 50, 0, now=st["last_touch"])[0])

    def test_old_status_restarts_clock_at_first_touch(self):
        with tempfile.TemporaryDirectory() as d:
            st = {"state": "active", "started": 0, "rounds": 0}      # written before work_s existed, long ago
            self.assertTrue(budget.evaluate(st, 50, 0, now=1076 * 60)[0])
            st = budget.touch(d, st, now=1076 * 60)
            self.assertEqual(budget.minutes_used(st, now=1076 * 60), 0.0)
            self.assertFalse(budget.evaluate(st, 50, 0, now=1076 * 60)[0])

    def test_count_override_measures(self):
        self.assertEqual(budget.count_override_measures("# c\nm3 V v1: C4/48\nm3 V v2: DELETE\nm9 V v1: R\n"), 2)


SHEET = """<?xml version="1.0"?><sheet><picture width="1000" height="1000"/>
<system id="1">
  <stack id="0" left="100" right="300" special="PICKUP"/>
  <stack id="1" left="300" right="500" repeat="LEFT"/>
  <stack id="2" left="500" right="700" repeat="RIGHT"/>
  <stack id="3" left="700" right="900"/>
  <sig><inters>
    <clef shape="G_CLEF" kind="TREBLE" staff="1"><bounds x="110" y="0" w="20" h="50"/></clef>
    <key fifths="-1" staff="1"><bounds x="140" y="0" w="10" h="30"/></key>
    <time-pair time-rational="2/4" staff="1"><bounds x="170" y="0" w="20" h="50"/></time-pair>
    <head><bounds x="220" y="0" w="10" h="10"/></head><head><bounds x="320" y="0" w="10" h="10"/></head>
    <head><bounds x="520" y="0" w="10" h="10"/></head><head><bounds x="720" y="0" w="10" h="10"/></head>
    <time-pair time-rational="3/4" staff="1"><bounds x="850" y="0" w="20" h="50"/></time-pair>
    <ending shape="ENDING_WRL"><bounds x="500" y="0" w="200" h="60"/><left-leg/><right-leg/></ending>
    <ending shape="ENDING"><bounds x="700" y="0" w="200" h="60"/><left-leg/></ending>
    <ending shape="ENDING"><bounds x="100" y="0" w="500" h="3"/></ending>
  </inters></sig>
</system></sheet>"""


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        (Path(self.d.name) / "sheet#1").mkdir()
        (Path(self.d.name) / "sheet#1" / "sheet#1.xml").write_text(SHEET)
        self.layout = [{"page": 1, "width_ratio": 1, "systems": [{"stacks": [(100, 300), (300, 500), (500, 700), (700, 900)], "first_stack": 1}]}]

    def tearDown(self):
        self.d.cleanup()

    def test_features_read_pickup_repeats_endings_and_changes(self):
        per, events, _ = structure.features(self.d.name, self.layout)
        self.assertTrue(per[1]["pickup"])
        self.assertEqual(per[2]["repeat"], "LEFT")
        self.assertEqual(per[3]["repeat"], "RIGHT")
        self.assertEqual((per[3]["ending_start"], per[3]["ending_stop"]), (1, (1, "stop")))
        self.assertEqual(per[4]["ending_stop"], (2, "discontinue"))      # the legless line is not an ending
        times = [(e["stack"], e["value"]) for e in events if e["kind"] == "time"]
        self.assertEqual(times, [(1, (2, 4)), (5, (3, 4))])              # shown after the last note of stack 4: applies from the next bar

    def test_to_project_converts_to_score_numbers_and_applies_safely(self):
        per, events, _ = structure.features(self.d.name, self.layout)
        project = {"skip_stacks": [], "staves": [{"key": "VOICE", "clef": "G"}]}
        prop = structure.to_project(per, events, project, structure.staff_resolver(project))
        self.assertEqual(prop["pickups"], [1])
        self.assertEqual(prop["barlines"]["3"]["right"], {"style": "light-heavy", "repeat": "backward", "ending": [1, "stop"]})
        self.assertEqual(prop["time"], [[1, [2, 4]], [5, [3, 4]]])
        structure.apply(project, prop)
        self.assertEqual(project["pickups"], [1])
        self.assertNotIn("time", project)                                 # meter reads are reported, not applied
        self.assertIn("no second ending", " ".join(structure.to_project({**per, 3: {"ending_stop": (1, "stop")}, 4: {}}, [], project)["notes"]))

    def test_phantom_stack_shifts_score_numbers(self):
        prop = structure.to_project({1: {}, 2: {}, 3: {"repeat": "RIGHT"}}, [], {"skip_stacks": [2], "staves": []})
        self.assertIn("2", prop["barlines"])


class LyricProofTests(unittest.TestCase):
    SP = "m1 V v1: C4/24:Silver-|Si D4/24:-ver C4/24:bells D4/24:ring\nm2 V v1: C4/24:i E4/24:ring-_ F4/24:-ing\n"

    def seqs(self, text_=None):
        sp = spec.read_lines(text_ or self.SP)
        return sp, lyrics.sequences(sp, ["V"], 2)

    def test_split_and_join_keep_markers(self):
        self.assertEqual(lyrics.split_syllable("-ver-_")[:4], (True, "ver", True, True))
        self.assertEqual(lyrics.join_syllable(True, "ver,", False, False), "-ver,")

    def test_rule_flags_catch_case_and_punctuation_faults(self):
        sp, seqs = self.seqs("m1 V v1: C4/24:Go. D4/24:home C4/24:i E4/24:sILver F4/24:a,b G4/24:x,,\nm2 V v1: R\n")
        msgs = " | ".join(m for _, m in lyrics.rule_flags(seqs[("V", 1)]))
        self.assertIn("lower case after", msgs)
        self.assertIn("pronoun I", msgs)
        self.assertIn("capital inside", msgs)
        self.assertIn("punctuation inside", msgs)
        self.assertIn("doubled punctuation", msgs)
        sp2, seqs2 = self.seqs("m1 V v1: C4/24:I\u2018m\nm2 V v1: R\n")
        self.assertIn("opening quote", lyrics.rule_flags(seqs2[("V", 1)])[0][1])

    def test_clean_lyrics_raise_no_flags(self):
        sp, seqs = self.seqs("m1 V v1: C4/24:I D4/24:hear- C4/24:-ing E4/24:\"Bells,\" F4/24:don't G4/24:go.\nm2 V v1: R\n")
        self.assertEqual(lyrics.rule_flags(seqs[("V", 1)]), [])

    def test_text_layer_supplies_exact_case_and_punctuation(self):
        sp, seqs = self.seqs("m1 V v1: C4/24:Sil- D4/24:-ver C4/24:bells D4/24:ring\nm2 V v1: C4/24:i E4/24:ring F4/24:Home\n")
        printed = {1: [["Sil-", "ver", "Bells,", "ring,", "I", "ring", "home."]]}
        fixes, notes = lyrics.text_layer_fixes(seqs, lambda n: 1, printed)
        self.assertEqual(notes, [])
        self.assertEqual([(f[0], f[3], f[4]) for f in fixes], [(1, 3, "Bells,"), (1, 4, "ring,"), (2, 1, "I"), (2, 3, "home.")])

    def test_text_layer_reports_lines_whose_letters_differ(self):
        sp, seqs = self.seqs("m1 V v1: C4/24:Sil- D4/24:-ver C4/24:hells D4/24:ring\nm2 V v1: R\n")
        fixes, notes = lyrics.text_layer_fixes(seqs, lambda n: 1, {1: [["Sil-", "ver", "Bells", "ring"]]})
        self.assertEqual(fixes, [])
        self.assertIn("letters differ", notes[0])

    def test_pdf_stream_glues_hyphenated_words(self):
        self.assertEqual(lyrics.pdf_stream(["Sil-", "ver", "Bells,", "ring-", "-ing"]), "Silver Bells, ringing")
        self.assertEqual(lyrics.pdf_stream(["I'm", "dream", "-", "ing", "ev", "-", "'ry", "dream-ing"]), "I'm dreaming ev'ry dreaming")
        self.assertEqual(lyrics.pdf_stream(["I'm", "dream", "-", "ing", "ev", "-", "'ry", "dream-ing"]), "I'm dreaming ev'ry dreaming")

    def test_fixes_survive_in_the_spec_and_keep_hyphens(self):
        sp, _ = self.seqs("m1 V v1: C4/24:Sil- D4/24:-ver C4/24:bells D4/24:ring\nm2 V v1: R\n")
        problems = lyrics.apply_fixes(sp, ["V"], 2, "m1 L1 n2: ver,\nm1 L1 n3: Bells\n")
        self.assertEqual(problems, [])
        self.assertEqual(sp[(1, "V")][1], "C4/24:Sil- D4/24:-ver, C4/24:Bells D4/24:ring")

    def test_whole_measure_fix_and_bad_fixes_are_reported(self):
        sp, _ = self.seqs("m1 V v1: C4/24:Sil- D4/24:-ver C4/24:bells D4/24:ring\nm2 V v1: R\n")
        self.assertEqual(lyrics.apply_fixes(sp, ["V"], 2, "m1 L1: Sil- ver Bells, ring."), [])
        self.assertEqual(sp[(1, "V")][1], "C4/24:Sil- D4/24:-ver C4/24:Bells, D4/24:ring.")
        bad = lyrics.apply_fixes(sp, ["V"], 2, "m1 L1: too few\nm1 L1 n9: x\nm2 L1 n1: x")
        self.assertEqual(len(bad), 3)

    def test_second_verse_and_two_staves(self):
        sp = spec.read_lines("m1 T v1: C4/24:a|b D4/24:c|d\nm1 B v1: C3/24:a|b D3/24:c|d\n")
        self.assertEqual(sorted(lyrics.sequences(sp, ["T", "B"], 1)), [("B", 1), ("B", 2), ("T", 1), ("T", 2)])
        problems = lyrics.apply_fixes(sp, ["T", "B"], 1, "m1 L2 n1: B\nm1 T L2 n2: D\n")
        self.assertEqual(len(problems), 1)                          # the first line is ambiguous: two staves sing verse 2
        self.assertEqual(sp[(1, "T")][1], "C4/24:a|b D4/24:c|D")

    def test_parse_fixes_rejects_garbage(self):
        with self.assertRaises(ValueError):
            lyrics.parse_fixes("m1 something odd")


class TextTests(unittest.TestCase):
    def test_is_chord(self):
        for c in ("Am", "Bb7", "Ebmaj7", "Em7b5", "C/E", "F#m7b5"):
            self.assertTrue(text.is_chord(c), c)
        for c in ("The", "I", "Moderately", "Rizzo:"):
            self.assertFalse(text.is_chord(c), c)

    def test_lyric_syntax_from_musicxml(self):
        xml = ET.fromstring("<note><lyric number='1'><syllabic>begin</syllabic><text>neigh</text></lyric>"
                            "<lyric number='2'><syllabic>single</syllabic><text>\ufb02irt</text></lyric></note>")
        self.assertEqual(spec._lyric_of(xml), "neigh-|flirt")

    def test_override_keeps_lyrics_when_note_count_matches(self):
        sp = spec.read_lines("m1 V v1: C4/24:la D4/24:-la\nm2 V v1: C4/48:x\n")
        lost = []
        spec.apply_overrides(sp, "m1 V v1: E4/24 F4/24\nm2 V v1: C4/24 D4/24\n", lost)
        self.assertEqual(sp[(1, "V")][1], "E4/24:la F4/24:-la")
        self.assertEqual(lost, [(2, "V", 1)])                       # note count changed: the lyric is reported, not guessed

    def test_verse_text_glues_syllables(self):
        self.assertEqual(text.verse_text(["I", "neigh-", "-bor-", "-hood", "thinks"]), "I neighborhood thinks")

    def test_chord_marks_and_gaps(self):
        project = {"skip_stacks": [2], "staves": [{"key": "VOICE"}], "marks": [{"m": 1, "kind": "words", "text": "Slow"}]}
        marks = text.chord_marks([(1, 0, "Am"), (3, 12, "D7"), (9, 0, "C")], project)
        self.assertEqual([(m["m"], m.get("offset", 0), m["text"]) for m in marks if m["kind"] == "chord"], [(1, 0, "Am"), (2, 12, "D7"), (8, 0, "C")])
        self.assertEqual(text.chord_gaps(marks + [{"m": 3, "kind": "chord"}], 9), [(4, 7)])

    def test_chords_from_sheet_positions_them_on_the_beat(self):
        sheet = ("<sheet><picture width='1000' height='1000'/><system id='1'>"
                 "<stack id='0' left='100' right='500'><slot id='1' x-offset='20' time-offset='0'/><slot id='2' x-offset='200' time-offset='1/4'/></stack>"
                 "<sig><inters><chord-name value='Dm7'><bounds x='305' y='0' w='30' h='10'/></chord-name>"
                 "<chord-name value='Hello'><bounds x='150' y='0' w='30' h='10'/></chord-name></inters></sig></system></sheet>")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sheet#1").mkdir()
            (Path(d) / "sheet#1" / "sheet#1.xml").write_text(sheet)
            layout = [{"page": 1, "systems": [{"first_stack": 1}]}]
            self.assertEqual(text.chords_from_sheet(d, layout, 12), ([(1, 12, "Dm7")], ["Hello"]))

class MovementMergeTests(unittest.TestCase):
    """Audiveris splits a coda (a system with no time signature) into its own score, and the plain export writes both to the same
    file name so only the last survived: I'll Make Love To You lost 38 of its 49 measures this way."""

    @staticmethod
    def _movement(numbers, pid="P1", divisions=4):
        ms = "".join(f'<measure number="{n}"><note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration></note></measure>' for n in numbers)
        return f'<score-partwise><part-list/><part id="{pid}"><attributes><divisions>{divisions}</divisions></attributes>{ms}</part></score-partwise>'

    def test_split_scores_counts_scores_in_the_log(self):
        self.assertEqual(omr.split_scores("x\nCreated scores: [{Score null}, {Score null}]\ny"), 2)
        self.assertEqual(omr.split_scores("Created scores: [{Score 1}]"), 1)
        self.assertEqual(omr.split_scores("no such line"), 1)

    def test_merge_appends_and_renumbers_in_order(self):
        root = ET.fromstring(omr.merge_movements([self._movement([0, 1, 2]), self._movement([1, 2, 3])]))
        nums = [m.get("number") for m in root.find("part").findall("measure")]
        self.assertEqual(nums, ["0", "1", "2", "3", "4", "5"])           # pickup 0 stays, the coda continues after measure 2

    def test_merge_three_movements(self):
        root = ET.fromstring(omr.merge_movements([self._movement([1, 2]), self._movement([1]), self._movement([1, 2])]))
        self.assertEqual(len(root.find("part").findall("measure")), 5)

    def test_merge_matches_parts_by_id(self):
        two = lambda pid_order, nums: ("<score-partwise><part-list/>" + "".join(
            f'<part id="{p}"><attributes><divisions>4</divisions></attributes>' + "".join(f'<measure number="{n}"/>' for n in nums) + "</part>" for p in pid_order) + "</score-partwise>")
        root = ET.fromstring(omr.merge_movements([two(["P1", "P2"], [1, 2]), two(["P2", "P1"], [1])]))
        self.assertEqual([len(p.findall("measure")) for p in root.findall("part")], [3, 3])

    def test_merge_refuses_mismatched_movements(self):
        with self.assertRaises(ValueError):
            omr.merge_movements([self._movement([1]), self._movement([1], divisions=8)])
        with self.assertRaises(ValueError):
            omr.merge_movements([self._movement([1]), self._movement([1], pid="P2")])


if __name__ == "__main__":
    unittest.main()


class PartialTests(unittest.TestCase):
    def test_kinds_and_reasons(self):
        from scorekit import partial
        self.assertEqual(partial.kind_of("pitch (PDF glyphs): m3 x"), "pitch")
        self.assertEqual(partial.kind_of("voc: 2 note onset(s) in the score, 6 note-head column(s) on the page"), "rhythm")
        self.assertEqual(partial.reason_of(["lyrics: 4 letters", "pitch (PDF glyphs): x"]), "pitch unclear vs the PDF")
        self.assertEqual(partial.reason_of(["lyrics: 4 letters"]), "")

    def test_choose_skips_only_note_problems_not_text_problems(self):
        from scorekit import partial
        flags = {2: ["lyrics: a"], 3: ["structure: m3 short bar"], 5: ["chords: x", "tuplets: 1 triplet group(s)"]}
        self.assertEqual(sorted(partial.choose(flags)), [3, 5])
        self.assertEqual(sorted(partial.choose(flags, kinds=("structure",))), [3])
        self.assertEqual(partial.choose({}, whole_reason="no OMR", nmeas=3), {1: "no OMR", 2: "no OMR", 3: "no OMR"})

    def test_ranges_and_runs(self):
        from scorekit import partial
        self.assertEqual(partial.parse_ranges("1-3, 7"), [1, 2, 3, 7])
        self.assertEqual(partial.runs({1: "a", 2: "b", 3: "a", 5: "a"}), [(1, 3, "a; b"), (5, 5, "a")])
        self.assertEqual(partial.label(5, 5, "x"), "SKIPPED m.5: x")
        self.assertEqual(partial.label(1, 21, "x"), "SKIPPED mm. 1–21: x")
        self.assertNotIn("/Users", partial.short("exported nothing; see /Users/x/audiveris.log"))

    def test_apply_blanks_whole_measures_drops_marks_and_adds_red_note(self):
        from scorekit import partial
        sp = spec.read_lines("m1 A v1: C4/12\\nm1 B v1: C3/12\\nm2 A v1: D4/12\\nm2 B v1: D3/12".replace("\\n", "\n"))
        project = {"skipped": {"1": "pitch unclear vs the PDF"}, "marks": [{"m": 1, "staff": "A", "kind": "chord", "text": "C"},
                                                                        {"m": 2, "staff": "A", "kind": "chord", "text": "D"}]}
        marks = partial.apply(project, sp, ["A", "B"])
        self.assertEqual(sp[(1, "A")], {1: "R"})
        self.assertEqual(sp[(1, "B")], {1: "R"})
        self.assertEqual(sp[(2, "A")], {1: "D4/12"})
        self.assertEqual([mk["text"] for mk in marks if mk["kind"] == "chord"], ["D"])
        note = [mk for mk in marks if mk["kind"] == "words"][0]
        self.assertEqual((note["m"], note["staff"], note["color"]), (1, "A", "#FF0000"))
        self.assertIn("SKIPPED m.1", note["text"])

    def test_red_words_reach_the_musicxml(self):
        from scorekit import partial
        project = {"title": "t", "U": 12, "nmeas": 1, "parts": [{"id": "P", "name": "P"}], "staves": [{"key": "A", "part": "P", "clef": "G"}],
                   "time": [[1, [4, 4]]], "key": [[1, 0]], "marks": [{"m": 1, "staff": "A", "kind": "words", "text": "SKIPPED m.1: x", "color": "#FF0000"}]}
        xml = ET.tostring(builder.build(project, {(1, "A"): {1: "R"}}).getroot(), encoding="unicode")
        self.assertIn('color="#FF0000"', xml)

    def test_report_counts_kept_and_skipped(self):
        from scorekit import partial
        text = partial.report("T", 10, {3: "x", 4: "x"}, "Why partial: budget.")
        self.assertIn("8 of 10 measures", text)
        self.assertIn("mm. 3–4: x", text)


class QuartetTests(unittest.TestCase):
    def parts(self, n):
        return [{"id": f"P{i}", "name": "Voice", "abbr": "V", "program": 54} for i in range(n)]

    def test_default_is_smooth_sax_and_names_resolve(self):
        from scorekit import quartets
        self.assertEqual(quartets.resolve(None), "sax")
        self.assertEqual(quartets.resolve("Smooth Sax Choir"), "sax")
        self.assertEqual(quartets.resolve("velvet"), "brass")
        self.assertEqual(quartets.resolve("Chamber String & Reed Choir"), "chamber")
        with self.assertRaises(ValueError):
            quartets.resolve("kazoo")

    def test_four_staves_get_generic_labels_and_one_sound_each(self):
        from scorekit import quartets
        ps = quartets.assign(self.parts(4), ["P0", "P1", "P2", "P3"])
        self.assertEqual([p["name"] for p in ps], ["T1", "T2", "B1", "B2"])
        self.assertEqual([p["instrument"] for p in ps], ["Alto Sax", "Tenor Sax", "Tenor Sax", "Bari Sax"])
        self.assertEqual([p["program"] for p in ps], [66, 67, 67, 68])

    def test_two_staves_are_t1_t2_and_b1_b2_and_other_counts_stay_voice(self):
        from scorekit import quartets
        ps = quartets.assign(self.parts(2), ["P0", "P1"], "chamber")
        self.assertEqual([p["name"] for p in ps], ["T1/T2", "B1/B2"])
        self.assertEqual([(p["instrument"], p["program"]) for p in ps], [("Viola", 42), ("Violoncello", 43)])
        self.assertEqual(quartets.assign(self.parts(3), ["P0", "P1", "P2"]), self.parts(3))

    def test_part_name_shows_the_label_and_instrument_name_carries_the_sound(self):
        from scorekit import quartets
        project = {"title": "t", "U": 12, "nmeas": 1, "staves": [{"key": "A", "part": "P0", "clef": "G"}], "time": [[1, [4, 4]]], "key": [[1, 0]],
                   "parts": quartets.assign(self.parts(2), ["P0", "P1"])[:1]}
        xml = ET.tostring(builder.build(project, {(1, "A"): {1: "R"}}).getroot(), encoding="unicode")
        self.assertIn("<part-name>T1/T2</part-name>", xml)
        self.assertIn("<instrument-name>Alto Sax</instrument-name>", xml)
        self.assertNotIn("<transpose", xml)

    def test_standard_style_hides_empty_staves_and_makes_multimeasure_rests_from_two(self):
        from scorekit import render
        self.assertIn("<hideEmptyStaves>1</hideEmptyStaves>", render.DEFAULT_STYLE)
        self.assertIn("<createMultiMeasureRests>1</createMultiMeasureRests>", render.DEFAULT_STYLE)
        self.assertIn("<minEmptyMeasures>2</minEmptyMeasures>", render.DEFAULT_STYLE)


class UnbuildableTests(unittest.TestCase):
    def test_off_grid_duration_and_short_bar_are_found_per_measure(self):
        import tempfile, json
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import p2m, paths
        with tempfile.TemporaryDirectory() as d:
            paths.PDF_TO_MUSESCORE = Path(d)
            w = Path(d) / "x"
            w.mkdir()
            (w / "project.json").write_text(json.dumps({"U": 12, "time": [[1, [4, 4]]]}), encoding="utf-8")
            (w / "overrides.txt").write_text("", encoding="utf-8")
            (w / "spec_auto.txt").write_text("m1 A v1: C4/48\nm2 A v1: C4/4 r/44\nm3 A v1: C4/24\nm4 A v1: R\n", encoding="utf-8")
            bad = p2m.unbuildable_measures("x")
        self.assertEqual(sorted(bad), [2, 3])


class PartialMinimumTests(unittest.TestCase):
    def test_below_forty_percent_kept_is_too_small(self):
        from scorekit import partial
        self.assertFalse(partial.too_small(10, {n: "x" for n in range(1, 7)}))     # 4 of 10 kept: exactly 40%
        self.assertTrue(partial.too_small(10, {n: "x" for n in range(1, 8)}))      # 3 of 10 kept
        self.assertTrue(partial.too_small(0, {}))
        self.assertIn("no score written", partial.report_too_small("T", 10, {n: "x" for n in range(1, 8)}))
