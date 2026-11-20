"""Instrument presets for TTBB scores (from the TTBB Instrument Cheat Sheet, concert pitch): one preset per quartet type.
The user names one when a score is started (`init NAME PDF --quartet brass`); with none given the default is the Smooth Sax Choir.

Each preset lists the four voices top to bottom (Tenor 1, Tenor 2, Baritone, Bass) as (instrument, General MIDI program, 1-based).
Parts are labelled with generic voice names (T1, T2, B1, B2) so only the sound changes, never the written pitch. Scores with four
vocal staves map one instrument to each staff. The usual TTBB layout has two staves: the top ("T1/T2") plays the Tenor 1 sound,
the bottom ("B1/B2") the Bass sound. Other staff counts keep the plain "Voice" parts.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""
DEFAULT = "sax"

PRESETS = {
    "sax": {"title": "Smooth Sax Choir", "aliases": ["smooth sax choir", "smooth sax", "saxes", "sax choir"],
            "voices": [("Alto Sax", 66), ("Tenor Sax", 67), ("Tenor Sax", 67), ("Bari Sax", 68)]},
    "brass": {"title": "Velvet Brass Choir", "aliases": ["velvet brass choir", "velvet brass", "velvet", "brass choir"],
              "voices": [("Flugelhorn", 57), ("Euphonium", 59), ("Euphonium", 59), ("Bass Trombone", 58)]},
    "chamber": {"title": "Chamber String & Reed Choir", "aliases": ["chamber string & reed choir", "chamber string and reed choir", "chamber", "strings", "string and reed"],
                "voices": [("Viola", 42), ("Strings", 49), ("Bassoon", 71), ("Violoncello", 43)]},
}
# voices = (instrument name, General MIDI program 1-based). The instrument name is what MuseScore matches to its own instrument
# (checked against MuseScore 4.7: "Bari Sax" and "Violoncello" are recognised, "Baritone Sax" and "Cello" are not); the name shown on
# the score is the generic voice label (T1, T2, B1, B2), so nothing in the score reads as a vocal or as a specific instrument.
LABELS = ["T1", "T2", "B1", "B2"]


def resolve(name):
    """Preset key for a user's words ('smooth sax choir', 'Velvet', ...); None or '' gives the default. Raises ValueError if unknown."""
    if not name:
        return DEFAULT
    low = str(name).strip().lower()
    for key, p in PRESETS.items():
        if low == key or low in p["aliases"] or low == p["title"].lower():
            return key
    raise ValueError(f"unknown quartet {name!r}; choose one of: " + ", ".join(f"{k} ({p['title']})" for k, p in PRESETS.items()))


def assign(parts, vocal_ids, quartet=None):
    """Label and re-sound the vocal parts (ids in `vocal_ids`, top to bottom) for the chosen quartet. 4 staves: T1, T2, B1, B2, one
    instrument each; 2 staves (usual TTBB): "T1/T2" with the Tenor 1 instrument and "B1/B2" with the Bass instrument. Any other count is
    left as it is. Every part keeps concert pitch (no transposition is written). Returns a new parts list."""
    v = PRESETS[resolve(quartet)]["voices"]
    n = len(vocal_ids)
    if n == 4:
        look = {pid: (LABELS[k], v[k][0], v[k][1]) for k, pid in enumerate(vocal_ids)}
    elif n == 2:
        look = {vocal_ids[0]: ("T1/T2", v[0][0], v[0][1]), vocal_ids[1]: ("B1/B2", v[3][0], v[3][1])}
    else:
        return parts
    out = []
    for p in parts:
        if p["id"] in look:
            label, inst, prog = look[p["id"]]
            p = dict(p, name=label, abbr=label, instrument=inst, program=prog)
        out.append(p)
    return out
