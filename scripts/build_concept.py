"""Build the animated concept figure from the Figma export (figures/concept.svg).

The paper figure stacks three rows (scene | TTC chart).  For the site each case
becomes its own column (scene on top, TTC chart below), and the three panels are
inlined into site/index.html between the markers

    <!-- concept-panel:a --> ... <!-- /concept-panel:a -->

so that the chart labels use the page's fonts and all panels share one SMIL
timeline.  Titles and captions live in the HTML, not in the SVG.

Animation is SMIL; the reduced-motion fallback (.still / .motion groups) is
switched by site/style.css.

The page's hero figure now shows scenarios from the data instead (scripts/build_hero_videos.py),
and the markers are no longer in site/index.html, so this script stops at its marker check.
It is kept for the drawings: put the markers back into a panel to use them again.

Run:  python scripts/build_concept.py
"""
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "figures" / "concept.svg"
HTML = ROOT / "site" / "index.html"

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)

GRAY = "#555A61"      # the dark grey of the inter-vehicle TTC lines
BLUE = "#437DF2"
RED = "#F2437D"
STAR_RED = "#E5484D"

# ---------------------------------------------------------------- timeline
DUR = 8.0            # seconds per loop
K0, K1 = 0.08, 0.78  # motion window (fraction of loop); TTC time axis maps onto it
FADE_IN, FADE_OUT0, FADE_OUT1 = 0.03, 0.93, 0.98
W = K1 - K0
AX0, AX1 = 463.0, 731.0   # source TTC time axis (x)
N_SAMPLES = 72


def t_of_x(x):
    """Loop time at which the TTC chart's time axis reaches x (source coordinates)."""
    return K0 + (x - AX0) / (AX1 - AX0) * W


# ---------------------------------------------------------------- panel layout
PW = 440                     # panel width (= scene width)
SCENE_H = 160
CX0, CX1 = 10.0, 432.0       # chart x-axis in panel coordinates
SX = (CX1 - CX0) / (AX1 - AX0)
CT = 186.0                   # chart top (y-axis arrow tip)
CB = CT + 160.0              # chart bottom (x-axis)
PH = CB + 26                 # panel height
ZONE_H = 52

ROWS = {  # source rows: scene top, chart bottom
    "a": dict(top=40, bottom=200),
    "b": dict(top=264, bottom=422),
    "c": dict(top=490, bottom=649),
}


def mx(x):
    return CX0 + (x - AX0) * SX


def my(y, row):
    return CB - (ROWS[row]["bottom"] - y)


# ---------------------------------------------------------------- geometry
def cubic(p0, p1, p2, p3, t):
    u = 1 - t
    return (u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1])


class Poly:
    """A path of line ('L') and cubic ('C') segments, sampled densely."""

    def __init__(self, segs, n=200):
        self.segs = segs
        pts = []
        for s in segs:
            if s[0] == "L":
                a, b = s[1], s[2]
                seg = [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
            else:
                seg = [cubic(*s[1:], i / n) for i in range(n + 1)]
            pts.extend(seg if not pts else seg[1:])
        self.pts = pts
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.length = self.cum[-1]

    def at(self, s):
        """Point and heading at arclength s."""
        s = max(0.0, min(self.length, s))
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid
        a, b = self.pts[lo], self.pts[hi]
        seg = self.cum[hi] - self.cum[lo] or 1
        f = (s - self.cum[lo]) / seg
        return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), math.atan2(b[1] - a[1], b[0] - a[0])

    def y_at_x(self, x):
        pts = self.pts
        if x <= pts[0][0]:
            return pts[0][1]
        for a, b in zip(pts, pts[1:]):
            if a[0] <= x <= b[0]:
                f = (x - a[0]) / ((b[0] - a[0]) or 1)
                return a[1] + (b[1] - a[1]) * f
        return pts[-1][1]

    def d(self):
        out = []
        for i, s in enumerate(self.segs):
            if i == 0:
                out.append(f"M{fmt(s[1][0], 2)} {fmt(s[1][1], 2)}")
            if s[0] == "L":
                out.append(f"L{fmt(s[2][0], 2)} {fmt(s[2][1], 2)}")
            else:
                out.append("C" + " ".join(f"{fmt(p[0], 2)} {fmt(p[1], 2)}" for p in s[2:]))
        return "".join(out)

    def mapped(self, f):
        segs = []
        for s in self.segs:
            segs.append((s[0], *[f(p) for p in s[1:]]))
        return Poly(segs)


