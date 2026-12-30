"""Partial output (ADR 0012): when a score is too hard or hits its budget, write what could be read and blank the rest.

A measure is either kept whole or skipped whole: if any note, rest, tie or tuplet in it is unclear, every staff of that measure
becomes a measure rest, its lyrics and marks are dropped, and a red text on the score says where the skip starts, how far it
runs and why. `project["skipped"]` = {"22": "pitch unclear vs PDF", ...} keyed by scored measure number.
"""
import re

RED = "#FF0000"
MIN_KEPT = 0.40      # a partial score is only written when at least this share of its measures was read
# what makes a measure unclear enough to skip; lyrics/chords flags only mean the text is unverified, not the notes
KINDS = ("structure", "pitch", "rhythm", "tuplets")
TEXT_KINDS = ("lyrics", "chords")


def kind_of(msg):
    """Category of a check message: structure / pitch / tuplets / lyrics / chords, else rhythm."""
    for k in ("structure", "pitch", "tuplets", "lyrics", "chords"):
        if msg.startswith(k):
            return k
    return "rhythm"


WORDS = {"structure": "bar length or ties wrong", "pitch": "pitch unclear vs the PDF", "rhythm": "rhythm unclear vs the PDF",
         "tuplets": "triplets unclear"}


def reason_of(msgs, kinds=KINDS):
    """Short reason for a measure from its check messages (only the kinds that cause a skip)."""
    seen = []
    for m in msgs:
        k = kind_of(m)
        if k in kinds and WORDS[k] not in seen:
            seen.append(WORDS[k])
    return "; ".join(seen)


def choose(flags, kinds=KINDS, whole_reason=None, nmeas=None):
    """{measure: reason} for flagged measures whose messages include a skipping kind. With whole_reason, every measure 1..nmeas."""
    if whole_reason is not None:
        return {n: whole_reason for n in range(1, nmeas + 1)}
    out = {}
    for n, msgs in flags.items():
        r = reason_of(msgs, kinds)
        if r:
            out[int(n)] = r
    return out


def parse_ranges(text):
    """'1-21,25,30-31' -> [1..21, 25, 30, 31]."""
    out = []
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


def runs(skipped):
    """[(first, last, reason)] of consecutive skipped measures; a run's reason lists each distinct reason once, in order."""
    out = []
    for n in sorted(int(k) for k in skipped):
        r = skipped[n] if n in skipped else skipped[str(n)]
        if out and out[-1][1] == n - 1:
            first, _, reasons = out[-1]
            out[-1] = (first, n, reasons + [x for x in r.split("; ") if x not in reasons])
        else:
            out.append((n, n, r.split("; ")))
    return [(a, b, "; ".join(rs)) for a, b, rs in out]


def short(reason, limit=110):
    """Reason text for the score: drop file paths ('; see /...') and cap the length."""
    reason = re.split(r";? see /", reason)[0].strip()
    return reason if len(reason) <= limit else reason[:limit - 1].rstrip() + "\u2026"


def label(first, last, reason):
    reason = short(reason)
    span = f"m.{first}" if first == last else f"mm. {first}–{last}"
    return f"SKIPPED {span}: {reason}"


def is_partial(musicxml_text):
    """True when the MusicXML carries a skipped-measures note, so it is not the whole score."""
    return re.search(r">SKIPPED (?:m\.|mm\. )\d", musicxml_text) is not None


def apply(project, sp, staves):
    """Blank every skipped measure in the spec (all staves, whole-measure rest) and return the project's marks without
    those measures' marks plus one red annotation per skipped run (on the top staff, first measure of the run)."""
    skipped = {int(k): v for k, v in project.get("skipped", {}).items()}
    for n in skipped:
        for st in staves:
            sp[(n, st)] = {1: "R"}
    marks = [mk for mk in project.get("marks", []) if mk.get("m") not in skipped]
    for first, last, reason in runs(skipped):
        marks.append({"m": first, "staff": staves[0], "kind": "words", "text": label(first, last, reason),
                      "color": RED, "bold": True, "placement": "above"})
    return marks


def too_small(nmeas, skipped):
    """True when fewer than MIN_KEPT of the measures would be kept: not worth writing as a score."""
    return nmeas <= 0 or (nmeas - len(skipped)) / nmeas < MIN_KEPT


def report_too_small(title, nmeas, skipped, context=""):
    """Markdown for a conversion that fell below the minimum: no score was written; says why and what to try."""
    kept = nmeas - len(skipped)
    lines = [f"# {title}: no score written", ""]
    if context:
        lines += [context, ""]
    lines += [f"Only {kept} of {nmeas} measures ({kept / max(nmeas, 1):.0%}) could be read reliably, below the {MIN_KEPT:.0%} minimum for a partial score, "
              "so nothing was written. The work folder is kept.", "",
              "Options: a cleaner PDF or rescan; `p2m.py partial NAME --kinds structure,pitch` to stop rhythm flags from skipping measures; "
              "correct measures in overrides.txt and run `partial` again; or transcribe it in MuseScore.", ""]
    if skipped:
        lines += ["## What was unclear", ""]
        for first, last, reason in runs(skipped):
            lines.append(f"- {label(first, last, reason)[len('SKIPPED '):]}")
        lines.append("")
    return "\n".join(lines)


