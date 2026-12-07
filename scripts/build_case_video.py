"""Render panel (c) of the concept figure as a video of a real JARD scenario.

A generated cut-in (jard_ttc_samples/) is drawn on its nuPlan map (D:/nuplan_transfer/maps):
the adversarial agent A cuts in, the reactive agent R brakes and avoids it.

The scenario files keep the scene in a local frame (positions / 104 m).  Its pose in the map
(UTM) was found by fitting the scenario's real-log tracks to the trajdata cache; the result is
stored in CASE below, so this script needs only the .pt file and the map.  (Pose: cached ego windows of the same log
give candidates; the orientation is the one whose real-log vehicles drive with the map's lane
directions (96 %); final ICP of real-log tracks + lane centrelines (road_graph) onto the map's
baseline paths within 45 m of A and R: tracks sit 0.24 m (median) from lane centres.)

Output: site/media/case_c.mp4 (+ poster .jpg) sized for the panel (440 x 372 aspect).

The page's hero figure now uses site/media/hero_{a,b,c}.mp4 from scripts/build_hero_videos.py (three
scenarios in one form: centred on R, with the TTC below); case_c.mp4 is no longer referenced by the page.

Run:  python scripts/build_case_video.py
"""
import glob
import sqlite3
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib import transforms as mtransforms
import numpy as np
import shapely.wkb
import torch
from scipy.interpolate import CubicSpline
from scipy.optimize import fsolve

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "site" / "media"
MAPS = Path("D:/nuplan_transfer/maps")

# ---------------------------------------------------------------- the case
CASE = dict(
    pt=ROOT / "jard_ttc_samples" / "cut_in" / "ttc_ge1p5_10_eval_s0_3adf9a7605c554d4.pt",
    city="us-nv-las-vegas-strip",
    # local metres -> UTM:  X = R @ p + t
    R=[[0.020225, 0.999795], [-0.999795, 0.020225]],
    t=[664426.804, 3997453.356],
    t_from=3.0,          # seconds of the 10 s scenario shown
    t_to=10.0,
)
POS_SCALE, VEL_SCALE, DT = 104.0, 4.0, 0.5

# ---------------------------------------------------------------- look
W_PX, H_PX, FPS = 880, 744, 30
VIEW_W = 36.0                       # metres across the frame
HOLD = 1.4                          # seconds held on the last frame
BG = "#E3E7EC"
ROAD = "#FBFCFD"
WALK = "#D6DCE3"
CROSS = "#E9EDF1"
LINE = "#B9C0C8"
EDGE = "#9AA3AE"
OTHER = "#8D96A3"
RED = "#F2437D"
BLUE = "#437DF2"
INK = "#1E2329"
CAR_L, CAR_W = 4.8, 2.0
plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]

# ---------------------------------------------------------------- map (GeoPackage, WGS84) -> UTM
ZONES = {"us-nv-las-vegas-strip": 11, "us-ma-boston": 19, "us-pa-pittsburgh-hazelwood": 17, "sg-one-north": 48}
_A, _F, _K0 = 6378137.0, 1 / 298.257223563, 0.9996
_N = _F / (2 - _F)
_AA = _A / (1 + _N) * (1 + _N ** 2 / 4 + _N ** 4 / 64)
_AL = (_N / 2 - 2 * _N ** 2 / 3 + 5 * _N ** 3 / 16, 13 * _N ** 2 / 48 - 3 * _N ** 3 / 5, 61 * _N ** 3 / 240)


def to_utm(lon, lat, zone):
    """WGS84 -> UTM north (Krueger series)."""
    lon = np.radians(np.asarray(lon, float)); lat = np.radians(np.asarray(lat, float))
    lon0 = np.radians(zone * 6 - 183)
    e = 2 * np.sqrt(_N) / (1 + _N)
    t = np.sinh(np.arctanh(np.sin(lat)) - e * np.arctanh(e * np.sin(lat)))
    xi0 = np.arctan2(t, np.cos(lon - lon0)); eta0 = np.arctanh(np.sin(lon - lon0) / np.sqrt(1 + t * t))
    xi, eta = xi0.copy(), eta0.copy()
    for j, a in enumerate(_AL, 1):
        xi += a * np.sin(2 * j * xi0) * np.cosh(2 * j * eta0)
        eta += a * np.cos(2 * j * xi0) * np.sinh(2 * j * eta0)
    return 500000 + _K0 * _AA * eta, _K0 * _AA * xi