def parse_d(d):
    """Absolute M/H/V/L/C path data -> Poly segments."""
    toks = re.findall(r"[MHVLCZ]|-?\d*\.?\d+(?:e-?\d+)?", d)
    segs, cur, i, cmd = [], None, 0, None
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd == "Z":
                continue
        if cmd == "M":
            cur = (float(toks[i]), float(toks[i + 1]))
            i += 2
            cmd = "L"
        elif cmd == "H":
            nxt = (float(toks[i]), cur[1])
            segs.append(("L", cur, nxt))
            cur = nxt
            i += 1
        elif cmd == "V":
            nxt = (cur[0], float(toks[i]))
            segs.append(("L", cur, nxt))
            cur = nxt
            i += 1
        elif cmd == "L":
            nxt = (float(toks[i]), float(toks[i + 1]))
            segs.append(("L", cur, nxt))
            cur = nxt
            i += 2
        elif cmd == "C":
            c = [(float(toks[i + k]), float(toks[i + k + 1])) for k in (0, 2, 4)]
            segs.append(("C", cur, *c))
            cur = c[2]
            i += 6
    return segs


def car_poly(front, heading, length, width):
    c, s = math.cos(heading), math.sin(heading)
    out = []
    for lx, ly in ((0, -width / 2), (0, width / 2), (-length, width / 2), (-length, -width / 2)):
        out.append((front[0] + lx * c - ly * s, front[1] + lx * s + ly * c))
    return out


def overlap(p, q):
    """Separating-axis test for two convex quads."""
    for poly in (p, q):
        for i in range(4):
            a, b = poly[i], poly[(i + 1) % 4]
            ax, ay = b[1] - a[1], a[0] - b[0]
            pa = [ax * x + ay * y for x, y in p]
            qa = [ax * x + ay * y for x, y in q]
            if max(pa) < min(qa) or max(qa) < min(pa):
                return False
    return True


def fmt(v, nd=4):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def joined(vals, nd=4):
    return ";".join(fmt(v, nd) for v in vals)


# ---------------------------------------------------------------- source
src = ET.parse(SRC).getroot()
by_id = {el.get("id"): el for el in src.iter() if el.get("id")}


def raw(eid, recolor=None, **attrs):
    el = by_id[eid]
    text = ET.tostring(el, encoding="unicode")
    text = re.sub(r'\s(?:xmlns(?::\w+)?|id)="[^"]*"', "", text)
    text = text.replace("ns0:", "")
    for a, b in (recolor or {}).items():
        text = text.replace(a, b)
    if attrs:
        extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items())
        text = re.sub(r"^<(\w+)", lambda m: f"<{m.group(1)}{extra}", text, count=1)
    return text.strip()


def attrs_of(eid, drop=("id", "d"), recolor=None):
    out = []
    for k, v in by_id[eid].attrib.items():
        if k in drop:
            continue
        out.append(f'{k}="{(recolor or {}).get(v, v)}"')
    return " ".join(out)


def rect_of(eid):
    el = by_id[eid]
    x, y = float(el.get("x", 0)), float(el.get("y", 0))
    w, h = float(el.get("width")), float(el.get("height"))
    pad = 0.5 if el.get("stroke") else 0.0      # Figma strokes are centred on the edge
    return dict(x=x - pad, y=y - pad, w=w + 2 * pad, h=h + 2 * pad, rx=el.get("rx", "7.5"),
                stroke=bool(el.get("stroke")))


def tip_of(eid):
    """Rightmost point of an arrowhead path."""
    return max(pt[0] for seg in parse_d(by_id[eid].get("d")) for pt in seg[1:])


# ---------------------------------------------------------------- vehicles and their paths
# The trajectory line is attached to the centre of each car's rear face: the motion
# path starts at the rear of the box, runs through the box to its front, then follows
# the drawn trajectory (a straight segment bridges any gap between box and line).
# The car's rear point moves along this path and its front stays on the path too (the
# body is a chord of the path), so the car follows the line like a vehicle tracking a
# lane-change trajectory instead of swinging its nose off the line on curves.  The trail
# grows from where the car started up to its rear.  Each car drives until its front
# reaches the end of its path.
VEH = {
    #        box            trajectory   end of motion (x)
    "a_red": ("Rectangle_9", "Vector_17", PW - 8),   # run on so the car settles level in its new lane
    "a_blue": ("Rectangle_11", "Vector_19", tip_of("Vector_21")),
    "b_red": ("Rectangle_8", "Vector_16", None),
    "b_blue": ("Rectangle_10", "Vector_18", None),
    "c_red": ("Rectangle_3", "Vector_6", tip_of("Vector_7")),
    "c_blue": ("Rectangle_4", "Vector_8", rect_of("Rectangle_5")["x"] + rect_of("Rectangle_5")["w"]),
}

