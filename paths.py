"""Filesystem locations and external programs for pdf-to-musescore.

Each setting comes from an environment variable, then from ~/.config/pdf-to-musescore/config.toml (or the file named by
P2M_CONFIG), then from a default. Example config:

    work_dir  = "/data/p2m_work"
    my_scores = "~/Documents/Scores"
    musescore = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"

work_dir holds one folder per score (Audiveris output, spec, overrides, renders) and is never tracked by git.
"""
import os
import shutil
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
_MAC_APP = Path("/Applications")


def _config():
    path = Path(os.environ.get("P2M_CONFIG", Path.home() / ".config" / "pdf-to-musescore" / "config.toml"))
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _setting(env, key, default):
    value = os.environ.get(env) or _config().get(key) or default
    return Path(value).expanduser()


# Per-score work folders (untracked; see .gitignore)
PDF_TO_MUSESCORE = _setting("P2M_WORK_DIR", "work_dir", REPO_ROOT / "_local_data" / "pdf_to_musescore")

# Where `p2m.py deliver` copies finished .mscz files
MY_SCORES = _setting("P2M_MY_SCORES", "my_scores", Path.home() / "pdf-to-musescore" / "scores")


def musescore():
    """The MuseScore 4 command-line program: P2M_MUSESCORE, config `musescore`, the macOS app, or `mscore` on the PATH."""
    mac = _MAC_APP / "MuseScore 4.app" / "Contents" / "MacOS" / "mscore"
    return str(_setting("P2M_MUSESCORE", "musescore", mac if mac.exists() else (shutil.which("mscore") or mac)))


def audiveris():
    """(java program, class path) for the Audiveris command line: P2M_AUDIVERIS (the Audiveris.app folder) or config `audiveris`."""
    app = _setting("P2M_AUDIVERIS", "audiveris", _MAC_APP / "Audiveris.app")
    return str(app / "Contents" / "runtime" / "Contents" / "Home" / "bin" / "java"), str(app / "Contents" / "app" / "*")