def report(title, nmeas, skipped, context="", unverified_text=None):
    """Markdown change log for a partial score."""
    skipped = {int(k): v for k, v in skipped.items()}
    kept = nmeas - len(skipped)
    lines = [f"# {title}: partial conversion", ""]
    if context:
        lines += [context, ""]
    lines += [f"{kept} of {nmeas} measures were read and are in the score; {len(skipped)} were skipped whole "
              "(a measure is skipped entirely if any note, rest, tie or tuplet in it was unclear). "
              "Skipped measures are measure rests with a red note above the staff saying where the skip starts and why.", ""]
    if skipped:
        lines += ["## Skipped", ""]
        for first, last, reason in runs(skipped):
            lines.append(f"- {label(first, last, reason)[len('SKIPPED '):]}")
        lines.append("")
    if unverified_text:
        lines += ["## Lyrics / chords not verified", "",
                  "Measures kept, but the lyric or chord text there differs from the PDF's text layer: " + ", ".join(f"m{n}" for n in sorted(unverified_text)), ""]
    lines += ["Measure numbers are the converter's own count of bars (a multi-measure rest counts as one bar), which can differ from "
              "the printed numbers.", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- skeleton: nothing usable came out of Audiveris
def _staves(page):
    ys = sorted({round(l["top"], 2) for l in page.lines if abs(l["top"] - l["bottom"]) < 0.1 and l["x1"] - l["x0"] > 100})
    out, cur = [], ys[:1]
    for y in ys[1:]:
        if y - cur[-1] < 7:
            cur.append(y)
        else:
            if len(cur) == 5:
                out.append(cur)
            cur = [y]
    if len(cur) == 5:
        out.append(cur)
    return out


def pdf_skeleton(pdf_path, pages, prof=None):
    """Read just the layout of a vector PDF: staves per system, measures per system, meter, clefs, title. Returns a dict with
    nmeas, staves_per_system, clefs, time, title and notes (what was guessed). Raises ValueError if the PDF has no vector staves."""
    import pdfplumber
    nums = []
    for part in str(pages).split(","):
        a, _, b = part.partition("-")
        nums.extend(range(int(a), int(b or a) + 1))
    systems = []          # (page index, [staff y lists], barline count, printed first number or None)
    title, notes, clefs, meter = None, [], [], None
    with pdfplumber.open(pdf_path) as pdf:
        for pn in nums:
            pg = pdf.pages[pn - 1]
            sts = _staves(pg)
            if not sts:
                raise ValueError("no vector staff lines on page %d" % pn)
            if title is None and pn == nums[0]:
                words = pg.extract_words(extra_attrs=["size"])
                if words:
                    big = max(w["size"] for w in words)
                    title = " ".join(w["text"] for w in words if w["size"] > big - 0.5) or None
            # a system = staves joined by a vertical line at the staff's left end (staff lines may start further right on page 1)
            lx = {round(l["top"], 2): l["x0"] for l in pg.lines if abs(l["top"] - l["bottom"]) < 0.1 and l["x1"] - l["x0"] > 100}
            vlines = [l for l in pg.lines if abs(l["x0"] - l["x1"]) < 0.1 and l["bottom"] - l["top"] > 15]
            groups = []
            for st in sts:
                sl = lx.get(round(st[0], 2), min(lx.values()))
                joined = [v for v in vlines if abs(v["x0"] - sl) < 3 and v["top"] - 1 <= st[0] and v["bottom"] + 1 >= st[4]]
                for g in groups:
                    if any(v["top"] - 1 <= g[0][0] and v["bottom"] + 1 >= st[4] for v in joined):
                        g.append(st)
                        break
                else:
                    groups.append([st])
            for g in groups:
                top = g[0]
                left = lx.get(round(top[0], 2), min(lx.values()))
                xs = sorted({round(l["x0"], 1) for l in pg.lines if abs(l["x0"] - l["x1"]) < 0.1 and abs(l["top"] - top[0]) < 1
                             and abs(l["bottom"] - top[4]) < 1 and l["x0"] > left + 3})
                bars = []
                for x in xs:
                    if not bars or x - bars[-1] > 8:
                        bars.append(x)
                first = None
                for w in pg.extract_words():
                    if w["text"].isdigit() and w["x0"] < left + 30 and top[0] - 26 < w["bottom"] <= top[0] + 2 and w["top"] > 30:
                        first = int(w["text"])
                systems.append((pn, g, len(bars), first))
                if prof and len(systems) == 1:
                    glyphs = [c for c in pg.chars if prof["font"] in c["fontname"] and c["x0"] < left + 70]
                    for st in g:
                        near = [c for c in glyphs if st[0] - 8 <= pg.height - c["matrix"][5] <= st[4] + 8]
                        cl = [c for c in near if c["text"] in (prof["clef_g"], prof["clef_f"]) and c["x0"] < left + 40]
                        clefs.append("F" if cl and cl[0]["text"] == prof["clef_f"] else "G")
                        digs = sorted((c for c in near if c["text"].isdigit()), key=lambda c: c["matrix"][5], reverse=True)
                        if len(digs) == 2 and meter is None:
                            meter = [int(digs[0]["text"]), int(digs[1]["text"])]
    counts = []
    for i, (pn, g, nb, first) in enumerate(systems):
        nxt = systems[i + 1][3] if i + 1 < len(systems) else None
        start = first if first is not None else (1 if i == 0 else None)
        counts.append((start, nb, nxt))
    total = 0
    for i, (start, nb, nxt) in enumerate(counts):
        if start is not None and nxt is not None:
            total += nxt - start
        else:
            total += nb
    spp = max(len(s[1]) for s in systems)
    notes.append("measure count from printed measure numbers and barlines; check it against the PDF")
    if meter is None:
        notes.append("meter not read: 4/4 assumed (give --time to set it)")
    return {"nmeas": total, "staves": spp, "title": title, "notes": notes, "clefs": clefs or ["G"] * spp, "time": meter}