# (a): the drawn lane change ends at the panel edge, which would leave the car tilted
# when it stops; in the animation it finishes a little earlier so the car settles level.
LANE_CHANGE_END = {"a_red": 380.0}


def squeeze(segs, x_to):
    """Compress the path horizontally (from its first bend) so it ends at x_to."""
    x0 = next(sg[1][0] for sg in segs if sg[0] == "C")
    x1 = segs[-1][-1][0]
    k = (x_to - x0) / (x1 - x0)
    f = lambda pt: (x0 + (pt[0] - x0) * k, pt[1]) if pt[0] > x0 else pt
    return [(sg[0], *[f(pt) for pt in sg[1:]]) for sg in segs]


PATH, BOX, TRAVEL = {}, {}, {}
for key, (box_id, traj_id, end_x) in VEH.items():
    box = rect_of(box_id)
    BOX[key] = box
    cy = box["y"] + box["h"] / 2
    rear, front = (box["x"], cy), (box["x"] + box["w"], cy)
    segs = parse_d(by_id[traj_id].get("d"))
    if key in LANE_CHANGE_END:
        segs = squeeze(segs, LANE_CHANGE_END[key])
    start = segs[0][1]
    if math.dist(front, start) > 1.5:
        print(f"{key}: bridged {math.dist(front, start):.1f}px between box front and trajectory")
        segs = [("L", front, start)] + segs
    else:
        segs = [(segs[0][0], front, *segs[0][2:])] + segs[1:]
    segs = [("L", rear, front)] + segs
    last = segs[-1][-1]
    if end_x is not None and end_x > last[0] + 0.5:
        segs = segs + [("L", last, (end_x, last[1]))]
    PATH[key] = Poly(segs)


def _on_path(poly, s):
    """Point at arclength s, continuing straight past the end of the path."""
    if s <= poly.length:
        return poly.at(s)[0]
    (x, y), h = poly.at(poly.length)
    return (x + (s - poly.length) * math.cos(h), y + (s - poly.length) * math.sin(h))


def front_at(key, s):
    """Front point of car `key` (one car-length ahead on the path) when its rear is at arclength s."""
    poly, w = PATH[key], BOX[key]["w"]
    rear = poly.at(s)[0]
    lo, hi = s, s + 2 * w
    for _ in range(40):
        mid = (lo + hi) / 2
        if math.dist(_on_path(poly, mid), rear) < w:
            lo = mid
        else:
            hi = mid
    return _on_path(poly, (lo + hi) / 2)


def heading_at(key, s):
    (rx, ry), (fx, fy) = PATH[key].at(s)[0], front_at(key, s)
    return math.atan2(fy - ry, fx - rx)


def body(key, s):
    """Footprint of car `key` when its rear point is at arclength s of its path."""
    b = BOX[key]
    return car_poly(front_at(key, s), heading_at(key, s), b["w"], b["h"])


for key in VEH:
    # rear arclength at which the front reaches the end of the path
    poly, w = PATH[key], BOX[key]["w"]
    lo, hi = max(0.0, poly.length - 2 * w), poly.length - w
    for _ in range(40):
        mid = (lo + hi) / 2
        if math.dist(poly.at(mid)[0], poly.at(poly.length)[0]) > w:
            lo = mid
        else:
            hi = mid
    TRAVEL[key] = (lo + hi) / 2

# TTC centrelines in source coordinates (the export outlined (a) and (c); these are
# the mid-lines of those outlines)
TTC_SRC = {
    "a": Poly([("C", (463, 82), (516, 83), (566.1, 94.9), (610.8, 104.9)),
               ("C", (610.8, 104.9), (655.5, 114.9), (694.75, 123), (726, 116.5))]),
    "b": Poly(parse_d(by_id["Vector_26"].get("d"))),
    "c": Poly([("C", (463, 531), (494, 532), (519.5, 553), (541.75, 574)),
               ("C", (541.75, 574), (552.95, 584.5), (563.2, 595), (572.97, 603)),
               ("C", (572.97, 603), (582.75, 611), (591.99, 616.5), (601, 617)),
               ("C", (601, 617), (610.5, 617.5), (619.5, 614.1), (628.6, 608.6)),
               ("C", (628.6, 608.6), (637.75, 603), (647, 595.25), (657, 587)),
               ("C", (657, 587), (677, 570.5), (700, 552), (731, 545))]),
}
TTC = {r: TTC_SRC[r].mapped(lambda p, r=r: (mx(p[0]), my(p[1], r))) for r in TTC_SRC}
TTC_END = {"a": 726, "b": 687, "c": 731}
TTC_COLOR = {"a": GRAY, "b": GRAY, "c": BLUE}