def to_lonlat(x, y, zone, guess):
    return fsolve(lambda v: np.array(to_utm(v[0], v[1], zone)) - [x, y], guess, xtol=1e-12)


def gpkg_layer(city, name, ll_box):
    path = glob.glob(str(MAPS / city / "*" / "map.gpkg"))[0]
    c = sqlite3.connect(path)
    x0, y0, x1, y1 = ll_box
    rows = c.execute(f'select t.geom from "{name}" t join "rtree_{name}_geom" r on t.fid=r.id '
                     f'where r.maxx>=? and r.minx<=? and r.maxy>=? and r.miny<=?', (x0, x1, y0, y1)).fetchall()
    out = []
    for (blob,) in rows:
        env = (blob[3] >> 1) & 7
        out.append(shapely.wkb.loads(bytes(blob[8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env]:])))
    return out


# ---------------------------------------------------------------- scenario
b = torch.load(CASE["pt"], map_location="cpu", weights_only=False)
gen = b["gen"][0].numpy().astype(float)
valid = b["valid"][0].numpy()
IA, IR = int(b["a"]), int(b["r"])
T0 = int(b["k"]) * int(b["chunk_size"]) * DT          # onset of the interaction (s)
pos = gen[..., :2] * POS_SCALE
head = np.arctan2(gen[..., 3], gen[..., 2])
speed = np.linalg.norm(gen[..., 4:6], axis=-1) * VEL_SCALE
tt = np.arange(gen.shape[1]) * DT

# view frame: R's heading at the onset points right
k0 = int(round(T0 / DT))
th = head[IR, k0]
ROT = np.array([[np.cos(-th), -np.sin(-th)], [np.sin(-th), np.cos(-th)]])
ORIGIN = pos[IR, k0].copy()


def view(p):
    return (np.asarray(p) - ORIGIN) @ ROT.T


RW = np.array(CASE["R"]); TW = np.array(CASE["t"])


def utm_to_view(xy):
    return view((np.asarray(xy) - TW) @ RW)          # inverse of X = R p + t


# smooth tracks
def spline(i):
    ok = valid[i]
    if ok.sum() < 2:
        return None
    ts = tt[ok]
    P = view(pos[i, ok])
    h = np.unwrap(head[i, ok]) - th
    return ts, CubicSpline(ts, P[:, 0]), CubicSpline(ts, P[:, 1]), CubicSpline(ts, h)


TRACKS = {i: spline(i) for i in range(gen.shape[0])}


def state(i, t):
    tr = TRACKS[i]
    if tr is None or t < tr[0][0] - 1e-6 or t > tr[0][-1] + 1e-6:
        return None
    return float(tr[1](t)), float(tr[2](t)), float(tr[3](t))


# moments for the labels
lat = np.array([view(pos[IA, k])[1] for k in range(len(tt))])
T_CUT = T0
dv = np.gradient(speed[IR], DT)
after = np.where((tt >= T0) & (dv < -1.5))[0]
T_REACT = float(tt[after[0]]) if len(after) else T0 + 0.5

# ---------------------------------------------------------------- static map, in view coordinates
cam_pts = np.array([view(pos[i, k]) for i in (IA, IR) for k in range(len(tt)) if valid[i, k]])
lo, hi = cam_pts.min(0) - 60, cam_pts.max(0) + 60
corners = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
inv_rot = ROT.T
utm_c = (corners @ ROT + ORIGIN) @ RW.T + TW      # view -> local -> UTM
zone = ZONES[CASE["city"]]
guess = [-115.17, 36.11] if zone == 11 else [-71.0, 42.3]
ll = np.array([to_lonlat(x, y, zone, guess) for x, y in utm_c])
LL_BOX = (ll[:, 0].min(), ll[:, 1].min(), ll[:, 0].max(), ll[:, 1].max())


def polys(name):
    out = []
    for g in gpkg_layer(CASE["city"], name, LL_BOX):
        for p in getattr(g, "geoms", [g]):
            X, Y = to_utm(*p.exterior.xy, zone)
            out.append(utm_to_view(np.c_[X, Y]))
    return out


