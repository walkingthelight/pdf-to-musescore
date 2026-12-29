"""What the tool itself last wrote in a work folder, so it can tell a current score from a stale one.

written.json: {file name: {"sha": hash of the file as written, "source": MusicXML it came from, "build": hash of that MusicXML}}
"""
import hashlib
import json
import shutil
from pathlib import Path

RECORD = "written.json"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def records(w):
    f = Path(w) / RECORD
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


# project.json keys the tool keeps for itself: a change to them is not a correction that needs a build
BOOKKEEPING = ("skipped", "chords_placed", "chords_hand", "chords_removed", "chords_ever", "chords_skips")


def inputs(w):
    """A fingerprint of everything a build reads that a person corrects: overrides and lyric fixes (comments aside), the
    spec and project.json."""
    w = Path(w)

    def lines(name):
        f = w / name
        return [l for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")] if f.exists() else []

    project = json.loads((w / "project.json").read_text(encoding="utf-8"))
    parts = {"overrides.txt": lines("overrides.txt"), "lyric_fixes.txt": lines("lyric_fixes.txt"), "spec_auto.txt": lines("spec_auto.txt"),
             "project.json": {k: v for k, v in project.items() if k not in BOOKKEEPING}}
    return {name: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest() for name, v in parts.items()}


def unbuilt(w, built):
    """Names of the files with changes that the build `built` (a MusicXML file) does not contain."""
    w, built = Path(w), Path(built)
    if not built.exists():
        return []
    then = records(w).get(built.name, {}).get("inputs")
    if then is None:                       # built before this record: only the file times can tell
        return [n for n in ("overrides.txt", "lyric_fixes.txt") if (w / n).exists() and (w / n).stat().st_mtime > built.stat().st_mtime
                and any(l.strip() and not l.startswith("#") for l in (w / n).read_text(encoding="utf-8").splitlines())]
    now = inputs(w)
    return [n for n in now if now[n] != then.get(n)]


def note(w, path, source=None, built_from=None):
    """Remember that the tool has just written `path` (from the MusicXML `source`, when it is a score)."""
    data = records(w)
    entry = {"sha": digest(path)}
    if source:
        entry.update(source=Path(source).name, build=digest(source))
    if built_from:
        entry["inputs"] = built_from
    data[Path(path).name] = entry
    (Path(w) / RECORD).write_text(json.dumps(data, indent=1), encoding="utf-8")


def retire(w, path, why):
    """Mark an earlier output as no longer deliverable. Its hash stays, so it is still known as the tool's own."""
    data = records(w)
    if entry := data.get(Path(path).name):
        entry["retired"] = why
        (Path(w) / RECORD).write_text(json.dumps(data, indent=1), encoding="utf-8")


def stale(w, score):
    """Why `score` cannot be trusted to match the latest build, or None when it does."""
    entry = records(w).get(Path(score).name)
    if entry and entry.get("retired"):
        return entry["retired"]
    if not entry or "build" not in entry:
        return "there is no record of which build it came from"
    source, full = Path(w) / entry["source"], Path(w) / "out.musicxml"
    if not source.exists() or digest(source) != entry["build"]:
        return "it was rendered before the latest build"
    if source.name != full.name and full.exists() and full.stat().st_mtime > source.stat().st_mtime:
        return "it is a partial score and a full build has been run since"
    return None


def hand_edited(w, path):
    """True when the file is not the one the tool wrote."""
    return records(w).get(Path(path).name, {}).get("sha") != digest(path)


def set_aside(path):
    """Copy `path` to the first free NAME.kept-N.ext beside it and return that."""
    path, n = Path(path), 1
    while (copy := path.with_name(f"{path.stem}.kept-{n}{path.suffix}")).exists():
        n += 1
    shutil.copy2(path, copy)
    return copy


def preserve(w, path):
    """Call before overwriting `path`. A file the tool did not write as it stands is copied to NAME.kept-N.ext first; says so."""
    path = Path(path)
    if not path.exists() or not hand_edited(w, path):
        return None
    copy = set_aside(path)
    print(f"{path.name} was edited by hand, or made before this check existed: kept a copy as {copy.name}")
    return copy