def x_where(curve, y_target, x_from, x_to, rising=True):
    """First x in [x_from, x_to] where the curve crosses y_target (rising = y increasing)."""
    prev = curve.y_at_x(x_from)
    x = x_from
    while x <= x_to:
        y = curve.y_at_x(x)
        if (rising and prev < y_target <= y) or (not rising and prev >= y_target > y):
            return x
        prev = y
        x += 0.25
    return None


# zone entries (source coordinates): TTC < 3 s is the band within ZONE_H of the bottom
b_enter = x_where(TTC_SRC["b"], 422 - ZONE_H, 465, 687)
c_enter = x_where(TTC_SRC["c"], 649 - ZONE_H, 463, 731)
c_exit = x_where(TTC_SRC["c"], 649 - ZONE_H, 601, 731, rising=False)
T_REACT = t_of_x(c_enter)      # the reactive agent responds once TTC drops below 3 s

# ---------------------------------------------------------------- (b): find first contact
T_CRASH = t_of_x(687)          # the TTC curve in (b) ends at the collision
u_contact = None          # both cars cover the same share of their travel
for i in range(1, 2001):
    u = i / 2000
    if overlap(body("b_red", u * TRAVEL["b_red"]), body("b_blue", u * TRAVEL["b_blue"])):
        u_contact = u
        break
assert u_contact, "cars in (b) never touch"
rf = front_at("b_red", u_contact * TRAVEL["b_red"])
bf = front_at("b_blue", u_contact * TRAVEL["b_blue"])
CRASH_PT = ((rf[0] + bf[0]) / 2, (rf[1] + bf[1]) / 2)


def pend(key, share=1.0):
    """keyPoints progress of car `key` after `share` of its travel."""
    return share * TRAVEL[key] / PATH[key].length


# ---------------------------------------------------------------- motion profiles
def profile(t0, t1, p_end, f=lambda u: u):
    """Sampled (time, progress) pairs over the whole loop."""
    ts, ps = [0.0, t0], [0.0, 0.0]
    for i in range(1, N_SAMPLES + 1):
        u = i / N_SAMPLES
        ts.append(t0 + (t1 - t0) * u)
        ps.append(p_end * f(u))
    ts.append(1.0)
    ps.append(p_end)
    return ts, ps


def cruise_then_brake(t0, t_brake, t1):
    """Constant speed until t_brake, then constant deceleration to a stop at t1 (u in [0,1])."""
    ub = (t_brake - t0) / (t1 - t0)
    total = ub + (1 - ub) / 2

    def f(u):
        if u <= ub:
            return u / total
        v = (u - ub) / (1 - ub)
        return (ub + (1 - ub) * (v - v * v / 2)) / total
    return f


PROFILES = {
    "a_red": profile(K0, K1, pend("a_red")),
    "a_blue": profile(K0, K1, pend("a_blue")),
    "b_red": profile(K0, T_CRASH, pend("b_red", u_contact)),
    "b_blue": profile(K0, T_CRASH, pend("b_blue", u_contact)),
    "c_red": profile(K0, K1, pend("c_red")),
    "c_blue": profile(K0, K1, pend("c_blue"), cruise_then_brake(K0, T_REACT, K1)),
}

# sanity: (c) must stay collision-free
for pr, pb in zip(PROFILES["c_red"][1], PROFILES["c_blue"][1]):
    assert not overlap(body("c_red", pr * PATH["c_red"].length), body("c_blue", pb * PATH["c_blue"].length)), \
        "cars in (c) overlap"


def anim(attr, ts, vals, nd=3):
    return (f'<animate attributeName="{attr}" dur="{DUR}s" repeatCount="indefinite" calcMode="linear" '
            f'keyTimes="{joined(ts)}" values="{joined(vals, nd)}"/>')


def step_anim(attr, pairs, nd=3):
    return anim(attr, [p[0] for p in pairs], [p[1] for p in pairs], nd)


