"""Lyric proofreading (ADR 0014): capitalization and punctuation of the lyrics as captured from the PDF.

Audiveris reads lyrics from the page image and gets letters right far more often than case and punctuation (a dropped comma, `I` read as
`l`, a capital lost or invented). Three layers, cheapest first:
- vector PDFs: the text layer is the ground truth. When a system's lyric line has the same letters as the score's, every syllable's exact
  text (case, punctuation) is taken from the PDF and written as an automatic fix (lyric_fixes_auto.txt); when the letters differ the two
  lines are shown side by side instead;
- every PDF: rule checks on the captured words (lower case after a sentence end, a stray lower-case `i`, capitals inside a word, junk
  characters, punctuation inside a word, doubled punctuation), reported per measure;
- every PDF: a proof sheet (lyrics_proof.html) with the PDF crop of each system above the captured lines, to be read by eye. For scans
  this is the check; it is not optional.
Fixes live in text files that survive every rebuild (syntax in `parse_fixes`), never in the MusicXML.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only (pdfplumber for vector PDFs)
"""
import difflib
import html
import re
from pathlib import Path

from scorekit import spec as specmod

FIX = re.compile(r"^m(\d+)(?: (\w+))? L(\d+)(?: n(\d+))?: (.*)$")
SENTENCE_END = ".!?"
OK_CHARS = re.compile(r"^[A-Za-z0-9'’,.!?;:\"“”‘()…—-]+$")


# ---------------------------------------------------------------- syllables
def split_syllable(raw):
    """Spec lyric text -> (lead_hyphen, core, trail_hyphen, ext, core_with_spaces). `-x-` mid-word, `x-` begins, `-x` ends, trailing `_` extends."""
    s = raw
    ext = s.endswith("_") and len(s) > 1
    if ext:
        s = s[:-1]
    lead = s.startswith("-") and len(s) > 1
    trail = s.endswith("-") and len(s) > 1
    core = s[1:] if lead else s
    core = core[:-1] if trail and core.endswith("-") else core
    return lead, core, trail, ext, core.replace("@", " ")


def join_syllable(lead, core, trail, ext):
    return ("-" if lead else "") + core.replace(" ", "@") + ("-" if trail else "") + ("_" if ext else "")


def letters(text):
    return re.sub(r"[^a-z]", "", text.lower())


def sequences(sp, staves, nmeas):
    """{(staff, verse): [(measure, index within the measure, syllable text, voice, token index, part index)]} in score order."""
    out = {}
    for n in range(1, nmeas + 1):
        for st in staves:
            seen = {}
            for v, txt in sorted(sp.get((n, st), {}).items()):
                toks = specmod.parse_tokens(txt)
                if toks == "R":
                    continue
                for ti, t in enumerate(toks):
                    if t.kind != "n" or not t.lyric:
                        continue
                    for k, part in enumerate(t.lyric.split("|"), 1):
                        if part and part != "_":
                            seen[k] = seen.get(k, 0) + 1
                            out.setdefault((st, k), []).append((n, seen[k], part, v, ti, k - 1))
    return out


def words_of(items):
    """Join a sequence's syllables into words: [(word text, first measure, [item indexes])]."""
    words, glue = [], False
    for i, (n, _, syl, *_rest) in enumerate(items):
        lead, core, trail, ext, shown = split_syllable(syl)
        if words and glue and lead:
            w = words[-1]
            words[-1] = (w[0] + shown, w[1], w[2] + [i])
        else:
            words.append((shown, n, [i]))
        glue = trail
    return words


# ---------------------------------------------------------------- rule checks
def rule_flags(items):
    """[(measure, message)] for the captured words of one sequence."""
    out = []
    words = words_of(items)
    prev = ""
    for text, n, _ in words:
        core = text.strip("\"'“”‘’()")
        first = next((c for c in core if c.isalpha()), "")
        if prev and prev[-1:] in SENTENCE_END and first and first.islower():
            out.append((n, f"{text!r} starts lower case after {prev!r}"))
        if re.fullmatch(r"[l1|i][,.!?;:]?", core):
            out.append((n, f"{text!r} alone: the pronoun I?"))
        if not OK_CHARS.match(text.replace(" ", "")):
            out.append((n, f"{text!r} has characters a lyric does not (OCR junk?)"))
        if re.search(r"[a-z][A-Z]", core) and not re.match(r"^(Mc|Mac)", core):
            out.append((n, f"{text!r} has a capital inside the word"))
        if re.search(r"[A-Za-z][,.!?;:][A-Za-z]", text):
            out.append((n, f"{text!r} has punctuation inside the word"))
        if re.search(r"[,.;:!?]{2,}", text.replace("...", "")):
            out.append((n, f"{text!r} has doubled punctuation"))
        if re.search("[A-Za-z]\u2018[A-Za-z]", text):
            out.append((n, f"{text!r} has an opening quote mark inside the word (apostrophe?)"))
        if re.search(r"\d", text):
            out.append((n, f"{text!r} has a digit"))
        prev = text
    return out


