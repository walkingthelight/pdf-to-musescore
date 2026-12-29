"""MuseScore 4 command-line wrappers and review images: convert MusicXML to .mscz, render pages to PNG, and build
side-by-side crops (PDF vs score) labelled with measure numbers.
"""
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import paths

MSCORE = paths.musescore()

# Standard style for every conversion: wider lyric spacing helps even when not strictly needed.
DEFAULT_STYLE = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="4.20"><Style>
<hideEmptyStaves>1</hideEmptyStaves><dontHideStavesInFirstSystem>0</dontHideStavesInFirstSystem>
<createMultiMeasureRests>1</createMultiMeasureRests><minEmptyMeasures>2</minEmptyMeasures>
<lyricsMinDistance>1.6</lyricsMinDistance><lyricsDashMinLength>0.4</lyricsDashMinLength>
<lyricsPosBelow>3</lyricsPosBelow><minNoteDistance>1.4</minNoteDistance></Style></museScore>
"""


class MuseScoreError(RuntimeError):
    """MuseScore did not produce a usable file; whatever was there before is untouched."""


class PageImageError(MuseScoreError):
    """The score is fine; only its page images failed."""


def check_output(path):
    """Raise MuseScoreError unless `path` is a whole file. The exit status is no guide: MuseScore can crash after a good save."""
    path = Path(path)
    if not path.exists() or not path.stat().st_size:
        raise MuseScoreError(f"MuseScore produced no file for {path.name}")
    suffix = path.suffix.lower()
    if suffix in (".musicxml", ".xml", ".mscx"):
        try:
            ET.parse(path)
        except ET.ParseError as e:
            raise MuseScoreError(f"MuseScore wrote a damaged score for {path.name} ({e})")
    if suffix == ".mxl" and not (zipfile.is_zipfile(path) and zipfile.ZipFile(path).testzip() is None):
        raise MuseScoreError(f"MuseScore wrote a damaged score for {path.name}")
    if suffix == ".mscz":
        try:
            with zipfile.ZipFile(path) as z:
                scores = [n for n in z.namelist() if n.endswith(".mscx")]
                if z.testzip() is not None or not scores:
                    raise MuseScoreError(f"MuseScore wrote a damaged score for {path.name}")
                ET.fromstring(z.read(scores[0]))
        except (zipfile.BadZipFile, ET.ParseError) as e:
            raise MuseScoreError(f"MuseScore wrote a damaged score for {path.name} ({e})")


def to_mscz(musicxml, mscz, style_text=DEFAULT_STYLE):
    """Convert (always `-f`: without it measure-length warnings crash the importer). The new file is made beside the old one,
    checked, then swapped in, so a failure leaves the old score and style as they were."""
    mscz = Path(mscz)
    with tempfile.TemporaryDirectory(prefix="tmp", dir=mscz.parent) as tmp:
        new, style = Path(tmp) / mscz.name, Path(tmp) / mscz.with_suffix(".mss").name
        style.write_text(style_text, encoding="utf-8")
        subprocess.run([MSCORE, "-f", "-S", str(style), "-o", str(new), str(musicxml)], capture_output=True)
        check_output(new)
        os.replace(style, mscz.with_suffix(".mss"))
        os.replace(new, mscz)
    return mscz


def render_pages(mscz, png_stem, dpi=80):
    """Page images of `mscz` as <png_stem>-N.png, replacing the earlier set only after a clean run with whole images. Unlike a
    score, a set of pages cannot be checked for completeness, so here a non-zero exit counts as failure."""
    png_stem = Path(png_stem)
    with tempfile.TemporaryDirectory(prefix="tmp", dir=png_stem.parent) as tmp:
        run = subprocess.run([MSCORE, "-f", "-r", str(dpi), "-o", str(Path(tmp) / png_stem.name) + ".png", str(mscz)], capture_output=True)
        new = sorted(Path(tmp).glob(png_stem.name + "-*.png"))
        if run.returncode or not new or not all(f.read_bytes().endswith(b"IEND\xae\x42\x60\x82") for f in new):
            raise PageImageError(f"MuseScore did not finish the page image(s) of {Path(mscz).name} (exit {run.returncode}); "
                                 f"any {png_stem.name}-*.png there are from before")
        for old in png_stem.parent.glob(png_stem.name + "-*.png"):
            old.unlink()
        for f in new:
            os.replace(f, png_stem.parent / f.name)
    return sorted(png_stem.parent.glob(png_stem.name + "-*.png"))


def measure_crops(pdf, layout, out_png, measures, dpi=170, pad=(40, 30)):
    """Side by side crops of the PDF systems that contain `measures` (Audiveris stack numbers)."""
    from PIL import Image
    ims, cache = [], {}
    wanted = set(measures)
    for pg in layout:
        for sysm in pg["systems"]:
            for j, (l, r) in enumerate(sysm["stacks"]):
                n = sysm["first_stack"] + j
                if n not in wanted:
                    continue
                if pg["page"] not in cache:
                    tmp = Path(out_png).with_suffix(f".p{pg['page']}")
                    subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pg["page"]), "-l", str(pg["page"]), "-png", str(pdf), str(tmp)], capture_output=True)
                    cache[pg["page"]] = Image.open(sorted(Path(tmp).parent.glob(tmp.name + "*.png"))[0]).convert("RGB")
                    for f in Path(tmp).parent.glob(tmp.name + "*.png"):
                        f.unlink()
                k = pg["width_ratio"] * dpi / 72      # omr pixels -> image pixels
                y0, y1 = sysm["y"]
                ims.append(cache[pg["page"]].crop((max(0, int(l * k) - 6), max(0, int(y0 * k) - pad[0] * 2), int(r * k) + 6, int(y1 * k) + pad[1] * 2)))
    if not ims:
        return None
    W = sum(i.width for i in ims) + 10 * len(ims)
    out = Image.new("RGB", (W, max(i.height for i in ims)), "white")
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.width + 10
    out.save(out_png)
    return Path(out_png)


def system_crop(pdf, layout, out_png, first_stack, dpi=130, pad=(30, 30)):
    """One image of the whole PDF system that starts at stack `first_stack` (for the lyric proof sheet); None when there is no such system."""
    from PIL import Image
    for pg in layout:
        for sysm in pg["systems"]:
            if sysm["first_stack"] != first_stack:
                continue
            tmp = Path(out_png).with_suffix(f".p{pg['page']}")
            subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pg["page"]), "-l", str(pg["page"]), "-png", str(pdf), str(tmp)], capture_output=True)
            files = sorted(Path(tmp).parent.glob(tmp.name + "*.png"))
            if not files:
                return None
            im = Image.open(files[0]).convert("RGB")
            for f in files:
                f.unlink()
            k = pg["width_ratio"] * dpi / 72
            y0, y1 = sysm["y"]
            im.crop((max(0, int(sysm["stacks"][0][0] * k) - 6), max(0, int(y0 * k) - pad[0] * 2), int(sysm["stacks"][-1][1] * k) + 6,
                     int(y1 * k) + pad[1] * 3)).save(out_png)
            return Path(out_png)
    return None
