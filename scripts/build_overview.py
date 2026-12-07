"""Build the animated method overview (site/figures/overview.svg) from the Figma export (overview.svg).

The figure builds up stage by stage (Temporal Chunking -> Sampling Guidance ->
(1) interaction block -> (2) scene completion -> (3) refinement), holds the
finished figure, then loops.  Animation is pure SMIL, so the file works as
<img src="figures/overview.svg">.

The animated version is re-laid out for the site: (1) has no separate output
grid (the input scene turns FIXED instead), and (2) shows a single result grid
without the circled step numbers, filled in step order.

Also writes site/figures/overview-still.svg (the original paper figure), used
for the page's "Full figure" view and for viewers who ask for reduced motion:
    <picture>
      <source srcset="figures/overview-still.svg" media="(prefers-reduced-motion: reduce)">
      <img src="figures/overview.svg" alt="...">
    </picture>

The page now tells the method scene by scene (scripts/build_scenes.py); of this script's two
outputs it uses only overview-still.svg, for its "Full figure" view.

Run:  python scripts/build_overview.py
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "figures" / "overview.svg"
OUT = ROOT / "site" / "figures" / "overview.svg"
OUT_STILL = ROOT / "site" / "figures" / "overview-still.svg"

NS = "http://www.w3.org/2000/svg"
TAG = lambda el: el.tag.replace("{%s}" % NS, "")
ET.register_namespace("", NS)

FADE = 0.35         # default appear time (s)

# ---------------------------------------------------------------- source & atoms
src = ET.parse(SRC).getroot()


def bbox(el):
    xs, ys = [], []
    for e in el.iter():
        t = TAG(e)
        if t == "rect":
            x, y = float(e.get("x", 0)), float(e.get("y", 0))
            xs += [x, x + float(e.get("width"))]
            ys += [y, y + float(e.get("height"))]
        elif t == "circle":
            cx, cy, r = float(e.get("cx")), float(e.get("cy")), float(e.get("r"))
            xs += [cx - r, cx + r]
            ys += [cy - r, cy + r]
        elif t == "line":
            xs += [float(e.get("x1")), float(e.get("x2"))]
            ys += [float(e.get("y1")), float(e.get("y2"))]
        elif t == "path":
            cmd, nums = None, []
            for tk in re.findall(r"[A-Za-z]|-?\d*\.?\d+(?:e-?\d+)?", e.get("d")):
                if tk.isalpha():
                    cmd, nums = tk, []
                    continue
                v = float(tk)
                if cmd == "H":
                    xs.append(v)
                elif cmd == "V":
                    ys.append(v)
                else:
                    nums.append(v)
                    if len(nums) == 2:
                        xs.append(nums[0])
                        ys.append(nums[1])
                        nums = []
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def is_atom_group(g):
    if set(g.attrib) - {"id"}:
        return True
    gid = g.get("id") or ""
    if any(TAG(c) == "circle" for c in g):
        return True
    if "\\" in gid or "{" in gid or gid in ("T", "N", "L", "C", "t_0", "t_0_2"):
        return True
    b = bbox(g)
    return bool(b and (b[2] - b[0]) < 60 and (b[3] - b[1]) < 40)


defs_xml = []
atoms = []


def walk(el):
    for c in el:
        t = TAG(c)
        if t == "defs":
            defs_xml.append(c)
            continue
        if t in ("clipPath", "linearGradient", "radialGradient"):
            continue
        if t == "g" and not is_atom_group(c):
            walk(c)
            continue
        atoms.append(c)


top = src[0] if TAG(src[0]) == "g" else src
for c in src:
    if TAG(c) == "defs":
        defs_xml.append(c)
walk(top)


def serialize(el):
    s = ET.tostring(el, encoding="unicode")
    s = re.sub(r'\s(?:xmlns(?::\w+)?|id)="[^"]*"', "", s)
    # 0.1 user-unit precision in path data (~0.06px at typical display width) keeps the file smaller
    s = re.sub(r' d="[^"]*"', lambda m: re.sub(r"(\d+\.\d)\d+", r"\1", m.group(0)), s)
    s = re.sub(r">\s+<", "><", s)
    return s.strip()


def serialize_defs(el):
    s = ET.tostring(el, encoding="unicode")
    s = re.sub(r'\sxmlns(?::\w+)?="[^"]*"', "", s)
    # drop the canvas clip (we don't use it) but keep gradients and their ids
    s = re.sub(r"<clipPath.*?</clipPath>", "", s, flags=re.S)
    s = re.sub(r">\s+<", "><", s)
    return s.strip()


# ---------------------------------------------------------------- choreography
import copy


def center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def inside(b, x1, y1, x2, y2):
    cx, cy = center(b)
    return x1 <= cx <= x2 and y1 <= cy <= y2


def S(kind, t, **kw):
    kw.update(kind=kind, t=t)
    return kw


DROP = "DROP"

GRAY = dict(fill="#494D64", fill_opacity="0.21", stroke="#494D64")
GREEN = dict(fill="#C8E0C3", stroke="#40A02B")
RED = dict(fill="#F0C6C6", stroke="#D64545")
ORANGE = dict(fill="#F5A97F", stroke="#FE640B")

STATIC_IDS = {"Rectangle 58", "Rectangle 59", "Rectangle 100_4", "Sampling Guidance", "Temporal Chunking",
              "Interaction-centered Generation", "(1) Interaction block generation", "(2) Scene completion",
              "(3) Refinement"}

# ---- Temporal Chunking -----------------------------------------------------------
T_GROUP = 1.75          # X is grouped L timesteps at a time
T_CHUNKS = 2.9          # the C chunks appear
T_FIX, T_ACT, T_MASK = 4.7, 5.1, 5.5   # the three chunk modes (and the top-right chunk follows them)

# ---- Sampling Guidance ---------------------------------------------------------------
SG = 6.0

# ---- (1) interaction block generation --------------------------------------------------
G1 = 9.4
T_T0 = G1 + 0.55        # t0 is fixed: FIXED states appear, agents appear on the road
T_RED = G1 + 1.2        # the interaction-block chunks become ACTIVE
T_JARD1 = G1 + 1.8
T_BLOCK = G1 + 2.2
T_RAG = G1 + 2.95       # role-aware guidance
T_OUT1 = G1 + 4.2
T_GREEN1 = G1 + 4.9     # generated chunks become FIXED back in the input scene

# ---- (2) scene completion ---------------------------------------------------------------
G2 = 14.9
T_BOX2 = G2 + 1.35
T_S1 = G2 + 2.0         # step 1 chunks generated
T_S2 = G2 + 2.5         # step 2 (o2 violates)
T_VIOL = G2 + 3.15      # "Violated chunks -> ACTIVE -> Regenerate"
T_ACT2 = G2 + 3.55
T_LOOP = G2 + 3.9
T_REGEN = G2 + 4.7
T_S3 = G2 + 5.2
T_OUT2 = G2 + 5.65
T_DONE = G2 + 6.05

# ---- (3) refinement: unchanged choreography, shifted -----------------------------------
D3 = 22.6 - 20.1

HOLD_END = 29.6
DUR = 30.4

# geometry of the (2) result box after removing the second grid
BOX2_RIGHT = 895.5
VIOL_DX = 762 - 1066          # move the violation note under the violating cell of the single grid
FIXTEXT_DX = -110             # make room for the violation note
TITLE2_DX = 613 - 665         # centre the shortened title in the narrower box
TITLE2_CLIP_X = 930           # "Generate remaining chunks" ends here (before "by extending")


def grid_col(x, x0, step):
    return int(round((x - x0) / step))


def rule(el, b):
    """Animation spec for one atom: dict, None (always visible) or DROP."""
    eid = el.get("id") or ""
    cx, cy = center(b)
    fill = el.get("fill") or ""
    tag = TAG(el)

    # ---- always visible: header pills, row titles, legend row, page background
    if eid in STATIC_IDS or (tag == "rect" and b[2] - b[0] > 1600):
        return None
    if inside(b, 500, 298, 1402, 330):
        return None

    # ================================================= Temporal Chunking
    if inside(b, 15, 60, 410, 92):                          # "Multi-agent traffic scene X ∈ R^{N×T×D}"
        return S("fade", 0.4)
    if tag == "rect" and inside(b, 70, 100, 305, 240):     # N×T grid, column by column
        return S("pop", 0.6 + (b[0] - 74) / 226 * 0.8)
    if inside(b, 36, 100, 70, 210) or inside(b, 165, 243, 300, 280) or inside(b, 222, 160, 252, 180):
        return S("fade", 1.3)                               # Agent / N, Timestep / T, ...
    if eid == "Rectangle 11 --> Rectangle 32":
        return S("wipe", T_CHUNKS - 0.3, dur=0.35)
    if inside(b, 610, 160, 640, 180):                       # \dots between chunks
        return S("fade", T_CHUNKS + 0.65)
    if inside(b, 485, 58, 655, 92):                         # C chunks ⌈T/L⌉
        return S("fade", T_CHUNKS + 0.7)
    if eid in ("Rectangle_67", "Rectangle_68"):             # top-right chunk follows the modes
        return S("pop", T_CHUNKS + 0.6, overlays=[(GREEN, T_FIX, T_ACT), (RED, T_ACT, T_MASK)])
    if inside(b, 425, 92, 700, 260):                        # chunk boxes + cells, chunk by chunk
        col = 0 if b[0] < 486 else 1 if b[0] < 548 else 2 if b[0] < 615 else 3
        return S("pop", T_CHUNKS + col * 0.2)
    if inside(b, 640, 258, 700, 300):                       # L brace
        return S("fade", T_CHUNKS + 0.85)
    if eid == "Arrow 6":
        return S("wipe", T_FIX - 0.7, dur=0.3)
    if eid == "Rectangle 107":
        return S("fade", T_FIX - 0.55)
    if inside(b, 745, 85, 952, 145):                        # "A chunk τ gets three modes"
        return S("fade", T_FIX - 0.4)
    if eid == "Rectangle_226":
        return S("pop", T_FIX)
    if eid == "Rectangle_225":
        return S("pop", T_ACT)
    if eid == "Rectangle_227":
        return S("pop", T_MASK)
    if inside(b, 785, 155, 935, 260):                       # FIXED / ACTIVE / MASKED words, one at a time
        return S("steps", T_FIX, region=(785, 155, 935, 262),
                 stops=[(T_FIX, 194), (T_ACT, 232), (T_MASK, 262)])

    # ================================================= Sampling Guidance
    if eid in ("Rectangle_229", "Vector_90", "Vector_91", "Vector_92", "Vector_93"):   # road first
        return S("fade", SG)
    if eid in ("Rectangle_230", "O", "Rectangle 106"):                              # then the agents
        return S("pop", SG + 0.4)
    if eid in ("Rectangle_234", "R_10"):
        return S("pop", SG + 0.55)
    if eid in ("Rectangle_235", "A_10"):
        return S("pop", SG + 0.7)
    if eid in ("Vector_94", "Vector_95"):                                             # then the objectives
        return S("wipe", SG + 1.0, dur=0.5, region=(988, 80, 1220, 106))
    if eid in ("Vector_98", "Vector_99"):
        return S("wipe", SG + 1.05, dur=0.35, region=(988, 150, 1076, 178))
    if eid in ("Vector_100", "Vector_101"):
        return S("wipe", SG + 1.1, dur=0.35, region=(988, 222, 1076, 250))
    if eid in ("Vector_96", "Vector_97"):
        return S("wipe", SG + 1.2, dur=0.55, region=(1290, 80, 1612, 106))
    if eid in ("Vector_102", "Vector_103"):
        return S("wipe", SG + 1.25, dur=0.5, region=(1397, 150, 1612, 178))
    if eid.startswith("J_{scene"):
        return S("fade", SG + 1.35)
    if eid in ("Vector_149", "Vector_150"):
        return S("wipe", SG + 1.6, dur=0.5, region=(1150, 150, 1292, 178))
    if eid.startswith("J_{react"):
        return S("fade", SG + 1.95)
    if eid in ("Vector_151", "Vector_152"):
        return S("wipe", SG + 1.8, dur=0.65, region=(1150, 150, 1370, 245))
    if eid == "J_{adv}":
        return S("fade", SG + 2.3)
    if eid == "Rectangle_233":                                                        # interaction block last
        return S("fade", SG + 2.65, dur=0.45)
    if eid in ("Interaction block_2", "\\mathcal{B}_2"):
        return S("fade", SG + 2.85)

    # ================================================= (1) Interaction block generation
    # the separate output grid is gone; the input scene itself turns FIXED afterwards
    if eid in ("Rectangle 53", "Rectangle 11 --> Rectangle 36", "Rectangle 74 --> Group 109"):
        return DROP
    if inside(b, 960, 400, 1250, 545):
        return DROP
    if inside(b, 12, 410, 42, 548):                         # A R o1 o2 labels
        return S("fade", G1)
    if tag == "rect" and eid.startswith("Fixed state at t0") and cy < 560 and cx < 120:
        return S("pop", T_T0 + 0.05)
    if inside(b, 44, 410, 292, 548) and tag == "rect" and eid != "Rectangle 69":
        spec = S("fade", G1 + (b[0] - 48) / 240 * 0.25)
        if fill == "#F0C6C6":                               # interaction-block chunks: gray -> ACTIVE -> FIXED
            spec["overlays"] = [(GRAY, None, T_RED), (GREEN, T_GREEN1, None)]
        return spec
    if eid == "Arrow 3":
        return S("fade", G1)
    if eid in ("Line 10", "t_0"):
        return S("fade", T_T0)
    if eid == "Rectangle 11 --> Rectangle 28":
        return S("wipe", T_JARD1 - 0.3, dur=0.35)
    if eid in ("Rectangle 61", "JARD"):
        return S("pop", T_JARD1, bumps=[T_JARD1 + 0.35])
    if eid == "Rectangle 69":
        return S("pop", T_BLOCK)
    if eid == "Interaction block --> Rectangle 69":
        return S("fade", T_BLOCK + 0.2)
    if eid in ("Rectangle 108", "Interaction block", "\\mathcal{B}"):
        return S("fade", T_BLOCK + 0.3)
    if eid == "Rectangle 11 --> Rectangle 33":
        return S("wipe", T_RAG - 0.4, dur=0.3)
    if eid == "Rectangle 76 --> Rectangle 77":
        return S("wipe", T_RAG - 0.45, dur=0.45)
    if eid in ("Rectangle 77", "Role-aware Guidance"):
        return S("fade", T_RAG - 0.2)
    if eid in ("Rectangle_197", "Rectangle_198", "\\tau_{A,c_0}", "\\tau_{A,c_h}"):
        return S("pop", T_RAG)
    if eid in ("Rectangle_199", "Rectangle_200", "\\tau_{R,c_0}", "\\tau_{R,c_h}"):
        return S("pop", T_RAG + 0.1)
    if eid in ("\\cdots", "\\cdots_2"):
        return S("fade", T_RAG + 0.15)
    if eid.startswith("\\nabla J_{adv}") or eid == "threat":
        return S("fade", T_RAG + 0.4)
    if eid == "Rectangle --> Rectangle":
        return S("fade", T_RAG + 0.55)
    if eid.startswith("\\nabla J_{react}") or eid == "react":
        return S("fade", T_RAG + 0.7)
    # generated interaction: the road and title come with the scene, the agents at t0,
    # A / R trajectories grow while JARD generates
    if inside(b, 1385, 425, 1495, 476) and tag == "path" and (el.get("stroke") or "").startswith("#"):
        return S("wipe", T_RAG - 0.2, dur=1.5, region=(1385, 425, 1495, 478))
    if eid in ("Rectangle_165", "A_5"):
        return S("pop", T_T0 + 0.1)
    if eid in ("Rectangle_166", "R_5"):
        return S("pop", T_T0 + 0.15)
    if inside(b, 1380, 495, 1440, 532):                     # o2 (semi-transparent)
        return S("pop", T_T0 + 0.2)
    if inside(b, 1540, 414, 1600, 452):                     # o1 (semi-transparent)
        return S("pop", T_T0 + 0.25)
    if eid == "Generated Interaction" or inside(b, 1328, 404, 1616, 542):
        return S("fade", G1)

    # ================================================= (2) Scene completion
    # gone: circled step numbers, the second grid, the arrow and dots between grids, old connectors
    if tag == "g" and (inside(b, 12, 630, 292, 768) or inside(b, 605, 630, 1190, 766) or inside(b, 1060, 600, 1180, 628)):
        return DROP
    if eid in ("Arrow 7", "\\dots_3", "\\dots_4", "Rectangle 11 --> Rectangle 39", "Rectangle 11 --> Rectangle 40",
               "Rectangle 74 --> Group 107", "Rectangle 74 --> Group 91"):
        return DROP
    if inside(b, 935, 630, 1190, 766):
        return DROP
    if inside(b, 12, 630, 292, 768):                        # input = the result of (1)
        spec = S("fade", G2)
        if fill == "#F0C6C6":
            spec["recolor"] = GRAY
        return spec
    if eid == "Rectangle 11 --> Rectangle 29":
        return S("wipe", G2 + 0.35, dur=0.35)
    if eid in ("Rectangle 62", "JARD_2"):
        return S("pop", G2 + 0.65, bumps=[G2 + 1.0])
    if eid == "Rectangle 11 --> Rectangle 34":
        return S("wipe", G2 + 1.15, dur=0.3)
    if eid == "Rectangle 74":
        return S("fade", T_BOX2, attrs={"width": str(BOX2_RIGHT - 592.5)})
    if eid == "Generate remaining chunks by extending":
        return S("fade", T_BOX2 + 0.1, dx=TITLE2_DX, clip=(600, 598, TITLE2_CLIP_X, 632))
    if inside(b, 600, 630, 935, 766):                       # the single grid, filled in step order
        if tag != "rect":
            return S("fade", T_BOX2 + 0.15)
        spec = S("fade", T_BOX2 + 0.15)
        col = grid_col(b[0], 638, 41)
        row = grid_col(b[1], 634, 34)
        if col in (1, 2) and row >= 2:                      # step 1
            spec["overlays"] = [(GRAY, None, T_S1 + 0.08 * (row - 2))]
        elif col == 3:                                      # step 2; o2 violates, is set ACTIVE, regenerated
            t = T_S2 + 0.12 * row
            spec["overlays"] = ([(GREEN, t, None)] if row < 3 else
                                [(ORANGE, t, T_ACT2), (RED, T_ACT2, T_REGEN), (GREEN, T_REGEN, None)])
            if row == 3:
                spec["bumps"] = [t + 0.05, t + 0.4]
        elif col == 0:                                      # step 3
            spec["overlays"] = [(GREEN, T_S3 + 0.08 * row, None)]
        return spec
    if eid.startswith("Rectangle --> Violating"):
        return S("fade", T_VIOL, dx=VIOL_DX)
    if inside(b, 1028, 776, 1516, 810):                     # "Violated chunks τ → ACTIVE → Regenerate"
        return S("fade", T_VIOL + 0.15, dx=VIOL_DX)
    if eid.startswith("Fix violation chunk"):
        return S("fade", T_LOOP + 0.4, dx=FIXTEXT_DX)
    if eid == "Completed Scene" or inside(b, 1328, 600, 1616, 768):
        if eid in ("Vector_30", "Vector_31", "Vector_32", "Vector_33", "Vector_34", "Vector_35"):
            return S("wipe", T_DONE + 0.6, dur=0.6, region=(1420, 650, 1610, 750))
        if inside(b, 1380, 722, 1440, 758) or inside(b, 1540, 641, 1600, 677):      # o2, o1 are created
            return S("pop", T_DONE + 0.45 if cy > 700 else T_DONE + 0.35)
        return S("fade", T_DONE)

    # ================================================= (3) Refinement (unchanged, shifted)
    if eid == "Rectangle 109":
        return S("pop", 20.45 + D3)
    if inside(b, 12, 852, 292, 994):
        return S("fade", 20.1 + D3)
    if inside(b, 75, 996, 230, 1024):                       # Infeasible A, R
        return S("fade", 20.55 + D3)
    if eid == "Group 94 --> Group 112":
        return S("wipe", 20.8 + D3, dur=0.4)
    if eid in ("Rectangle 80", "Kinematic Correction"):
        return S("pop", 21.1 + D3, bumps=[21.45 + D3])
    if inside(b, 420, 978, 560, 1003):                      # Applied to A, R
        return S("fade", 21.25 + D3)
    if eid == "Rectangle 11 --> Rectangle 37":
        return S("wipe", 21.6 + D3, dur=0.4)
    if inside(b, 690, 852, 970, 994):                       # o2 is flagged as violating
        spec = S("fade", 21.85 + D3)
        if fill == "#F5A97F":
            spec["overlays"] = [(GREEN, None, 22.3 + D3 + (b[0] - 724) / 204 * 0.3)]
        return spec
    if inside(b, 698, 994, 1252, 1024):                     # Violating agents i ∉ {A,R} → ACTIVE → Regenerate
        return S("fade", 22.75 + D3)
    if eid == "Rectangle 11 --> Rectangle 38":
        return S("wipe", 23.0 + D3, dur=0.4)
    if eid in ("Rectangle 63", "JARD_3"):
        return S("pop", 23.3 + D3, bumps=[23.65 + D3])
    if eid == "Rectangle 63 --> Rectangle 80":
        return S("wipe", 23.8 + D3, dur=0.4)
    if eid == "Final Scene":
        return S("fade", 24.1 + D3)
    if inside(b, 1336, 870, 1612, 980) and tag == "path" and el.get("stroke") == "#40A02B":
        return S("wipe", 24.3 + D3, dur=0.7, region=(1336, 870, 1612, 980))   # final trajectories
    if inside(b, 1328, 850, 1616, 992):
        return S("fade", 24.1 + D3)

    return "UNMATCHED"


# ---------------------------------------------------------------- new shapes (not in the export)
EXTRA_DEFS = [
    '<linearGradient id="ov-out1" x1="864" y1="481" x2="980" y2="481" gradientUnits="userSpaceOnUse">'
    '<stop stop-color="#E9A23B"/><stop offset="1" stop-color="#8A98AC"/></linearGradient>',
]


def extras():
    """(svg, bbox, spec) for shapes added for the site version."""
    out = []
    # X is grouped L (= 2) timesteps at a time, column pair by column pair
    for k, x0 in enumerate((74, 126, 178, 254)):
        rects = "".join(
            f'<rect x="{x0 - 1.5}" y="{y0 - 2}" width="49" height="31" rx="5" stroke="#7287FD" stroke-width="2" '
            f'stroke-opacity="0.85"/>' for y0 in (107, 142, 176, 209))
        out.append((rects, (x0 - 2, 104, x0 + 49, 241), S("pop", T_GROUP + 0.18 * k)))
    # (1): role-aware guidance -> generated interaction
    out.append(('<path d="M879 479.5L864 472.34V489.66L879 482.5Z" fill="#E9A23B"/>'
                '<path d="M877 481H1331" stroke="url(#ov-out1)" stroke-width="3"/>'
                '<circle cx="1331" cy="481" r="8" fill="#8A98AC"/>',
                (862, 470, 1340, 492), S("wipe", T_OUT1, dur=0.6, region=(860, 465, 1342, 497))))
    # (2): result box -> completed scene
    out.append((f'<path d="M{BOX2_RIGHT + 1} 699H1331" stroke="#8A98AC" stroke-width="3"/>'
                '<circle cx="1331" cy="699" r="8" fill="#8A98AC"/>',
                (BOX2_RIGHT, 690, 1340, 708), S("wipe", T_OUT2, dur=0.5, region=(BOX2_RIGHT - 2, 688, 1342, 710))))
    # (2): "fix violation chunk and repeat" loop from the narrower box back to the input scene
    lx = 664                       # leaves the box left of the violation note, so the two never cross
    out.append((f'<path d="M{lx} 775V795A12 12 0 0 1 {lx - 12} 807H181A12 12 0 0 1 169 795V771" '
                f'stroke="url(#paint9_linear_314_170)" stroke-width="3" fill="none"/>'
                '<path d="M160.5 778.5L169 770L177.5 778.5" stroke="#666666" stroke-width="3" '
                'stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
                (157, 766, lx + 2, 809), S("wipe", T_LOOP, dur=0.8, dir="l", region=(150, 760, lx + 4, 812))))
    return out


# ---------------------------------------------------------------- SMIL helpers
def f(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def _keytimes(pairs):
    pts = sorted(pairs)
    if pts[0][0] > 0:
        pts.insert(0, (0, pts[0][1]))
    if pts[-1][0] < DUR:
        pts.append((DUR, pts[-1][1]))
    kt, vals, last = [], [], -1
    for s, v in pts:
        k = min(1.0, s / DUR)
        if k <= last:
            k = last + 1e-4
        kt.append(k)
        vals.append(v)
        last = k
    kt[-1] = 1.0
    return kt, vals


def keyed(attr, pairs, extra=""):
    """pairs: [(seconds, value)] -> <animate> over the loop (linear between pairs)."""
    kt, vals = _keytimes(pairs)
    return (f'<animate attributeName="{attr}" dur="{DUR}s" repeatCount="indefinite" calcMode="linear" '
            f'keyTimes="{";".join(f(k) for k in kt)}" values="{";".join(str(v) for v in vals)}"{extra}/>')


def scale_anim(pairs):
    kt, vals = _keytimes(pairs)
    return (f'<animateTransform attributeName="transform" type="scale" dur="{DUR}s" repeatCount="indefinite" '
            f'calcMode="linear" keyTimes="{";".join(f(k) for k in kt)}" values="{";".join(f(v) for v in vals)}"/>')


def around(c, inner, anim):
    cx, cy = c
    return (f'<g transform="translate({f(cx)} {f(cy)})"><g>{anim}'
            f'<g transform="translate({f(-cx)} {f(-cy)})">{inner}</g></g></g>')


clip_defs = []


def new_clip(rect_xml):
    cid = f"w{len(clip_defs)}"
    clip_defs.append(f'<clipPath id="{cid}" clipPathUnits="userSpaceOnUse">{rect_xml}</clipPath>')
    return cid


def wrap(inner, b, spec, el=None):
    c = center(b)

    # colour overlays: the cell shows another state during [t_on, t_off)
    if spec.get("overlays"):
        attrs = {k: el.get(k) for k in ("x", "y", "width", "height", "rx", "stroke-width") if el.get(k)}
        geo = " ".join(f'{k}="{v}"' for k, v in attrs.items())
        layers, switches = [], []
        for style, t_on, t_off in spec["overlays"]:
            st = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in style.items())
            pairs = [(0, 0 if t_on is not None else 1)]
            if t_on is not None:
                pairs += [(t_on, 0), (t_on + 0.12, 1)]
                switches.append(t_on)
            if t_off is not None:
                pairs += [(t_off, 1), (t_off + 0.12, 0)]
                switches.append(t_off)
            layers.append(f'<g>{keyed("opacity", pairs)}<rect {geo} fill="white" stroke="white"/><rect {geo} {st}/></g>')
        inner = f'<g>{inner}{"".join(layers)}</g>'
        pairs = [(0, 1)]
        for t in sorted(set(switches)):
            pairs += [(t, 1), (t + 0.12, 1.18), (t + 0.3, 1)]
        inner = around(c, inner, scale_anim(pairs))

    # bumps: brief emphasis (JARD processing, violation flash)
    if spec.get("bumps"):
        pairs = [(0, 1)]
        for t in spec["bumps"]:
            pairs += [(t, 1), (t + 0.15, 1.08), (t + 0.35, 1)]
        inner = around(c, inner, scale_anim(pairs))

    t = spec["t"]
    kind = spec["kind"]
    if kind == "fade":
        d = spec.get("dur", FADE)
        return f'<g opacity="0">{keyed("opacity", [(0, 0), (t, 0), (t + d, 1)])}{inner}</g>'
    if kind == "pop":
        d = spec.get("dur", 0.4)
        anim = (scale_anim([(0, 0.4), (t, 0.4), (t + d * 0.6, 1.1), (t + d, 1)]) +
                keyed("opacity", [(0, 0), (t, 0), (t + d * 0.4, 1)]))
        cx, cy = c
        return (f'<g transform="translate({f(cx)} {f(cy)})"><g opacity="0">{anim}'
                f'<g transform="translate({f(-cx)} {f(-cy)})">{inner}</g></g></g>')
    if kind == "steps":                                     # reveal downwards in steps
        x1, y1, x2, y2 = spec["region"]
        pairs = [(0, 0)]
        prev = 0
        for ts, y_to in spec["stops"]:
            pairs += [(ts, prev), (ts + 0.3, round(y_to - y1, 2))]
            prev = round(y_to - y1, 2)
        cid = new_clip(f'<rect x="{f(x1)}" y="{f(y1)}" width="{f(x2 - x1)}" height="0">{keyed("height", pairs)}</rect>')
        return f'<g clip-path="url(#{cid})">{inner}</g>'
    if kind == "wipe":
        d = spec.get("dur", 0.4)
        x1, y1, x2, y2 = spec.get("region") or (b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4)
        w, h = x2 - x1, y2 - y1
        direction = spec.get("dir", "r")
        if direction == "r":
            r = (f'<rect x="{f(x1)}" y="{f(y1)}" width="0" height="{f(h)}">'
                 f'{keyed("width", [(0, 0), (t, 0), (t + d, round(w, 2))])}</rect>')
        elif direction == "l":
            r = (f'<rect x="{f(x2)}" y="{f(y1)}" width="0" height="{f(h)}">'
                 f'{keyed("x", [(0, round(x2, 2)), (t, round(x2, 2)), (t + d, round(x1, 2))])}'
                 f'{keyed("width", [(0, 0), (t, 0), (t + d, round(w, 2))])}</rect>')
        else:
            r = (f'<rect x="{f(x1)}" y="{f(y1)}" width="{f(w)}" height="0">'
                 f'{keyed("height", [(0, 0), (t, 0), (t + d, round(h, 2))])}</rect>')
        return f'<g clip-path="url(#{new_clip(r)})">{inner}</g>'
    raise ValueError(kind)


def prepare(el, b, spec):
    """Apply static edits (recolour, resize, clip, move) and return (inner svg, bbox after the move)."""
    if spec.get("recolor") or spec.get("attrs"):
        el = copy.deepcopy(el)
        for k, v in (spec.get("recolor") or {}).items():
            el.set(k.replace("_", "-"), v)
        if spec.get("recolor") and "fill_opacity" not in spec["recolor"]:
            el.attrib.pop("fill-opacity", None)
        for k, v in (spec.get("attrs") or {}).items():
            el.set(k, v)
    inner = serialize(el)
    if spec.get("clip"):
        x1, y1, x2, y2 = spec["clip"]
        cid = new_clip(f'<rect x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}"/>')
        inner = f'<g clip-path="url(#{cid})">{inner}</g>'
    dx = spec.get("dx", 0)
    if dx:
        inner = f'<g transform="translate({dx} 0)">{inner}</g>'
        b = (b[0] + dx, b[1], b[2] + dx, b[3])
    return inner, b, el


# ---------------------------------------------------------------- assemble
body, still, unmatched, dropped = [], [], [], 0
for el in atoms:
    b = bbox(el)
    still.append(serialize(el))
    if b is None:
        body.append(serialize(el))
        continue
    spec = rule(el, b)
    if spec == DROP:
        dropped += 1
        continue
    if spec == "UNMATCHED":
        unmatched.append((el.get("id"), tuple(round(v) for v in b)))
        body.append(serialize(el))
    elif spec is None:
        body.append(serialize(el))
    else:
        inner, b2, el2 = prepare(el, b, spec)
        body.append(("anim", wrap(inner, b2, spec, el2)))
for svg_xml, b, spec in extras():
    body.append(("anim", wrap(svg_xml, b, spec)))

anim_count = sum(1 for x in body if not isinstance(x, str))

defs = "".join(serialize_defs(d) for d in defs_xml)
loop = keyed("opacity", [(0, 1), (HOLD_END, 1), (HOLD_END + 0.5, 0)])

svg = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1615" height="1024" viewBox="0 0 1615 1024" fill="none" '
    'role="img" aria-labelledby="ov-title ov-desc">'
    '<title id="ov-title">Method overview: temporal chunking, sampling guidance and interaction-centered generation</title>'
    '<desc id="ov-desc">Builds up step by step. A multi-agent scene is grouped into chunks of L timesteps, and a chunk '
    'can be FIXED, ACTIVE or MASKED. Sampling guidance places the agents on the road, applies a scene objective to everyone '
    'and a reactive objective to R and an adversarial objective to A inside the interaction block. (1) Once t0 is fixed, the '
    'interaction-block chunks of A and R become ACTIVE and JARD generates them with role-aware guidance; they then become '
    'FIXED. (2) The remaining chunks are generated step by step; a violating chunk is set ACTIVE and regenerated, completing '
    'the scene. (3) Infeasible A and R trajectories are corrected kinematically and violating agents are regenerated.</desc>'
    f"<defs>{defs}{''.join(EXTRA_DEFS)}{''.join(clip_defs)}</defs>"
)
# static header parts stay visible across the loop reset; animated parts fade out together at the end
out = [svg]
run = []
for x in body:
    if isinstance(x, str):
        if run:
            out.append(f'<g>{loop}{"".join(run)}</g>')
            run = []
        out.append(x)
    else:
        run.append(x[1])
if run:
    out.append(f'<g>{loop}{"".join(run)}</g>')
out.append("</svg>\n")

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("".join(out), encoding="utf-8")
still_svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="1615" height="1024" viewBox="0 0 1615 1024" fill="none" '
             'role="img" aria-label="Method overview: temporal chunking, sampling guidance and interaction-centered generation">'
             f"<defs>{defs}</defs>{''.join(still)}</svg>\n")
OUT_STILL.write_text(still_svg, encoding="utf-8")

print(f"atoms: {len(atoms)}  animated: {anim_count}  dropped: {dropped}")
print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f} KB), "
      f"{OUT_STILL.relative_to(ROOT)} ({OUT_STILL.stat().st_size / 1024:.0f} KB)")
if unmatched:
    print("UNMATCHED (left static):")
    for u in unmatched:
        print("  ", u)