def boundaries():
    """Lane markings: road edges solid, lane dividers dashed, connector boundaries dashed and lighter."""
    path = glob.glob(str(MAPS / CASE["city"] / "*" / "map.gpkg"))[0]
    c = sqlite3.connect(path)
    x0, y0, x1, y1 = LL_BOX
    rows = c.execute('select t.geom, t.boundary_type_fid from boundaries t join rtree_boundaries_geom r on t.fid=r.id '
                     'where r.maxx>=? and r.minx<=? and r.maxy>=? and r.miny<=?', (x0, x1, y0, y1)).fetchall()
    out = {"edge": [], "lane": [], "conn": []}
    for blob, ty in rows:
        env = (blob[3] >> 1) & 7
        g = shapely.wkb.loads(bytes(blob[8 + {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env]:]))
        if ty == 2:
            parts, kind = [g], "edge"
        elif ty == 3:
            parts, kind = [g], "conn"
        else:
            parts, kind = [g], "lane"
        for part in parts:
            for l in getattr(part, "geoms", [part]):
                if l.is_empty or l.length == 0:
                    continue
                X, Y = to_utm(*l.xy, zone)
                out[kind].append(utm_to_view(np.c_[X, Y]))
    return out


BOUNDS = boundaries()
MAP = dict(
    walk=polys("walkways") + polys("carpark_areas"),
    road=polys("lane_groups_polygons") + polys("lane_group_connectors") + polys("intersections")
         + polys("generic_drivable_areas"),
    cross=polys("crosswalks"),
)

# ---------------------------------------------------------------- camera
def cam_center(t):
    a, r = state(IA, t), state(IR, t)
    pts = [p[:2] for p in (a, r) if p]
    c = np.mean(pts, axis=0)
    return c + np.array([4.0, 0.0])


T_FRAMES = np.arange(CASE["t_from"], CASE["t_to"] + 1e-9, 1 / FPS)
raw = np.array([cam_center(t) for t in T_FRAMES])
k = int(FPS * 1.2)                                   # heavy smoothing so the map glides
pad = np.r_[np.repeat(raw[:1], k, 0), raw, np.repeat(raw[-1:], k, 0)]
ker = np.hanning(2 * k + 1); ker /= ker.sum()
CAM = np.c_[np.convolve(pad[:, 0], ker, "valid"), np.convolve(pad[:, 1], ker, "valid")]
CAM[:, 1] = CAM[:, 1].mean()                         # no vertical drift for a straight road


# ---------------------------------------------------------------- drawing
def car_patch(x, y, h, color, z, alpha=1.0, edge="white", lw=1.6):
    p = FancyBboxPatch((-CAR_L / 2, -CAR_W / 2), CAR_L, CAR_W, boxstyle="round,pad=0,rounding_size=0.45",
                       fc=color, ec=edge, lw=lw, alpha=alpha, zorder=z)
    p.set_transform(mtransforms.Affine2D().rotate(h).translate(x, y) + AX.transData)
    return p


def chip(ax, x, y, text, color, alpha, scale):
    if alpha <= 0:
        return
    ax.annotate(text, (x, y), ha="center", va="center", fontsize=21 * scale, fontweight="bold", color="white",
                alpha=alpha, zorder=30,
                bbox=dict(boxstyle="round,pad=0.38,rounding_size=0.9", fc=color, ec="none", alpha=alpha))