def time_when(key, arclen):
    """First loop time at which car `key`'s rear reaches arclength `arclen`."""
    poly, (ts, ps) = PATH[key], PROFILES[key]
    for (t0, p0), (t1, p1) in zip(zip(ts, ps), zip(ts[1:], ps[1:])):
        s0, s1 = p0 * poly.length, p1 * poly.length
        if s0 <= arclen <= s1 and s1 > s0:
            return t0 + (t1 - t0) * (arclen - s0) / (s1 - s0)
    return None


# ---------------------------------------------------------------- builders
def car(key, color, extras="", overlay=""):
    """A car whose rear point follows its path.  `extras` turn with the body, `overlay` only translates."""
    b, (ts, ps) = BOX[key], PROFILES[key]
    st = f' stroke="{color}"' if b["stroke"] else ""
    w, h = b["w"] - (1 if b["stroke"] else 0), b["h"] - (1 if b["stroke"] else 0)
    angles = [math.degrees(heading_at(key, p * PATH[key].length)) for p in ps]
    return (f'<g><animateMotion dur="{DUR}s" repeatCount="indefinite" calcMode="linear" '
            f'path="{PATH[key].d()}" keyTimes="{joined(ts)}" keyPoints="{joined(ps)}"/>'
            f'<g><animateTransform attributeName="transform" type="rotate" dur="{DUR}s" repeatCount="indefinite" '
            f'calcMode="linear" keyTimes="{joined(ts)}" values="{joined(angles, 2)}"/>'
            f'<rect x="{fmt(0.5 if b["stroke"] else 0)}" y="{fmt(-h / 2)}" width="{fmt(w)}" height="{fmt(h)}" '
            f'rx="{b["rx"]}" fill="{color}"{st}/>{extras}</g>{overlay}</g>')


def halo(w, h, color, at, pulses=2, gap=0.07):
    """Glowing outline that pulses out from a car body (local frame: rear centre at the origin)."""
    kt, sc, op = [0.0], [1.0], [0.0]
    for k in range(pulses):
        a = at + k * gap
        kt += [a, a + 0.001, a + 0.065]
        sc += [1.0, 1.0, 1.45]
        op += [0.0, 0.9, 0.0]
    kt.append(1.0)
    sc.append(1.45)
    op.append(0.0)
    return (f'<g transform="translate({fmt(w / 2)} 0)"><g>'
            f'<animateTransform attributeName="transform" type="scale" dur="{DUR}s" repeatCount="indefinite" '
            f'calcMode="linear" keyTimes="{joined(kt)}" values="{joined(sc, 3)}"/>'
            f'<rect x="{fmt(-w / 2 - 4)}" y="{fmt(-h / 2 - 4)}" width="{fmt(w + 8)}" height="{fmt(h + 8)}" '
            f'rx="11" stroke="{color}" stroke-width="3" opacity="0">{anim("opacity", kt, op)}</rect></g></g>')


def chip(label, color, cx, cy, width, at):
    """Pill label that pops in at loop time `at` and stays for the rest of the loop."""
    show = [(0, 0), (at, 0), (at + 0.02, 1), (1, 1)]
    return (f'<g transform="translate({fmt(cx)} {fmt(cy)})"><g opacity="0">{step_anim("opacity", show)}'
            f'<animateTransform attributeName="transform" type="scale" dur="{DUR}s" repeatCount="indefinite" '
            f'calcMode="linear" keyTimes="0;{fmt(at)};{fmt(at + 0.025)};{fmt(at + 0.045)};1" values="0.6;0.6;1.15;1;1"/>'
            f'<rect x="{fmt(-width / 2)}" y="-10.5" width="{fmt(width)}" height="21" rx="10.5" fill="{color}"/>'
            f'<text x="0" y="4.5" class="chip" text-anchor="middle">{label}</text></g></g>')


def cut_in_time(key):
    """Loop time at which the adversarial car starts its lane change (its front reaches the first bend)."""
    segs = PATH[key].segs
    i = next(k for k, sg in enumerate(segs) if sg[0] == "C")
    return time_when(key, Poly(segs[:i]).length - BOX[key]["w"])


def cut_in_car(key):
    """Adversarial car that glows and shows a 'Cut-in' tag as it starts to cut in."""
    b, t = BOX[key], cut_in_time(key)
    return car(key, RED, halo(b["w"], b["h"], RED, t), chip("Cut-in", RED, b["w"] / 2, -30, 60, t))


def trail(key, traj_id, color):
    poly, (ts, ps) = PATH[key], PROFILES[key]
    # the trail grows from the car's start and ends exactly at its rear (the round cap tucks under the body)
    offs = [1 - p for p in ps]
    return (f'<path d="{poly.d()}" {attrs_of(traj_id, recolor={BLUE: color})} pathLength="1" '
            f'stroke-dasharray="1 2" stroke-dashoffset="1">{anim("stroke-dashoffset", ts, offs, 4)}</path>')


