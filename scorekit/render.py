"""MuseScore 4 command-line wrappers and review images: convert MusicXML to .mscz, render pages to PNG, and build
side-by-side crops (PDF vs score) labelled with measure numbers.

Project: pdf -> MuseScore
Status: active
Needs: MuseScore 4 (mscore), pdftoppm (poppler), pip: Pillow
"""
import subprocess
from pathlib import Path

MSCORE = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"

# Standard style for every conversion (Carlos 2026-11-19: wider lyric spacing helps even when not strictly needed).
DEFAULT_STYLE = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="4.20"><Style>
<hideEmptyStaves>1</hideEmptyStaves><dontHideStavesInFirstSystem>0</dontHideStavesInFirstSystem>
<createMultiMeasureRests>1</createMultiMeasureRests><minEmptyMeasures>2</minEmptyMeasures>
<lyricsMinDistance>1.6</lyricsMinDistance><lyricsDashMinLength>0.4</lyricsDashMinLength>
<lyricsPosBelow>3</lyricsPosBelow><minNoteDistance>1.4</minNoteDistance></Style></museScore>
"""


def to_mscz(musicxml, mscz, style_text=DEFAULT_STYLE):
    """Convert (always `-f`: without it measure-length warnings crash the importer). Judged by the file existing."""
    style = Path(mscz).with_suffix(".mss")
    style.write_text(style_text, encoding="utf-8")
    subprocess.run([MSCORE, "-f", "-S", str(style), "-o", str(mscz), str(musicxml)], capture_output=True)
    if not Path(mscz).exists():
        raise RuntimeError("MuseScore produced no file for " + str(musicxml))
    return Path(mscz)


def render_pages(mscz, png_stem, dpi=80):
    subprocess.run([MSCORE, "-f", "-r", str(dpi), "-o", str(png_stem) + ".png", str(mscz)], capture_output=True)
    return sorted(Path(png_stem).parent.glob(Path(png_stem).name + "-*.png"))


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
