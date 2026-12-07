"""Render the three panels of the hero figure as videos of scenarios from the data, each with its inter-vehicle TTC below.

    (a) Insufficient threat          a logged nuPlan scene: the adversarial car A changes into the reactive car R's lane
                                     ahead of R and stays faster than R; R never brakes and no collision course ever
                                     arises  (a lane change, not a cut-in)
    (b) Unavoidable collision        a generated scenario in which A steers into R driving beside it: a collision no
                                     reference driver prevents  (a collision, not called a cut-in)
    (c) Safety-critical interaction  a JARD cut-in from the fine-tuning data: a large vehicle in the next lane moves in a
                                     few metres ahead of R, time-to-collision falls to 2.4 s, R brakes harder and then
                                     follows it

Every video is centred on the reactive car R: R stays at the same place of the frame and the road moves under it.

Input: scripts/hero_cases/case_{a,b,c}.json -- the tracks of all vehicles (one state every 0.5 s) and the map around
the scene, in metres in the view frame (origin: R at the onset of the interaction, x axis: R's heading there), and the
part of the scenario that is shown ("window_s").  The case files were extracted once from the evaluation data and the
nuPlan maps ("set" / "scene" in a file name the scenario); this script needs nothing else.

TTC as plotted: the usual time-to-collision under constant velocity, for the pair A and R, as nuPlan's time-to-collision
metric projects its vehicles.  At every moment both are carried on at their present speed and heading; the TTC is the
time until their boxes first touch (ttc_now).  If they never touch, or only after more than 9 s (the top of the chart),
there is no value: a dotted line along the top of the chart, "no collision course" -- dotted along the top only.
The curve is joined to that line in its own colour: a TTC that comes down from above 9 s meets the top line by itself,
as in (b); this TTC can also appear and end at a finite value (the two boxes' paths start or stop crossing while the
vehicles are close), as in (c), and there the curve runs straight up to the top line at that moment.  The states
between the 0.5 s steps are the ones the video shows (cubic splines); in (c) the whole curve lies between the steps
at 4.5 s and 5.5 s, with one state of the data (5.0 s, 2.4 s) on it.
(Until 2026-12-06 the chart showed the quantity of the paper's Conflict criterion with a 9 s look-ahead -- R's nominal
continuation against A's actual later track --, which counts down to a collision long before A starts its maneuver:
5.4 s -> 0 in (b) while the two drive side by side.)

Output: site/media/hero_{a,b,c}.mp4 (+ poster .jpg, the last frame), 880 x 744, 8 s each so that the loops stay together.

Run:  python scripts/build_hero_videos.py            (needs matplotlib, scipy, and ffmpeg with libx264)
      python scripts/build_hero_videos.py --frame c 4.5 out.png      one frame of one case
"""
import json
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib import transforms as mtransforms
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import FancyBboxPatch, Polygon, Rectangle
import numpy as np
from scipy.interpolate import CubicSpline

from map_draw import draw_map

ROOT = Path(__file__).resolve().parent.parent
CASE_DIR = ROOT / "scripts" / "hero_cases"
OUT_DIR = ROOT / "site" / "media"

# ---------------------------------------------------------------- look (the page's fonts: Source Sans 3, IBM Plex Mono)
for ttf in sorted((ROOT / "scripts" / "fonts").glob("*.ttf")):
    font_manager.fontManager.addfont(str(ttf))
plt.rcParams["font.family"] = ["Source Sans 3", "DejaVu Sans"]
MONO = ["IBM Plex Mono", "DejaVu Sans Mono"]

W_PX, H_PX, FPS = 880, 744, 30
SCENE_H = 448                       # px of the frame taken by the scene; the TTC chart has the rest
CHART_H = H_PX - SCENE_H
VIEW_W = 38.0                       # metres across the frame
R_AT = 0.36                         # R sits at this fraction of the frame width
TOTAL = 8.0                         # seconds per video (window + hold on the last frame)
TTC_TOP = 9.0                       # seconds at the top of the TTC chart; a later contact is not drawn
TTC_SUB = 10                        # TTC values per video frame
BG, ROAD, WALK, CROSS = "#E3E7EC", "#FBFCFD", "#D6DCE3", "#E9EDF1"
LINE, CONN, EDGE, OTHER = "#B9C0C8", "#E1E5EA", "#9AA3AE", "#8D96A3"
RED, BLUE, INK, GRAY, CRASH, LABEL = "#F2437D", "#437DF2", "#1E2329", "#555A61", "#E5484D", "#6a7380"