def still_trail(traj_id, key, color):
    return f'<path d="{by_id[traj_id].get("d")}" {attrs_of(traj_id, recolor={BLUE: color})}/>'


def still_car(key, color, opacity=None):
    b = BOX[key]
    st = f' stroke="{color}"' if b["stroke"] else ""
    pad = 0.5 if b["stroke"] else 0
    op = f' fill-opacity="{opacity}"' if opacity else ""
    return (f'<rect x="{fmt(b["x"] + pad)}" y="{fmt(b["y"] + pad)}" width="{fmt(b["w"] - 2 * pad)}" '
            f'height="{fmt(b["h"] - 2 * pad)}" rx="{b["rx"]}" fill="{color}"{op}{st}/>')


def reveal_clip(cid, t_end=K1):
    full = 4 + (AX1 - AX0) * (t_end - K0) / W
    return (f'<clipPath id="{cid}"><rect x="{fmt(mx(AX0 - 4))}" y="{CT - 10}" height="{CB - CT + 24}" width="0">'
            f'{step_anim("width", [(0, 0), (K0, 0), (t_end, full * SX), (1, full * SX)])}</rect></clipPath>')


def ttc_dot(row, color, tail=""):
    x_end = TTC_END[row]
    t_end = t_of_x(x_end)
    curve = TTC_SRC[row]
    ts, xs, ys = [0.0], [AX0], [curve.y_at_x(AX0 + 0.5)]
    for i in range(N_SAMPLES + 1):
        u = i / N_SAMPLES
        x = AX0 + (x_end - AX0) * u
        ts.append(K0 + (t_end - K0) * u)
        xs.append(x)
        ys.append(curve.y_at_x(x))
    ts.append(1.0)
    xs.append(xs[-1])
    ys.append(ys[-1])
    xs = [mx(x) for x in xs]
    ys = [my(y, row) for y in ys]
    return (f'<circle r="6" fill="{color}" stroke="#fff" stroke-width="2.5" cx="{fmt(xs[0], 2)}" cy="{fmt(ys[0], 2)}">'
            f'{anim("cx", ts, xs, 2)}{anim("cy", ts, ys, 2)}{tail}</circle>')


def pop(eid, center, at, to, opacity=1):
    """A star that pops in at loop time `at` (scaled about its centre)."""
    cx, cy = center
    tx, ty = to
    return (f'<g transform="translate({fmt(tx, 2)} {fmt(ty, 2)})"><g>'
            f'<animateTransform attributeName="transform" type="scale" dur="{DUR}s" repeatCount="indefinite" '
            f'calcMode="linear" keyTimes="0;{fmt(at)};{fmt(at + 0.025)};{fmt(at + 0.045)};1" values="0;0;1.3;1;1"/>'
            f'<path d="{by_id[eid].get("d")}" {attrs_of(eid)} transform="translate({-cx} {-cy})" opacity="{opacity}"/></g></g>')


def fade_in(inner, at, length=0.03):
    return f'<g opacity="0">{step_anim("opacity", [(0, 0), (at, 0), (at + length, 1), (1, 1)])}{inner}</g>'


def zone_rect(extra=""):
    return f'<rect x="{fmt(mx(AX0))}" y="{CB - ZONE_H}" width="{fmt((AX1 - AX0) * SX)}" height="{ZONE_H}" {extra}/>'


def zone_flash(t_on, t_off=None):
    pairs = [(0, 0), (t_on, 0), (t_on + 0.02, 1)]
    if t_off:
        pairs += [(t_off, 1), (t_off + 0.02, 0)]
    pairs.append((1, pairs[-1][1]))
    return (f'<rect x="{fmt(mx(AX0))}" y="{CB - ZONE_H}" width="{fmt((AX1 - AX0) * SX)}" height="{ZONE_H}" '
            f'fill="#E04045" fill-opacity="0.22" opacity="0">{step_anim("opacity", pairs)}</rect>')


