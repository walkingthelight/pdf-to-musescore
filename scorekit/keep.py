"""What the tool itself last wrote in a work folder, so it can tell a current score from a stale one.

written.json: {file name: {"sha": hash of the file as written, "source": MusicXML it came from, "build": hash of that MusicXML}}
"""
import hashlib
import json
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


def stale(w, score):
    """Why `score` cannot be trusted to match the latest build, or None when it does."""
    entry = records(w).get(Path(score).name)
    if not entry or "build" not in entry:
        return "there is no record of which build it came from"
    source = Path(w) / entry["source"]
    if not source.exists() or digest(source) != entry["build"]:
        return "it was rendered before the latest build"
    return None


def hand_edited(w, path):
    """True when the file is not the one the tool wrote."""
    return records(w).get(Path(path).name, {}).get("sha") != digest(path)