def capital_notes(items):
    """Capitalised words that do not follow a sentence end: line starts or a stray capital. Information for the proof sheet, not a flag."""
    words = words_of(items)
    out, prev = [], ""
    for k, (text, n, _) in enumerate(words):
        core = text.strip("\"'“”‘’()")
        if k and core[:1].isupper() and core != "I" and not core.startswith("I'") and prev[-1:] not in SENTENCE_END + ":":
            out.append((n, text))
        prev = text
    return out


def ending_note(items):
    words = words_of(items)
    if words and words[-1][0][-1:] not in SENTENCE_END + ",;:":
        return f"the last word {words[-1][0]!r} (m{words[-1][1]}) has no punctuation after it"
    return None


# ---------------------------------------------------------------- the PDF text layer (vector PDFs)
def pdf_lines(pdf_path, layout, piano=0, music_font=None):
    """{system first_stack: [line]} where a line is the raw lyric words of one printed lyric line, left to right.
    Bands are the 34 points under each vocal staff (as in text.pdf_text); lines inside a band are split by height (verses).
    Words set in the music font (`music_font`, a substring of its name) are note and clef glyphs, not lyrics, and are dropped."""
    import pdfplumber
    from scorekit import checks
    out = {}
    with pdfplumber.open(pdf_path) as pdf:
        for pg in layout:
            page = pdf.pages[pg["page"] - 1]
            k = pg["width_ratio"]
            staves = checks.staves_of_page(page)
            words = page.extract_words(keep_blank_chars=False, extra_attrs=["fontname"])
            if music_font:
                words = [w for w in words if music_font not in w["fontname"]]
            at = 0
            for sysm in pg["systems"]:
                mine = staves[at:at + sysm["staves"]]
                at += sysm["staves"]
                if not mine:
                    continue
                nvoc = max(0, len(mine) - piano)
                left, right = sysm["stacks"][0][0], sysm["stacks"][-1][1]
                for i, st in enumerate(mine[:nvoc]):
                    nxt = mine[i + 1][0] - 4 if i + 1 < len(mine) else st[-1] + 34
                    lo, hi = st[-1], min(st[-1] + 34, nxt)
                    band = [w for w in words if lo <= (w["top"] + w["bottom"]) / 2 <= hi and left <= (w["x0"] + w["x1"]) / 2 / k < right]
                    band.sort(key=lambda w: (w["top"] + w["bottom"]) / 2)
                    lines, last = [], None
                    for w in band:
                        cy = (w["top"] + w["bottom"]) / 2
                        if last is None or cy - last > 4:
                            lines.append([])
                        lines[-1].append(w)
                        last = cy
                    for ln in lines:
                        ln.sort(key=lambda w: w["x0"])
                        out.setdefault(sysm["first_stack"], []).append([w["text"] for w in ln])
    return out


DASHES = "-‐‑–—"


def pdf_stream(tokens):
    """Raw words -> one string: syllable hyphens removed and the syllables glued (a dash that is its own word, one at the start or end of
    a word, or one inside it, all join the neighbours), words separated by a space; extension underscores dropped."""
    out, glue = "", False
    for t in tokens:
        core = re.sub("[" + DASHES + "_]", "", t)
        if not core:
            glue = True if t and t[0] in DASHES else glue
            continue
        if out and not (glue or t[0] in DASHES):
            out += " "
        out += core
        glue = t[-1] in DASHES
    return out.replace("’", "'")


def align(shown, stream):
    """Cut `stream` into one slice per syllable of `shown` (display texts) by their letters; None where the letters disagree."""
    pos, out = 0, []
    for text in shown:
        want = letters(text)
        while pos < len(stream) and stream[pos] == " ":
            pos += 1
        start, got = pos, ""
        while pos < len(stream) and len(got) < len(want):
            c = stream[pos]
            if c.isalpha():
                if c.lower() != want[len(got)]:
                    return None
                got += c.lower()
            pos += 1
        if got != want:
            return None
        while pos < len(stream) and stream[pos] not in " " and not stream[pos].isalpha():
            pos += 1
        out.append(stream[start:pos])
    return out if letters(stream[pos:]) == "" else None