def chart_base():
    ax = "#1E2329"
    return (
        zone_rect('fill="#E04045" fill-opacity="0.25"')
        + f'<path d="M{CX0} {CB}V{CT}M{CX0 - 6.4} {CT + 6.4}L{CX0} {CT}L{CX0 + 6.4} {CT + 6.4}" '
          f'stroke="{ax}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        + f'<path d="M{CX0} {CB}H{CX1}M{CX1 - 6.4} {CB - 6.4}L{CX1} {CB}L{CX1 - 6.4} {CB + 6.4}" '
          f'stroke="{ax}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        + f'<text x="{CX0 + 14}" y="{CT + 17}" class="lbl">Inter-vehicle TTC</text>'
        + f'<text x="{CX0 + 6}" y="{CB - ZONE_H + 20}" class="lbl zone">&lt; 3 s</text>'
        + f'<text x="{CX1}" y="{CB + 21}" class="lbl" text-anchor="end">Time</text>'
    )


def scene(row, inner):
    return f'<g transform="translate(0 {-ROWS[row]["top"]})">{inner}</g>'


def pulse_ring(cx, cy, r0, at, color=BLUE, times=2, gap=0.07):
    """Expanding ring(s) centred on (cx, cy) starting at loop time `at`."""
    kt, sc, op = [0.0], [1.0], [0.0]
    for k in range(times):
        a = at + k * gap
        kt += [a, a + 0.001, a + 0.06]
        sc += [1.0, 1.0, 1.9]
        op += [0.0, 0.85, 0.0]
    kt.append(1.0)
    sc.append(1.9)
    op.append(0.0)
    return (f'<g transform="translate({fmt(cx, 2)} {fmt(cy, 2)})"><g>'
            f'<animateTransform attributeName="transform" type="scale" dur="{DUR}s" repeatCount="indefinite" '
            f'calcMode="linear" keyTimes="{joined(kt)}" values="{joined(sc, 3)}"/>'
            f'<circle r="{r0}" fill="none" stroke="{color}" stroke-width="2.5" opacity="0">'
            f'{anim("opacity", kt, op)}</circle></g></g>')


# ---------------------------------------------------------------- panels
loop_fade = step_anim("opacity", [(0, 0), (FADE_IN, 1), (FADE_OUT0, 1), (FADE_OUT1, 0), (1, 0)])


def ttc_path(row):
    return (f'<path d="{TTC[row].d()}" stroke="{TTC_COLOR[row]}" stroke-width="5.5" '
            f'stroke-linecap="round" fill="none"/>')


def panel(row, scene_base, still, motion, label, defs=""):
    return (
        f'<svg class="concept-svg" viewBox="0 0 {PW} {fmt(PH)}" fill="none" role="img" aria-label="{label}" '
        f'xmlns="http://www.w3.org/2000/svg">'
        f'<defs>{defs}</defs>'
        f'{scene(row, scene_base)}{chart_base()}'
        f'<g class="still">{still}</g>'
        f'<g class="motion" opacity="0">{loop_fade}{motion}</g>'
        f'</svg>'
    )


# (a) insufficient threat -------------------------------------------------------------
a_still = (scene("a", still_trail("Vector_17", "a_red", RED) + still_trail("Vector_19", "a_blue", GRAY)
                 + raw("Vector_21", recolor={BLUE: GRAY})
                 + still_car("a_red", RED) + still_car("a_blue", GRAY))
           + ttc_path("a"))
a_motion = (scene("a", trail("a_red", "Vector_17", RED) + trail("a_blue", "Vector_19", GRAY)
                  + car("a_blue", GRAY) + cut_in_car("a_red"))
            + f'<g clip-path="url(#ca-rev)">{ttc_path("a")}</g>'
            + ttc_dot("a", GRAY))
PANEL_A = panel("a", raw("Group 10"), a_still, a_motion,
                "The adversarial car changes lanes far ahead; time-to-collision never drops below 3 seconds.",
                reveal_clip("ca-rev"))

# (b) unavoidable collision -----------------------------------------------------------
star4_to = (mx(685), my(422, "b"))
b_still = (scene("b", still_trail("Vector_16", "b_red", RED) + still_trail("Vector_18", "b_blue", GRAY)
                 + still_car("b_red", RED) + still_car("b_blue", GRAY) + raw("Star_3"))
           + ttc_path("b")
           + f'<path d="{by_id["Star_4"].get("d")}" fill="{STAR_RED}" '
             f'transform="translate({fmt(star4_to[0] - 685, 2)} {fmt(star4_to[1] - 422, 2)})"/>')
