"""Filesystem locations for pdf-to-musescore.

Edit this file to match your machine. WORK_DIR holds one folder per score (Audiveris output, spec, overrides,
renders); it is untracked. Override either location with an environment variable, e.g. for a scratch copy:

    P2M_WORK_DIR=/tmp/p2m_work  P2M_MY_SCORES=/tmp/scores  python3 p2m.py queue
"""
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent

# Per-score work folders (untracked; see .gitignore)
PDF_TO_MUSESCORE = Path(os.environ.get("P2M_WORK_DIR", REPO_ROOT / "_local_data" / "pdf_to_musescore"))

# Where `p2m.py deliver` copies finished .mscz files (iCloud Drive)
MY_SCORES = Path(os.environ.get(
    "P2M_MY_SCORES",
    "/Users/carlosdeleon/Library/Mobile Documents/com~apple~CloudDocs/My Arrangements/My Scores",
))
