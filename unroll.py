#!/usr/bin/env python3
"""Unroll a score: follow repeats, 1st/2nd endings and D.S./D.C./coda/fine jumps and write every pass out as plain bars.

Scores are worked on unrolled. The output has no repeat signs, no volta brackets and no
segno/coda/D.S. markers; the measures are copied in playing order and renumbered.

  unroll.py IN.musicxml|IN.mscz OUT.mscz [--style STYLE.mss] [--dry-run]

IN may be a MusicXML file (repeats as <repeat>/<ending>, jumps as <sound segno|coda|tocoda|dalsegno|dacapo|fine>) or a
.mscz (exported to MusicXML first with the MuseScore CLI). Exit status 3 means "nothing to unroll" (no OUT is written).

Order: the first end repeat may lack a start sign and goes back to the beginning; a later one must have its own. Endings are
numbered 1 to N and give N passes; after a D.C. or D.S. repeats are not taken again and only the last ending is played. Anything
it cannot order for certain (two jumps, a jump inside a repeated section, gaps in the ending numbers, a jump written only as
text, ...) stops the run with the bar number, and nothing is written.
Reads key/time per measure and re-emits them wherever the new order changes them; clef changes are copied as they are.
"""
import copy
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import paths
from scorekit import keep, render

MSCORE = paths.musescore()
PLAIN_JUMP = re.compile(r"\b(d\.\s?[sc]\.?|d[sc]\s+al\b|da\s+capo|dal\s+segno|to\s+coda)", re.I)
JUMP_WORDS = re.compile(r"^\s*(to\s+coda|d\.?\s?s\.?(\s+al\s+(coda|fine))?|d\.?\s?c\.?(\s+al\s+(coda|fine))?|fine|coda|segno)\s*$", re.I)


class Unsupported(ValueError):
    """A layout of repeats, endings and jumps whose playing order is not certain."""


def _sound_attrs(d):
    s = d.find("sound")
    return dict(s.attrib) if s is not None else {}


def measure_info(m):
    """Repeat / ending / jump facts of one <measure> (part 1)."""
    inf = {"start": False, "end": 0, "times": None, "volta": None, "opens": False, "unclosed": False, "segno": [], "coda": [],
           "tocoda": [], "dalsegno": [], "dacapo": False, "fine": False, "text_jump": False, "text_fine": False,
           "al_coda": False, "al_fine": False}
    for b in m.findall("barline"):
        r = b.find("repeat")
        if r is not None:
            if r.get("direction") == "forward":
                inf["start"] = True
            else:
                inf["end"] = int(r.get("times", "2"))
                inf["times"] = int(r.get("times")) if r.get("times") else None
        e = b.find("ending")
        if e is not None and e.get("type") == "start":
            nums = [int(x) for x in re.findall(r"\d+", e.get("number", ""))]
            inf["volta"] = set(nums)
            inf["opens"] = True
    bare = [dict(s.attrib) for s in m.findall("sound")]          # <sound> may also sit straight under the measure
    for a in [_sound_attrs(d) for d in m.findall("direction")] + bare:
        if "segno" in a:
            inf["segno"].append(a["segno"])
        if "coda" in a:
            inf["coda"].append(a["coda"])
        if "tocoda" in a:
            inf["tocoda"].append(a["tocoda"])
        if "dalsegno" in a:
            inf["dalsegno"].append(a["dalsegno"])
        if a.get("dacapo") == "yes":
            inf["dacapo"] = True
        if a.get("fine") == "yes":
            inf["fine"] = True
    words = [(w.text or "").strip() for w in m.iter("words")]
    inf["text_jump"] = any(PLAIN_JUMP.search(w) for w in words) and not (inf["dalsegno"] or inf["dacapo"] or inf["tocoda"])
    inf["al_coda"] = any(re.search(r"\bal\s+coda\b", w, re.I) for w in words)
    inf["al_fine"] = any(re.search(r"\bal\s+fine\b", w, re.I) for w in words)
    inf["text_fine"] = any(w.lower().rstrip(".") == "fine" for w in words) and not inf["fine"]
    return inf


def fill_voltas(measures, infos):
    """A volta starts at a measure with <ending type=start> and runs to the next stop/discontinue (inclusive)."""
    cur = None
    for i, m in enumerate(measures):
        if infos[i]["volta"] is not None:
            cur = infos[i]["volta"]
        if cur is not None:
            infos[i]["volta"] = cur
        for b in m.findall("barline"):
            e = b.find("ending")
            if e is not None and e.get("type") in ("stop", "discontinue"):
                cur = None
    if cur is not None:
        infos[-1]["unclosed"] = True