b_motion = (zone_flash(t_of_x(b_enter))
            + scene("b", trail("b_red", "Vector_16", RED) + trail("b_blue", "Vector_18", GRAY)
                    + car("b_blue", GRAY) + cut_in_car("b_red")
                    + pop("Star_3", (384, 382), T_CRASH, CRASH_PT))
            + f'<g clip-path="url(#cb-rev)">{ttc_path("b")}</g>'
            + ttc_dot("b", GRAY, step_anim("opacity", [(0, 1), (T_CRASH, 1), (T_CRASH + 0.005, 0), (1, 0)]))
            + pop("Star_4", (685, 422), T_CRASH, star4_to))
PANEL_B = panel("b", raw("Group 11"), b_still, b_motion,
                "The cut-in leaves no time to react: time-to-collision falls to zero and the cars collide.",
                reveal_clip("cb-rev"))

# (c) safety-critical interaction ------------------------------------------------------
cb = BOX["c_blue"]
cw = cb["w"]
T_STOP = K1


def brake_lights():
    """Brake lights at the rear of the reactive car, lit while it decelerates."""
    on = [(0, 0), (T_REACT, 0), (T_REACT + 0.01, 1), (T_STOP, 1), (T_STOP + 0.05, 0.0), (1, 0)]
    lights = ""
    for y in (-cb["h"] / 2 + 4, cb["h"] / 2 - 10):
        lights += (f'<rect x="-3" y="{fmt(y - 2)}" width="9" height="10" rx="4" fill="#FF3B30" opacity="0.35"/>'
                   f'<rect x="0.5" y="{fmt(y)}" width="4.5" height="6" rx="1.5" fill="#FF3B30"/>')
    return f'<g opacity="0">{step_anim("opacity", on)}{lights}</g>'


# the blue arrowhead appears once the car's rear passes the end of the drawn line
t_arrow_c = time_when("c_blue", parse_d(by_id["Vector_8"].get("d"))[-1][-1][0] - PATH["c_blue"].pts[0][0])
react_pt = (mx(c_enter), my(649 - ZONE_H, "c"))
c_still = (scene("c", still_trail("Vector_6", "c_red", RED) + raw("Vector_7")
                 + still_trail("Vector_8", "c_blue", BLUE) + raw("Vector_9")
                 + still_car("c_red", RED) + still_car("c_blue", BLUE) + raw("Rectangle_5"))
           + ttc_path("c"))
c_motion = (zone_flash(t_of_x(c_enter), t_of_x(c_exit))
            + scene("c", trail("c_red", "Vector_6", RED) + trail("c_blue", "Vector_8", BLUE)
                    + fade_in(raw("Vector_9"), t_arrow_c, 0.01)
                    + car("c_blue", BLUE, halo(cw, cb["h"], BLUE, T_REACT) + brake_lights(),
                          chip("Evasive response", BLUE, cw / 2, 29.5, 116, T_REACT))
                    + cut_in_car("c_red"))
            + f'<g clip-path="url(#cc-rev)">{ttc_path("c")}</g>'
            + pulse_ring(*react_pt, 9, T_REACT)
            + ttc_dot("c", BLUE))
PANEL_C = panel("c", raw("Rectangle_2") + raw("Vector"), c_still, c_motion,
                "Time-to-collision drops below 3 seconds; the reactive car brakes and the collision is avoided.",
                reveal_clip("cc-rev"))

# ---------------------------------------------------------------- inject into the page
html = HTML.read_text(encoding="utf-8")
# panel (c) is a video of a real JARD scenario now (scripts/build_case_video.py), so only (a) and (b) are injected
for row, svg in (("a", PANEL_A), ("b", PANEL_B)):
    pat = re.compile(rf"(<!-- concept-panel:{row} -->).*?(<!-- /concept-panel:{row} -->)", re.S)
    assert pat.search(html), f"marker for panel {row} missing in index.html"
    html = pat.sub(lambda m: m.group(1) + "\n          " + svg + "\n          " + m.group(2), html)
HTML.write_text(html, encoding="utf-8")

print(f"panels: a {len(PANEL_A) / 1024:.1f} KB, b {len(PANEL_B) / 1024:.1f} KB, c {len(PANEL_C) / 1024:.1f} KB -> {HTML.relative_to(ROOT)}")
print(f"(b) contact at {u_contact:.3f} of travel, point {CRASH_PT[0]:.1f},{CRASH_PT[1]:.1f}, loop time {T_CRASH:.3f}")
print("cut-in starts at t=" + ", ".join(f"{k} {cut_in_time(k):.3f}" for k in ("a_red", "b_red", "c_red")))
print(f"(c) TTC < 3 s from x={c_enter:.1f} (t={T_REACT:.3f}) to x={c_exit:.1f}; arrow passed at t={t_arrow_c:.3f}")