def text_layer_fixes(seqs, systems_of, pdf_by_system):
    """Compare each sequence with the printed lyric lines of its system.
    -> (fixes [(measure, staff, verse, idx, new text, old text)], notes [str]) where notes describe lines whose letters differ."""
    fixes, notes = [], []
    by_system = {}
    for (st, verse), items in seqs.items():
        for it in items:
            by_system.setdefault(systems_of(it[0]), {}).setdefault((st, verse), []).append(it)
    for sysid, group in sorted(by_system.items(), key=lambda kv: (kv[0] is None, kv[0])):
        lines = [(pdf_stream(l), l) for l in pdf_by_system.get(sysid, [])]
        used = set()
        for (st, verse), items in sorted(group.items()):
            shown = [split_syllable(it[2])[4] for it in items]
            want = letters("".join(shown))
            pick = next((i for i, (s, _) in enumerate(lines) if i not in used and letters(s) == want), None)
            if pick is None:
                free = [(difflib.SequenceMatcher(None, want, letters(s)).ratio(), i) for i, (s, _) in enumerate(lines) if i not in used]
                best = max(free, default=(0, None))
                if best[0] >= 0.5:
                    used.add(best[1])
                    notes.append(f"{st} verse {verse}, m{items[0][0]}-m{items[-1][0]}: letters differ from the PDF text layer\n"
                                 f"    score: {' '.join(shown)}\n    PDF:   {lines[best[1]][0]}")
                else:
                    notes.append(f"{st} verse {verse}, m{items[0][0]}-m{items[-1][0]}: no printed lyric line with these letters in the PDF text layer")
                continue
            used.add(pick)
            cuts = align(shown, lines[pick][0])
            if cuts is None:
                continue
            for it, cut, old in zip(items, cuts, shown):
                if cut != old:
                    fixes.append((it[0], st, verse, it[1], cut.replace(" ", "@"), old))
    return fixes, notes


# ---------------------------------------------------------------- fix files
def format_fixes(fixes, header):
    lines = [header]
    for n, st, verse, idx, new, _old in sorted(fixes, key=lambda f: (f[0], f[1], f[2], f[3])):
        lines.append(f"m{n} {st} L{verse} n{idx}: {new}")
    return "\n".join(lines) + "\n"


def parse_fixes(text):
    """Lines `m12 L1 n2: Bells,` (one syllable), `m12 L1: Sil- ver Bells,` (the whole measure) and, when more than one staff sings
    in that measure, `m12 T1 L1 n2: Bells,`. Returns [(measure, staff|None, verse, index|None, text)]. # starts a comment."""
    out = []
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            continue
        m = FIX.match(ln)
        if not m:
            raise ValueError("bad lyric fix line: " + ln)
        n, st, verse, idx, val = m.groups()
        out.append((int(n), st, int(verse), int(idx) if idx else None, val.strip()))
    return out


def _new_syllable(old, given):
    """The replacement text for a syllable: a hyphen/underscore written in `given` is taken as written, otherwise the old markers stay."""
    lead, core, trail, ext, _ = split_syllable(old)
    g = given
    g_lead, g_trail, g_ext = g.startswith("-") and len(g) > 1, g.endswith("-") and len(g) > 1, g.endswith("_") and len(g) > 1
    if g_lead or g_trail or g_ext:
        return g.replace(" ", "@")
    return join_syllable(lead, g, trail, ext)


