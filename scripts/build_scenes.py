"""Build the scene-by-scene method animation and inline it into site/index.html between

    <!-- overview-scenes --> ... <!-- /overview-scenes -->

The paper's overview figure is told as separate scenes that follow one another:

    1  Temporal chunking
    2  Sampling guidance
    3  Interaction-centered generation
         (1) Interaction block generation -> (2) Scene completion -> (3) Refinement

Each scene is an inline SVG (960 x 500) drawn with the figure's colours and the page's fonts.
A scene is a list of steps; every element states from which step it is shown (data-in / data-out),
which classes it gains (data-add) and, for chunk cells, which mode it has from which step (data-m).
What is on screen is therefore a function of the step number alone, so the player (site/scenes.js)
can play, pause, jump to a scene or show a finished scene without animation.

Wording follows the paper (Sec. 4) and the figure caption.

Run:  python scripts/build_scenes.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = ROOT / "site" / "index.html"

W, H = 960, 500

# colours of the paper figure
ADV, REACT, OTHER = "#F2437D", "#437DF2", "#8A93A0"
INK, MUTED, LINE = "#1E2329", "#59616C", "#8A98AC"
TEAL, PINK, BLUE = "#81C8BE", "#F5C2E7", "#89B4FA"          # the three title pills
LAV = "#7287FD"                                              # chunk outline
GREEN = "#40A02B"
ROAD, LANE = "#E9ECF0", "#FFFFFF"

A_T = '<span class="adv-t">A</span>'
R_T = '<span class="react-t">R</span>'
T0 = "<i>t</i><sub>0</sub>"
BLK = "<i>&#x1D4D1;</i>"
FIXED = '<span class="mode fixed">FIXED</span>'
ACTIVE = '<span class="mode active">ACTIVE</span>'
MASKED = '<span class="mode masked">MASKED</span>'


# ---------------------------------------------------------------- scene / step bookkeeping
class Scene:
    def __init__(self, sid, title, label):
        self.id, self.title, self.label = sid, title, label
        self.steps, self.names, self.body = [], {}, []

    def step(self, name, dur, cap, seg):
        """A step lasts `dur` ms, shows caption `cap` and belongs to navigation segment `seg`."""
        self.names[name] = len(self.steps) + 1
        self.steps.append(dict(d=dur, cap=cap, seg=seg))

    def i(self, name):
        return self.names[name]

    def add(self, *xml):
        self.body.extend(xml)


def f(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s or "0"


def at(sc, inn=None, out=None, add=None, modes=None, pulse=None, d=None, cls=None, **kw):
    """Attribute string.  inn / out: step names; add: [(from, cls)] or [(from, to, cls)];
    modes: [(step, mode)]; pulse: [step]; d: delay in ms when the element turns on."""
    a = {}
    if cls:
        a["class"] = cls
    if inn:
        a["data-in"] = sc.i(inn)
    if out:
        a["data-out"] = sc.i(out)
    if add:
        a["data-add"] = ";".join(
            f"{sc.i(x[0])}:{x[1]}" if len(x) == 2 else f"{sc.i(x[0])}-{sc.i(x[1])}:{x[2]}" for x in add)
    if modes:
        a["data-m"] = ";".join(f"{sc.i(s) if s else 0}:{m}" for s, m in modes)
    if pulse:
        a["data-pulse"] = ",".join(str(sc.i(p)) for p in pulse)
    if d:
        a["style"] = f"--d:{int(d)}ms"
    for k, v in kw.items():
        a[k.rstrip("_").replace("_", "-")] = f(v) if isinstance(v, (int, float)) else v
    return "".join(f' {k}="{v}"' for k, v in a.items())


def text(x, y, parts, size=17, anchor="start", fill=INK, cls="f-b", weight=None, extra=""):
    """parts: str or [(kind, text[, fill])], kind in t / i / b / bi (bold italic) / sub / sup / isub / m (mono)."""
    if isinstance(parts, str):
        parts = [("t", parts)]
    out, pend = [], 0.0
    for p in parts:
        kind, s = p[0], p[1]
        col = f' fill="{p[2]}"' if len(p) > 2 else ""
        dy, fs, style = pend, None, ""
        pend = 0.0
        if kind in ("sub", "isub"):
            dy += 0.26 * size
            pend = -0.26 * size
            fs = 0.7 * size
        elif kind == "sup":
            dy -= 0.36 * size
            pend = 0.36 * size
            fs = 0.7 * size
        if kind in ("i", "isub"):
            style = ' font-style="italic"'
        elif kind == "bi":
            style = ' font-style="italic" font-weight="700"'
        elif kind == "b":
            style = ' font-weight="700"'
        elif kind == "m":
            style = ' class="f-m"'
        a = (f' dy="{f(dy)}"' if abs(dy) > 1e-6 else "") + (f' font-size="{f(fs)}"' if fs else "") + style + col
        out.append(f"<tspan{a}>{s}</tspan>")
    w = f' font-weight="{weight}"' if weight else ""
    return (f'<text x="{f(x)}" y="{f(y)}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
            f'class="{cls}"{w}{extra}>{"".join(out)}</text>')


def pill(x, y, w, h, fill, label):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="{fill}"/>'
            + text(x + w / 2, y + h / 2 + 6.5, label, 19, "middle", INK, "f-d", 700))


def head(x, y, ang, s=9, fill=LINE):
    """arrow head with its tip at (x, y) pointing along `ang` degrees (0 = right)"""
    return (f'<path d="M0 0L{-s * 1.5} {-s * 0.8}V{s * 0.8}Z" fill="{fill}" '
            f'transform="translate({f(x)} {f(y)}) rotate({ang})"/>')


def agent(sc, cx, cy, letter, fill, w=44, h=24, size=15, **kw):
    lab = text(cx, cy + size * 0.36, letter, size, "middle", "#fff", "f-d", 700)
    return (f'<g{at(sc, **kw)}><rect x="{f(cx - w / 2)}" y="{f(cy - h / 2)}" width="{w}" height="{h}" rx="6" '
            f'fill="{fill}" stroke="#fff" stroke-width="2"/>{lab}</g>')


def swatch(x, y, mode, w=30, h=22):
    return f'<rect x="{f(x)}" y="{f(y)}" width="{w}" height="{h}" rx="5" class="cell" data-mode="{mode}"/>'


# ================================================================ scene 1: temporal chunking
def scene_chunk():
    sc = Scene("chunk", "Temporal chunking", "Temporal chunking")
    s = sc.step
    s("grid", 2300, "A multi-agent traffic scene <i>X</i> holds the trajectories of <i>N</i> agents over "
                    "<i>T</i> timesteps.", 0)
    s("chunk", 2700, "<i>L</i> consecutive timesteps form a <b>temporal chunk</b>, the basic unit of generation: "
                     "<i>C</i>&nbsp;=&nbsp;<i>T</i>&nbsp;/&nbsp;<i>L</i> chunks for every agent.", 0)
    s("modes", 1700, "Each chunk <i>&tau;</i><sub><i>i</i>,<i>c</i></sub> is assigned a generation mode "
                     f"<i>m</i><sub><i>i</i>,<i>c</i></sub>: {FIXED}, {ACTIVE} or {MASKED}.", 0)
    s("fixed", 1500, f"{FIXED} chunks remain unchanged.", 0)
    s("active", 1500, f"{ACTIVE} chunks are denoised.", 0)
    s("masked", 1500, f"{MASKED} chunks are withheld until later stages.", 0)
    s("all", 1600, "Temporal chunks give time-localized control over what is generated, and when.", 0)

    sc.add(pill(36, 24, 236, 38, TEAL, "Temporal chunking"))
    sc.add(f'<g{at(sc, inn="grid")}>'
           + text(298, 50, [("t", "Multi-agent traffic scene "), ("i", "X"), ("t", " = ("), ("bi", "&#964;"), ("sub", "0"),
                            ("t", ", &#8230;, "), ("bi", "&#964;"), ("isub", "N"), ("sub", "&#8722;1"), ("t", ") &#8712; &#8477;"),
                            ("sup", "N&#215;T&#215;D")], 19) + "</g>")

    rows = [132 + r * 46 for r in range(4)]
    xu = lambda c: 136 + c * 33                          # 21 single timesteps
    xc = lambda c: 128 + (c // 3) * 103 + (c % 3) * 30   # the same cells, three to a chunk
    cells, outlines, tiles = [], [], []
    # an example assignment for the three modes (one row per agent, one letter per chunk).  It is a general picture and
    # deliberately not the state of any step of scene 3: every agent has chunks in each mode, at its own position
    MODES = ["FFFAAMM", "FFFFAMM", "FFAAAMM", "FFFAAMM"]
    for r, y in enumerate(rows):
        for c in range(21):
            cells.append(f'<rect x="{xu(c)}" y="{y}" width="27" height="30" rx="5"'
                         + at(sc, inn="grid", out="modes", add=[("chunk", "sh")], cls="ts")
                         + f' style="--d:{c * 42 + r * 25}ms;--tx:{xc(c) - xu(c)}px"/>')
        for g in range(7):
            x = xc(3 * g) - 5
            outlines.append(f'<rect x="{x}" y="{y - 5}" width="97" height="40" rx="9" fill="none" stroke="{LAV}" '
                            f'stroke-width="2.4"' + at(sc, inn="chunk", out="modes", d=650 + g * 90, cls="pop") + "/>")
            kind = MODES[r][g]
            if kind == "F":
                modes, hl, pulse = [("modes", "m"), ("fixed", "f")], [("fixed", "active", "hl")], None
            elif kind == "A":
                modes, hl, pulse = [("modes", "m"), ("active", "a")], [("active", "masked", "hl")], ["active"]
            else:
                modes, hl, pulse = [("modes", "m")], [("masked", "all", "hl")], None
            tiles.append(f'<rect x="{x}" y="{y - 5}" width="97" height="40" rx="9"'
                         + at(sc, inn="modes", modes=modes, add=hl, pulse=pulse, d=g * 50 + r * 30, cls="cell pop") + "/>")
    sc.add('<g fill="#E9ECEF" stroke="#8A93A0" stroke-width="1.2">' + "".join(cells) + "</g>", "".join(outlines), "".join(tiles))

    # axes and counts
    sc.add(f'<g{at(sc, inn="grid", d=500)}>'
           + text(98, 213, [("i", "N"), ("t", " agents")], 18, "middle", MUTED, extra=' transform="rotate(-90 98 213)"')
           + f'<path d="M128 322H822" stroke="{LINE}" stroke-width="2.5"/>' + head(834, 322, 0)
           + text(480, 349, [("i", "T"), ("t", " timesteps")], 18, "middle", MUTED) + "</g>")
    sc.add(f'<g{at(sc, inn="chunk", out="modes", d=900)}>'
           f'<path d="M123 121V113H220V121" fill="none" stroke="{LAV}" stroke-width="2.2"/>'
           + text(171.5, 103, [("i", "L"), ("t", " timesteps")], 17, "middle", "#4C5BD4")
           + text(838, 103, [("i", "C"), ("t", " = "), ("i", "T"), ("t", " / "), ("i", "L"), ("t", " chunks")], 17, "end", "#4C5BD4")
           + "</g>")

    # the c-th chunk of agent i (Eq. 1), shown from the moment the scene is divided into chunks
    chunk_eq = [("bi", "&#964;"), ("isub", "i,c"), ("t", " = ( "),
                ("b", "s"), ("isub", "i,cL"), ("t", ", "),
                ("b", "s"), ("isub", "i,cL"), ("sub", "+1"), ("t", ", &#8230;, "),
                ("b", "s"), ("isub", "i,"), ("sub", "("), ("isub", "c"), ("sub", "+1)"), ("isub", "L"), ("sub", "&#8722;1"),
                ("t", " ) &#8712; &#8477;"), ("sup", "L&#215;D")]
    sc.add(f'<g{at(sc, inn="chunk", d=1100, cls="rise")}>' + text(480, 390, chunk_eq, 21, "middle", INK) + "</g>")

    # the three modes
    items = [("fixed", "f", "FIXED", "remains unchanged", "#2F7D24", 132),
             ("active", "a", "ACTIVE", "is denoised", "#B8363B", 398),
             ("masked", "m", "MASKED", "withheld until later stages", "#494D64", 622)]
    for name, mode, word, desc, ink, x in items:
        sc.add(f'<g{at(sc, inn="modes", add=[(name, "hot")], d=350, cls="lg")}>'
               + swatch(x, 418, mode, 40, 30)
               + text(x + 52, 432, word, 17, "start", ink, "f-m", 500)
               + text(x + 52, 452, desc, 15.5, "start", MUTED) + "</g>")
    return sc


# ================================================================ scene 2: sampling guidance
def scene_guide():
    sc = Scene("guide", "Sampling guidance", "Sampling guidance")
    s = sc.step
    s("road", 1900, "Sampling guidance steers denoising with differentiable objectives, which specify the agents' "
                    "roles without extra conditioning inputs.", 1)
    s("scene", 2400, "<b>Scene guidance</b> <i>J</i><sub>scene</sub> promotes collision avoidance, physically feasible "
                     "motion and lane alignment for every agent.", 1)
    s("block", 2200, f"<b>Role-aware guidance</b> gives the adversarial agent {A_T} and the reactive agent {R_T} "
                     f"distinct objectives inside the interaction block {BLK}.", 1)
    s("adv", 2600, f"<i>J</i><sub>adv</sub> induces a conflict with {R_T}'s nominal continuation, which keeps "
                   f"{R_T}'s lane and speed from the onset {T0}.", 1)
    s("react", 2400, f"<i>J</i><sub>react</sub> guides {R_T} to avoid {A_T} through braking or steering.", 1)
    s("eq", 3200, "Role-aware guidance is active only during interaction block generation, and gradients update "
                  f"only {ACTIVE} chunks.", 1)

    sc.add(pill(36, 24, 232, 38, PINK, "Sampling guidance"))
    y1, y2, y3 = 132, 210, 288                       # lane centres
    sc.add(f'<g{at(sc, inn="road")}><rect x="40" y="93" width="880" height="234" rx="12" fill="{ROAD}"/>'
           f'<path d="M40 171H920M40 249H920" stroke="{LANE}" stroke-width="3" stroke-dasharray="18 14"/></g>')

    # interaction block (under the agents)
    sc.add(f'<g{at(sc, inn="block")}><rect x="138" y="177" width="556" height="142" rx="8" fill="#FBC8D6" fill-opacity="0.55" '
           f'stroke="{INK}" stroke-width="3.5"/>'
           + text(680, 309, [("t", "Interaction block "), ("i", "&#x1D4D1;")], 18, "end", INK) + "</g>")

    # scene guidance: every agent, along its lane
    def jscene(x1, x2, y, lab=None, d=0):
        g = (f'<path d="M{x1} {y}H{x2 - 10}" stroke="{LINE}" stroke-width="3" pathLength="1"'
             + at(sc, inn="scene", d=d, cls="draw") + "/>"
             + f'<g{at(sc, inn="scene", d=d + 650)}>' + head(x2, y, 0) + "</g>")
        if lab:
            g += (f'<g{at(sc, inn="scene", d=d + 350)}>'
                  + text(lab, y - 12, [("i", "J"), ("sub", "scene")], 19, "middle", "#5E6875") + "</g>")
        return g
    sc.add(jscene(62, 474, y1, 268), jscene(566, 898, y1, 732, 120),
           jscene(62, 128, y2, None, 60), jscene(706, 898, y2, 802, 180),
           jscene(62, 128, y3, None, 120), jscene(706, 898, y3, 802, 240))

    # R's nominal continuation, A's maneuver, R's response
    sc.add(f'<g{at(sc, inn="block", d=400)}>'
           f'<g opacity="0.6"><path d="M224 {y2}H620" stroke="{REACT}" stroke-width="3" stroke-dasharray="8 8"/>'
           + head(636, y2, 0, 10, REACT) + "</g>"
           + text(626, y2 + 26, "nominal continuation", 15, "end", REACT) + "</g>")
    sc.add(f'<path d="M224 {y3}C330 {y3} 352 {y2} 470 {y2}H552" fill="none" stroke="{ADV}" stroke-width="4.5" '
           f'stroke-linecap="round" pathLength="1"' + at(sc, inn="adv", cls="draw slow") + "/>"
           + f'<g{at(sc, inn="adv", d=1050)}>' + head(566, y2, 0, 10, ADV) + "</g>"
           + f'<g{at(sc, inn="adv", d=500)}>' + text(396, y3 - 14, [("i", "J"), ("sub", "adv")], 21, "middle", ADV) + "</g>")
    sc.add(f'<g{at(sc, inn="adv", d=1100, cls="pop")}><circle cx="470" cy="{y2}" r="15" fill="none" stroke="#E5484D" '
           f'stroke-width="3"/></g>'
           + f'<g{at(sc, inn="adv", d=1250)}>' + text(492, y2 - 13, "conflict", 15, "start", "#B8363B", weight=600) + "</g>")
    sc.add(f'<path d="M224 {y2}H352" stroke="{REACT}" stroke-width="4.5" stroke-linecap="round" pathLength="1"'
           + at(sc, inn="react", cls="draw") + "/>"
           + f'<g{at(sc, inn="react", d=650)}>' + head(366, y2, 0, 10, REACT) + "</g>"
           + f'<g{at(sc, inn="react", d=300)}>' + text(296, y2 - 14, [("i", "J"), ("sub", "react")], 21, "middle", REACT) + "</g>")

    sc.add(agent(sc, 520, y1, "O", OTHER, 66, 32, 18, inn="road", d=250, cls="pop"),
           agent(sc, 190, y2, "R", REACT, 66, 32, 18, inn="road", d=400, cls="pop"),
           agent(sc, 190, y3, "A", ADV, 66, 32, 18, inn="road", d=550, cls="pop"))

    # the objective
    eq_y = 392
    sc.add(f'<g{at(sc, inn="eq")}>'
           f'<rect x="196" y="346" width="568" height="118" rx="14" fill="#F4F5F7"/>'
           + text(330, eq_y, [("i", "J"), ("t", " =")], 26, "end")
           + text(470, eq_y, [("i", "I"), ("isub", "AR"), ("t", " ( "), ("i", "J", ADV), ("sub", "adv", ADV), ("t", " + "),
                              ("i", "J", REACT), ("sub", "react", REACT), ("t", " )")], 26, "middle")
           + text(612, eq_y, "+", 26, "middle")
           + text(668, eq_y, [("i", "J"), ("sub", "scene")], 26, "middle")
           + f'<path d="M352 410v6h236v-6M630 410v6h76v-6" fill="none" stroke="{LINE}" stroke-width="2"/>'
           + text(470, 440, "role-aware guidance", 15.5, "middle", MUTED)
           + text(668, 440, "scene guidance", 15.5, "middle", MUTED) + "</g>")
    return sc


# ================================================================ scene 3: interaction-centered generation
def scene_gen():
    sc = Scene("gen", "Interaction-centered generation", "Interaction-centered generation")
    s = sc.step
    c_fix = f"With {BLK} {FIXED}, JARD first generates the chunks of the remaining agents within the interaction interval."
    c_ext = ("Generation then proceeds bidirectionally from the interaction block. New chunks are checked for motion "
             "discontinuities, physical infeasibility and road violations.")
    c_reg = f"A violating chunk is regenerated before it is {FIXED}."
    c_all = f"Chunk by chunk, all trajectories are completed, including {A_T} and {R_T} outside the interaction interval."
    c_ref = ("Other agents with collisions, off-road motion, comfort violations or lane-direction violations are "
             f"regenerated, while the corrected {A_T} and {R_T} remain {FIXED}.")
    # (1) interaction block generation
    s("init", 1600, f"Given the adversarial agent {A_T}, the reactive agent {R_T} and the onset {T0}, JARD generates one "
                    "interaction block, completes the scene and refines violations.", 2)
    s("t0", 1900, f"All agents' states at {T0} remain fixed as conditioning inputs.", 2)
    s("block", 2100, f"The chunks of the interaction block {BLK} ({A_T} and {R_T}, 3&nbsp;s from {T0}) are set {ACTIVE}; "
                     f"all remaining chunks are {MASKED}.", 2)
    s("denoise", 3200, f"During joint denoising, role-aware guidance induces a threat to {R_T}'s nominal continuation "
                       "and an adaptive evasive response.", 2)
    s("blockfix", 1800, f"The generated interaction block becomes {FIXED}.", 2)
    # (2) scene completion
    s("c1a", 1100, c_fix, 3)
    s("c1f", 1300, c_fix, 3)
    s("c2a", 1200, c_ext, 3)
    s("c2v", 2000, c_ext, 3)
    s("c2r", 1200, c_reg, 3)
    s("c2f", 1300, c_reg, 3)
    s("c3a", 1000, c_all, 3)
    s("c3f", 900, c_all, 3)
    s("c4a", 1000, c_all, 3)
    s("c4f", 800, c_all, 3)
    s("c5a", 1000, c_all, 3)
    s("c5f", 800, c_all, 3)
    s("c6a", 1000, c_all, 3)
    s("c6f", 2000, c_all, 3)
    # (3) refinement
    s("kc", 3000, f"Unicycle-model kinematic correction is applied to agents with infeasible motion, including {A_T} "
                  f"and {R_T} when necessary.", 4)
    s("viol", 1500, c_ref, 4)
    s("regen", 1300, c_ref, 4)
    s("regenfix", 1500, c_ref, 4)
    s("final", 3400, "The final scene: the threat requires a response, and the response avoids the collision.", 4)

    sc.add(pill(36, 22, 366, 38, BLUE, "Interaction-centered generation"))
    for num, title, a, b in ((1, "Interaction block generation", "init", "c1a"), (2, "Scene completion", "c1a", "kc"),
                             (3, "Refinement", "kc", None)):
        sc.add(f'<g{at(sc, inn=a, out=b, add=[(b, "gone")] if b else None, cls="slide")}>'
               f'<rect x="420" y="23" width="36" height="36" rx="10" fill="#F9E2AF" stroke="#F2B85B" stroke-width="2"/>'
               + text(438, 48, str(num), 19, "middle", INK, "f-d", 700)
               + text(468, 48, title, 20, "start", INK, "f-d", 700) + "</g>")

    # ---- chunk grid: rows A, R, o1, o2; seven chunks; the onset before chunk 1
    X = lambda c: 84 + c * 54
    Y = lambda r: 114 + r * 46
    CW, CH = 46, 36
    rows = [("A", ADV), ("R", REACT), ("o", OTHER), ("o", OTHER)]
    g = [f'<g{at(sc, inn="init")}>']
    for r, (lab, col) in enumerate(rows):
        parts = [("t", lab)] if r < 2 else [("i", "o"), ("sub", str(r - 1))]
        g.append(text(58, Y(r) + 25, parts, 20, "middle", col, "f-d", 700))
    g.append(f'<path d="M84 302H458" stroke="{LINE}" stroke-width="2"/>' + head(468, 302, 0, 8))
    g.append("</g>")
    sc.add("".join(g))

    cells = []
    for r in range(4):
        for c in range(7):
            m = [("init", "m")]
            d = c * 30 + r * 25
            if c in (1, 2) and r < 2:
                m += [("block", "a"), ("blockfix", "f")]
            elif c in (1, 2):
                m += [("c1a", "a"), ("c1f", "f")]
            elif c == 3:
                m += [("c2a", "a"), ("c2v", "f")] if r < 3 else [("c2a", "a"), ("c2v", "v"), ("c2r", "a"), ("c2f", "f")]
            elif c == 0:
                m += [("c3a", "a"), ("c3f", "f")]
            else:
                m += [(f"c{c}a", "a"), (f"c{c}f", "f")]            # forwards to the end: (4), (5), (6)
            if r == 3:
                m += [("viol", "v"), ("regen", "a"), ("regenfix", "f")]
            cells.append(f'<rect x="{X(c)}" y="{Y(r)}" width="{CW}" height="{CH}" rx="6"'
                         + at(sc, inn="init", modes=m, d=d, cls="cell") + "/>")
    sc.add("".join(cells))


    # onset, fixed states, interaction block
    tx = X(1) - 4
    sc.add(f'<g{at(sc, inn="t0")}><path d="M{tx} 104V310" stroke="{INK}" stroke-width="1.6" stroke-dasharray="4 4"/>'
           + text(tx, 328, [("i", "t"), ("sub", "0")], 18, "middle", INK) + "</g>")
    def t0_bar(x, y, h, w=7.0, r=5.3, ins=0.7):
        """the fixed state at the onset: a bar inside the chunk cell, following the cell's rounded left corners"""
        x0, y0, y1 = x + ins, y + ins, y + h - ins
        return (f"M{f(x0 + r)} {f(y0)}H{f(x0 + w)}V{f(y1)}H{f(x0 + r)}A{r} {r} 0 0 1 {f(x0)} {f(y1 - r)}"
                f"V{f(y0 + r)}A{r} {r} 0 0 1 {f(x0 + r)} {f(y0)}Z")
    sc.add("".join(f'<path d="{t0_bar(X(1), Y(r), CH)}" fill="{GREEN}"'
                   + at(sc, inn="t0", d=150 + r * 110, cls="pop") + "/>" for r in range(4)))
    sc.add(f'<g{at(sc, inn="block", out="kc")}>'
           f'<rect x="{X(1) - 5}" y="{Y(0) - 5}" width="{2 * CW + 18}" height="{2 * CH + 20}" rx="7" fill="none" '
           f'stroke="{INK}" stroke-width="3"/>'
           f'<path d="M{X(1) + 50} {Y(0) - 5}V96" stroke="{INK}" stroke-width="1.6"/>'
           f'<rect x="138" y="70" width="196" height="27" rx="13.5" fill="#FBC8D6" fill-opacity="0.7" stroke="{INK}" stroke-width="1.6"/>'
           + text(236, 89, [("t", "Interaction block "), ("i", "&#x1D4D1;")], 16, "middle", INK) + "</g>")
    # refinement: A and R are corrected
    sc.add(f'<rect x="{X(0) - 5}" y="{Y(0) - 5}" width="{7 * 54 + 2}" height="{2 * CH + 20}" rx="8" fill="none" stroke="{INK}" '
           f'stroke-width="3"' + at(sc, inn="kc", out="viol") + "/>")

    # ---- JARD and the kinematic correction
    sc.add(f'<g{at(sc, inn="init")}><path d="M472 206H488" stroke="{LINE}" stroke-width="3"/>' + head(499, 206, 0)
           + f'<path d="M606 206H630" stroke="{LINE}" stroke-width="3"/>' + head(641, 206, 0) + "</g>")
    sc.add(f'<g{at(sc, inn="init", pulse=["denoise", "c1a", "c2a", "c2r", "c3a", "c4a", "c5a", "c6a", "regen"], cls="blk")}>'
           f'<rect x="500" y="176" width="104" height="60" rx="9" fill="#F9E2AF" stroke="#F2B85B" stroke-width="3"/>'
           + text(552, 213, "JARD", 20, "middle", INK, "f-d", 700) + "</g>")
    sc.add(f'<g{at(sc, inn="kc", pulse=["kc"], cls="blk")}>'
           f'<path d="M552 154V176" stroke="#179299" stroke-width="2.5"/>'
           f'<rect x="486" y="98" width="132" height="56" rx="9" fill="#8BD5CA" stroke="#179299" stroke-width="3"/>'
           + text(552, 122, "Kinematic", 15.5, "middle", INK, "f-d", 700)
           + text(552, 141, "correction", 15.5, "middle", INK, "f-d", 700) + "</g>")

    # ---- the scene on the road
    RX, RY, RW, RH = 644, 104, 284, 204
    l1, l2, l3 = 138, 206, 274
    sc.add(f'<g{at(sc, inn="init")}><rect x="{RX}" y="{RY}" width="{RW}" height="{RH}" rx="10" fill="{ROAD}"/>'
           f'<path d="M{RX} 172H{RX + RW}M{RX} 240H{RX + RW}" stroke="{LANE}" stroke-width="2.6" stroke-dasharray="13 10"/></g>')
    for title, a, b in (("Generated interaction", "blockfix", "c6f"), ("Completed scene", "c6f", "final"),
                        ("Final scene", "final", None)):
        sc.add(f'<g{at(sc, inn=a, out=b, add=[(b, "gone")] if b else None, cls="slide")}>'
               + text(RX + RW / 2, 93, title, 17, "middle", INK, "f-d", 700) + "</g>")

    def path(d, col, inn, out=None, add=None, delay=0, cls="draw", w=4.2):
        add = (add or []) + [("final", "fin")]
        return (f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" '
                f'pathLength="1"' + at(sc, inn=inn, out=out, add=add, d=delay, cls=cls) + "/>")
    P = []
    # (1) the interaction: R's nominal continuation, A's maneuver (as generated: slightly infeasible), R's response
    P.append(f'<path d="M726 {l2}H858" stroke="{REACT}" stroke-width="2.6" stroke-dasharray="6 6" opacity="0.5"'
             + at(sc, inn="denoise", out="c1a") + "/>")
    P.append(path(f"M774 {l1}C795 {l1} 801 149 806 170L815 199L846 {l2}H866", ADV, "denoise", "kc", cls="draw slow"))
    P.append(path(f"M774 {l1}C806 {l1} 812 {l2} 846 {l2}H866", ADV, "kc", cls="fade"))
    P.append(path(f"M726 {l2}H762", REACT, "denoise", cls="draw slow"))
    # (2) step 1: the other agents within the interval
    P.append(path(f"M872 {l1}H890", OTHER, "c1a"))
    P.append(path(f"M764 {l3}H818", OTHER, "c1a", "regen", [("viol", "bad")]))
    # step 2: forwards; o2's new chunk does not continue the previous one
    P.append(path(f"M866 {l2}H890", ADV, "c2a"))
    P.append(path(f"M762 {l2}H772", REACT, "c2a"))
    P.append(path(f"M890 {l1}H906", OTHER, "c2a"))
    P.append(path(f"M826 262H858", OTHER, "c2a", "c2r", [("c2v", "bad")]))
    P.append(path(f"M818 {l3}H858", OTHER, "c2f", "regen", [("viol", "bad")]))
    # step 3: backwards, then the rest
    P.append(path(f"M730 {l1}H660", ADV, "c3a"))
    P.append(path(f"M682 {l2}H660", REACT, "c3a"))
    P.append(path(f"M828 {l1}H792", OTHER, "c3a"))
    P.append(path(f"M720 {l3}H660", OTHER, "c3a", "regen", [("viol", "bad")]))
    grow = [("c4a", "p1"), ("c5a", "p2"), ("c6a", "p3")]
    P.append(path(f"M890 {l2}H918", ADV, "c4a", add=grow, cls="draw3"))
    P.append(path(f"M772 {l2}H780", REACT, "c4a", add=grow, cls="draw3"))
    P.append(path(f"M906 {l1}H920", OTHER, "c4a", add=grow, cls="draw3"))
    # o2 goes on in its lane in (4) and (5); in (6) it leaves the road -- the violation that the refinement removes
    P.append(path(f"M858 {l3}H872", OTHER, "c4a", "regen", [("viol", "bad")]))
    P.append(path(f"M872 {l3}H886", OTHER, "c5a", "regen", [("viol", "bad")]))
    P.append(path(f"M886 {l3}C901 {l3} 905 292 909 324", OTHER, "c6a", "regen", [("viol", "bad")], cls="draw slow"))
    P.append(f'<g{at(sc, inn="c6a", out="regen", add=[("viol", "bad")], d=900, cls="offcar pop")}>'
             f'<rect x="-14" y="-8" width="28" height="16" rx="4" transform="translate(910 328) rotate(80)"/></g>')
    # (3) o2 is regenerated as a whole
    P.append(path(f"M720 {l3}H660", OTHER, "regenfix"))
    P.append(path(f"M764 {l3}H918", OTHER, "regenfix", cls="draw slow"))
    sc.add("".join(P))
    sc.add(agent(sc, 704, l2, "R", REACT, inn="t0", d=200, cls="pop"),
           agent(sc, 752, l1, "A", ADV, inn="t0", d=320, cls="pop"))
    for k, (cx, cy) in enumerate(((850, l1), (742, l3))):
        lab = text(cx, cy + 5.2, [("i", "o"), ("sub", str(k + 1))], 15, "middle", "#fff", "f-d", 700)
        sc.add(f'<g{at(sc, inn="t0", add=[("c1a", "solid")], d=440 + k * 100, cls="ghost")}>'
               f'<rect x="{cx - 22}" y="{cy - 12}" width="44" height="24" rx="6" fill="{OTHER}" stroke="#fff" stroke-width="2"/>{lab}</g>')

    # ---- what happens in each part (below the grid)
    ny = 356
    # (1) role-aware guidance
    sc.add(f'<g{at(sc, inn="denoise", out="c1a")}>'
           f'<path d="M552 236V338" stroke="#F2B85B" stroke-width="2.5"/><circle cx="552" cy="338" r="4.5" fill="#F2B85B"/>'
           f'<rect x="318" y="338" width="468" height="106" rx="12" fill="#fff" stroke="{INK}" stroke-width="2"/>'
           + text(552, 361, "Role-aware guidance", 16, "middle", INK, "f-d", 700)
           + f'<rect x="340" y="372" width="40" height="22" rx="5" fill="#FBC8D6" stroke="{ADV}" stroke-width="1.6"/>'
             f'<rect x="386" y="372" width="40" height="22" rx="5" fill="#FBC8D6" stroke="{ADV}" stroke-width="1.6"/>'
           + text(442, 389, [("t", "&#8711;"), ("i", "J"), ("sub", "adv")], 17, "start", ADV)
           + text(528, 389, [("t", "threat to "), ("b", "R", REACT), ("t", "'s nominal continuation")], 14.5, "start", MUTED)
           + f'<rect x="340" y="406" width="40" height="22" rx="5" fill="#CFDDFB" stroke="{REACT}" stroke-width="1.6"/>'
             f'<rect x="386" y="406" width="40" height="22" rx="5" fill="#CFDDFB" stroke="{REACT}" stroke-width="1.6"/>'
           + text(442, 423, [("t", "&#8711;"), ("i", "J"), ("sub", "react")], 17, "start", REACT)
           + text(528, 423, "adaptive evasive response", 14.5, "start", MUTED) + "</g>")

    def jard_chip(x, y):
        """the JARD block of the diagram, small, for the note lines"""
        return (f'<rect x="{x}" y="{y}" width="54" height="22" rx="5" fill="#F9E2AF" stroke="#F2B85B" stroke-width="1.8"/>'
                + text(x + 27, y + 16, "JARD", 13.5, "middle", INK, "f-d", 700))

    # (2) scene completion (the order shows in the grid itself: no numbers)
    sc.add(f'<g{at(sc, inn="c1a", out="kc")}>'
           + text(84, ny + 6, "Generate the remaining chunks by extending from the interaction block", 16, "start", INK) + "</g>")
    sc.add(f'<g{at(sc, inn="c2v", out="kc")}>' + swatch(84, ny + 30, "v")
           + text(124, ny + 46, "Violating chunk", 15.5, "start", "#C2410C", weight=600)
           + text(240, ny + 46, "&#8594;", 16, "start", MUTED) + swatch(266, ny + 30, "a")
           + text(306, ny + 46, "ACTIVE", 14.5, "start", "#B8363B", "f-m", 500)
           + text(372, ny + 46, "&#8594;", 16, "start", MUTED) + jard_chip(398, ny + 30)
           + text(462, ny + 46, "&#8594;", 16, "start", MUTED) + swatch(488, ny + 30, "f")
           + text(528, ny + 46, "FIXED", 14.5, "start", "#2F7D24", "f-m", 500) + "</g>")
    # (3) refinement
    sc.add(f'<g{at(sc, inn="kc")}>'
           + text(84, ny + 6, [("t", "Infeasible "), ("b", "A", ADV), ("t", ", "), ("b", "R", REACT),
                               ("t", " &#8594; unicycle-model kinematic correction")], 16, "start", INK) + "</g>")
    sc.add(f'<g{at(sc, inn="viol")}>' + swatch(84, ny + 30, "v")
           + text(124, ny + 46, [("t", "Violating agents "), ("i", "i"), ("t", " &#8713; {"), ("b", "A", ADV), ("t", ", "),
                                 ("b", "R", REACT), ("t", "}")], 15.5, "start", "#C2410C", weight=600)
           + text(318, ny + 46, "&#8594;", 16, "start", MUTED) + swatch(344, ny + 30, "a")
           + text(384, ny + 46, "ACTIVE", 14.5, "start", "#B8363B", "f-m", 500)
           + text(450, ny + 46, "&#8594;", 16, "start", MUTED) + jard_chip(476, ny + 30)
           + text(540, ny + 46, "&#8594;", 16, "start", MUTED) + swatch(566, ny + 30, "f")
           + text(606, ny + 46, "FIXED", 14.5, "start", "#2F7D24", "f-m", 500) + "</g>")

    # ---- legend
    ly = 462
    leg = [f'<g{at(sc, inn="init")}>']
    for x, mode, word in ((84, "f", "FIXED"), (176, "a", "ACTIVE"), (278, "m", "MASKED"), (384, "v", "VIOLATION")):
        leg.append(swatch(x, ly, mode, 24, 17) + text(x + 31, ly + 13.5, word, 12.5, "start", MUTED, "f-m"))
    leg.append(f'<rect x="508" y="{ly}" width="6" height="17" rx="2" fill="{GREEN}"/>'
               + text(522, ly + 13.5, [("t", "Fixed state at "), ("i", "t"), ("sub", "0")], 13.5, "start", MUTED))
    leg.append("</g>")
    sc.add("".join(leg))
    return sc


