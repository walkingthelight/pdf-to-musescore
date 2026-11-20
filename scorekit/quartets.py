"""Instrument presets for TTBB scores (from the TTBB Instrument Cheat Sheet, concert pitch): one preset per quartet type.
The user names one when a score is started (`init NAME PDF --quartet brass`); with none given the default is the Smooth Sax Choir.

Each preset lists the four voices top to bottom (Tenor 1, Tenor 2, Baritone, Bass) as (name, abbreviation, General MIDI program,
1-based). Scores with four vocal staves map one instrument to each staff. The usual TTBB layout has two staves (Tenors on the
top, Baritone + Bass below): the top staff is named for both tenor instruments and plays the Tenor 1 sound, the bottom staff for
both low instruments and plays the Bass sound. Other staff counts keep the plain "Voice" parts.

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""
DEFAULT = "sax"

PRESETS = {
    "sax": {"title": "Smooth Sax Choir", "aliases": ["smooth sax choir", "smooth sax", "saxes", "sax choir"],
            "voices": [("Alto Sax", "A. Sax", 66), ("Tenor Sax 1", "T. Sax 1", 67), ("Tenor Sax 2", "T. Sax 2", 67), ("Baritone Sax", "B. Sax", 68)]},
    "brass": {"title": "Velvet Brass Choir", "aliases": ["velvet brass choir", "velvet brass", "velvet", "brass choir"],
              "voices": [("Flugelhorn", "Flgh.", 57), ("Euphonium 1", "Euph. 1", 59), ("Euphonium 2", "Euph. 2", 59), ("Bass Trombone", "B. Tbn.", 58)]},
    "chamber": {"title": "Chamber String & Reed Choir", "aliases": ["chamber string & reed choir", "chamber string and reed choir", "chamber", "strings", "string and reed"],
                "voices": [("Viola", "Vla.", 42), ("Viola Section", "Vla. sec.", 49), ("Bassoon", "Bsn.", 71), ("Cello", "Vc.", 43)]},
}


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
    """Rename and re-sound the vocal parts (ids in `vocal_ids`, top to bottom) for the chosen quartet. 4 staves: one instrument each;
    2 staves: tenors / low voices. Any other count is left as it is. Returns a new parts list."""
    key = resolve(quartet)
    v = PRESETS[key]["voices"]
    n = len(vocal_ids)
    if n == 4:
        picks = [v[0], v[1], v[2], v[3]]
        look = {pid: ((a, b, c)) for pid, (a, b, c) in zip(vocal_ids, picks)}
    elif n == 2:
        look = {vocal_ids[0]: (f"{v[0][0]} / {v[1][0]}", f"{v[0][1]}/{v[1][1]}", v[0][2]),
                vocal_ids[1]: (f"{v[2][0]} / {v[3][0]}", f"{v[2][1]}/{v[3][1]}", v[3][2])}
    else:
        return parts
    out = []
    for p in parts:
        if p["id"] in look:
            name, abbr, prog = look[p["id"]]
            p = dict(p, name=name, abbr=abbr, program=prog)
        out.append(p)
    return out