def apply_fixes(sp, staves, nmeas, fix_text, label="lyric fix"):
    """Rewrite lyric syllables in the spec. Returns messages for the ones that could not be applied (wrong measure, index or staff)."""
    problems = []
    seqs = sequences(sp, staves, nmeas)
    for n, st, verse, idx, val in parse_fixes(fix_text):
        cands = [(s, v) for (s, v) in seqs if v == verse and any(it[0] == n for it in seqs[(s, v)]) and (st is None or s == st)]
        if not cands:
            problems.append(f"{label}: m{n} L{verse}{' ' + st if st else ''}: no lyric there")
            continue
        if len(cands) > 1:
            problems.append(f"{label}: m{n} L{verse}: sung on {len(cands)} staves ({', '.join(c[0] for c in cands)}); name the staff, e.g. `m{n} {cands[0][0]} L{verse} ...`")
            continue
        items = [it for it in seqs[cands[0]] if it[0] == n]
        if idx is None:
            parts = val.split()
            if len(parts) != len(items):
                problems.append(f"{label}: m{n} L{verse}: {len(parts)} syllable(s) given, {len(items)} in the score")
                continue
            todo = list(zip(items, parts))
        elif 1 <= idx <= len(items):
            todo = [(items[idx - 1], val)]
        else:
            problems.append(f"{label}: m{n} L{verse} n{idx}: the measure has {len(items)} syllable(s)")
            continue
        for it, given in todo:
            _n, _i, old, v, ti, part = it
            key = (n, cands[0][0])
            toks = specmod.parse_tokens(sp[key][v])
            parts = toks[ti].lyric.split("|")
            parts[part] = _new_syllable(old, given)
            toks[ti].lyric = "|".join(parts)
            sp[key][v] = specmod.format_tokens(toks)
            seqs = sequences(sp, staves, nmeas)
    return problems


# ---------------------------------------------------------------- reports
def measure_flags(seqs):
    """{measure: ['lyrics: ...']} from the rule checks, for the review pack."""
    flags = {}
    for (st, verse), items in sorted(seqs.items()):
        for n, msg in rule_flags(items):
            flags.setdefault(n, []).append(f"lyrics: proofread {st} verse {verse}: {msg}")
    return flags


def report_lines(seqs, fixes, notes, has_text_layer):
    out = ["# Lyric proofreading", ""]
    out.append("Source of truth: " + ("the PDF text layer (exact case and punctuation), then the rule checks and the proof sheet" if has_text_layer
                                       else "none in the file (a scan): read lyrics_proof.html against the PDF crops; the rule checks only catch the obvious"))
    out.append("")
    for (st, verse), items in sorted(seqs.items()):
        words = words_of(items)
        out.append(f"## {st}, verse {verse}")
        out.append(" ".join(f"{t}" for t, _, _ in words))
        for n, msg in rule_flags(items):
            out.append(f"  - m{n}: {msg}")
        caps = capital_notes(items)
        if caps:
            out.append("  - capitalised mid-phrase (line starts are normal; an OCR capital is not): " + ", ".join(f"m{n} {t!r}" for n, t in caps[:40]))
        end = ending_note(items)
        if end:
            out.append("  - " + end)
        out.append("")
    if has_text_layer:
        out.append(f"## Text layer: {len(fixes)} syllable(s) differ in case or punctuation (written to lyric_fixes_auto.txt)")
        for n, st, verse, idx, new, old in sorted(fixes)[:200]:
            out.append(f"  - m{n} {st} L{verse} n{idx}: {old!r} -> {new.replace('@', ' ')!r}")
        if notes:
            out += ["", "## Lines whose letters differ from the PDF (fix these by hand, see the proof sheet)"] + [f"  - {x}" for x in notes]
    return out


def write_proof_sheet(path, title, systems, has_text_layer):
    """systems: [(label, crop relative path or None, [(heading, captured text, [flag messages])])] -> HTML."""
    rows = []
    for label, crop, blocks in systems:
        body = (f'<img src="{html.escape(str(crop))}" style="max-width:100%">' if crop else "<p><em>no crop</em></p>")
        for head, text, flags in blocks:
            body += f"<h3>{html.escape(head)}</h3><pre>{html.escape(text)}</pre>"
            if flags:
                body += "<ul>" + "".join(f"<li>{html.escape(f)}</li>" for f in flags) + "</ul>"
        rows.append(f"<section><h2>{html.escape(label)}</h2>{body}</section>")
    intro = ("Read each captured line against the crop above it: capitalization, commas, periods, apostrophes, hyphenation. "
             + ("The text layer already supplied exact text where the letters matched." if has_text_layer else "This is a scan: nothing else checks the text."))
    Path(path).write_text(f"<!doctype html><meta charset=utf-8><title>{html.escape(title)} lyric proof</title>"
                          "<style>body{font:15px system-ui;max-width:1100px;margin:2em auto;padding:0 1em}section{border-top:2px solid #888;margin-top:1.5em}"
                          "pre{background:#f4f4f4;padding:.6em;white-space:pre-wrap}h3{margin:.8em 0 .2em}</style>"
                          f"<h1>{html.escape(title)}: lyric proof</h1><p>{intro}</p>" + "\n".join(rows), encoding="utf-8")
    return Path(path)
