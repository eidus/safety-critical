"""Map drawing shared by the video scripts (build_hero_videos.py, build_qual_videos.py).

The case files hold the map around a scene in the view frame:
    walk, road, cross   polygons, each a list of rings [exterior, hole, ...]; road = the drivable surface of the nuPlan map (lane groups,
                        connectors, intersections, drivable areas, car parks) merged into one, so that no seam or gap shows
    curb                outline of that surface (one continuous line, not the per-lane-group boundaries of the map)
    sep                 lane-group boundaries running inside the surface (e.g. between the two directions of a road), solid
    lane                lane dividers (the markings), dashed; 2.2 px wide so that every marking renders equally dark (at 1.4 px a
                        line straddling two pixel columns looked lighter than one on a column -- the "light and dark dashes" the user saw)
    center              lane centre lines of every lane and lane connector, so that lanes and the turning paths through junctions
                        show (2026-12-05, the user: lanes were not visible, the routes unclear; then "차선은 그대로 있는데 lane이 보여야
                        돼": the dashed markings stay and the centre lines come on top of them, thin, solid and lighter);
                        inside junctions only the connectors A or R drive along
    center_faint        the other junction connectors (every possible turn)
                        Both are drawn alike, very light (the user, 2026-12-05: "색이 연한 옅은 것이랑 진한 것이랑 구분하지 말고 그냥
                        다 옅은 것으로 해줘"); the split is kept in the case files only.
"""
import numpy as np
from matplotlib.collections import LineCollection
from matplotlib.patches import PathPatch
from matplotlib.path import Path

ROAD, WALK, CROSS = "#FBFCFD", "#D6DCE3", "#E9EDF1"
LINE, EDGE, FAINT, MARK = "#B3BBC4", "#9AA3AE", "#E6E9ED", "#BCC3CB"


def rings_path(polys):
    """one compound path of polygons with holes (exterior counter-clockwise, holes clockwise in the case files)"""
    verts, codes = [], []
    for poly in polys:
        for ring in poly:
            r = np.asarray(ring, float)
            if len(r) < 4:
                continue
            verts.append(r)
            codes += [Path.MOVETO] + [Path.LINETO] * (len(r) - 2) + [Path.CLOSEPOLY]
    return Path(np.concatenate(verts), codes) if verts else None


def draw_map(ax, m, lw=1.0):
    """the static map layers of a case on ax; lw scales the line widths"""
    for key, kw in (("walk", dict(fc=WALK, ec="none", zorder=1)),
                    ("road", dict(fc=ROAD, ec="none", zorder=2)),
                    ("cross", dict(fc=CROSS, ec=LINE, lw=0.8 * lw, hatch="////", zorder=3))):
        p = rings_path(m.get(key, []))
        if p is not None:
            ax.add_patch(PathPatch(p, **kw))
    lines = lambda key: [np.asarray(q, float) for q in m.get(key, []) if len(q) > 1]
    ax.add_collection(LineCollection(lines("center_faint") + lines("center"), colors=FAINT, lw=1.0 * lw, zorder=4, capstyle="round",
                                     joinstyle="round"))
    ax.add_collection(LineCollection(lines("lane"), colors=MARK, lw=2.2 * lw, linestyles=(0, (3.6, 3.6)), zorder=4))
    ax.add_collection(LineCollection(lines("sep"), colors=EDGE, lw=1.3 * lw, zorder=4))
    ax.add_collection(LineCollection(lines("curb"), colors=EDGE, lw=1.9 * lw, zorder=4, capstyle="round", joinstyle="round"))