def ending_groups(infos):
    """{bar index: group} for every bar under an ending bracket. A group is one set of endings, 1 to N:
    {"first": bar, "last": bar, "total": passes}."""
    runs = []                                        # [first, last, numbers] of each bracket
    for i, inf in enumerate(infos):
        if inf["volta"] is None:
            continue
        if not inf["opens"] and runs and runs[-1][1] == i - 1:
            runs[-1][1] = i
        else:
            runs.append([i, i, sorted(inf["volta"])])
    groups = []
    for run in runs:
        if groups and groups[-1][-1][1] == run[0] - 1 and 1 not in run[2]:
            groups[-1].append(run)
        else:
            groups.append([run])
    out = {}
    for g in groups:
        first, last = g[0][0], g[-1][1]
        at = f"the ending at bar {first + 1}"
        numbers = [n for _, _, ns in g for n in ns]
        if numbers != list(range(1, len(numbers) + 1)) or not numbers:
            raise Unsupported(f"{at}: the ending numbers are not 1 to N in order ({numbers})")
        lone = len(numbers) == 1                     # only a 1st ending, repeated; the second time skips it
        total = 2 if lone else len(numbers)
        for k, (a, b, _) in enumerate(g):
            repeats = [i for i in range(a, b + 1) if infos[i]["end"]]
            final = k == len(g) - 1 and not lone
            if (final and repeats) or (not final and repeats != [b]):
                raise Unsupported(f"{at}: every ending but the last must finish with an end repeat, and the last with none")
        for i in range(first, last + 1):
            if infos[i]["start"]:
                raise Unsupported(f"bar {i + 1}: a repeat start sign under an ending")
            if infos[i]["times"] not in (None, 2, total):
                raise Unsupported(f"bar {i + 1}: the repeat asks for {infos[i]['times']} passes but the endings give {total}")
            out[i] = {"first": first, "last": last, "total": total}
    return out


def check_start_signs(infos, groups):
    """After a repeated section, a further end repeat needs its own start sign: where it goes back to is read two ways."""
    closed, signed = None, False
    for i, inf in enumerate(infos):
        signed = signed or inf["start"]
        if groups[i]["last"] == i if i in groups else inf["end"]:
            if closed is not None and not signed:
                raise Unsupported(f"bar {i + 1}: an end repeat with no start sign after the one at bar {closed + 1}; "
                                  "add the start sign in MuseScore")
            closed, signed = i, False


def check_jumps(infos, groups):
    """Refuse the D.C. / D.S. / coda / fine layouts whose order is not certain. Returns (segno, coda): {label: bar index}."""
    def bars(key):
        return [i for i, inf in enumerate(infos) if inf[key]]

    def labels(key):
        found = {}
        for i in bars(key):
            for label in infos[i][key]:
                if label in found:
                    raise Unsupported(f"bars {found[label] + 1} and {i + 1}: two {key} signs with one name")
                found[label] = i
        return found

    for i in bars("unclosed"):
        raise Unsupported(f"bar {i + 1}: an ending bracket is never closed")
    for i in bars("text_jump"):
        raise Unsupported(f"bar {i + 1}: a jump is written in words only; make it a D.C. / D.S. / To Coda mark in MuseScore")
    seg, cod = labels("segno"), labels("coda")
    jumps = [i for i, inf in enumerate(infos) if inf["dacapo"] or inf["dalsegno"]]
    tocodas = bars("tocoda")
    if len(jumps) > 1:
        raise Unsupported(f"bars {', '.join(str(i + 1) for i in jumps)}: more than one D.C. / D.S.")
    if len(tocodas) > 1:
        raise Unsupported(f"bars {', '.join(str(i + 1) for i in tocodas)}: more than one To Coda")
    for i in tocodas:
        if infos[i]["tocoda"][0] not in cod:
            raise Unsupported(f"bar {i + 1}: there is no coda sign for this To Coda")
        if not jumps:
            raise Unsupported(f"bar {i + 1}: a To Coda with no D.C. / D.S. to take it")
    for j in jumps:
        if infos[j]["dalsegno"] and infos[j]["dalsegno"][0] not in seg:
            raise Unsupported(f"bar {j + 1}: there is no segno sign for this D.S.")
        if cod and not tocodas:
            raise Unsupported(f"bar {j + 1}: there is a coda but no To Coda")
        for i in bars("text_fine"):
            raise Unsupported(f"bar {i + 1}: 'Fine' is written in words only; make it a Fine mark in MuseScore")
        if infos[j]["al_coda"] and not tocodas:
            raise Unsupported(f"bar {j + 1}: it says al Coda but there is no To Coda mark")
        if infos[j]["al_fine"] and not bars("fine"):
            raise Unsupported(f"bar {j + 1}: it says al Fine but there is no Fine mark")
        if infos[j]["dalsegno"] and seg[infos[j]["dalsegno"][0]] > j:
            raise Unsupported(f"bar {j + 1}: the segno for this D.S. is later in the score")
        for i in tocodas + bars("fine"):
            if i > j:
                raise Unsupported(f"bar {i + 1}: a To Coda or Fine after the D.C. / D.S. at bar {j + 1}")
        for i in tocodas:
            if cod[infos[i]["tocoda"][0]] <= i:
                raise Unsupported(f"bar {i + 1}: the coda sign is before its To Coda")
        later = next((x for x in infos[j + 1:] if x["start"] or x["end"]), None)
        if later is not None and not later["start"]:
            raise Unsupported(f"bar {j + 1}: a D.C. / D.S. inside a repeated section")
        for i in [j] + tocodas + bars("fine"):
            if i in groups and groups[i]["total"] not in (infos[i]["volta"] or ()):
                raise Unsupported(f"bar {i + 1}: a jump, To Coda or Fine under an ending that is not the last")
    return seg, cod