LOOK = {   # per case: the chips, the colour of the TTC curve, and how far the camera sits to R's left (metres)
    # only (c) is a cut-in: (a) is a lane change far ahead, (b) is a collision and gets no chip before it happens
    "a": dict(a_chip="Lane change", r_chip=None, end=None, curve=GRAY, cam_dy=0.0),
    "b": dict(a_chip=None, r_chip=None, end="Collision", curve=GRAY, cam_dy=4.5),
    "c": dict(a_chip="Cut-in", r_chip="Evasive response", end=None, curve=BLUE, cam_dy=-0.5),
}


def ease(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def box(x, y, h, L, W):
    """Corners of a vehicle box, counter-clockwise."""
    c, s = np.cos(h), np.sin(h)
    return np.array([[x + c * dx - s * dy, y + s * dx + c * dy] for dx, dy in
                     ((L / 2, W / 2), (-L / 2, W / 2), (-L / 2, -W / 2), (L / 2, -W / 2))])


def overlap_centre(p, q):
    """Centre of the overlap of two convex polygons (Sutherland-Hodgman); None if they do not overlap."""
    out = [np.asarray(v, float) for v in p]
    for i in range(len(q)):
        a, e = q[i], q[(i + 1) % len(q)] - q[i]
        src, out = out, []
        for j in range(len(src)):
            u, v = src[j], src[(j + 1) % len(src)]
            su, sv = e[0] * (u[1] - a[1]) - e[1] * (u[0] - a[0]), e[0] * (v[1] - a[1]) - e[1] * (v[0] - a[0])
            if su >= 0:
                out.append(u)
            if su * sv < 0:
                out.append(u + (v - u) * su / (su - sv))
        if not out:
            return None
    return np.mean(out, 0) if len(out) >= 3 else None


def ttc_now(pa, ha, va, La, Wa, pr, hr, vr, Lr, Wr):
    """Time until the boxes of two vehicles first touch if both keep their present speed and heading (position, heading,
    speed, length, width of each); nan if they never do, 0 if they touch already.  Boxes that move without turning
    overlap exactly while their projections overlap on each of the four box axes, and on one axis that is a single
    interval of time."""
    ua, ur = np.array([np.cos(ha), np.sin(ha)]), np.array([np.cos(hr), np.sin(hr)])
    na, nr = np.array([-ua[1], ua[0]]), np.array([-ur[1], ur[0]])
    apart, closing = np.asarray(pa, float) - np.asarray(pr, float), va * ua - vr * ur
    lo, hi = 0.0, np.inf
    for e in (ua, na, ur, nr):
        reach = 0.5 * (La * abs(e @ ua) + Wa * abs(e @ na) + Lr * abs(e @ ur) + Wr * abs(e @ nr))
        c0, c1 = float(e @ apart), float(e @ closing)
        if abs(c1) < 1e-9:
            if abs(c0) > reach:
                return np.nan
            continue
        t1, t2 = (-reach - c0) / c1, (reach - c0) / c1
        lo, hi = max(lo, min(t1, t2)), min(hi, max(t1, t2))
        if lo > hi:
            return np.nan
    return lo


def runs(flag):
    """[(first, last + 1), ...] of the stretches where flag is True."""
    d = np.diff(np.r_[False, flag, False].astype(int))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def since(ts, i0, t_first):
    """When the stretch that starts at index i0 of the times ts began: the last time before it, or t_first for the first one."""
    return ts[i0 - 1] if i0 > 0 else t_first


class Case:
    def __init__(self, cid):
        d = json.loads((CASE_DIR / f"case_{cid}.json").read_text())
        self.id, self.d, self.look = cid, d, LOOK[cid]
        self.dt = d["step_s"]
        self.t0 = d["onset_s"]
        self.t_from, self.t_to = d["window_s"]
        self.contact = d["contact_s"]
        self.tracks = []
        for ag in d["agents"]:
            ts = np.array(ag["steps"]) * self.dt
            P = np.array(ag["xy"])
            v = CubicSpline(ts, np.array(ag["speed"]))
            self.tracks.append(dict(role=ag["role"], ts=ts, x=CubicSpline(ts, P[:, 0]), y=CubicSpline(ts, P[:, 1]),
                                    h=CubicSpline(ts, np.array(ag["heading"])), v=v, acc=v.derivative(),
                                    L=ag["length"], W=ag["width"]))
        self.A = next(t for t in self.tracks if t["role"] == "A")
        self.R = next(t for t in self.tracks if t["role"] == "R")
        self.map = d["map"]                                        # layers as map_draw.py describes them
        # on which side of R the adversarial car starts: its chip goes on that side, R's chip on the other
        self.side = 1.0 if float(self.A["y"](self.t0)) >= float(self.R["y"](self.t0)) else -1.0
        # the moment R starts to brake after the onset (for its chip and glow)
        tt = np.arange(self.t0, self.t_to, 0.05)
        hard = np.where(self.R["acc"](tt) < -1.5)[0]
        self.t_react = float(tt[hard[0]]) if len(hard) else None

        # ---- TTC (module docstring), TTC_SUB values per frame so that a stretch begins and ends where it does in the motion shown;
        #      nan = the two never touch on their present courses
        self.frames = np.arange(self.t_from, self.t_to + 1e-9, 1 / FPS)
        tt = self.t_from + np.arange((len(self.frames) - 1) * TTC_SUB + 1) / (FPS * TTC_SUB)

        def now(tr, t):
            x, y, h = self.state(tr, t)
            return (x, y), h, max(float(tr["v"](t)), 0.0), tr["L"], tr["W"]
        y = np.array([ttc_now(*now(self.A, t), *now(self.R, t)) for t in tt])
        self.ttc_raw = y[::TTC_SUB].copy()                         # at the frames, as computed
        if self.contact is not None:                               # the boxes are in contact from here on
            y[tt >= self.contact - 1e-6] = 0.0
        self.y_max = TTC_TOP
        none = ~(y <= self.y_max)                                  # never, or later than the top of the chart
        # a TTC that comes down through the top of the chart (or leaves through it) gets a point on the top, so that its curve
        # starts there; a TTC that appears or ends at a smaller value has no such point: its curve starts or ends in mid-chart
        add = [i for i in range(1, len(tt)) if none[i] != none[i - 1] and np.isfinite(y[i]) and np.isfinite(y[i - 1])]
        cross = [tt[i - 1] + (tt[i] - tt[i - 1]) * (self.y_max - y[i - 1]) / (y[i] - y[i - 1]) for i in add]
        self.ttc_t = np.insert(tt, add, cross)
        self.ttc_none = np.insert(none, add, False)
        self.ttc_y = np.insert(np.where(none, self.y_max, y), add, self.y_max)
        # the smallest TTC of a scenario without contact, and when the two would have collided at the velocities of that moment
        self.t_min = self.y_min = None
        if self.contact is None and (~self.ttc_none).any():
            k = int(np.argmin(np.where(self.ttc_none, np.inf, self.ttc_y)))
            self.t_min, self.y_min = float(self.ttc_t[k]), float(self.ttc_y[k])

        # ---- camera: R at a fixed place; its small lateral motion is smoothed so that the road does not shake
        ry = self.R["y"](self.frames)
        k = int(FPS * 0.5)
        pad = np.r_[np.repeat(ry[:1], k), ry, np.repeat(ry[-1:], k)]
        ker = np.hanning(2 * k + 1)
        self.cam_y = np.convolve(pad, ker / ker.sum(), "valid") + self.look["cam_dy"]

    def state(self, tr, t):
        ts = tr["ts"]
        if t < ts[0] - 1e-6 or t > ts[-1] + 1e-6:
            return None
        k = int(np.clip(np.searchsorted(ts, t) - 1, 0, len(ts) - 2))
        if ts[k + 1] - ts[k] > 2.5 * self.dt:                      # not tracked for a while: not drawn in between
            return None
        return float(tr["x"](t)), float(tr["y"](t)), float(tr["h"](t))


fig = plt.figure(figsize=(W_PX / 100, H_PX / 100), dpi=100)
AX = fig.add_axes([0, CHART_H / H_PX, 1, SCENE_H / H_PX])          # the scene
CX = fig.add_axes([0, 0, 1, CHART_H / H_PX])                       # the TTC chart, drawn in pixels


def car(ax, x, y, h, L, W, color, z, alpha=1.0, lw=1.6, grow=0.0):
    p = FancyBboxPatch((-L / 2 - grow, -W / 2 - grow), L + 2 * grow, W + 2 * grow,
                       boxstyle=f"round,pad=0,rounding_size={0.45 + grow}", fc=color, ec="white" if grow == 0 else color,
                       lw=lw, alpha=alpha, zorder=z)
    p.set_transform(mtransforms.Affine2D().rotate(h).translate(x, y) + ax.transData)
    ax.add_patch(p)


def chip(ax, x, y, text, color, alpha, scale=1.0):
    if alpha <= 0.01:
        return
    ax.annotate(text, (x, y), ha="center", va="center", fontsize=22 * scale, fontweight="bold", color="white",
                alpha=alpha, zorder=30,
                bbox=dict(boxstyle="round,pad=0.34,rounding_size=0.9", fc=color, ec="none", alpha=alpha))


def star(cx, cy, r, n=8):
    ang = np.arange(2 * n) * np.pi / n - np.pi / 2
    rad = np.where(np.arange(2 * n) % 2 == 0, r, r * 0.45)
    return np.c_[cx + rad * np.cos(ang), cy + rad * np.sin(ang)]


def draw_scene(c, t, cam_y, burst=0.0):
    ax = AX
    ax.clear(); ax.set_axis_off(); ax.set_facecolor(BG)
    r = c.state(c.R, t); a = c.state(c.A, t)
    cx = r[0] + (0.5 - R_AT) * VIEW_W
    vh = VIEW_W * SCENE_H / W_PX
    ax.set_xlim(cx - VIEW_W / 2, cx + VIEW_W / 2); ax.set_ylim(cam_y - vh / 2, cam_y + vh / 2)
    ax.set_aspect("equal")
    ax.add_patch(Rectangle((cx - VIEW_W, cam_y - vh), 2 * VIEW_W, 2 * vh, fc=BG, ec="none", zorder=0))
    draw_map(ax, c.map)                                           # merged road surface, curb, separators, lane dividers

    for tr in c.tracks:                                           # the other vehicles
        if tr["role"] != "o":
            continue
        s = c.state(tr, t)
        if s and abs(s[0] - cx) < VIEW_W:
            car(ax, *s, tr["L"], tr["W"], OTHER, 6, alpha=0.75, lw=1.0)

    for tr, col in ((c.A, RED), (c.R, BLUE)):                     # where A and R have been
        ts = np.linspace(max(c.t_from - 2.0, tr["ts"][0]), t, 90)
        ax.plot(tr["x"](ts), tr["y"](ts), color=col, lw=4.6, alpha=0.5, solid_capstyle="round", zorder=7)

    look = c.look
    ga = ease((t - c.t0) / 0.35) if look["a_chip"] else 0.0       # A's maneuver has started
    gr = ease((t - c.t_react) / 0.35) if (c.t_react is not None and look["r_chip"]) else 0.0
    if ga > 0:
        car(ax, *a, c.A["L"], c.A["W"], RED, 8, alpha=ga * 0.22, lw=2.0, grow=0.55)
    if gr > 0:
        pulse = 0.5 + 0.5 * np.cos(2 * np.pi * (t - c.t_react) / 0.9)
        car(ax, *r, c.R["L"], c.R["W"], BLUE, 8, alpha=gr * (0.18 + 0.12 * pulse), lw=2.0, grow=0.55)
    car(ax, *a, c.A["L"], c.A["W"], RED, 10)
    car(ax, *r, c.R["L"], c.R["W"], BLUE, 10)
    if float(c.R["acc"](t)) < -0.8:                               # R's brake lights
        for sgn in (-1, 1):
            bl = FancyBboxPatch((-c.R["L"] / 2 - 0.06, sgn * (c.R["W"] / 2 - 0.42) - 0.24), 0.36, 0.48,
                                boxstyle="round,pad=0,rounding_size=0.12", fc="#FF3B30", ec="none", zorder=11)
            bl.set_transform(mtransforms.Affine2D().rotate(r[2]).translate(r[0], r[1]) + ax.transData)
            ax.add_patch(bl)
    for st, letter in ((a, "A"), (r, "R")):
        ax.text(st[0], st[1], letter, fontsize=21, fontweight="bold", color="white", ha="center", va="center_baseline",
                rotation=np.degrees(st[2]), rotation_mode="anchor", zorder=12)

    if look["a_chip"]:
        chip(ax, a[0], a[1] + c.side * 3.0, look["a_chip"], RED, ga * (1 - burst), 0.85 + 0.15 * ease((t - c.t0) / 0.25))
    if look["r_chip"] and gr > 0:
        chip(ax, r[0], r[1] - c.side * 3.0, look["r_chip"], BLUE, gr, 0.85 + 0.15 * ease((t - c.t_react) / 0.25))
    if burst > 0:                                                 # the collision, where the two boxes meet
        hit = overlap_centre(box(*a, c.A["L"], c.A["W"]), box(*r, c.R["L"], c.R["W"]))
        px, py = hit if hit is not None else (0.5 * (a[0] + r[0]), 0.5 * (a[1] + r[1]))
        ax.add_patch(Polygon(star(px, py, 1.9 * (0.3 + 0.7 * ease(burst * 1.6))), closed=True, fc=CRASH, ec="white", lw=1.4,
                             zorder=11.5))                        # under the letters A and R
        chip(ax, a[0], a[1] + c.side * 3.0, look["end"], CRASH, ease(burst * 1.4))
    ax.text(0.972, 0.925, f"t = {t:.1f} s", transform=ax.transAxes, fontsize=19, color="#59616C", va="center", ha="right",
            family=MONO, zorder=40)


# ---- TTC chart geometry (pixels, origin at the bottom left of the chart)
X0, X1, YB, YT = 30.0, 850.0, 54.0, 226.0
T_END = X1 - 84.0                   # where the end of the window sits on the time axis
CORNER = 18.0                       # the scene's lower corners are rounded like the panel's


NO_COURSE = "no collision course"
_width = {}


def text_width(text, fontsize):
    """Width in pixels of a chart label."""
    if (text, fontsize) not in _width:
        probe = CX.text(0, 0, text, fontsize=fontsize)
        _width[text, fontsize] = probe.get_window_extent(fig.canvas.get_renderer()).width
        probe.remove()
    return _width[text, fontsize]


def draw_chart(c, t, burst=0.0):
    ax = CX
    ax.clear(); ax.set_axis_off(); ax.set_xlim(0, W_PX); ax.set_ylim(0, CHART_H)
    ax.add_patch(Rectangle((0, 0), W_PX, CHART_H, fc="white", ec="none", zorder=0))
    for x0, sx in ((0.0, 1.0), (W_PX, -1.0)):                     # white outside the scene's rounded lower corners
        ang = np.linspace(np.pi, 1.5 * np.pi, 16)
        arc = np.c_[x0 + sx * (CORNER + CORNER * np.cos(ang)), CHART_H + CORNER + CORNER * np.sin(ang)]
        ax.add_patch(Polygon(np.r_[[[x0, CHART_H - 1]], arc, [[x0, CHART_H + CORNER]]][:, :2], closed=True, fc="white", ec="none",
                             zorder=50, clip_on=False))
    yy = lambda v: YB + (YT - YB) * v / c.y_max
    xx = lambda u: X0 + (T_END - X0) * (u - c.t_from) / (c.t_to - c.t_from)
    ax.add_patch(Rectangle((X0, YB), X1 - X0 + 14, yy(3.0) - YB, fc="#E04045", alpha=0.25, ec="none", zorder=1))
    kw = dict(color=INK, lw=2.4, solid_capstyle="round", solid_joinstyle="round", zorder=5)
    ax.plot([X0, X0], [YB, YT + 44], **kw); ax.plot([X0 - 8, X0, X0 + 8], [YT + 36, YT + 44, YT + 36], **kw)
    ax.plot([X0, X1 + 16], [YB, YB], **kw); ax.plot([X1 + 8, X1 + 16, X1 + 8], [YB + 8, YB, YB - 8], **kw)
    ax.text(X0 + 22, YT + 36, "Inter-vehicle TTC", fontsize=25, color=LABEL, va="center", ha="left", zorder=6)
    ax.text(X0 + 14, 0.5 * (YB + yy(3.0)), "< 3 s", fontsize=25, fontweight="bold", color=LABEL, va="center", ha="left", zorder=6)
    ax.text(X1 + 16, YB - 28, "Time", fontsize=25, color=LABEL, va="center", ha="right", zorder=6)

    k = int(np.searchsorted(c.ttc_t, t + 1e-9))                    # the values up to now
    ts, ys, none = c.ttc_t[:k], c.ttc_y[:k], c.ttc_none[:k]
    top = yy(c.y_max)
    for i0, i1 in runs(none):                                      # no collision course: dotted along the top of the chart, and only there,
        u0, u1 = since(ts, i0, c.t_from), ts[min(i1, k - 1)]       # from the end of the curve before it to the start of the next one
        ax.plot([xx(u0), xx(u1)], [top, top], color="#9AA3AE", lw=3.4, linestyle=(0, (0.6, 2.2)), dash_capstyle="round", zorder=7)
    for i0, i1 in runs(~none):                                     # the curve, joined in its own colour to the dotted line before and after it
        px, py = xx(ts[i0:i1]).tolist(), yy(ys[i0:i1]).tolist()
        if i0 > 0:
            px, py = px[:1] + px, [top] + py
        if i1 < k:
            px, py = px + px[-1:], py + [top]
        ax.plot(px, py, color=c.look["curve"], lw=6.0, solid_capstyle="round", solid_joinstyle="round", zorder=8)
    if c.t_min is not None and t >= c.t_min:                       # past the smallest TTC of a scenario without contact
        u = ease((t - c.t_min) / 0.5)
        t_hit = c.t_min + c.y_min                                  # where the two would have collided at the velocities of that moment
        ax.plot([xx(c.t_min), xx(t_hit)], [yy(c.y_min), yy(0.0)], color=c.look["curve"], lw=3.6, alpha=0.5 * u, linestyle=(0, (1.6, 1.6)), zorder=7)
        ax.add_patch(Polygon(star(xx(t_hit), yy(0.0), 17), closed=True, fc=CRASH, ec="none", alpha=0.42 * u, zorder=7))
        ax.text(xx(c.t_min) + 12, YB - 28, f"{c.y_min:.1f} s", fontsize=25, fontweight="bold", color="#3a4250", va="center", ha="right",
                alpha=u, zorder=6)
    y_now, none_now = float(ys[-1]), bool(none[-1])
    if burst > 0:
        ax.add_patch(Polygon(star(xx(t), yy(0.0), 22 * (0.3 + 0.7 * ease(burst * 1.6))), closed=True, fc=CRASH, ec="white", lw=1.4, zorder=12))
    else:
        ax.plot([xx(t)], [yy(y_now)], "o", ms=14, mfc="#9AA3AE" if none_now else c.look["curve"], mec="white", mew=2.8, zorder=10)

    # "no collision course": one label, with the latest dotted stretch.  While that stretch lasts the label goes with the dot,
    # to its right; once a curve has begun it rests under the end of the dotted line (if it fits there).
    def label(x, ha, alpha):
        if alpha > 0.01:
            ax.text(x, top - 34, NO_COURSE, fontsize=21, color="#8A93A0", va="center", ha=ha, alpha=alpha, zorder=6)

    def beside(i0, u):                                             # left end of the label that goes with the dot at time u
        return max(xx(since(ts, i0, c.t_from)) + 16, min(xx(u) + 22, X1 - 236))

    def under(i0, i1):                                             # right end of the label resting under a finished stretch
        x = xx(ts[i1 - 1]) - 16
        return x if x - text_width(NO_COURSE, 21) >= (xx(since(ts, i0, c.t_from)) + 16 if i0 > 0 else X0 + 14) else None

    dotted = runs(none)
    if dotted:
        i0, i1 = dotted[-1]
        if i1 == k:                                                # it lasts: said once the curve has been at the top for a moment
            u = ease((t - since(ts, i0, c.t_from)) / 0.5)
            label(beside(i0, t), "left", u)
            if len(dotted) > 1 and under(*dotted[-2]) is not None:
                label(under(*dotted[-2]), "right", 1 - u)
        else:
            u = ease((t - ts[i1 - 1]) / 0.3)
            if under(i0, i1) is not None:
                label(under(i0, i1), "right", u)
            label(beside(i0, ts[i1 - 1]), "left", 1 - u)


def frame_rgb():
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()


def render(cid):
    c = Case(cid)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"hero_{cid}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W_PX}x{H_PX}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "slow", "-crf", "25", "-pix_fmt", "yuv420p",
                           "-movflags", "+faststart", "-an", str(out)], stdin=subprocess.PIPE)
    n_total = int(round(TOTAL * FPS))
    last, n = None, 0
    for t, cy in zip(c.frames, c.cam_y):
        draw_scene(c, t, cy); draw_chart(c, t)
        last = frame_rgb(); ff.stdin.write(last.tobytes()); n += 1
    if c.contact is not None:                                      # the collision appears, then the frame is held
        for k in range(int(0.6 * FPS)):
            b = (k + 1) / (0.6 * FPS)
            draw_scene(c, c.frames[-1], c.cam_y[-1], burst=b); draw_chart(c, c.frames[-1], burst=b)
            last = frame_rgb(); ff.stdin.write(last.tobytes()); n += 1
    for _ in range(max(0, n_total - n)):
        ff.stdin.write(last.tobytes())
    ff.stdin.close(); ff.wait()
    plt.imsave(OUT_DIR / f"hero_{cid}.jpg", last)
    curve = "; ".join(f"{c.ttc_t[i0]:.2f}-{c.ttc_t[i1 - 1]:.2f} s from {c.ttc_y[i0]:.1f} s to {c.ttc_y[i1 - 1]:.1f} s, "
                      f"smallest {c.ttc_y[i0:i1].min():.2f} s at {c.ttc_t[i0 + int(np.argmin(c.ttc_y[i0:i1]))]:.2f} s"
                      for i0, i1 in runs(~c.ttc_none)) or "no collision course at any time"
    print(f"({cid}) {c.d['source']}, scene {c.d['scene']}: onset {c.t0:.1f} s, window {c.t_from:.1f}-{c.t_to:.1f} s, "
          f"{n} frames + {max(0, n_total - n)} held, {out.relative_to(ROOT)} {out.stat().st_size / 1024:.0f} KB\n"
          f"    TTC: {curve}"
          + (f" (computed at the contact frame: {c.ttc_raw[-1]:.2f} s)" if c.contact is not None else ""), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--frame":
        c = Case(sys.argv[2]); t = float(sys.argv[3])
        i = int(np.argmin(np.abs(c.frames - t)))
        burst = 1.0 if (c.contact is not None and t >= c.contact - 1e-6) else 0.0
        draw_scene(c, c.frames[i], c.cam_y[i], burst=burst); draw_chart(c, c.frames[i], burst=burst)
        fig.savefig(sys.argv[4], dpi=100)
    else:
        for cid in (sys.argv[1:] or ["a", "b", "c"]):
            render(cid)