# ================================================================ assemble
SEGS = [
    dict(k="01", t="Temporal chunking", col=TEAL),
    dict(k="02", t="Sampling guidance", col=PINK),
    dict(k="(1)", t="Interaction block generation", col=BLUE),
    dict(k="(2)", t="Scene completion", col=BLUE),
    dict(k="(3)", t="Refinement", col=BLUE),
]

scenes = [scene_chunk(), scene_guide(), scene_gen()]


def seg_button(i):
    g = SEGS[i]
    return (f'<button type="button" class="scn-seg" data-seg="{i}" style="--c:{g["col"]}">'
            f'<span class="scn-k">{g["k"]}</span><span class="scn-t">{g["t"]}</span>'
            f'<i class="scn-bar" aria-hidden="true"><b></b></i></button>')


svgs = []
for sc in scenes:
    svgs.append(f'<svg class="scene" data-scene="{sc.id}" viewBox="0 0 {W} {H}" fill="none" aria-hidden="true" '
                f'xmlns="http://www.w3.org/2000/svg">{"".join(sc.body)}</svg>')

data = dict(scenes=[dict(id=sc.id, steps=sc.steps) for sc in scenes])

block = f"""
        <div class="scenes" id="scenes" hidden>
          <div class="scn-nav" role="group" aria-label="Scenes of the method animation">
            {seg_button(0)}
            {seg_button(1)}
            <div class="scn-group">
              <p class="scn-gt"><span class="scn-k">03</span> Interaction-centered generation</p>
              <div class="scn-sub">
                {seg_button(2)}
                {seg_button(3)}
                {seg_button(4)}
              </div>
            </div>
          </div>
          <div class="scn-scroll">
            <div class="scn-stage" role="img" aria-label="Animation of the method in five scenes: temporal chunking, sampling guidance, and interaction-centered generation with (1) interaction block generation, (2) scene completion and (3) refinement. The text below the animation describes each step.">
              {"".join(svgs)}
            </div>
          </div>
          <div class="scn-foot">
            <button type="button" class="scn-play" aria-label="Pause the animation" data-state="playing">
              <svg viewBox="0 0 16 16" aria-hidden="true"><path class="i-pause" d="M4 2.5h3v11H4zM9 2.5h3v11H9z"/><path class="i-play" d="M4.5 2.2v11.6L13.5 8z"/></svg>
            </button>
            <p class="scn-cap" id="scn-cap"></p>
          </div>
          <script type="application/json" id="scenes-data">{json.dumps(data, ensure_ascii=False)}</script>
        </div>
        """

html = HTML.read_text(encoding="utf-8")
pat = re.compile(r"(<!-- overview-scenes -->).*?(<!-- /overview-scenes -->)", re.S)
assert pat.search(html), "markers <!-- overview-scenes --> ... <!-- /overview-scenes --> missing in index.html"
html = pat.sub(lambda m: m.group(1) + block + m.group(2), html)
HTML.write_text(html, encoding="utf-8")

total = sum(st["d"] for sc in scenes for st in sc.steps) / 1000
print(f"scenes: {len(scenes)}  steps: {[len(sc.steps) for sc in scenes]}  loop: {total:.1f} s  "
      f"block: {len(block) / 1024:.0f} KB")