def playing_order(infos):
    """Bar indexes in the order they are played. Raises Unsupported rather than guess."""
    n = len(infos)
    groups = ending_groups(infos)
    check_start_signs(infos, groups)
    seg, cod = check_jumps(infos, groups)
    out, i, rep_start, pas, jumped, used, back = [], 0, 0, 1, False, False, False
    while i < n:
        if len(out) > 20 * n:
            raise Unsupported("the repeats never reach the end of the score")
        inf, g = infos[i], groups.get(i)
        if inf["start"] and not back:
            rep_start, pas = i, 1
        back = False
        if g is None or (g["total"] if jumped else pas) in inf["volta"]:
            out.append(i)
            if jumped and inf["tocoda"]:
                i = cod[inf["tocoda"][0]]
                rep_start, pas, jumped = i, 1, False
                continue
            if jumped and inf["fine"]:
                break
            if inf["end"] and not jumped:
                if pas < (g["total"] if g else inf["end"]):
                    pas += 1
                    i, back = rep_start, True
                    continue
                pas, rep_start = 1, i + 1
            if not used and (inf["dalsegno"] or inf["dacapo"]):
                used = jumped = True
                i = seg[inf["dalsegno"][0]] if inf["dalsegno"] else 0
                rep_start, pas = i, 1
                continue
        if g and i == g["last"] and pas >= g["total"]:
            pas, rep_start = 1, i + 1                # this repeated section is over
        i += 1
    return out


def has_structure(infos):
    return any(x["start"] or x["end"] or x["volta"] or x["segno"] or x["coda"] or x["tocoda"] or x["dalsegno"] or x["dacapo"]
               or x["fine"] or x["text_jump"] for x in infos)


def effective_signatures(measures):
    """key fifths and time (beats, beat-type) in force at each measure of one part."""
    key = time = None
    out = []
    for m in measures:
        a = m.find("attributes")
        if a is not None:
            k = a.find("key/fifths")
            if k is not None:
                key = int(k.text)
            t = a.find("time")
            if t is not None and t.find("beats") is not None:
                time = (t.find("beats").text, t.find("beat-type").text)
        out.append((key, time))
    return out


def strip_structure(m, last):
    for b in list(m.findall("barline")):
        for tag in ("repeat", "ending"):
            for x in b.findall(tag):
                b.remove(x)
        style = b.find("bar-style")
        final = b.get("location", "right") == "right" and style is not None and style.text in ("light-heavy", "light-light") and last
        if not final:
            m.remove(b)
    for d in list(m.findall("direction")):
        a = _sound_attrs(d)
        words = " ".join((w.text or "") for w in d.iter("words"))
        is_jump = any(k in a for k in ("segno", "coda", "tocoda", "dalsegno", "dacapo", "fine")) or d.find(".//segno") is not None \
            or d.find(".//coda") is not None or (words and JUMP_WORDS.match(words))
        if is_jump:
            m.remove(d)
    for s in m.findall("sound"):
        for k in ("segno", "coda", "tocoda", "dalsegno", "dacapo", "fine"):
            s.attrib.pop(k, None)
        if not s.attrib and not len(s):
            m.remove(s)
    for p in m.findall("print"):
        m.remove(p)


