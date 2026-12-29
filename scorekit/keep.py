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


def note(w, path, source=None):
    """Remember that the tool has just written `path` (from the MusicXML `source`, when it is a score)."""
    data = records(w)
    entry = {"sha": digest(path)}
    if source:
        entry.update(source=Path(source).name, build=digest(source))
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
