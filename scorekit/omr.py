"""Audiveris wrapper and reader for its .omr project: runs recognition on a PDF, unpacks the MusicXML, and reports the
page / system / measure layout (which staves belong to which part, where each measure sits).

Project: pdf -> MuseScore
Status: active
Needs: Audiveris 5.11 (Audiveris.app), stdlib only
"""
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

AUDIVERIS_JAVA = "/Applications/Audiveris.app/Contents/runtime/Contents/Home/bin/java"
AUDIVERIS_CP = "/Applications/Audiveris.app/Contents/app/*"


def expand_pages(spec_text):
    """'2-4,6' -> [2, 3, 4, 6]"""
    out = []
    for part in spec_text.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        elif part:
            out.append(int(part))
    return out


def failed_sheets(log_text, pages):
    """Pages Audiveris rejected: its log names them by position in the requested list (`[in#K]`)."""
    import re
    bad = set()
    for m in re.finditer(r"\[in#(\d+)\].*Error processing stub", log_text):
        bad.add(int(m.group(1)))
    return sorted(p for p in bad if p in pages)


def run_audiveris(pdf, out_dir, sheets=None, retries=3):
    """Recognise `pdf` (optionally only `sheets`, e.g. '2-6'). A page with no staves aborts the whole batch, so rejected pages are
    dropped and the run is repeated (up to `retries` times). Returns (MusicXML path, list of .mxl files)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = expand_pages(sheets) if sheets else None
    for attempt in range(retries + 1):
        cmd = [AUDIVERIS_JAVA, "-cp", AUDIVERIS_CP, "Audiveris", "-batch", "-transcribe", "-export", "-save"]
        if pages:
            cmd += ["-sheets", ",".join(map(str, pages))]
        cmd += ["-output", str(out_dir), str(pdf)]      # -sheets must come before -output (it swallows following numbers)
        log = subprocess.run(cmd, capture_output=True, text=True)
        text = log.stdout + "\n" + log.stderr
        (out_dir / "audiveris.log").write_text(text, encoding="utf-8")
        mxl = sorted(out_dir.glob("*.mxl"))
        if mxl:
            if split_scores(text) > 1:
                merged = export_merged(out_dir)
                if merged:
                    return merged, mxl[:1]
            return unpack(mxl[0], out_dir / "mx"), mxl
        bad = failed_sheets(text, pages or [])
        if not bad or attempt == retries:
            break
        pages = [p for p in pages if p not in bad]
        (out_dir / "pages_dropped.txt").write_text(f"dropped pages Audiveris rejected: {bad}\n", encoding="utf-8")
    raise RuntimeError("Audiveris exported nothing; see " + str(out_dir / "audiveris.log"))


def split_scores(log_text):
    """How many scores Audiveris created from the book (a coda or D.S. system with no time signature becomes its own score)."""
    m = re.search(r"Created scores: \[(.*)\]", log_text)
    return len(re.findall(r"\{Score", m.group(1))) if m else 1


def merge_movements(xml_texts):
    """Join MusicXML movements (Audiveris scores) end to end into one score: each part gets the later movements' measures
    appended in order and renumbered after the last one. Parts are matched by id; movements with a different divisions value
    or part list cannot be joined and raise ValueError."""
    roots = [ET.fromstring(t) for t in xml_texts]
    base = roots[0]
    parts = {p.get("id"): p for p in base.findall("part")}
    last = {}
    for pid, part in parts.items():
        nums = [int(m.get("number")) for m in part.findall("measure") if (m.get("number") or "").isdigit()]
        last[pid] = max(nums) if nums else 0
    div = _divisions(base)
    for r in roots[1:]:
        if set(p.get("id") for p in r.findall("part")) != set(parts) or _divisions(r) != div:
            raise ValueError("movements differ in parts or divisions")
        for p in r.findall("part"):
            for m in p.findall("measure"):
                last[p.get("id")] += 1
                m.set("number", str(last[p.get("id")]))
                parts[p.get("id")].append(m)
    return ET.tostring(base, encoding="unicode")


def _divisions(root):
    d = root.find(".//divisions")
    return d.text.strip() if d is not None and d.text else None


def export_merged(out_dir):
    """Re-export the book as an opus (the plain export writes every score to the same file name, so the last one overwrites
    the others), merge its movements into one MusicXML under mx/ and return that path, or None if that did not work."""
    out_dir = Path(out_dir)
    omr_file = next(out_dir.glob("*.omr"), None)
    if omr_file is None:
        return None
    subprocess.run([AUDIVERIS_JAVA, "-cp", AUDIVERIS_CP, "Audiveris", "-batch", "-export", "-option",
                    "org.audiveris.omr.sheet.BookManager.useOpus=true", "-output", str(out_dir), str(omr_file)],
                   capture_output=True, text=True)
    opus = next(iter(sorted(out_dir.glob("*.opus.mxl"))), None)
    if opus is None:
        return None
    with zipfile.ZipFile(opus) as z:
        names = sorted((n for n in z.namelist() if re.search(r"mvt\d+\.xml$", n)), key=lambda n: int(re.search(r"mvt(\d+)", n).group(1)))
        if len(names) < 2:
            return None
        try:
            merged = merge_movements([z.read(n).decode("utf-8") for n in names])
        except ValueError:
            return None
    dest = out_dir / "mx"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / (names[0].rsplit(".mvt", 1)[0] + ".merged.xml")
    path.write_text(merged, encoding="utf-8")
    return path


def unpack(mxl, dest):
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(mxl) as z:
        names = [n for n in z.namelist() if n.endswith(".xml") and "container" not in n]
        z.extract(names[0], dest)
    return dest / names[0]


def unpack_omr(omr, dest):
    dest = Path(dest)
    with zipfile.ZipFile(omr) as z:
        z.extractall(dest)
    return dest


def layout(omr_dir, pdf_widths):
    """Page/system/stack layout from the unpacked .omr.

    pdf_widths: {page: pdf page width in points}. Returns [{'page', 'width_ratio', 'systems': [{'staves': n, 'part_ids': [...],
    'part_staves': [[staff ids]], 'y': (top, bottom) of the system in omr pixels, 'stacks': [(left, right)], 'first_stack': k}]}], with stack numbers running across pages.
    """
    pages = sorted(int(p.name.split("#")[1]) for p in Path(omr_dir).glob("sheet#*"))
    out, stack_no = [], 0
    for page in pages:
        root = ET.parse(Path(omr_dir) / f"sheet#{page}" / f"sheet#{page}.xml").getroot()
        ratio = pdf_widths[page] / float(root.find("picture").get("width"))
        systems = []
        for sysm in root.iter("system"):
            stacks = [(float(s.get("left")), float(s.get("right"))) for s in sysm.findall("stack")]
            parts = sysm.findall("part")
            ys = [float(p.get("y")) for st in sysm.iter("staff") for ln in (st.find("lines")[0], st.find("lines")[-1]) for p in ln.findall("point")]
            systems.append({"y": (min(ys), max(ys)), "staves": len(list(sysm.iter("staff"))), "part_ids": [int(p.get("id")) for p in parts],
                            "part_staves": [[int(s.get("id")) for s in p.iter("staff")] for p in parts],
                            "stacks": stacks, "first_stack": stack_no + 1})
            stack_no += len(stacks)
        out.append({"page": page, "width_ratio": ratio, "systems": systems})
    return out


def staff_roles(n_staves, npiano):
    """Role of each staff top-down: the last `npiano` staves are the piano (rh/lh), the rest vocal."""
    roles = ["voc"] * (n_staves - npiano)
    if npiano == 2:
        roles += ["rh", "lh"]
    elif npiano == 1:
        roles += ["rh"]
    return roles


def default_staff_names(n_vocal):
    """Bottom-aligned names for vocal staves: VOICE is the lowest, then V2, V3 above it (the usual divisi layout)."""
    if n_vocal <= 0:
        return []
    names = ["VOICE"] + [f"V{i}" for i in range(2, n_vocal + 1)]
    return list(reversed(names))