def set_signatures(m, key, time, first, prev):
    a = m.find("attributes")
    if a is not None:
        for tag in ("key", "time"):
            for x in a.findall(tag):
                a.remove(x)
    need = first or (key, time) != prev
    if need and (key is not None or time is not None):
        if a is None:
            a = ET.Element("attributes")
            m.insert(0, a)
        pos = 1 if a.find("divisions") is not None else 0
        if time is not None:
            t = ET.Element("time")
            ET.SubElement(t, "beats").text = time[0]
            ET.SubElement(t, "beat-type").text = time[1]
            a.insert(pos, t)
        if key is not None:
            k = ET.Element("key")
            ET.SubElement(k, "fifths").text = str(key)
            a.insert(pos, k)
    if a is not None and len(a) == 0:
        m.remove(a)


def unroll_tree(root):
    parts = root.findall("part")
    base = parts[0].findall("measure")
    infos = [measure_info(m) for m in base]
    fill_voltas(base, infos)
    if not has_structure(infos):
        return None, list(range(len(base)))
    order = playing_order(infos)
    for p in parts:
        ms = p.findall("measure")
        sigs = effective_signatures(ms)
        new, prev = [], None
        for k, idx in enumerate(order):
            m = copy.deepcopy(ms[idx])
            m.set("number", str(k + 1))
            if k > 0 or idx != 0:
                m.attrib.pop("implicit", None)
            strip_structure(m, last=(k == len(order) - 1))
            set_signatures(m, sigs[idx][0], sigs[idx][1], k == 0, prev)
            prev = sigs[idx]
            new.append(m)
        last = new[-1]
        if not any(b.get("location", "right") == "right" for b in last.findall("barline")):
            b = ET.SubElement(last, "barline", {"location": "right"})
            ET.SubElement(b, "bar-style").text = "light-heavy"
        for m in ms:
            p.remove(m)
        for m in new:
            p.append(m)
    return root, order


def to_musicxml(src, tmp):
    src = Path(src)
    if src.suffix.lower() in (".mscz", ".mscx"):
        out = Path(tmp) / "in.musicxml"
        subprocess.run([MSCORE, "-f", "-o", str(out), str(src)], capture_output=True, timeout=300)
        if not out.exists():
            sys.exit(f"MuseScore could not export {src}")
        return out
    return src


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    style = argv[argv.index("--style") + 1] if "--style" in argv else None
    if style in args:
        args.remove(style)
    dry = "--dry-run" in argv
    if len(args) < 2:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        xml = to_musicxml(args[0], tmp)
        tree = ET.parse(xml)
        try:
            root, order = unroll_tree(tree.getroot())
        except Unsupported as e:
            sys.exit(f"cannot unroll {args[0]}: {e}. Nothing was written.")
        if root is None:
            print(f"nothing to unroll: {args[0]} has no repeats, endings or jumps")
            return 3
        runs, prev = [], None
        for i in order:
            if prev is not None and i == prev + 1:
                runs[-1][1] = i + 1
            else:
                runs.append([i + 1, i + 1])
            prev = i
        print("playing order (original measure numbers): " + ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in runs))
        print(f"{len(order)} measures after unrolling")
        if dry:
            return 0
        out_xml = Path(tmp) / "unrolled.musicxml"
        tree.write(out_xml, xml_declaration=True, encoding="utf-8")
        out = Path(args[1])
        if not out.parent.is_dir():
            sys.exit(f"there is no folder {out.parent}")
        with tempfile.TemporaryDirectory(prefix="tmp", dir=out.parent) as beside:      # made beside OUT, checked, then swapped in
            new = Path(beside) / out.name
            cmd = [MSCORE, "-f"] + (["-S", style] if style else []) + ["-o", str(new), str(out_xml)]
            subprocess.run(cmd, capture_output=True, timeout=300)
            try:
                render.check_output(new)
            except render.MuseScoreError as e:
                sys.exit(f"MuseScore did not write the unrolled score ({e}); {out} was not changed")
            if out.exists():
                print(f"{out.name} already existed: kept it as {keep.set_aside(out).name}")
            os.replace(new, out)
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
