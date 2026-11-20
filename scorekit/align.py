"""Page bar <-> score measure alignment (Audiveris's MusicXML does not always have one measure per page bar).

A TTBB intro of "4" empty bars is one page bar but four rest measures in the MusicXML; Audiveris can also drop or merge a bar. Without
an alignment every later measure of the PDF is compared with the wrong score measure and the whole score looks wrong.

align(stack_sets, xml_sets) -> [(stack, xml)] one entry per score measure: `stack` is the page bar (1-based), `xml` the MusicXML measure
(1-based) or 0 when Audiveris has no measure for that bar. Dynamic programming over the two sequences; the sets are Counters of the
(letter, octave) heads of each bar / measure. Moves: 1:1 (free if the sets are equal, 1 if not); one empty bar facing k >= 2 empty
measures (a multi-measure rest, free); a bar with no measure or a measure with no bar (3 each). Returns None when the alignment is the
identity (nothing to fix).

Project: pdf -> MuseScore
Status: active
Needs: stdlib only
"""
import collections

MISS = 3
MAX_REST = 24


def align(stack_sets, xml_sets):
    S, X = len(stack_sets), len(xml_sets)
    INF = float("inf")
    cost = [[INF] * (X + 1) for _ in range(S + 1)]
    back = [[None] * (X + 1) for _ in range(S + 1)]
    cost[0][0] = 0
    empty_run = [0] * (X + 2)             # empty_run[j] = consecutive empty xml measures starting at j (0-based)
    for j in range(X - 1, -1, -1):
        empty_run[j] = empty_run[j + 1] + 1 if not xml_sets[j] else 0
    for i in range(S + 1):
        for j in range(X + 1):
            c = cost[i][j]
            if c == INF:
                continue
            if i < S and j < X:
                d = c + (0 if stack_sets[i] == xml_sets[j] else 1)
                if d < cost[i + 1][j + 1]:
                    cost[i + 1][j + 1], back[i + 1][j + 1] = d, ("m", i, j, 1)
            if i < S and not stack_sets[i] and j < X:
                for k in range(2, min(empty_run[j], MAX_REST) + 1):
                    if c < cost[i + 1][j + k]:
                        cost[i + 1][j + k], back[i + 1][j + k] = c, ("m", i, j, k)
            if i < S and c + MISS < cost[i + 1][j]:
                cost[i + 1][j], back[i + 1][j] = c + MISS, ("s", i, j, 0)
            if j < X and c + MISS < cost[i][j + 1]:
                cost[i][j + 1], back[i][j + 1] = c + MISS, ("x", i, j, 0)
    out, i, j = [], S, X
    while (i, j) != (0, 0):
        kind, pi, pj, k = back[i][j]
        if kind == "m":
            out.extend((pi + 1, pj + 1 + t) for t in range(k - 1, -1, -1))
        elif kind == "s":
            out.append((pi + 1, 0))
        i, j = pi, pj
    out.reverse()
    if out == [(n, n) for n in range(1, S + 1)]:
        return None
    return out


def first_score_measure(stack_map_):
    """{stack: first score measure number} for a stack_map list."""
    first = {}
    for n, s in enumerate(stack_map_, 1):
        first.setdefault(s, n)
    return first
