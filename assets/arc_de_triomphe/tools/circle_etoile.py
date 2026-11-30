#  Franco De Escondrillas ft. Claude Code · 2026-11-30
"""Repaint the Étoile lane lines as concentric circles that match the simulation's lanes.

usage: circle_etoile.py <obj> [<obj> ...]      (edits each file in place; safe to re-run)

The simulation drives the Étoile on circles fitted to the OSM lanes (environment/road_network.py),
but build.py painted the dashes along the raw OSM lines, which wobble ±1.3 m around them. This
drops every white face whose centre falls in the Étoile's lane block and appends an object
`markings_etoile` with dashes on the circles midway between consecutive lanes. Works on both the
textured OBJ and the vertex-colour OBJ.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../.."))
from environment.road_network import ETOILE_CENTER, ETOILE_RADII   # noqa: E402

LINE_W = 0.15            # m, as build.py
DASH_ON, DASH_OFF = 3.0, 5.0
MARK_Y = 0.17            # m, build.py's MARK_Z
DASH_STEPS = 6           # arc pieces per dash
BAND_MARGIN = 0.6        # m beyond the outer lanes' centres still counted as Étoile lines
NEW_OBJECT = "markings_etoile"
WHITE = (0.95, 0.95, 0.95)


def lane_circles():
    """Centre (x, z) and radius of each Étoile lane, from the simulation's own fit."""
    return np.array(ETOILE_CENTER), list(ETOILE_RADII)


def dashes(center, r):
    """Triangles (n, 3, 3) of a dashed circle of radius r, every dash starting at a whole period."""
    n = max(1, round(2 * np.pi * r / (DASH_ON + DASH_OFF)))
    on = DASH_ON / r
    tris = []
    for k in range(n):
        phi = np.linspace(0.0, on, DASH_STEPS + 1) + 2 * np.pi * k / n
        ring = []
        for rr in (r - LINE_W / 2, r + LINE_W / 2):
            ring.append(np.column_stack([center[0] + rr * np.cos(phi), np.full_like(phi, MARK_Y),
                                         center[1] - rr * np.sin(phi)]))
        inner, outer = ring
        for i in range(DASH_STEPS):
            # Counter-clockwise seen from +Y (z grows toward the viewer), so the normal points up
            tris.append([inner[i], outer[i + 1], inner[i + 1]])
            tris.append([inner[i], outer[i], outer[i + 1]])
    return np.array(tris)


def patch(path, center, radii, tris):
    lines = open(path).read().splitlines()
    vcolor = not any(ln.startswith("mtllib") for ln in lines)
    # Drop a previous run's object; it is always the last one
    for k, ln in enumerate(lines):
        if ln == f"o {NEW_OBJECT}":
            lines = lines[:k]
            break
    verts, n_vn, obj = [], 0, None
    lo, hi = radii[-1] - BAND_MARGIN, radii[0] + BAND_MARGIN
    out, dropped = [], 0
    for ln in lines:
        if ln.startswith("v "):
            verts.append([float(t) for t in ln.split()[1:4]])
        elif ln.startswith("vn "):
            n_vn += 1
        elif ln.startswith("o "):
            obj = ln.split()[1]
        elif ln.startswith("f ") and obj == "markings_white":
            ids = [int(t.split("/")[0]) - 1 for t in ln.split()[1:]]
            x, _, z = np.mean([verts[i] for i in ids], axis=0)
            if lo < np.hypot(x - center[0], z - center[1]) < hi:
                dropped += 1
                continue
        out.append(ln)

    v0 = len(verts)
    out.append(f"o {NEW_OBJECT}")
    color = " " + " ".join(str(c) for c in WHITE) if vcolor else ""
    out += [f"v {x:.3f} {y:.3f} {z:.3f}{color}" for x, y, z in tris.reshape(-1, 3)]
    if not vcolor:
        out.append("usemtl markings_white")
    out.append("vn 0.0000 1.0000 0.0000")
    out += [f"f {v0 + 3 * i + 1}//{n_vn + 1} {v0 + 3 * i + 2}//{n_vn + 1} {v0 + 3 * i + 3}//{n_vn + 1}"
            for i in range(len(tris))]
    open(path, "w").write("\n".join(out) + "\n")
    return dropped


def main():
    center, radii = lane_circles()
    lines_r = [(a + b) / 2 for a, b in zip(radii, radii[1:])]
    tris = np.concatenate([dashes(center, r) for r in lines_r])
    for path in sys.argv[1:]:
        dropped = patch(path, center, radii, tris)
        print(f"{os.path.basename(path)}: -{dropped} faces, +{len(tris)} faces on r = "
              + ", ".join(f"{r:.2f}" for r in lines_r) + " m")


if __name__ == "__main__":
    main()