def ease(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


fig = plt.figure(figsize=(W_PX / 100, H_PX / 100), dpi=100)
AX = fig.add_axes([0, 0, 1, 1])


def draw(t, cam):
    ax = AX
    ax.clear(); ax.set_axis_off()
    ax.set_facecolor(BG); fig.patch.set_facecolor(BG)
    vh = VIEW_W * H_PX / W_PX
    ax.set_xlim(cam[0] - VIEW_W / 2, cam[0] + VIEW_W / 2)
    ax.set_ylim(cam[1] - vh / 2, cam[1] + vh / 2)
    ax.set_aspect("equal")
    ax.add_collection(PatchCollection([Polygon(p) for p in MAP["walk"]], fc=WALK, ec="none", zorder=1))
    ax.add_collection(PatchCollection([Polygon(p) for p in MAP["road"]], fc=ROAD, ec=ROAD, lw=0.6, zorder=2))
    ax.add_collection(PatchCollection([Polygon(p) for p in MAP["cross"]], fc=CROSS, ec=LINE, lw=0.8,
                                      hatch="////", zorder=3))
    ax.add_collection(LineCollection(BOUNDS["lane"], colors=LINE, lw=1.6, linestyles=(0, (5, 5)), zorder=4))
    ax.add_collection(LineCollection(BOUNDS["conn"], colors="#D3D8DE", lw=1.3, linestyles=(0, (5, 5)), zorder=4))
    ax.add_collection(LineCollection(BOUNDS["edge"], colors=EDGE, lw=1.8, zorder=4))

    # others
    for i, tr in TRACKS.items():
        if i in (IA, IR) or tr is None:
            continue
        s = state(i, t)
        if s:
            ax.add_patch(car_patch(*s, OTHER, 6, alpha=0.75, edge="white", lw=1.0))

    # trails of A and R
    for i, col in ((IA, RED), (IR, BLUE)):
        ts = np.linspace(max(CASE["t_from"] - 1.5, TRACKS[i][0][0]), t, 80)
        P = np.array([state(i, u)[:2] for u in ts if state(i, u)])
        if len(P) > 1:
            ax.plot(P[:, 0], P[:, 1], color=col, lw=4.2, alpha=0.55, solid_capstyle="round", zorder=7)

    a, r = state(IA, t), state(IR, t)
    # R glow once it reacts
    g = ease((t - T_REACT) / 0.35)
    if g > 0:
        pulse = 0.5 + 0.5 * np.cos(2 * np.pi * (t - T_REACT) / 0.9)
        glow = FancyBboxPatch((-CAR_L / 2 - 0.55, -CAR_W / 2 - 0.55), CAR_L + 1.1, CAR_W + 1.1,
                              boxstyle="round,pad=0,rounding_size=0.9", fc=BLUE, ec=BLUE, lw=2.0,
                              alpha=g * (0.18 + 0.12 * pulse), zorder=8)
        glow.set_transform(mtransforms.Affine2D().rotate(r[2]).translate(r[0], r[1]) + ax.transData)
        ax.add_patch(glow)
    ga = ease((t - T_CUT) / 0.35)
    if ga > 0:
        glow = FancyBboxPatch((-CAR_L / 2 - 0.55, -CAR_W / 2 - 0.55), CAR_L + 1.1, CAR_W + 1.1,
                              boxstyle="round,pad=0,rounding_size=0.9", fc=RED, ec=RED, lw=2.0,
                              alpha=ga * 0.22, zorder=8)
        glow.set_transform(mtransforms.Affine2D().rotate(a[2]).translate(a[0], a[1]) + ax.transData)
        ax.add_patch(glow)
    ax.add_patch(car_patch(*a, RED, 10))
    ax.add_patch(car_patch(*r, BLUE, 10))
    # brake lights
    if g > 0 and dv[min(int(t / DT), len(dv) - 1)] < -0.5:
        for sgn in (-1, 1):
            bl = FancyBboxPatch((-CAR_L / 2 - 0.05, sgn * 0.62 - 0.22), 0.32, 0.44,
                                boxstyle="round,pad=0,rounding_size=0.12", fc="#FF3B30", ec="none", zorder=11)
            bl.set_transform(mtransforms.Affine2D().rotate(r[2]).translate(r[0], r[1]) + ax.transData)
            ax.add_patch(bl)

    chip(ax, a[0], a[1] - 3.1, "Cut-in", RED, ga, 0.85 + 0.15 * ease((t - T_CUT) / 0.25))
    chip(ax, r[0], r[1] + 3.1, "Evasive response", BLUE, g, 0.85 + 0.15 * ease((t - T_REACT) / 0.25))

    # role letters on the cars, clock in the corner
    for st, letter in ((a, "A"), (r, "R")):
        ax.text(st[0], st[1], letter, fontsize=19, fontweight="bold", color="white", ha="center", va="center",
                rotation=np.degrees(st[2]), rotation_mode="anchor", zorder=12)
    ax.text(0.965, 0.94, f"t = {t:4.1f} s", transform=ax.transAxes, fontsize=19, color="#59616C", va="center",
            ha="right", family="Consolas", zorder=40)


def frame_rgb():
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "case_c.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W_PX}x{H_PX}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-pix_fmt", "yuv420p",
                           "-movflags", "+faststart", "-an", str(out)], stdin=subprocess.PIPE)
    last = None
    for t, cam in zip(T_FRAMES, CAM):
        draw(t, cam)
        last = frame_rgb()
        ff.stdin.write(last.tobytes())
    for _ in range(int(HOLD * FPS)):
        ff.stdin.write(last.tobytes())
    ff.stdin.close(); ff.wait()
    plt.imsave(OUT_DIR / "case_c.jpg", last)
    print(f"onset {T0:.1f} s, R reacts {T_REACT:.1f} s, frames {len(T_FRAMES)}, "
          f"{out.relative_to(ROOT)} {out.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--frame":
        t = float(sys.argv[2])
        i = int(np.argmin(np.abs(T_FRAMES - t)))
        draw(T_FRAMES[i], CAM[i])
        fig.savefig(sys.argv[3], dpi=100)
    else:
        main()
