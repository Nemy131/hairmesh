# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
# Ported from Stylized HairMesh Creator 1.0.3 by catarackta (https://catarackta.netlify.app/), used with the author's permission.
"""The Profile modifier (item type 'tube'), the core of step 4.5: a cross-section profile swept along its source curve
(three profiles since 1.0.1: start, middle, end), the automatic radius, the display data of the modifier, and Convert
to curves & walls (curves `para` with their cross-sections `sec`, glued profile points forking in a Y). Pure Python,
no bpy; selection, toasts, undo steps (commit) and display objects are the caller's.

  BUILTIN_PROFILES (9580)       the presets
  ease / tri (6373-6374)        start -> middle -> end, smooth in between
  tubeRadius (9598)             the radius at t, with the tip collapsing
  framesAlong (9607)            parallel-transport frames (THREE.Quaternion.setFromUnitVectors: mat4.Quat)
  sweepFrames (9606)            the frames of NR points evenly along a curve
  tubeProfs / profAt / ownProfs (6407-6416)   the three profiles, the profile at t, the profiles made editable
  tubeRings (9639)              rings[i][j]: profile point j on ring i
  autoTubeRadius (9976)         half the typical wall width (the median), 2 %-20 % of the curve length
  ensureTubeRef (6665)          the automatic radius once for modifiers made before rRef
  rebuildTube (9997)            the data of the modifier's display (no three.js mesh: rings, quads, edge lines)
  modTargets / applyModifier (6699-6703)   the curves Apply works on; Apply (new modifiers, or a new profile)
  convertTube (10100)            Convert to curves & walls, with glued points (Y) and the collapsed tip
  tubeConv / tubeRows (ours, lot 4.7b item 4)   the conversion settings the lock will get (the modifier's own loop
                                step, else the group's) and the loops it will have: what the live preview shows
  samePt / gluedRun (6816-6818) points glued in a profile (a run of neighbours at the very same place)

The Extra modifiers (item type 'xmod', step 4.7: the core; 4.7b: the weight brush's dab):
  MASK_N / XKIND / PAINTED / SIGNED (6431-6434), TWIST_CW (9806)
  extrasOf / activeExtras / curlTurns (6435-6437)   the extras of a modifier, the turns of a curl
  mirroredExtra / curlHand / signedLike (fork.35)   mirror an extra across a reversed frame; keep a slider's direction
  extraRings (9660)             more rings when the lock curls or waves a lot (at most 900)
  maskAt / onlyList / extraWeight (6443-6457)   the painted weights at t, "Affects only", how much of an extra works at t
  four / rootIn (6459-6463)     a value through 4 control values; the root stays where it is
  applyExtras (9686)            noise, curls (smooth the path, shrink on bends), painted thickness and twist
  thinCrowded (9755)            "Thin where crowded" (O(n²) in the rings: the radii precomputed, the distance in scalars)
  newExtra / modTubes / addExtra (6549-6573)   the Extra tab's "+ <kind>" (the modifiers' part; imported meshes: no)
  xmodProps (10389)              what the extra's properties panel writes into the model when it renders
  maskOp (7089, 7097, 7106)     the panel's Clear (every painted extra) / Fill / Invert (the Mask's)
  paintMask (9937)              one dab of the weight brush on the modifiers' Mask / Thickness / Twist weights (4.7b)
  rebuildTube's colours (6689-6703)   the painted weights on the display (TubeMesh.colors)

The formulas keep the original's operation order (docs/js-para-python.md): the zeros of three.js as float +0, `%` as
math.fmod (the sign of the dividend, as JS). Line numbers refer to
reference/hair-modeler.clean.html, 1.0.1."""
import itertools
import math
from math import hypot
import re
from dataclasses import dataclass, field

from . import tubeanchor as TA
from . import tubesub as SUB
from .edit import NEW_CURVE, addItem, deleteItem, makeCurve, newAnchor
from .brush import brushWeight
from .density import MASK_N                                         # (6431 in 1.0.1, 8581 in 1.0.2; one definition, in density.py)
from .geom import pointOnCurve, polyLen, resample
from .groups import convShown, convTargets, projectStep
from .js import INF, NAN, clamp, index_of, js_cos, js_max, js_min, js_or, js_pow, js_round, js_sin, nullish, to_int32, truthy
from .mat4 import Quat, applyQuaternion
from .sections import BEND_EPS, bArgBest, bCeil, bGe, bGt, bLe, bLt, bRound, bTol
from .vec3 import V3, Vec3
from .walls import makeSurface

TUBE_NR = 96                                                        # rings of the modifier's display (6672)
CONVERT_NR = 200                                                    # rings Convert reads the edges from (6761)
DEG2RAD = math.pi / 180                                             # THREE.MathUtils.DEG2RAD (Math.PI / 180)
BEND_DEFAULT = 15.0                                                 # fork.40: default Bend Angle (degrees; missing key)
BEND_MAX = 90.0                                                     # fork.40: maximum Bend Angle (degrees)
BEND_SEC_ANGLES = (20, 25, 30, 35, 40, 45)                          # fork.40: candidate section-split turn thresholds (degrees)
BEND_SEC_RATIO = 3                                                  # fork.40: max neighbouring section width ratio
SEC_CAP = 160                                                       # fork.40: section budget for bendSections
_PLAN_CACHE_MAX = 64                                                # fork.40: max cached TubePlan entries
_PLAN_CACHE = {}                                                    # fork.40: LRU cache keyed by planKey(P, it)
_DEC_CACHE = {}                                                     # fork.40: bendDecisions keyed by planKey(P, it) (LRU)
PLAN_STATS = {'computed': 0, 'hits': 0}                             # fork.40: tubePlan cache counters
_COVER_SHELL_VER = itertools.count(1)                               # fork.40: monotonic version for cover-shell memo entries


def bendOf(p) -> float:
    """fork.40: Bend Angle (degrees) of a Profile modifier's settings dict; missing/invalid -> 15.0, 0 -> off."""
    v = p.get('bend') if isinstance(p, dict) else None
    if v is None or isinstance(v, bool) or not isinstance(v, (int, float)):
        return BEND_DEFAULT
    try:
        f = float(v)
    except OverflowError:
        return BEND_DEFAULT
    if not math.isfinite(f):
        return BEND_DEFAULT
    return clamp(f, 0.0, BEND_MAX) + 0.0


def degToRad(degrees):
    # port of THREE.MathUtils.degToRad (three/src/math/MathUtils.js r160): degrees * DEG2RAD
    return degrees * DEG2RAD


def _num(p, k):
    """`p.k` as a JS expression reads it in arithmetic: a missing key is undefined (NaN), null is 0"""
    if k not in p:
        return NAN
    v = p[k]
    return 0 if v is None else v


# port of BUILTIN_PROFILES (hair-modeler.clean.html:9580): profile points in [-1, 1]²: x — across the lock, y — outwards
# from the model's vertical axis
BUILTIN_PROFILES = [
    ['Quad', [[-1, -0.35], [1, -0.35], [1, 0.35], [-1, 0.35]]],
    ['Trapezoid', [[-1, -0.35], [1, -0.35], [0.55, 0.35], [-0.55, 0.35]]],
    ['Triangle', [[-1, -0.35], [1, -0.35], [0, 0.5]]],
    ['Circle', [[math.cos(k * math.pi / 4 - math.pi / 2), math.sin(k * math.pi / 4 - math.pi / 2)] for k in range(8)]],
    ['Half circle', [[math.cos(k * math.pi / 5), math.sin(k * math.pi / 5) * 0.8 - 0.35] for k in range(6)]],
    ['Diamond', [[-1, 0], [0, -0.35], [1, 0], [0, 0.35]]],
]


def builtinProfile(name):
    """the built-in part of profileByName (9589): a copy of the preset's points, or None (the user's profiles live in
    the add-on preferences, step 4.6)"""
    b = next((q for q in BUILTIN_PROFILES if q[0] == name), None)
    return [list(q) for q in b[1]] if b is not None else None


# ======================= radius, rotation and frames along the curve (6371-6400) =======================
# radius and rotation: start → middle → end, smooth in between; with the tip collapsing, the last `tipLen` share
# of the length narrows to a point

def ease(s):
    # port of ease (6373): s * s * (3 - 2 * s)
    return s * s * (3 - 2 * s)


def tri(a, b, c, t):
    # port of tri (6374)
    return a + (b - a) * ease(t * 2) if t < 0.5 else b + (c - b) * ease(t * 2 - 1)


def tubeRadius(p, t):
    # port of tubeRadius (hair-modeler.clean.html:9598)
    r = tri(_num(p, 'r0'), _num(p, 'r1'), _num(p, 'r2'), t)
    L = clamp(nullish(p.get('tipLen'), 0.25), 0.01, 1)
    if truthy(p.get('collapse')) and t > 1 - L:
        u = (1 - t) / L
        r *= u * (2 - u)
    return NAN if r != r else r if r > 0 else 0.0                   # Math.max(r, 0): +0 beats -0


@dataclass(eq=False, slots=True)
class Frame:
    """one frame of framesAlong: { p, T, N, B }"""
    p: Vec3
    T: Vec3
    N: Vec3
    B: Vec3


def _perp(v, t):
    # perp (6387): v.clone().addScaledVector(t, -v.dot(t))
    return v.clone().addScaledVector(t, -v.dot(t))


def framesAlong(P, pts):
    """port of framesAlong (hair-modeler.clean.html:9607): frames along the polyline `pts`. The start normal points
    outwards from the model's vertical axis (through S.center: P.S.center), up if the curve runs along that direction;
    then it is carried along the curve without twisting (parallel transport: THREE.Quaternion.setFromUnitVectors of
    one tangent to the next). B = N × T."""
    NR = len(pts)
    T = []
    for i in range(NR):
        t = pts[min(i + 1, NR - 1)].clone().sub(pts[max(i - 1, 0)])
        T.append(t.normalize() if t.lengthSq() > 1e-20 else V3(0.0, -1.0, 0.0))
    ctr = P.S.center
    h = V3(pts[0].x - ctr.x, 0.0, pts[0].z - ctr.z)
    N = _perp(h, T[0])
    if h.lengthSq() < 1e-12 or N.lengthSq() < 0.09 * h.lengthSq():
        N = _perp(V3(0.0, 1.0, 0.0), T[0])
    if N.lengthSq() < 1e-12:
        N = _perp(V3(1.0, 0.0, 0.0), T[0])
    N.normalize()
    out = []
    for i, p in enumerate(pts):
        if i:
            applyQuaternion(N, Quat().setFromUnitVectors(T[i - 1], T[i]))
            N = _perp(N, T[i])
            if N.lengthSq() < 1e-12:
                N = _perp(V3(0.0, 1.0, 0.0), T[i])
            N.normalize()
        out.append(Frame(p, T[i], N.clone(), V3().crossVectors(N, T[i]).normalize()))
    return out


def sweepFrames(P, c, NR):
    # port of sweepFrames (9606): the frames of NR points evenly along the curve's samples
    return framesAlong(P, resample([s.p for s in c.samples], NR))


# ======================= the three profiles (6400-6416) =======================
# The profile modifier has three profiles — start, middle, end (it.profs; older saves and new modifiers: one, it.profile,
# for all three). They always have the same number of points; along the lock each point goes from one profile to the
# next like the radius does (tri). Points glued in a profile (at the same place) are one there: where they come apart
# along the lock, the lock forks (Convert makes a Y of the edge curves there).

def _profsOk(it):
    return it.profs is not None and len(it.profs) == 3 and all(len(Q) == len(it.profs[0]) for Q in it.profs)


def tubeProfs(it):
    # port of tubeProfs (9629)
    return it.profs if _profsOk(it) else [it.profile, it.profile, it.profile]


def profAt(it, t):
    # port of profAt (hair-modeler.clean.html:9630): the profile at t (0 root … 1 tip)
    A, B, C = tubeProfs(it)
    return [[tri(q[0], B[j][0], C[j][0], t), tri(q[1], B[j][1], C[j][1], t)] for j, q in enumerate(A)]


def ownProfs(it):
    # port of ownProfs (9635): the three profiles as their own arrays, ready to edit (it.profile stays the start one)
    if not _profsOk(it):
        it.profs = [[list(q) for q in it.profile] for _k in range(3)]
    it.profile = it.profs[0]
    return it.profs


# ======================= rings (6417) and the Extra modifiers (6430-6600) =======================
# Extra modifiers (item type 'xmod', kind mask / thick / twist / noise / curl) hang on a profile modifier (x.tube).
# Extras painted along the lock with the weight brush: Mask 0…1; Thickness and Twist −1…1 (x.mask, MASK_N weights).

XKIND = {'mask': ['Mask', '◐'], 'thick': ['Thickness', '⬤'], 'twist': ['Twist', '⟳'], 'noise': ['Noise', '≋'],
         'curl': ['Curls', '➰'], 'xform': ['Transform', '✥']}      # (6432)
PAINTED = ['mask', 'thick', 'twist']                                # (6434)
MASK_BRUSH = {'strength': 1, 'intensity': 0, 'twist': 0.5, 'mode': 'add'}   # S.maskBrush's settings (6578): twist −1 ↺ … +1 ↻
# the sign that makes a positive twist clockwise seen from the root along the lock (tubeRings turns the profile from N
# towards B — anticlockwise seen that way) (6581)
TWIST_CW = -1


def SIGNED(k):
    # (6434): Thickness and Twist are painted −1…1
    return k == 'thick' or k == 'twist'


def extrasOf(P, t):
    # port of extrasOf (9657): the Extra modifiers hanging on the profile modifier t (xmods() order)
    return [x for x in P.of_type('xmod') if x.tube == t.id]


def activeExtras(P, t):
    # port of activeExtras (9658)
    return [x for x in extrasOf(P, t) if x.visible is not False]


SIGNED_KEYS = ('d0', 'd1', 'd2', 'd3', 'sy', 'deg')


def mirroredExtra(kind, p) -> dict:
    # fork.35: the mirrored curve's frame is the reflection of N and the reversed reflection of B: every angle from N
    # towards B turns the other way.
    q = p.copy()

    def flip(key, default=0, keep_zero=False):
        raw = p.get(key)
        if raw is None:
            if default:
                q[key] = -default
            return
        if raw == 0:
            q[key] = (0.0 if math.copysign(1, raw) < 0 else -0.0) if keep_zero else abs(raw)
        else:
            q[key] = -raw

    if kind == 'twist':
        flip('deg', 180)
    elif kind == 'noise':
        for k in range(3):
            flip('rot' + str(k))
        flip('sy', 1, keep_zero=True)
    elif kind == 'curl':
        flip('phase'); flip('spin')
        for k in range(4):
            flip('d' + str(k), 1, keep_zero=True)
    return q


def curlHand(p):
    # fork.35: zero quarters take their direction from the rest of the curl.
    return -1 if any(math.copysign(1, nullish(p.get('d' + str(k)), 1)) < 0 for k in range(4)) else 1


def signedLike(p, key, v):
    # fork.35: a slider edits the size of a value and keeps its direction (d0..d3 turns, sy, deg); a zero quarter
    # takes the curl's handedness (curlHand).
    cur = nullish(p.get(key), 180 if key == 'deg' else 1)
    neg = curlHand(p) < 0 if cur == 0 and key in ('d0', 'd1', 'd2', 'd3') else math.copysign(1, cur) < 0
    if neg:
        return -0.0 if v == 0 else -abs(v)
    return v


def curlTurns(x):
    # port of curlTurns (9659): turns over the lock (one value per quarter)
    s = 0
    for k in range(4):
        s = s + nullish(x.p.get('d' + str(k)), 1)
    return abs(s)   # fork.35: sampling is independent of handedness


def curlTwist(p):
    """fork.32: the share of the coil's turn and where to start adding it."""
    amount = nullish(p.get('followAmt'), 1) if truthy(p.get('follow')) else 0
    start = js_or(p.get('followFrom'), 0)
    if not isinstance(amount, (int, float)) or (type(amount) is not int and not math.isfinite(amount)):
        amount = 1
    if not isinstance(start, (int, float)) or (type(start) is not int and not math.isfinite(start)):
        start = 0
    return clamp(amount, 0, 1), clamp(start, 0, 1)


def withCurlTwist(p, v) -> dict:
    # fork.32: the two ends still fit in the original switch alone.
    out = {**p, 'follow': v > 0}
    if 0 < v < 1:
        out['followAmt'] = v
    else:
        out.pop('followAmt', None)
    return out


def withCurlStart(p, v) -> dict:
    # fork.32
    out = dict(p)
    if v:
        out['followFrom'] = v
    else:
        out.pop('followFrom', None)
    return out


def extraRings(it, ex, NR):
    # port of extraRings (hair-modeler.clean.html:9660): more rings when the lock curls or waves a lot
    n = NR
    for x in ex:
        if x.kind == 'curl':
            n = js_max(n, curlTurns(x) * 24 + 24)
        if x.kind == 'noise':
            n = js_max(n, js_or(x.p.get('freq'), 1) * 16 + 24)
    return js_min(js_round(n), 900)


def _mv(m, i):
    """m[i] as JS arithmetic reads it: undefined (out of range) is NaN, null is 0"""
    if 0 <= i < len(m):
        v = m[i]
        return 0 if v is None else v
    return NAN


def maskAt(m, t):
    # port of maskAt (9665): the painted weight at t (0 root … 1 tip), linear between the MASK_N weights
    if m is None:                                                   # (!m: an empty array is truthy in JS)
        return 0
    x = clamp(t, 0, 1) * (len(m) - 1)
    if x != x:                                                      # (a NaN place: Math.floor and Math.min give NaN, m[NaN] is undefined)
        return NAN
    i = min(math.floor(x), len(m) - 2)
    a = _mv(m, i)
    return a + (_mv(m, i + 1) - a) * (x - i)


def onlyList(P, m):
    # port of onlyList (9667): the extras a mask is limited to ("Affects only"; older saves keep one id)
    if getattr(m, 'only_', None) is not None:                       # fork.40: resolved list passed into the plan's copy
        return m.only_
    o = m.p.get('only')
    ids = o if isinstance(o, list) else [o] if o is not None else []
    return [i for i in ids if i in P.items]


def extraWeight(P, x, t, ex):
    """port of extraWeight (hair-modeler.clean.html:9669): how much of extra x works at t — every mask of the same
    modifier that applies to x lowers it (100% mask → nothing)"""
    w = 1
    for m in ex:
        if m.kind != 'mask' or m is x:
            continue
        only = onlyList(P, m)
        applies = not only or ((x.id not in only) if truthy(m.p.get('ignore')) else (x.id in only))
        if applies:
            w *= 1 - maskAt(m.mask, t)
    return w


def four(x, key, t):
    """port of four (9681): a smooth value through 4 control values at the root (k = 0), 1/3, 2/3 and the tip (k = 3)
    of the lock; the coil radius 'r' falls back to the single radius of older saves"""
    p = x.p

    def v(k):
        k = 0 if k < 0 else 3 if k > 3 else k                       # clamp(k, 0, 3) (k is an integer here)
        val = p.get(key + str(k))
        if val is None:                                             # (??)
            return js_or(p.get('radius'), 0) if key == 'r' else 1
        return val
    u = clamp(t, 0, 1) * 3; k = min(math.floor(u), 2); s = ease(u - k)
    vk = v(k)
    return vk + (v(k + 1) - vk) * s


def rootIn(t):
    # port of rootIn (9685): the root stays where it is
    return ease(clamp(t / 0.08, 0, 1))


def _gt0(v):
    """`v > 0` with a value of the file (undefined and null are not)"""
    return v is not None and v > 0


def applyExtras(P, it, ex, F, ev=None, thin=True):
    """port of applyExtras (hair-modeler.clean.html:9686): the Extra modifiers on the frames F of the source curve —
    Noise and Curls displace the centre line (Mask limits them), Curls, Thickness and Twist scale / turn the profile.
    Returns (the frames along the displaced line, twist[i] in radians, thick[i] the radius factor)."""
    # fork.32: keep the original arithmetic when the whole profile follows (or none of it does).
    if ev is None:
        ev = TA.evaluator(P.items.get(it.src), it.p)
    has_share = ev is not None and ev.shares
    n = len(F)
    off = [V3() for _f in F]; twist = [0] * n; thick = [1] * n
    for x in ex:
        if x.kind == 'noise':
            p = x.p
            seed = nullish(p.get('seed'), 1) * 12.9898
            # ph(k) (a pure function of k): the JS `%` keeps the dividend's sign, as math.fmod (exact) does
            ph = [math.fmod(js_sin(seed * (k + 1) * 78.233) * 43758.5453, 2 * math.pi) for k in range(4)]
            amp = js_or(p.get('amp'), 0)
            for i in range(n):
                t = i / (n - 1); w = extraWeight(P, x, t, ex) * rootIn(t) * amp
                if not w or w != w:                                 # (!w: 0, -0, NaN)
                    continue
                a = degToRad(tri(js_or(p.get('rot0'), 0), js_or(p.get('rot1'), 0), js_or(p.get('rot2'), 0), t)); f = F[i]
                ca = js_cos(a); sa = js_sin(a)
                U = f.N.clone().multiplyScalar(ca).addScaledVector(f.B, sa)
                Vv = f.B.clone().multiplyScalar(ca).addScaledVector(f.N, -sa)
                q = 2 * math.pi * js_or(p.get('freq'), 1) * t
                # Pure sine (p.pure 0…1): from the irregular mix of waves to one clean sine (the second direction a
                # quarter turn behind — a clean spiral when both spreads are on)
                k1 = clamp(js_or(p.get('pure'), 0), 0, 1)
                sq = js_sin(q + ph[0])
                s1 = (0.75 * sq + 0.25 * js_sin(2.13 * q + ph[1])) * (1 - k1) + sq * k1
                s2 = (0.75 * js_sin(1.07 * q + ph[2]) + 0.25 * js_sin(2.71 * q + ph[3])) * (1 - k1) + js_cos(q + ph[0]) * k1
                off[i].addScaledVector(U, w * nullish(p.get('sx'), 1) * s1)
                if not truthy(p.get('plane')):
                    off[i].addScaledVector(Vv, w * nullish(p.get('sy'), 1) * s2)
        if x.kind == 'curl':
            p = x.p; th = degToRad(js_or(p.get('phase'), 0))
            # anti-clipping 1 ("Smooth the path"): the spiral winds around a smoothed path — on tight bends of a curved
            # lock the coils no longer cut into each other (the root stays in place)
            G = F
            sm = clamp(js_or(p.get('smooth'), 0), 0, 1)
            if sm > 0:
                Q = [f.p.clone() for f in F]; h = max(1, js_round(sm * n * 0.12))
                for _pass in range(3):
                    pre = [V3()]
                    for q in Q:
                        pre.append(pre[len(pre) - 1].clone().add(q))
                    Q = [pre[min(n - 1, i + h) + 1].clone().sub(pre[max(0, i - h)]).divideScalar(min(n - 1, i + h) - max(0, i - h) + 1) for i in range(n)]
                G = framesAlong(P, [F[i].p.clone().lerp(q, rootIn(i / (n - 1))) for i, q in enumerate(Q)])
            # anti-clipping 2 ("Shrink on bends"): where the path bends tighter than ~3 coil radii, the radius smoothly
            # goes down
            shr = clamp(js_or(p.get('shrink'), 0), 0, 1); fac = [1] * n
            if shr > 0:
                k = max(1, js_round(n * 0.02))
                for i in range(n):
                    a = max(0, i - k); b = min(n - 1, i + k); ang = math.acos(clamp(G[a].T.dot(G[b].T), -1, 1))
                    rho = G[a].p.distanceTo(G[b].p) / js_max(ang, 1e-6); R0 = js_max(four(x, 'r', i / (n - 1)), 1e-9)
                    fac[i] = 1 - shr * (1 - clamp((rho - 0.3 * R0) / (R0 * 2.7), 0.05, 1))   # the inner side of a bend is crowded long before rho < R
                pre = [0]; h2 = 3 * k                               # a smooth change, no steps
                for v in fac:
                    pre.append(pre[len(pre) - 1] + v)
                for i in range(n):
                    a = max(0, i - h2); b = min(n - 1, i + h2); fac[i] = (pre[b + 1] - pre[a]) / (b - a + 1)
            # fork.32: weight the growth, not the angle. A falling share would unwind the earlier turns
            # (24 degrees per ring on a coil turning only 6).
            amount, start = curlTwist(p); follow = amount == 1
            direct = amount in (0, 1) and start == 0 and not has_share
            spin = degToRad(js_or(p.get('spin'), 0)); tk = nullish(p.get('thick'), 1)

            if not direct:
                tw = th * (amount * ev(0)[2] if has_share else amount)
            for i in range(n):
                t = i / (n - 1); w = extraWeight(P, x, t, ex)
                if i:
                    dth = 2 * math.pi * four(x, 'd', t) * 4 / (n - 1) * w   # dN turns per quarter of the lock
                    th += dth
                    if not direct:
                        t0 = (i - 1) / (n - 1); lo = max(t0, start)
                        if lo < t:
                            if has_share:
                                span = ev.integral(lo, t)
                                # fork.32: a full turn increment stays bit-identical to direct despite Simpson roundoff.
                                full = amount == 1 and lo == t0 and abs(span - (t - t0)) <= math.ulp(t - t0)
                                tw += dth if full else dth * amount * span / (t - t0)
                            else:
                                tw += dth * (t - lo) / (t - t0) * amount
                f = G[i]; R = four(x, 'r', t) * fac[i] * w * rootIn(t)
                if G is not F:
                    off[i].addScaledVector(G[i].p.clone().sub(F[i].p), w)
                off[i].addScaledVector(f.N, R * js_cos(th)).addScaledVector(f.B, R * js_sin(th))
                if direct:
                    twist[i] += (th if follow else 0) + spin * w
                else:
                    twist[i] += tw + spin * w
                thick[i] *= 1 + (tk - 1) * w
        if x.kind == 'thick' and x.mask is not None:                # painted weights: −1 thinner (to a point) … +1 twice as thick
            for i in range(n):
                t = i / (n - 1); thick[i] *= js_max(0.02, 1 + maskAt(x.mask, t) * extraWeight(P, x, t, ex))
        if x.kind == 'twist' and x.mask is not None:                # painted weights: +1 — the profile turned clockwise by the
            a = degToRad(nullish(x.p.get('deg'), 180)) * TWIST_CW   # angle (seen from the root along the lock), −1 — anticlockwise
            for i in range(n):
                t = i / (n - 1); twist[i] += a * maskAt(x.mask, t) * extraWeight(P, x, t, ex)
    Q = [f.p.clone().add(off[i]) for i, f in enumerate(F)]
    if thin:                                                       # fork.36: defer crowding until after the strand edit
        _thin(P, it, ex, Q, thick)
    return framesAlong(P, Q), twist, thick


def _thin(P, it, ex, Q, thick):
    for x in ex:
        if x.kind == 'curl' and _gt0(x.p.get('thin')):
            thinCrowded(P, it, x, Q, thick, ex)


def thinCrowded(P, it, x, Q, thick, ex):
    """port of thinCrowded (hair-modeler.clean.html:9755). Anti-clipping 3 ("Thin where crowded"): where other parts of
    the lock come closer than its thickness (neighbouring coils, tight bends), the cross-section gets thinner so the
    surfaces just touch. Only the thickness changes (thick, in place) — the path and the frames stay, so the lock
    doesn't turn (unlike Shrink on bends, which moves the path).

    O(n²) in the rings (n up to 900; step 2 from 800). Bit for bit faster (docs/fase-4-desempenho.md, 4.7): r(i) —
    tubeRadius × thick, which the loop never changes — is computed once per ring instead of once per pair, the
    positions are read as scalars and the distance (Vector3.distanceTo: sqrt(dx*dx + dy*dy + dz*dz), dx = Pi - Pj) is
    written out; Math.max / Math.min keep their NaN as the original's."""
    n = len(Q); L = [0]
    for i in range(1, n):
        L.append(L[i - 1] + Q[i].distanceTo(Q[i - 1]))
    p = it.p; R = [tubeRadius(p, i / (n - 1)) * thick[i] for i in range(n)]
    ev = TA.evaluator(P.items.get(it.src), p)                       # fork.32: test the actual radii for crowding
    if ev is not None:
        for i in range(n):
            R[i] *= ev(i / (n - 1))[0]
    step = max(1, n // 400); f = [1] * n; k = clamp(x.p.get('thin'), 0, 1)
    X = [q.x for q in Q]; Y = [q.y for q in Q]; Z = [q.z for q in Q]
    js = range(0, n, step)
    for i in range(n):
        ri = R[i]
        if not (ri > 0):
            continue
        room = INF; Li = L[i]; xi = X[i]; yi = Y[i]; zi = Z[i]
        for j in js:
            rj = R[j]
            if abs(L[j] - Li) < 3 * (ri if ri >= rj else rj):     # the lock's own neighbourhood (Math.max(ri, rj): rj NaN → NaN)
                continue
            dx = xi - X[j]; dy = yi - Y[j]; dz = zi - Z[j]
            s = ri + rj
            v = math.sqrt(dx * dx + dy * dy + dz * dz) * ri / (s if s >= 1e-12 or s != s else 1e-12)   # the gap shared in proportion
            if v != v:
                room = NAN                                          # (Math.min: NaN sticks)
            elif v < room:
                room = v
        if room < ri:
            g = room / ri
            f[i] = 1 - k * (1 - (g if g >= 0.1 else 0.1)) * extraWeight(P, x, i / (n - 1), ex)
    h = max(1, js_round(n * 0.015)); pre = [0]                      # smooth, no steps
    for v in f:
        pre.append(pre[len(pre) - 1] + v)
    for i in range(n):
        a = max(0, i - h); b = min(n - 1, i + h); thick[i] *= js_min(f[i], (pre[b + 1] - pre[a]) / (b - a + 1))


MEMO_EXTRAS = [True]                                                # (tools/sim_c47_shots.py times the profile editor with it off and on)


def _extrasKey(P, it, c, ex):
    import json
    # fork.32: tilt never changes the frames. Only crowding reads size, only a following curl reads share.
    # fork.40: bend never changes applyExtras (NR is already part of the memo slot).
    p = {k: v for k, v in it.p.items() if k not in (TA.KEY, SUB.KEY, 'bend', 'bendShare')}
    sizes = shares = None
    if TA.KEY in it.p:
        thin = any(x.kind == 'curl' and _gt0(x.p.get('thin')) for x in ex)
        follow = any(x.kind == 'curl' and curlTwist(x.p)[0] > 0 for x in ex)
        known = TA.knots(c, it.p) if thin or follow else None
        if known:
            closed, rows_s, _, rows_f = known
            if thin and rows_s:
                sizes = closed, rows_s
            if follow and rows_f:
                shares = closed, rows_f
    # fork.36: deleting a hidden extra can change a mask without changing the mask's settings.
    return (json.dumps(p, sort_keys=True, default=str), sizes, shares, P.S.center.x, P.S.center.y, P.S.center.z, P.S.scale,
            tuple((x.id, x.kind, json.dumps(x.p, sort_keys=True, default=str), tuple(x.mask) if x.mask is not None else None) for x in ex),
            tuple(tuple(onlyList(P, m)) for m in ex if m.kind == 'mask'))


def _extras_frames(P, it, c, ex, NR, ev=None, thin=True):
    """sweepFrames + applyExtras of tubeRings, kept per modifier and ring count while everything they read stays the
    same (ours, lot 4.7b: the profile editor's drag rebuilt them on every move — ~150 ms with curls — though a profile
    reads neither): the curve's samples (the list itself), the modifier's settings, every active extra's kind,
    settings, weights and eye, the scene's centre and scale. The same objects come back; tubeRings only reads them."""
    key = _extrasKey(P, it, c, ex)
    slot = (it.id, NR) if thin else (it.id, NR, 'base')
    memo = P._memo.setdefault('extras_frames', {})
    e = memo.get(slot)
    if MEMO_EXTRAS[0] and e is not None and e[0] is c.samples and e[1] == key:
        return e[2]
    F = sweepFrames(P, c, extraRings(it, ex, NR))
    out = applyExtras(P, it, ex, F, ev, thin)
    memo[slot] = (c.samples, key, out)
    if len(memo) > 64:
        memo.pop(next(iter(memo)))
    return out


# fork.36: strand offsets use the display's source axes even when Convert samples more rings.
def editFrames(P, it, c):
    count = extraRings(it, activeExtras(P, it), TUBE_NR)
    ctr = P.S.center; center = (ctr.x, ctr.y, ctr.z)
    memo = P._memo.setdefault('edit_frames', {})
    e = memo.get(it.id)
    if e is not None and e[0] is c.samples and e[1:3] == (count, center):
        return e[3]
    F = sweepFrames(P, c, count)
    memo[it.id] = (c.samples, count, center, F)
    if len(memo) > 64:
        memo.pop(next(iter(memo)))
    return F


def _interval(F, t):
    last = len(F) - 1; z = clamp(t, 0, 1) * last
    j = round(z)
    if t == j / last:                                              # (i / last) * last can miss i by one ulp
        return j, 0.0
    i = math.floor(z)
    return i, z - i


def _frameAt(F, t):
    i, u = _interval(F, t); f = F[i]
    if not u:
        return f.p, f.N, f.B, f.T
    g = F[i + 1]; p = f.p.clone().lerp(g.p, u)
    T = f.T.clone().lerp(g.T, u); length2 = T.lengthSq()
    N = _perp(f.N.clone().lerp(g.N, u), T.normalize())
    if min(length2, N.lengthSq()) < 1e-20:
        near = f if u < 0.5 else g
        return p, near.N, near.B, near.T
    N.normalize()
    return p, N, V3().crossVectors(N, T).normalize(), T


def _offset(p, axes, d):
    N, B, T = axes
    return p.clone().addScaledVector(N, d[0]).addScaledVector(B, d[1]).addScaledVector(T, d[2])


def _baseFrames(P, it, c, ex, NR, ev):
    if ex:
        return _extras_frames(P, it, c, ex, NR, ev, thin=False)
    return sweepFrames(P, c, NR), None, None


def _movedFrames(P, it, c, ex, NR, ev):
    memo = P._memo.setdefault('sub_frames', {})
    key = (_extrasKey(P, it, c, ex), SUB.key(it.p))
    e = memo.get((it.id, NR))
    if MEMO_EXTRAS[0] and e is not None and e[0] is c.samples and e[1] == key:
        return e[2]
    F0, twist, thick = _baseFrames(P, it, c, ex, NR, ev)
    closed = TA._loops(c.closed, c.anchors)
    field = SUB.field(it.p, closed)
    E = editFrames(P, it, c); last = len(F0) - 1
    Q = []
    for i, f in enumerate(F0):
        t = i / last; d = field(t)
        Q.append(f.p if d == (0, 0, 0) else _offset(f.p, _frameAt(E, t)[1:], d))

    # Turn each original frame locally. Transport along the edited line would twist every later section.
    # The offset field has zero value and zero slope at the root (and at the seam of a closed curve).
    F = []
    for i, f in enumerate(F0):
        a = max(i - 1, 0); b = min(i + 1, last)
        if i == 0 or (closed and i == last) or (Q[a] is F0[a].p and Q[i] is f.p and Q[b] is F0[b].p):
            F.append(f)
            continue
        T = Q[b].clone().sub(Q[a])
        T = T.normalize() if T.lengthSq() > 1e-20 else f.T
        src = F[-1] if i and f.T.dot(T) < -0.98 else f
        N = applyQuaternion(src.N.clone(), Quat().setFromUnitVectors(src.T, T))
        N = _perp(N, T).normalize()
        F.append(Frame(Q[i], T, N, V3().crossVectors(N, T).normalize()))
    if thick is not None:
        thick = list(thick)                                        # Thin writes in place, the base is shared
        _thin(P, it, ex, Q, thick)
    out = F, twist, thick
    memo[(it.id, NR)] = (c.samples, key, out)
    if len(memo) > 64:
        memo.pop(next(iter(memo)))
    return out


def _frames(P, it, c, NR, ev):
    ex = activeExtras(P, it)
    if SUB.moved(it.p):
        return _movedFrames(P, it, c, ex, NR, ev)
    if ex:
        return _extras_frames(P, it, c, ex, NR, ev)
    return sweepFrames(P, c, NR), None, None


@dataclass
class Strand:
    line: list
    share: list
    at: dict
    base: dict
    frame: dict


def strand(P, it, c):
    """Display line with exact anchor places, including the handles of a disabled strand."""
    if c is None or len(c.samples) < 2 or c.arc is None:
        return None
    ex = activeExtras(P, it); R = SUB.rows(it.p); enabled = SUB.on(it.p)
    key = (_extrasKey(P, it, c, ex), R, enabled)
    memo = P._memo.setdefault('strand', {})
    e = memo.get(it.id)
    if MEMO_EXTRAS[0] and e is not None and e[0] is c.samples and e[1] == key:
        return e[2]
    ev = TA.evaluator(c, it.p)
    F = _frames(P, it, c, TUBE_NR, ev)[0]
    last = len(F) - 1
    points = {i / last: f.p for i, f in enumerate(F)}
    at = {}; base = {}; frame = {}
    if R:
        F0 = _baseFrames(P, it, c, ex, TUBE_NR, ev)[0] if SUB.moved(it.p) else F
        E = editFrames(P, it, c); closed = TA._loops(c.closed, c.anchors)
        for aid, t, n, b, u in R:
            i, w = _interval(F0, t)
            p = F0[i].p
            if w:
                p = p.clone().lerp(F0[i + 1].p, w)
            base[aid] = p
            frame[aid] = _frameAt(E, t)[1:]
            if enabled and not (closed and t == 1) and (n or b or u):
                p = _offset(p, frame[aid], (n, b, u))
            at[aid] = points.setdefault(t, p)
    share = sorted(points)
    out = Strand([points[t] for t in share], share, at, base, frame)
    memo[it.id] = (c.samples, key, out)
    if len(memo) > 64:
        memo.pop(next(iter(memo)))
    return out


def strandShare(P, it, c, point):
    s = strand(P, it, c)
    if s is None:
        return 0.0
    best = (INF, 0.0)
    for i in range(len(s.line) - 1):
        a, b = s.line[i], s.line[i + 1]
        ab = V3().subVectors(b, a); l2 = ab.dot(ab)
        u = clamp(V3().subVectors(point, a).dot(ab) / l2, 0, 1) if l2 > 0 else 0
        d = a.clone().lerp(b, u).distanceToSquared(point)
        if d < best[0]:
            best = (d, s.share[i] + (s.share[i + 1] - s.share[i]) * u)
    return best[1]


def tubeRings(P, it, c, NR):
    """port of tubeRings (hair-modeler.clean.html:9639): rings[i][j] — profile point j on ring i (NR rings evenly along
    the arc length), as Vec3. With Extra modifiers (Noise, Curls; Mask limits them) the centre line is displaced and the
    profile twisted / scaled first; the profile is then carried along the displaced line. More rings are used when the
    lock curls or waves a lot (extraRings). it.cl keeps the (displaced) centre line — the mask brush paints along it."""
    return _rings(P, it, c, NR, None)                               # fork.32


def ringsAt(P, it, c, ts, NR=TUBE_NR):
    """fork.32: sample the profile at the requested arc fractions without replacing the brush's centre line."""
    return _rings(P, it, c, NR, ts)


def _rings(P, it, c, NR, ts):
    p = it.p
    ev = TA.evaluator(c, p)                                        # fork.32
    F, twist, thick = _frames(P, it, c, NR, ev)                     # fork.36
    rot0 = _num(p, 'rot0'); rot1 = _num(p, 'rot1'); rot2 = _num(p, 'rot2')

    def ring(t, center, N, B, turn, size):
        r = tubeRadius(p, t) * size
        a = degToRad(tri(rot0, rot1, rot2, t)) + turn
        if ev is not None:                                         # fork.32
            s, d, _ = ev(t)
            r *= s; a += degToRad(d)
        ca = js_cos(a); sa = js_sin(a)
        n = N.clone().multiplyScalar(ca).addScaledVector(B, sa)
        b = B.clone().multiplyScalar(ca).addScaledVector(N, -sa)
        return [center.clone().addScaledVector(b, x * r).addScaledVector(n, y * r) for x, y in profAt(it, t)]

    last = len(F) - 1
    if ts is None:
        it.cl = [f.p for f in F]
        return [ring(i / last, f.p, f.N, f.B, twist[i] if twist is not None else 0, thick[i] if thick is not None else 1)
                for i, f in enumerate(F)]
    # Interpolate the frame, never the rotated corners (a whole turn can fit between frames).
    # fork.36: for a moved strand, evaluate the offset field directly at t instead of lerping moved rings.
    field = SUB.field(p, TA._loops(c.closed, c.anchors))
    if field is not None:
        F0 = _baseFrames(P, it, c, activeExtras(P, it), NR, ev)[0]
        E = editFrames(P, it, c)
    out = []
    for t in ts:
        t = clamp(t, 0, 1); z = t * last
        i = math.floor(z); u = z - i; f = F[i]
        center, N, B = f.p, f.N, f.B
        turn = twist[i] if twist is not None else 0
        size = thick[i] if thick is not None else 1
        if u:
            g = F[i + 1]
            if field is not None:
                center = F0[i].p.clone().lerp(F0[i + 1].p, u)
                d = field(t)
                if d != (0, 0, 0):
                    center = _offset(center, _frameAt(E, t)[1:], d)
            else:
                center = center.clone().lerp(g.p, u)
            N = N.clone().lerp(g.N, u).normalize()
            B = _perp(B.clone().lerp(g.B, u), N)
            if N.lengthSq() < 1e-20 or B.lengthSq() < 1e-20:        # opposite frames at a fold
                near = f if u < 0.5 else g
                N, B = near.N, near.B
            else:
                B.normalize()
            if twist is not None:
                turn += (twist[i + 1] - turn) * u
                size += (thick[i + 1] - size) * u
        out.append(ring(t, center, N, B, turn, size))
    return out


# ======================= adding extras (6549-6573) and their panel (7039) =======================

def newExtra(P, t, kind):
    """port of newExtra (hair-modeler.clean.html:9771): a new extra of `kind` on the modifier t, with the defaults
    around the modifier's radius; named "<Kind> N (<curve>)" and placed after the modifier and its other extras. Marks
    the modifier dirty. Reads autoTubeRadius when the modifier has no rRef (the caller rebuilds dirty curves first)."""
    r = t.p.get('rRef')                                             # (t.p.rRef || autoTubeRadius(c) || S.scale * 0.01)
    if not truthy(r):
        r = autoTubeRadius(P, P.items.get(t.src))
        if not truthy(r):
            r = P.S.scale * 0.01
    if kind == 'mask':
        p = {'only': None, 'ignore': False}
    elif kind == 'thick':
        p = {}
    elif kind == 'twist':
        p = {'deg': 180}
    elif kind == 'noise':
        p = {'amp': r, 'freq': 3, 'sx': 1, 'sy': 1, 'plane': False, 'rot0': 0, 'rot1': 0, 'rot2': 0, 'seed': 1, 'ampRef': r, 'pure': 0}
    else:
        p = {'r0': r * 1.5, 'r1': r * 1.5, 'r2': r * 1.5, 'r3': r * 1.5, 'radRef': r, 'd0': 1.5, 'd1': 1.5, 'd2': 1.5, 'd3': 1.5,
             'thick': 1, 'spin': 0, 'follow': False, 'phase': 0, 'smooth': 0, 'shrink': 0}
    x = addItem(P, 'xmod', t.parent, {'tube': t.id, 'kind': kind, 'p': p, 'mask': [0] * MASK_N if kind in PAINTED else None})
    m = re.fullmatch(r'Modifier [0-9]+ \((.*)\)', t.name)           # (t.name.replace(/^Modifier \d+ \((.*)\)$/, '$1'))
    x.name = f'{XKIND[kind][0]} {P.counters["xmod"]} ({m.group(1) if m else t.name})'
    arr = P.childrenOf(x.parent)
    arr.remove(x.id)                                                # (indexOf + splice: its one place, at the end)
    after = [index_of(arr, i) for i in [t.id] + [e.id for e in extrasOf(P, t) if e is not x] if i in arr]
    arr.insert((max(after) if after else len(arr) - 1) + 1, x.id)
    t.dirty = True
    P.gen += 1
    return x


def modTubes(P, sel_ids):
    # port of modTubes (9784): the modifiers Extra works on — selected modifiers, modifiers of selected curves, of
    # selected extras (each once, in selection order)
    out = []
    for iid in sel_ids:
        it = P.items.get(iid)
        t = None
        if it is None:
            pass
        elif it.type == 'tube':
            t = it
        elif it.type == 'xmod':
            t = P.items.get(it.tube)
        elif it.type == 'curve':
            t = next((y for y in P.tubes() if y.src == it.id), None)
        if t is not None and t not in out:
            out.append(t)
    return out


def addExtra(P, sel_ids, kind):
    """port of addExtra (hair-modeler.clean.html:9786), the data part: "+ <kind>" of the Extra tab on the modifiers of
    the selection (modTubes). Returns (the extras made, the toast). The caller then does what the original does after:
    S.maskBrush on with this kind for a painted one (the brush, 4.7b), S.asel = [], S.sel = them, onSelChange (the
    panel of the last one: xmodProps, groups.panelsRendered) and commit — only when something was made.
    Imported meshes (modMeshes / newMeshExtra, 3473-3550: Mask and Thickness on an imported mesh) are not in the port."""
    ts = modTubes(P, sel_ids)
    if not ts:
        return [], ('Select a modifier (or its curve) or an imported mesh first' if kind in ('mask', 'thick')
                    else 'Select a modifier (or its curve) — apply a profile in the Profile tab first')
    made = [newExtra(P, t, kind) for t in ts]
    return made, ('Mask added — paint it with the mask brush (Ctrl — erase, Shift — smooth)' if kind == 'mask'
                  else 'Thickness added — set the intensity, then paint (Ctrl — inverted, Ctrl+Alt — erase, Shift — smooth)' if kind == 'thick'
                  else 'Twist added — paint it: ↻ clockwise, Ctrl — ↺ anticlockwise, Ctrl+Alt — erase, Shift — smooth' if kind == 'twist'
                  else f'{XKIND[kind][0]} added — its settings are in the properties panel')


def xmodProps(P, x):
    """What the extra's properties panel (xmodProps, hair-modeler.clean.html:10389) writes into the model when it renders
    (renderProps of a selected extra: groups.panelsRendered): Twist's angle 180, Noise's Pure sine 0, Curls' four coil
    radii (older saves: one radius) and the anti-clipping sliders 0, where missing. An imported mesh's extra
    (meshXmodProps) is not in the port. Returns True when it wrote."""
    if x.mesh is not None:
        return False
    p = x.p; wrote = False
    if x.kind == 'twist':
        if p.get('deg') is None:
            p['deg'] = 180; wrote = True
    elif x.kind == 'noise':
        if p.get('pure') is None:
            p['pure'] = 0; wrote = True
    elif x.kind == 'curl':
        ref = js_or(js_or(js_or(p.get('radRef'), p.get('radius')), p.get('r0')), P.S.scale * 0.01)
        for k in range(4):
            if p.get('r' + str(k)) is None:                         # older saves: one radius
                p['r' + str(k)] = nullish(p.get('radius'), ref * 1.5); wrote = True
        for k in ('smooth', 'shrink', 'thin'):
            if p.get(k) is None:
                p[k] = 0; wrote = True
    return wrote


def maskOp(P, x, op):
    """the Clear / Fill / Invert buttons of the extra's panel (7089 the Mask's three, 7097 Thickness's Clear, 7106
    Twist's Clear): every weight to 0 / to 1 / 1 - w — Fill and Invert are the Mask's alone (False elsewhere); the
    modifier dirty. The caller commits."""
    if x.mask is None or (op in ('fill', 'invert') and x.kind != 'mask'):
        return False
    if op == 'clear':
        x.mask[:] = [0] * len(x.mask)
    elif op == 'fill':
        x.mask[:] = [1] * len(x.mask)
    elif op == 'invert':
        x.mask[:] = [1 - (0 if v is None else v) for v in x.mask]   # (1 - null is 1: a NaN weight saved as null)
    else:
        raise ValueError(op)
    t = P.items.get(x.tube)
    if t is not None:
        t.dirty = True
    return True


def paintMask(P, sel_ids, m, op, amt, mb, R, hard, screen, shown=None, only=None):
    """port of paintMask (hair-modeler.clean.html:9937), the profile modifiers' part (an imported mesh's weights,
    paintMeshWeights, are not in the port): one dab of the weight brush at m = (x, y) pixels. op: 'paint' | 'invert'
    (thickness / twist with Ctrl) | 'erase' | 'smooth' (core/brush.weightOp); amt: how much the dab adds in Add mode
    (brush.FIRST_DAB on the press, brush.dabAmount on a move); mb the brush (S.maskBrush: kind, strength, intensity,
    twist, mode 'add' | 'abs'); R, hard: S.brushR, S.brushHard in the pixels of `screen(p)` (toScreen: (x, y, z), or
    None behind the camera); shown(t): the modifier's display shows (t.obj.visible; default its eye). The weights
    are painted along the source curve (it stays put while they change the shape); with modifiers selected (modTubes)
    only they are. `only` (ours, the list of the Extras): the ids of the Extras to paint, the others of the kind left
    as they are; None, every one, as the original. Returns whether a weight changed (the modifiers painted are dirty)."""
    kind = mb['kind']; lo = -1 if SIGNED(kind) else 0
    sel = modTubes(P, sel_ids)
    lst = [x for x in P.of_type('xmod') if x.kind == kind and x.visible is not False and x.mask is not None and (only is None or x.id in only)]
    changed = False
    target = 0 if op == 'erase' else mb['strength'] if kind == 'mask' else (-1 if op == 'invert' else 1) * (mb['twist'] if kind == 'twist' else mb['intensity'])
    if shown is None:
        from .edit import isVisible
        shown = lambda t: isVisible(P, t)                           # noqa: E731
    for x in lst:
        if x.mesh is not None:
            continue                                                # (an imported mesh's extra: not in the port)
        t = P.items.get(x.tube)
        c = P.items.get(t.src) if t is not None else None
        if t is None or c is None or c.arc is None or len(c.samples) < 2 or len(t.profile) < 3 or not shown(t):
            continue                                                # (!t.obj: rebuildTube made no display)
        if sel and t not in sel:
            continue                                                # with modifiers selected only they are painted
        W = x.mask; src = list(W); ch = False
        for k in range(MASK_N):
            s = screen(pointOnCurve(c, k / (MASK_N - 1)))
            if s is None or s[2] > 1:
                continue
            d = hypot(s[0] - m[0], s[1] - m[1])
            if d >= R:
                continue
            bw = brushWeight(d, R, hard); old = W[k]; o = 0 if old is None else old
            if op == 'smooth':
                sm = 0; n = 0
                for j in range(k - 3, k + 4):
                    if 0 <= j < MASK_N:
                        sm = sm + (0 if src[j] is None else src[j]); n += 1
                W[k] = o + (sm / n - o) * bw * 0.5
            elif mb['mode'] == 'abs':
                W[k] = o + (target - o) * bw
            elif op == 'erase':
                W[k] = js_max(0, o - bw * amt) if o > 0 else js_min(0, o + bw * amt)
            else:
                W[k] = clamp(o + target * bw * amt, lo, 1)
            if W[k] != old:
                ch = True
        if ch:
            t.dirty = True; changed = True
    return changed


# ======================= the automatic radius and the display (6650-6698) =======================

def autoTubeRadius(P, c):
    """port of autoTubeRadius (hair-modeler.clean.html:9976). Automatic radius: half the typical wall width of the
    locks already in the scene (the median, so a few odd walls don't matter); without walls — 6% of the curve length.
    Always kept between 2% and 20% of the curve length. Reads the samples as they are (the caller rebuilds dirty
    curves first, as the frame loop would have)."""
    length = c.arc[len(c.arc) - 1] if c.arc else polyLen([s.p for s in c.samples])
    ws = []
    for s in P.surfaces():
        A = P.items.get(s.a); B = P.items.get(s.b)
        if A is None or B is None or len(A.samples) < 2 or len(B.samples) < 2:
            continue
        p = A.samples[len(A.samples) >> 1].p
        d = INF
        for q in B.samples:
            x = q.p.distanceToSquared(p)
            if x != x:
                d = NAN
            elif x < d:                                             # Math.min (NaN sticks: x < NaN is false)
                d = x
        ws.append(math.sqrt(d))
    ws.sort()
    r = ws[len(ws) >> 1] * 0.5 if ws else length * 0.06
    return js_or(clamp(r, length * 0.02, length * 0.2), P.S.scale * 0.01)


def ensureTubeRef(P, it):
    """port of ensureTubeRef (6665): the slider range is built around rRef (the automatic radius), so it sits in the
    middle of the sliders; modifiers made before this existed get the automatic radius once. Returns True when it
    wrote it.p (ours: a model change the next operator saves)."""
    if truthy(it.p.get('rRef')):
        return False
    c = P.items.get(it.src)
    if c is None or len(c.samples) < 2:
        return False
    r = autoTubeRadius(P, c)
    it.p.update({'rRef': r, 'r0': r, 'r1': r, 'r2': r})
    return True


@dataclass(eq=False, kw_only=True)
class TubeMesh:
    """The data of the modifier's display (rebuildTube, 9997) without three.js: `rings` (NR × n Vec3, doubles — the
    original's Float32Array rounds them for the GPU, as a Blender mesh does), `pos` (ring i point j at i * n + j),
    `faces` (the quads a, b, d, e between two rings — the original indexes them as the triangles a b d, a d e), `edges`
    (the lines along the lock, a - e: the light edge lines), `loops` (every ls-th ring, ls = round(NR / 16): the
    dark loop lines) and `colors` (4.7: with painted extras, the colour of every ring — [r, g, b] in three.js's linear
    working space, doubles; the original's Float32Array repeats it on the ring's n points and on the edge lines —, else
    None: the plain modifier colour)."""
    rings: list = field(default_factory=list)
    n: int = 0
    pos: list = field(default_factory=list)
    faces: list = field(default_factory=list)
    edges: list = field(default_factory=list)
    loops: list = field(default_factory=list)
    colors: list | None = None


def bendRingCount(P, it, c) -> int:
    """fork.40: deformation frame count for a Bend Angle modifier (shared by preview wire, colours and Convert); a
    mirrored half takes its partner's (bendDecisions)."""
    if bendOf(it.p) > 0 and c is not None and len(c.samples) >= 2 and c.arc and len(c.anchors) >= 2 and len(it.profile or []) >= 3:
        return bendDecisions(P, it, c)[0]
    return _ownRingCount(P, it, c)


def _ownRingCount(P, it, c) -> int:
    """fork.40: the frame count bendRingCount works out from the modifier's own curve and loop step"""
    step = tubeStep(P, it)
    if not truthy(step) or isinstance(step, bool) or not isinstance(step, (int, float)) or not math.isfinite(step) or step <= 0:
        step = projectStep(P)
    arc_len = c.arc[-1] if c is not None and c.arc else None
    if (arc_len is not None and isinstance(step, (int, float)) and not isinstance(step, bool)
            and math.isfinite(step) and step > 0 and math.isfinite(arc_len)):
        raw = arc_len / (0.1 * step)
        base = int(clamp(bCeil(raw), CONVERT_NR, 640)) if math.isfinite(raw) else CONVERT_NR
    else:
        base = CONVERT_NR
    ex = activeExtras(P, it)
    if ex:
        r = extraRings(it, ex, base)
        if isinstance(r, (int, float)) and not isinstance(r, bool) and math.isfinite(r):
            return max(base, int(r))
    return base


def rebuildTube(P, it, nr=None):
    """port of rebuildTube (hair-modeler.clean.html:9997), the data part: (TubeMesh or None — no display, wrote) where
    `wrote` says ensureTubeRef changed it.p. Clears it.dirty. The painted weights' colours (masks black, thickness
    orange / blue, twist green / pink: 6689-6703) in TubeMesh.colors (tubeColors).
    fork.40: `nr=None` uses bendRingCount when Bend Angle > 0, else TUBE_NR; explicit `nr` overrides."""
    it.dirty = False
    c = P.items.get(it.src)
    if c is None or len(c.samples) < 2 or len(it.profile) < 3:
        return None, False
    wrote = ensureTubeRef(P, it)
    n = len(it.profile)
    if nr is None:
        nr = bendRingCount(P, it, c) if bendOf(it.p) > 0 else TUBE_NR
    rings = tubeRings(P, it, c, nr)
    NR = len(rings)
    m = TubeMesh(rings=rings, n=n, pos=[q for R in rings for q in R])
    for i in range(NR - 1):
        for j in range(n):
            j1 = (j + 1) % n; a = i * n + j; b = i * n + j1; d = (i + 1) * n + j1; e = (i + 1) * n + j
            m.faces.append([a, b, d, e]); m.edges.append((a, e))
    ls = max(1, _js_round_pos(NR / 16))
    for i in range(0, NR, ls):
        for j in range(n):
            m.loops.append((i * n + j, i * n + (j + 1) % n))
    m.colors = tubeColors(P, it, NR)
    return m, wrote


def _srgb_to_linear(c):
    # port of SRGBToLinear (three/src/math/ColorManagement.js r160)
    return c * 0.0773993808 if c < 0.04045 else js_pow(c * 0.9478672986 + 0.0521327014, 2.4)


def _hex_color(h):
    """new THREE.Color(0xRRGGBB) in r160: setHex — the sRGB bytes / 255, then to the linear working space
    (ColorManagement.enabled)"""
    return [_srgb_to_linear((h >> 16 & 255) / 255), _srgb_to_linear((h >> 8 & 255) / 255), _srgb_to_linear((h & 255) / 255)]


def _lerp_color(c, d, a):
    # Color.lerp (r160): r += (color.r - r) * alpha
    c[0] += (d[0] - c[0]) * a; c[1] += (d[1] - c[1]) * a; c[2] += (d[2] - c[2]) * a


def tubeColorsAt(P, it, ts):
    """fork.40: painted-weight colours (as tubeColors) evaluated at arbitrary arc shares ts, or None without painted extras."""
    masks = [x for x in activeExtras(P, it) if x.kind in PAINTED and x.mask is not None]
    if not masks:
        return None
    base = _hex_color(0x8f78e0); fat = [1, 0.55, 0.15]; thin = [0.2, 0.62, 1]   # (new THREE.Color(r, g, b): as given)
    cw = [0.3, 0.9, 0.45]; ccw = [1, 0.35, 0.75]
    mk = [m for m in masks if m.kind == 'mask']; th = [m for m in masks if m.kind == 'thick']; tw = [m for m in masks if m.kind == 'twist']
    out = []
    for t in ts:
        mv = js_max(*[maskAt(m.mask, t) for m in mk]) if mk else 0
        s = 0
        for m in th:
            s = s + maskAt(m.mask, t)
        w = clamp(s, -1, 1)
        s = 0
        for m in tw:
            s = s + maskAt(m.mask, t)
        wt = clamp(s, -1, 1)
        c3 = list(base)
        _lerp_color(c3, fat if w >= 0 else thin, js_min(1, abs(w) * 1.5))
        _lerp_color(c3, cw if wt >= 0 else ccw, js_min(1, abs(wt) * 1.5))
        k = 1 - mv * 0.92
        out.append([c3[0] * k, c3[1] * k, c3[2] * k])
    return out


def tubeColors(P, it, NR):
    """the colours of rebuildTube (hair-modeler.clean.html:6689-6703): painted weights show on the modifier — masks
    black, thickness orange (fatter) / blue (thinner), twist green (clockwise) / pink (anticlockwise). One [r, g, b] per
    ring (three.js's linear working space), or None without painted extras."""
    return tubeColorsAt(P, it, (i / (NR - 1) for i in range(NR)))


def _js_round_pos(x):
    # Math.round for x >= 0 (half up)
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


# ======================= Apply (6699-6721) =======================

def modTargets(P, sel_ids):
    # port of modTargets (6700): the curves Apply works on — selected curves, and the source curves of selected
    # modifiers (each once, in selection order; not a disc's ring)
    out = []
    for iid in sel_ids:
        it = P.items.get(iid)
        c = P.items.get(it.src) if it is not None and it.type == 'tube' else it
        if c is not None and c.type == 'curve' and not c.ring and c not in out:
            out.append(c)
    return out


def newTube(P, c, prof):
    """the new modifier of applyModifier (6714-6718): the automatic radius at start, middle and end, no rotation, the
    tip collapsing over its last quarter; named "Modifier N (<curve>)" and placed right after its curve"""
    r = autoTubeRadius(P, c)
    t = addItem(P, 'tube', c.parent, {'src': c.id, 'profile': [list(q) for q in prof], 'dirty': True,
                                      'p': {'r0': r, 'r1': r, 'r2': r, 'rRef': r, 'rot0': 0, 'rot1': 0, 'rot2': 0, 'collapse': True, 'tipLen': 0.25}})
    t.name = f'Modifier {P.counters["tube"]} ({c.name})'
    arr = P.childrenOf(t.parent)
    arr.remove(t.id)                                                # (indexOf + splice: its one place, at the end)
    arr.insert(index_of(arr, c.id) + 1, t.id)
    P.gen += 1
    return t


def applyModifier(P, sel_ids, prof):
    """port of applyModifier (hair-modeler.clean.html:6703), the data part: the profile `prof` (modProfile: the tool
    panel's) on the selected curves. A curve that has a modifier gets the new profile (all three) and keeps its
    settings. Returns (the modifiers, the toast); the caller selects them (S.asel = [], S.sel = them), onSelChange,
    commit."""
    cs = [c for c in modTargets(P, sel_ids) if len(c.samples) >= 2]
    if not cs:
        return [], 'Select a curve in the viewport, then press Apply'
    if len(prof) < 3:
        return [], 'The profile needs at least 3 points'
    made = []
    for c in cs:
        t = next((x for x in P.tubes() if x.src == c.id), None)
        if t is not None:                                           # re-apply: new profile (all three), same settings
            t.profile = [list(q) for q in prof]; t.profs = None; t.dirty = True; made.append(t)
            P.rev += 1
            continue
        made.append(newTube(P, c, prof))
    return made, 'Modifier applied — its settings are in the properties panel' if len(made) == 1 else f'Modifier applied to {len(made)} curves'


# ======================= Convert to curves & walls (6755-6814) =======================

def _js_ceil(x):
    # Math.ceil: NaN and the infinities as they are (math.ceil raises on them)
    return x if x != x or x in (INF, -INF) else math.ceil(x)


def samePt(a, b):
    # port of samePt (10159)
    return abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9


def gluedRun(pts, i):
    """port of gluedRun (hair-modeler.clean.html:10161): the points glued to point i (a run of neighbours at the very
    same place, around the outline), in outline order"""
    n = len(pts); run = [i]
    k = (i + 1) % n
    while k != i and samePt(pts[k], pts[i]):
        run.append(k); k = (k + 1) % n
    k = (i - 1 + n) % n
    while k != i and k not in run and samePt(pts[k], pts[i]):
        run.insert(0, k); k = (k - 1 + n) % n
    return run


def _rootSrc(P):
    # (convertTube 6777) the group whose settings the lock of a curve at the root takes: a ticked one, else any hair group
    return next((x for x in convTargets(P) if x.conv is not None), None) or \
        next((x for x in P.groups() if x.conv is not None and not x.guidesGroup and not x.meshesGroup), None)


def _peekConv(P, c):
    """groupConv of the curve's nearest group (1589) read, never written: its conv with the defaults of S where a key is
    missing (the step: an old density, else the project's default) — convOf without filling the group in"""
    from .rowbase import settings_conv
    g = P.parentOf(c)
    while g is not None and g.type != 'group':
        g = P.parentOf(g)
    return settings_conv(P) if g is None else convShown(P, g)


def tubeConv(P, it):
    """the conversion settings the lock of this modifier gets on Convert to curves & walls (ours, lot 4.7b item 4; read,
    never written): a curve in a group, that group's (groupConv); a curve at the root, its new group's ({ ...src.conv,
    step: projectStep() }, 6777) — the modifier's own loop step (it.p.step > 0) over either. None without its curve."""
    from .rowbase import CONV_KEYS, settings_conv
    c = P.items.get(it.src)
    if c is None:
        return None
    own = it.p.get('step')
    if c.parent is None:
        src = _rootSrc(P)
        conv = {**settings_conv(P), **(dict(src.conv) if src is not None else {})}
        conv['step'] = projectStep(P)
        for k in CONV_KEYS:
            conv.setdefault(k, getattr(P.settings, k))
    else:
        conv = _peekConv(P, c)
    if truthy(own):
        conv['step'] = own
    return conv


def tubeStep(P, it):
    """the loop step of this modifier's lock after Convert (its own, else the one it inherits); None without its curve"""
    conv = tubeConv(P, it)
    return conv['step'] if conv is not None else None


def _arcFraction(c, p):
    """where p lies along curve c, as a share of its arc (the nearest point of its sample polyline)"""
    S = [s.p for s in c.samples]; best = (INF, 0.0); acc = 0.0; tot = 0.0
    for i in range(len(S) - 1):
        tot += S[i].distanceTo(S[i + 1])
    for i in range(len(S) - 1):
        a = S[i]; b = S[i + 1]; ab = V3().subVectors(b, a); l2 = ab.dot(ab)
        u = clamp(V3().subVectors(p, a).dot(ab) / l2, 0, 1) if l2 > 0 else 0
        d = a.clone().lerp(b, u).distanceTo(p)
        seg = math.sqrt(l2)
        if d < best[0]:
            best = (d, acc + seg * u)
        acc += seg
    return best[1] / tot if tot > 0 else 0.0


@dataclass
class TubePlan:
    """fork.40: shared plan of a Bend Angle Profile modifier (preview and Convert)."""
    fs: list
    loops: list
    faces: list
    fr: list
    bend: float
    state: str
    nr: int
    edge_of: list
    tape: tuple | None = None                                       # fork.40: (signature, decisions) of its lock's rows (rows.BendTape)


def bendSections(cl, fr, ratio=BEND_SEC_RATIO, cap=SEC_CAP, angles=BEND_SEC_ANGLES) -> list:
    """fork.40: add sections where the displaced centre line turns more than a candidate angle `d` between two
    existing sections, then keep neighbouring section widths within `ratio`, both inside `max(cap, len(fr))`.
    Tries `angles` in order and returns the first feasible result; returns `fr` unchanged when no span turns more
    than `angles[0]` or when no candidate fits."""
    if len(cl) < 2 or len(fr) < 2 or not angles:
        return list(fr)
    from .rows import _turn                                         # fork.40: avoid acos amplification on near-parallel tangents
    n = len(cl); A = [0.0] * n
    for i in range(1, n - 1):
        u = cl[i].clone().sub(cl[i - 1]); v = cl[i + 1].clone().sub(cl[i])
        A[i] = A[i - 1] + (_turn(u, v) * 180 / math.pi if u.lengthSq() > 1e-20 and v.lengthSq() > 1e-20 else 0.0)   # fork.40:
    A[n - 1] = A[n - 2]

    def Aa(f):
        x = clamp(f, 0, 1) * (n - 1); i = min(math.floor(x), n - 2)
        return A[i] + (A[i + 1] - A[i]) * (x - i)

    turn = [Aa(b) - Aa(a) for a, b in zip(fr, fr[1:])]
    if bLe(max(turn), angles[0], angles[0]):
        return list(fr)
    room = max(cap, len(fr))

    def bisect_turn(a, b, w):                                       # fork.40: float-converged plateau-safe bisection
        e = bTol(Aa(b))
        lo, hi = a, b
        for _ in range(200):
            mi = (lo + hi) / 2
            if not (lo < mi < hi):
                break
            if Aa(mi) < w - e:
                lo = mi
            else:
                hi = mi
        f_lo = hi
        lo, hi = a, b
        for _ in range(200):
            mi = (lo + hi) / 2
            if not (lo < mi < hi):
                break
            if Aa(mi) <= w + e:
                lo = mi
            else:
                hi = mi
        f_hi = lo
        # fork.40: root is a decision input; snapping to 1/64 cell gives mirrored strands identical fractions (half-samples like 476.5 stay exact)
        x = (f_lo + f_hi) / 2 * (n - 1) * 64
        return bRound(x) / 64 / (n - 1)

    def make(d):
        need = [max(1, bCeil(t / d)) for t in turn]
        if 1 + sum(need) > room:
            return None
        res = [fr[0]]
        for a, b, m in zip(fr, fr[1:], need):
            mn = (b - a) * 0.25 / m                                 # keep splits away from a sharp corner's ends
            for q in range(1, m):
                w = Aa(a) + (Aa(b) - Aa(a)) * q / m
                x = bisect_turn(a, b, w)
                lo_b = max(res[-1] + mn, a + mn * q); hi_b = b - mn * (m - q)
                res.append(min(max(x, lo_b), max(lo_b, hi_b)) if bLe(lo_b, hi_b, 1.0) else (res[-1] + b) / 2)
            res.append(b)
        while True:
            W = [b - a for a, b in zip(res, res[1:])]
            if len(W) < 2:
                return res
            ratios = []
            for i, w in enumerate(W):
                nb = min(W[i - 1] if i else INF, W[i + 1] if i + 1 < len(W) else INF)
                ratios.append((i, w / nb if nb > 0 else (INF if w > 0 else 1.0)))
            best_i, best_r = bArgBest(ratios, lambda x: x[1])
            if bLe(best_r, ratio, ratio):
                return res
            if len(res) >= room:
                return None
            i = best_i
            left = W[i - 1] if i else INF; right = W[i + 1] if i + 1 < len(W) else INF
            go_left = (bLe(left, right, max(left, right)) if math.isfinite(left) and math.isfinite(right)
                       else left <= right)
            pos = res[i] + min(ratio * 0.75 * left, W[i] / 2) if go_left else res[i + 1] - min(ratio * 0.75 * right, W[i] / 2)
            if not (res[i] < pos < res[i + 1]):
                return None
            res.insert(i + 1, pos)

    for d in angles:
        if not (d > 0):
            continue
        res = make(d)
        if res is not None:
            return res
    return list(fr)


def _legacyTipOf(P, c):
    """fork.40: active legacy (pre-v2) Tip Density item above curve c, matching density.tipOf / lockTip."""
    g = P.parentOf(c) if c is not None else None
    while g is not None:
        if g.type == 'group':
            k = next((x for x in (P.items.get(i) for i in g.children) if x and x.type == 'tip'), None)
            if k is not None:
                return k if k.p.get('v') != 2 and k.visible is not False and k.p.get('dens') != 1 else None
        g = P.parentOf(g)
    return None


def _ancestorEvens(P, c) -> list:
    """fork.40: Even Loops items in c's group and ancestor groups (nearest group first)."""
    out = []
    g = P.parentOf(c) if c is not None else None
    while g is not None:
        if g.type == 'group':
            for i in g.children:
                x = P.items.get(i)
                if x is not None and x.type == 'even':
                    out.append(x)
        g = P.parentOf(g)
    return out


def _coverEvens(P, c) -> list:
    """fork.40: active non-Relax Even Loops items in c's group or any ancestor group."""
    return [k for k in _ancestorEvens(P, c)
            if k.visible is not False and k.mask is not None and (k.p or {}).get('relax') is not True]


def _shellDefFp(k):
    """fork.40: value fingerprint of a Proxy Shell's deformation grid (`def_`), or None."""
    D = getattr(k, 'def_', None)
    if D is None:
        return None
    d = getattr(D, 'd', None)
    return (id(D), getattr(D, 'ns', None), getattr(D, 'na', None), getattr(D, 'v', None),
            tuple(d) if d is not None else None)


def _shellCoverFp(P, k):
    """fork.40: input fingerprint and alive references for one Proxy Shell's cover memo entry."""
    vis = k.visible is not False
    baked = bool(truthy(getattr(k, 'baked', None)))
    mask = k.mask
    def_fp = _shellDefFp(k)
    refs = [mask, getattr(k, 'def_', None)]
    if mask is not None:
        mask_fp = []
        for cid, W in mask.items():
            cv = P.items.get(cid)
            if cv is not None and cv.type == 'curve':
                cv_fp = (id(cv.samples) if cv.samples else None, tuple(a.id for a in cv.anchors))
                refs.append(cv.samples)
            else:
                cv_fp = None
            w_fp = (id(W), tuple(W)) if W is not None else None
            refs.append(W)
            mask_fp.append((cid, w_fp, cv_fp))
        mask_key = tuple(mask_fp)
    else:
        mask_key = None
    fp = (vis, baked, id(mask) if mask is not None else None, P.S.scale, mask_key, def_fp)
    return fp, tuple(refs)


def _computeCoverShell(P, k):
    """fork.40: compute (padded_box, frozenset(anchor_ids)) for one active baked Proxy Shell, or None."""
    if k.visible is False or not truthy(getattr(k, 'baked', None)) or k.mask is None:
        return None
    scale = P.S.scale
    painted = []
    for cid, W in k.mask.items():
        cv = P.items.get(cid)
        if cv is None or cv.type != 'curve' or not cv.samples or not W:
            continue
        if any(v is not None and v >= 0.5 for v in W):
            painted.append(cv)
    if not painted:
        return None
    diam2 = 0.0
    for f in (0.0, 0.25, 0.5, 0.75, 1.0):
        pts = [cv.samples[round(f * (len(cv.samples) - 1))].p for cv in painted]
        m = len(pts)
        for i in range(m):
            pi = pts[i]
            px = pi.x; py = pi.y; pz = pi.z
            for j in range(i + 1, m):
                pj = pts[j]
                dx = px - pj.x; dy = py - pj.y; dz = pz - pj.z
                d2 = dx * dx + dy * dy + dz * dz
                if d2 > diam2:
                    diam2 = d2
    margin = max(math.sqrt(diam2) + scale * 0.01, scale * 0.02)
    minx = miny = minz = INF
    maxx = maxy = maxz = -INF
    aids = set()
    for cv in painted:
        for a in cv.anchors:
            aids.add(a.id)
        for s in cv.samples:
            p = s.p
            if p.x < minx: minx = p.x
            if p.y < miny: miny = p.y
            if p.z < minz: minz = p.z
            if p.x > maxx: maxx = p.x
            if p.y > maxy: maxy = p.y
            if p.z > maxz: maxz = p.z
    box = (float(minx - margin), float(miny - margin), float(minz - margin),
           float(maxx + margin), float(maxy + margin), float(maxz + margin))
    return box, frozenset(aids)


def _coverShellEntries(P) -> list:
    """fork.40: memoised active baked Proxy Shells as [(shell, ver, padded_box, anchor_ids)]."""
    shells = P.shells()
    memo = P._memo.get('cover_shells')
    if not shells:
        if memo:
            memo.clear()
        return []
    if memo is None:
        memo = P._memo['cover_shells'] = {}
    alive = set()
    out = []
    for k in shells:
        alive.add(k.id)
        if k.visible is False or not truthy(getattr(k, 'baked', None)) or k.mask is None:
            memo.pop(k.id, None)
            continue
        fp, refs = _shellCoverFp(P, k)
        entry = memo.get(k.id)
        if entry is None or entry[0] != fp:
            res = _computeCoverShell(P, k)
            ver = next(_COVER_SHELL_VER)
            entry = memo[k.id] = (fp, ver, res, refs)
        _, ver, res, _ = entry
        if res is not None:
            box, aids = res
            out.append((k, ver, box, aids))
    for sid in [sid for sid in memo if sid not in alive]:
        del memo[sid]
    return out


def _coverShells(P) -> list:
    """fork.40: active baked Proxy Shells with painted curves as (shell, padded_box, anchor_ids)."""
    return [(k, box, aids) for k, _ver, box, aids in _coverShellEntries(P)]


def _stripBox(P, it, c) -> tuple:
    """fork.40: axis-aligned box of `it`'s deformed centre line padded by twice its max radius."""
    F = _frames(P, it, c, TUBE_NR, TA.evaluator(c, it.p))[0]
    p = it.p or {}
    rs = []
    for k in ('rRef', 'r0', 'r1', 'r2'):
        v = p.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            rs.append(float(v))
    r = max(rs) if rs else float(autoTubeRadius(P, c))
    pad = 2.0 * max(0.0, r) if math.isfinite(r) else 0.0
    minx = miny = minz = INF
    maxx = maxy = maxz = -INF
    for f in F:
        q = f.p
        if q.x < minx: minx = q.x
        if q.y < miny: miny = q.y
        if q.z < minz: minz = q.z
        if q.x > maxx: maxx = q.x
        if q.y > maxy: maxy = q.y
        if q.z > maxz: maxz = q.z
    return (float(minx - pad), float(miny - pad), float(minz - pad),
            float(maxx + pad), float(maxy + pad), float(maxz + pad))


def _boxesOverlap(a, b) -> bool:
    """fork.40: True when two axis-aligned boxes (minx, miny, minz, maxx, maxy, maxz) overlap on all three axes."""
    return a[0] <= b[3] and b[0] <= a[3] and a[1] <= b[4] and b[1] <= a[4] and a[2] <= b[5] and b[2] <= a[5]


def _shellCovers(P, it, c) -> bool:
    """fork.40: conservative no-copy check for Even Loops or Proxy Shell coverage of modifier `it`."""
    if c is None:
        return False
    if _coverEvens(P, c):
        return True
    shells = _coverShells(P)
    if not shells:
        return False
    c_aids = {a.id for a in c.anchors}
    for k, _box, anchor_ids in shells:
        W = k.mask.get(c.id)
        if (W and any(v is not None and v >= 0.5 for v in W)) or (c_aids & anchor_ids):
            return True
    sbox = _stripBox(P, it, c)
    return any(_boxesOverlap(sbox, box) for _k, box, _aids in shells)


def planKey(P, it, share=True):
    """fork.40: hashable fingerprint of every input that affects tubePlan(P, it) (`share`: with the mirror partners
    whose decisions it may take, _shareKey)."""
    import json
    from .guides import discRings, guideExcludes, guideOn
    from .model import CONV_KEYS
    c = P.items.get(it.src)
    conv = tubeConv(P, it)
    if c is not None:
        c_samp = c.sample_key if c.sample_key is not None else tuple((repr(s.p.x), repr(s.p.y), repr(s.p.z), s.seg) for s in c.samples)
        c_anc = tuple((a.id, repr(a.pos.x), repr(a.pos.y), repr(a.pos.z), a.sec, a.smooth,
                       tuple(a.pass_) if a.pass_ else None) for a in c.anchors)
        c_ovr = tuple((k,
                       (repr(o.in_.x), repr(o.in_.y), repr(o.in_.z)) if o.in_ is not None else None,
                       (repr(o.out.x), repr(o.out.y), repr(o.out.z)) if o.out is not None else None)
                      for k, o in c.ovr.items())
        c_key = (c.id, c.parent, c.closed, c.round, c.fair, c_samp, c_anc, c_ovr)
        auto_r = None if truthy(it.p.get('rRef')) or len(c.samples) < 2 else repr(autoTubeRadius(P, c))
        ltip = _legacyTipOf(P, c)
        ltip_key = (ltip.id, ltip.visible, json.dumps(ltip.p, sort_keys=True, default=str)) if ltip is not None else None
        discs = []
        for gd in P.guides():
            if gd.kind != 'disc' or not guideOn(P, gd) or guideExcludes(P, gd, c):
                continue
            rkeys = []
            for r in discRings(P, gd):
                r_samp = r.sample_key if r.sample_key is not None else tuple((repr(s.p.x), repr(s.p.y), repr(s.p.z), s.seg) for s in r.samples)
                r_anc = tuple((a.id, repr(a.pos.x), repr(a.pos.y), repr(a.pos.z), a.smooth) for a in r.anchors)
                rkeys.append((r.id, r.closed, r.round, r.fair, r_anc, r_samp))
            discs.append((gd.id, gd.parent, gd.off,
                          json.dumps(gd.p, sort_keys=True, default=str), tuple(rkeys)))
        discs_key = tuple(discs)
    else:
        c_key = None; auto_r = None; ltip_key = None; discs_key = ()
    ex = activeExtras(P, it)
    ex_key = tuple((x.id, x.kind, json.dumps(x.p, sort_keys=True, default=str),
                    tuple(x.mask) if x.mask is not None else None, x.visible,
                    tuple(onlyList(P, x)) if x.kind == 'mask' else None) for x in ex)
    st_key = (json.dumps({k: getattr(P.settings, k) for k in CONV_KEYS}, sort_keys=True, default=str),
              json.dumps(P.settings.guideDefaults, sort_keys=True, default=str))
    s_key = (repr(P.S.center.x), repr(P.S.center.y), repr(P.S.center.z),
             repr(P.S.scale), repr(P.S.headH), repr(P.S.yRef))
    if c is not None:                                               # fork.40: fingerprint only the conservative cover inputs
        even_key = tuple(
            (k.id, k.visible, (k.p or {}).get('relax'), k.mask is not None)
            for k in _ancestorEvens(P, c)
        )
        shells = P.shells()
        if shells:
            active_shells = {k.id: (ver, box, anchor_ids) for k, ver, box, anchor_ids in _coverShellEntries(P)}
            sk = []
            for k in shells:
                baked = bool(truthy(getattr(k, 'baked', None)))
                ent = active_shells.get(k.id)
                if ent is not None:
                    ver, box, anchor_ids = ent
                    sk.append((k.id, k.visible, baked, k.mask is not None,
                               ver, tuple(repr(v) for v in box), tuple(sorted(anchor_ids))))
                else:
                    dfp = _shellDefFp(k)
                    dkey = (dfp[0], hash(dfp)) if dfp is not None else None
                    sk.append((k.id, k.visible, baked, k.mask is not None, dkey))
            shell_key = tuple(sk)
        else:
            shell_key = ()
    else:
        even_key = ()
        shell_key = ()
    return (it.id, it.src, json.dumps(it.p, sort_keys=True, default=str),
            json.dumps(it.profile, default=str), json.dumps(it.profs, default=str),
            TA.knots(c, it.p), SUB.key(it.p), auto_r,
            c_key, ex_key, json.dumps(conv, sort_keys=True, default=str),
            st_key, s_key, discs_key, ltip_key, even_key, shell_key, _shareKey(P, it) if share else None)


def _strictFs(out):
    """fork.40: ensure row shares start at 0.0, end at 1.0 and strictly increase."""
    K = len(out)
    if K < 2:
        return [0.0] if K == 1 else []
    out = [float(x) if isinstance(x, (int, float)) and math.isfinite(x) else i / (K - 1) for i, x in enumerate(out)]
    out[0] = 0.0; out[-1] = 1.0
    if all(out[i] < out[i + 1] for i in range(K - 1)):
        return out
    eps = min(1e-7, 0.25 / K)
    for i in range(1, K - 1):
        lo = out[i - 1] + eps
        hi = 1.0 - eps * (K - 1 - i)
        if out[i] < lo:
            out[i] = lo
        elif out[i] > hi:
            out[i] = hi
    return out


def _planFaces(Q, surfs, made, edge_of, n, T):
    """fork.40: preview faces from the converted walls' surfaceData (exact wall topology and winding)."""
    from .surfaces import surfaceData
    edge_idx = {e.id: i for i, e in enumerate(made)}
    first_corner = {}
    for j, ei in enumerate(edge_of):
        if ei not in first_corner:
            first_corner[ei] = j
    faces = []
    for s in surfs:
        ia = edge_idx.get(s.a); ib = edge_idx.get(s.b)
        if ia is None or ib is None or ia not in first_corner or ib not in first_corner:
            continue
        d = surfaceData(Q, s, T)
        if d is None or not d.faces:
            continue
        segs = js_max(1, to_int32(nullish(s.p.get('segs'), 0))) if s.p else 1
        Mw = segs + 1
        if Mw != 2:
            continue
        cols = (first_corner[ia], first_corner[ib])
        for q in d.faces:
            f = [(v // 2) * n + cols[v % 2] for v in q]
            if len(set(f)) >= 3:
                faces.append(f)
    return faces


def _planFs(Q, made, T, fr, cl):
    """fork.40: row shares along the source curve from comp.sec_ inverted through fr (fallback: cl / arc)."""
    K = len(T[0].rows)
    if K < 2:
        return [0.0] if K == 1 else []
    sec = getattr(T[0].comp, 'sec_', None) if T[0].comp is not None else None
    if sec is not None and len(sec) == K and len(fr) >= 2:
        out = []; last = len(fr) - 2
        for q in sec:
            k = min(max(math.floor(q), 0), last)
            out.append(fr[k] + (fr[k + 1] - fr[k]) * (q - k))
    elif cl and len(cl) >= 2:
        out = []
        for k in range(K):
            q = V3(0, 0, 0)
            for r in T:
                q.add(r.rows[k])
            out.append(_lineFraction(cl, q.multiplyScalar(1 / len(T))))
    else:
        e = Q.items[made[0].id]
        out = [_arcFraction(e, q) for q in T[0].rows]
    return _strictFs(out)


def _runPlan(P, it, c, conv, use_deg, dec=None, play=None):
    """fork.40: run _convertTube + settle + buildRowTables in a normalised temporary project Q. `dec` (nr, fr): the
    sections of bendDecisions; `play`: the (signature, decisions) of the mirror partner's rows (rows.BendTape)."""
    import copy
    from .guides import discRings, guideExcludes, guideOn
    from .rowbase import RowBuild
    from .rows import buildRowTables
    from .scene import settle
    memo = {}
    for v in (c.ribF, c.ribRings, c.ribX, c.rib_geom, c.rib_key):
        if v is not None:
            memo[id(v)] = None
    c2 = copy.deepcopy(c, memo)
    t2 = copy.deepcopy(it, memo); t2.p = {k: v for k, v in it.p.items() if k != 'step'}
    if use_deg > 0 and not truthy(t2.p.get('rRef')):                # fork.40: initialise radius against real project P
        r = autoTubeRadius(P, c)
        t2.p.update({'rRef': r, 'r0': r, 'r1': r, 'r2': r})
    xs = [copy.deepcopy(x, memo) for x in activeExtras(P, it)]
    for x in xs:
        if x.kind == 'mask':
            x.only_ = onlyList(P, x)
    ltip = _legacyTipOf(P, c)
    k2 = copy.deepcopy(ltip, memo) if ltip is not None else None
    discs = []
    for gd in P.guides():
        if gd.kind != 'disc' or not guideOn(P, gd) or guideExcludes(P, gd, c):
            continue
        rs = [copy.deepcopy(r, memo) for r in discRings(P, gd)]
        d = copy.deepcopy(gd, memo); d.parent = None
        d.p = {k: v for k, v in gd.p.items() if k not in ('excl', 'exclMode')}
        d.hits = []; d.hitPts = None; d.dirty = True
        discs.append((d, rs))
    max_id = max([P.uid - 1, c2.id, t2.id, *(x.id for x in xs), *(a.id for a in c2.anchors),
                  *([k2.id] if k2 is not None else []),
                  *(d.id for d, _ in discs),
                  *(r.id for _, rs in discs for r in rs),
                  *(a.id for _, rs in discs for r in rs for a in r.anchors)])
    Q = type(P)(name='tube preview', uid=max(P.uid, max_id + 1), counters=dict(P.counters))
    Q.S = copy.deepcopy(P.S); Q.settings = copy.deepcopy(P.settings)
    g = addItem(Q, 'group', None); g.conv = dict(conv); g.name = 'Lock'
    for x in [c2, t2, *xs]:
        x.parent = g.id; Q.items[x.id] = x; g.children.append(x.id)
    for a in c2.anchors:
        a.att = None; Q.anchors[a.id] = a
    if k2 is not None:
        k2.parent = g.id; k2.mask = None
        Q.items[k2.id] = k2; g.children.append(k2.id)
    for d, rs in discs:
        for r in rs:
            r.parent = None; Q.items[r.id] = r
            for a in r.anchors:
                Q.anchors[a.id] = a
        Q.items[d.id] = d
    Q.gen += 1
    made, _msg, info = _convertTube(Q, t2, bend=use_deg, want_info=True, dec=dec if use_deg > 0 else None)
    if not made:
        return None, None, None, None, None
    settle(Q)
    ctx0 = RowBuild(Q); ctx0.BEND_PLAY = play if use_deg > 0 else None
    ctx = buildRowTables(Q, ctx=ctx0)
    if ctx.STALE_CURVES:                                        # fork.40: an old Tip item was painted into a mask (tipConvert):
        from .scene import spread_changed                       # build its locks again, as live.row_tables does
        ctx = buildRowTables(Q, changed=sorted(spread_changed(Q, sorted(ctx.STALE_CURVES))), ctx=ctx)
    T = [ctx.T.get(e.id) for e in made] if ctx.T is not None else []
    if not T or any(r is None or not r.rows for r in T) or len({len(r.rows) for r in T}) != 1:
        return None, None, None, None, None
    info['tape'] = getattr(ctx, 'BEND_TAPES', {}).get(made[0].id)
    return Q, made, info, ctx, T


def tubePlan(P, it) -> TubePlan | None:
    """fork.40: shared plan for a Bend Angle Profile modifier (preview and Convert). Returns None when Bend Angle is
    0 or the modifier cannot be converted."""
    deg = bendOf(it.p)
    if not (deg > 0):
        return None
    c = P.items.get(it.src); conv = tubeConv(P, it)
    if c is None or conv is None or len(c.samples) < 2 or c.arc is None or len(c.anchors) < 2 or len(it.profile or []) < 3:
        return None
    key = planKey(P, it)
    cached = _PLAN_CACHE.get(key)
    if cached is not None:
        _PLAN_CACHE.pop(key)
        _PLAN_CACHE[key] = cached
        PLAN_STATS['hits'] += 1
        return cached
    PLAN_STATS['computed'] += 1
    if _shellCovers(P, it, c):                                      # fork.40: conservative Even Loops / Proxy Shell check -> bend off
        Q, made, info, ctx, T = _runPlan(P, it, c, conv, 0.0)
        if Q is None:
            return None
        state = 'off'
        actual_bend = 0.0
    else:
        nr_, fr_, src = bendDecisions(P, it, c)                     # fork.40: a mirrored half takes its partner's decisions
        play = None
        if src is not None and src[0] == 'live':
            px = P.items.get(src[1])
            plan_x = tubePlan(P, px) if px is not None else None
            play = plan_x.tape if plan_x is not None else None
        elif src is not None and src[0] == 'stash':
            e0 = P.items.get(src[1][0])
            play = getattr(e0, 'bendTape_', None) if e0 is not None else None
        Q, made, info, ctx, T = _runPlan(P, it, c, conv, deg, dec=(nr_, fr_), play=play)
        if Q is None:
            return None
        state = getattr(ctx, 'BEND_STATE', {}).get(made[0].id)
        actual_bend = deg
        if state == 'off' or state is None:
            Q, made, info, ctx, T = _runPlan(P, it, c, conv, 0.0)
            if Q is None:
                return None
            state = 'off'
            actual_bend = 0.0
    edge_of = info['edge_of']
    fr = info['fr']
    nr = info['nr']
    surfs = info['surfs']
    n = len(it.profile)
    K = len(T[0].rows)
    loops = [[T[edge_of[j]].rows[k] for j in range(n)] for k in range(K)]
    faces = _planFaces(Q, surfs, made, edge_of, n, ctx.T)
    fs = _planFs(Q, made, T, fr, info.get('cl'))
    plan = TubePlan(fs=fs, loops=loops, faces=faces, fr=list(fr), bend=actual_bend, state=state, nr=nr, edge_of=edge_of,
                    tape=info.get('tape') if actual_bend > 0 else None)
    _PLAN_CACHE[key] = plan
    while len(_PLAN_CACHE) > _PLAN_CACHE_MAX:
        _PLAN_CACHE.pop(next(iter(_PLAN_CACHE)))
    return plan


def _tubeRowsOff(P, it):
    """fork.36 tubeRows path (used verbatim when Bend Angle is 0)."""
    import copy
    from .rows import buildRowTables
    from .scene import settle
    c = P.items.get(it.src); conv = tubeConv(P, it)
    if c is None or conv is None or len(c.samples) < 2:
        return None
    memo = {}
    for v in (c.ribF, c.ribRings, c.ribX, c.rib_geom, c.rib_key):   # (a flat lock's derived state is not copied: the copy's frame makes its own)
        if v is not None:
            memo[id(v)] = None
    c2 = copy.deepcopy(c, memo)
    t2 = copy.deepcopy(it, memo); t2.p = {k: v for k, v in it.p.items() if k != 'step'}
    xs = [copy.deepcopy(x, memo) for x in activeExtras(P, it)]
    Q = type(P)(name='tube preview', uid=max([c2.id, t2.id, *(x.id for x in xs), *(a.id for a in c2.anchors)]) + 1, counters=dict(P.counters))
    Q.S = copy.deepcopy(P.S); Q.settings = copy.deepcopy(P.settings)
    g = addItem(Q, 'group', None); g.conv = dict(conv); g.name = 'Lock'   # (an id after the copies': none is overwritten)
    for x in [c2, t2, *xs]:
        x.parent = g.id; Q.items[x.id] = x; g.children.append(x.id)
    for a in c2.anchors:
        a.att = None; Q.anchors[a.id] = a
    Q.gen += 1
    made, _msg = convertTube(Q, t2)
    if not made:
        return None
    settle(Q)
    ctx = buildRowTables(Q)
    T = [ctx.T.get(e.id) for e in made] if ctx.T is not None else []
    if not T or any(r is None or not r.rows for r in T) or len({len(r.rows) for r in T}) != 1:
        return None
    cl = getattr(it, 'cl', None)
    if not cl or len(cl) < 2:
        e = Q.items[made[0].id]
        return [_arcFraction(e, q) for q in T[0].rows]
    out = []                                                        # (each loop: the centre of its points on the edges, on the rings' centre line)
    for k in range(len(T[0].rows)):
        q = V3(0, 0, 0)
        for r in T:
            q.add(r.rows[k])
        out.append(_lineFraction(cl, q.multiplyScalar(1 / len(T))))
    out[0] = 0.0; out[len(out) - 1] = 1.0
    return out


def tubeRows(P, it):
    """the loops the lock of this modifier will have (ours, lot 4.7b item 4: the preview showed its 96 rings, the
    converted walls far fewer), as shares of the arc from the root (0) to the tip (1): Convert to curves & walls run on
    a project holding only this modifier, its curve, its active extras and the settings its lock gets (tubeConv), then
    the row tables of that one lock — what Convert makes, loop for loop. Guides, Densities and welds with other locks
    act after Convert only. None without a curve.
    fork.40: Bend Angle > 0 reads tubePlan(P, it).fs; Bend Angle 0 keeps the fork.36 path verbatim."""
    if bendOf(it.p) > 0:
        plan = tubePlan(P, it)
        return list(plan.fs) if plan is not None else None
    return _tubeRowsOff(P, it)


def _lineFraction(pts, p):
    """where p lies along the polyline pts, as a share of its points (index / (n - 1): the rings of rebuildTube are one
    per point of it.cl)"""
    best = (INF, 0.0)
    for i in range(len(pts) - 1):
        a = pts[i]; b = pts[i + 1]; ab = V3().subVectors(b, a); l2 = ab.dot(ab)
        u = clamp(V3().subVectors(p, a).dot(ab) / l2, 0, 1) if l2 > 0 else 0
        d = a.clone().lerp(b, u).distanceTo(p)
        if d < best[0]:
            best = (d, i + u)
    return best[1] / (len(pts) - 1)


def rowRings(rings, ts):
    """the rings at the shares ts of the arc (rebuildTube's rings are even along it; between two: lerped)"""
    out = []; n = len(rings)
    for t in ts:
        f = clamp(t, 0, 1) * (n - 1)
        i = min(max(0, math.floor(f)), n - 2); x = f - i
        out.append([a.clone().lerp(b, x) for a, b in zip(rings[i], rings[i + 1])])
    return out


def _pickOptional(M, pool, room):
    """fork.40: pick up to `room` optional section shares from sorted `pool`, largest M-span first."""
    if room <= 0:
        return list(M)
    if len(pool) <= room:
        return sorted((*M, *pool))
    spans = []
    j = 0
    for idx, (a, b) in enumerate(zip(M, M[1:])):                    # fork.40: track span order for symmetric tie-breaking
        while j < len(pool) and bLe(pool[j], a, 1.0):
            j += 1
        start = j
        while j < len(pool) and bLt(pool[j], b, 1.0):
            j += 1
        if j > start:
            spans.append([b - a, pool[start:j], 0, idx])
    for _ in range(room):
        best = bArgBest(                                            # fork.40: tolerant primary / secondary scores, exact tie-breaks
            (s for s in spans if s[2] < len(s[1])),
            (lambda s: s[0] / (s[2] + 1), lambda s: s[0]),
            tie=lambda s: (-s[2], -s[3]),
            s=1.0,
        )
        if best is None:
            break
        best[2] += 1
    picked = [pts[((2 * i + 1) * len(pts)) // (2 * cnt)] for _, pts, cnt, _ in spans if cnt for i in range(cnt)]
    return sorted((*M, *picked))


def _bendFr(it, c, anc, fr6, ex, ev, moved, cl):
    """fork.40: section arc shares for a Bend Angle conversion — required anchors and knots first, then optional
    Extras, Tilt and Bend sections inside SEC_CAP."""
    tol = BEND_EPS
    collapse = truthy(it.p.get('collapse'))
    cand = list(fr6)
    if ex:
        s = 0
        for x in ex:
            s = s + (curlTurns(x) * 8 if x.kind == 'curl' else js_or(x.p.get('freq'), 1) * 6)
        need = js_min(160, _js_ceil(s) + 4)
        if need > len(cand):
            cand = [k / (need - 1) for k in range(need)]
    M = []

    def add_m(t):
        if all(abs(t - u) >= tol for u in M):
            M.append(t)

    for t in anc:
        add_m(t)
    if moved:
        for t in cand:
            if t in (0, 1):
                add_m(t)
        rows = SUB.rows(it.p)
        knots = [0.0] + [r[1] for r in rows]
        if knots[-1] != 1:
            knots.append(1.0)
        for k, (_, t, n0, b0, u0) in enumerate(rows, 1):
            if n0 or b0 or u0:
                for u in (knots[k - 1], (knots[k - 1] + t) / 2, t):
                    add_m(u)
                if k + 1 < len(knots):
                    for u in ((t + knots[k + 1]) / 2, knots[k + 1]):
                        add_m(u)
    if collapse:
        ts = 1 - clamp(nullish(it.p.get('tipLen'), 0.25), 0.01, 1)
        if all(bGt(abs(f - ts), 0.04, 1.0) for f in M):
            add_m(ts)
    closed_loop = c.closed and len(c.anchors) > 2
    if closed_loop:                                                 # fork.40: closed loop always ends at exact share 1.0
        M = [u for u in M if 1.0 - u >= tol]
        M.append(1.0)
    M.sort()
    if closed_loop and not collapse and 1.0 - max(cand) >= tol:
        cand.append((max(anc) + 1) / 2)
    gap = max(tol, (max(cand) - min(cand)) * 0.25 / (len(cand) - 1) if len(cand) > 1 else 0)
    pool = []
    for t in sorted(cand):
        if all(bGe(abs(t - u), gap, 1.0) for u in M) and (not pool or t - pool[-1] >= tol):
            pool.append(t)
    fr = _pickOptional(M, pool, SEC_CAP - len(M))
    if ev is not None:
        fr = TA.sections(fr, M, ev, cap=SEC_CAP, stable=True)
        lim = max(SEC_CAP, len(M))
        if len(fr) > lim:
            mset = set(M)
            fr = _pickOptional(M, sorted(t for t in fr if t not in mset), lim - len(M))
    anc_set = set(anc)
    m_set = set(M)

    def pri(f):
        if closed_loop and f == 1.0:
            return 3
        return 2 if f in anc_set else 1 if f in m_set else 0

    q = [fr[0]]
    for f in fr[1:]:                                                # sections at one place (coincident anchors): one
        if f - q[-1] >= tol:                                        # fork.40: match tol (1e-9) so close required anchors survive
            q.append(f)
        elif pri(f) > pri(q[-1]):
            q[-1] = f
    if len(q) < 2:
        q = [fr[0], 1.0 if closed_loop else fr[-1]]
    elif closed_loop:
        q[-1] = 1.0
    elif q[-1] < fr[-1]:
        q[-1] = fr[-1]
    return bendSections(cl, q, ratio=BEND_SEC_RATIO, cap=SEC_CAP, angles=BEND_SEC_ANGLES)


# ---- fork.40: Apply Symmetry's two halves take the same decisions ----
# A Profile modifier on the negative side of a symmetry plane (x, y or z through S.center) whose curve is the mirror
# image of another's on the positive side takes that one's frame count and sections (bendDecisions) and, through the
# preview's rows, its row decisions (rows.BendTape): the two halves always get the same loops. Its own inputs must match
# the partner's (the same settings, and its rings at those sections the mirror images of the partner's); otherwise it
# decides on its own. When the partner is converted first, its sections stay in this one's p['bendShare'] (with the
# edges they made, which must still match).

def _baseFr(c):
    """the anchors' arc shares and the even grid (6 at least) Convert starts from"""
    tot = js_or(c.arc[len(c.arc) - 1], 1)
    fr = [c.arc[min(k * 24, len(c.arc) - 1)] / tot for k in range(len(c.anchors))]
    anc = fr
    while len(fr) < 6:
        nx = [fr[0]]
        for k in range(1, len(fr)):
            nx.append((fr[k - 1] + fr[k]) / 2); nx.append(fr[k])
        fr = nx
    return fr, anc


def _withRef(P, it, c):
    """it, or (no automatic radius yet) a copy with the one ensureTubeRef gives it on Convert"""
    if truthy(it.p.get('rRef')) or c is None or len(c.samples) < 2:
        return it
    import copy
    t = copy.copy(it); r = autoTubeRadius(P, c)
    t.p = {**it.p, 'rRef': r, 'r0': r, 'r1': r, 'r2': r}
    t.cl = None
    return t


def _ownDecisions(P, it, c):
    """(frame count, sections) of a Bend Angle conversion from the modifier's own inputs"""
    t = _withRef(P, it, c)
    nr = _ownRingCount(P, t, c)
    fr6, anc = _baseFr(c)
    ex = [x for x in activeExtras(P, t) if x.kind != 'mask']
    ev = TA.evaluator(c, t.p)
    F = _frames(P, t, c, nr, ev)[0]
    return nr, _bendFr(t, c, anc, fr6, ex, ev, SUB.moved(t.p), [f.p for f in F])


def _decInputs(P, it, c):
    """the settings _bendFr reads besides the geometry (JSON-ready): two halves must have the same"""
    ex = [x for x in activeExtras(P, it) if x.kind != 'mask']
    moved = SUB.moved(it.p)
    step = tubeStep(P, it)
    return [bool(truthy(it.p.get('collapse'))), it.p.get('tipLen'), bool(c.closed), len(c.anchors), len(it.profile or []),
            bendOf(it.p), [[x.kind, curlTurns(x) if x.kind == 'curl' else js_or(x.p.get('freq'), 1)] for x in ex],
            bool(moved), [[r[1], bool(r[2]), bool(r[3]), bool(r[4])] for r in SUB.rows(it.p)] if moved else [],
            TA.evaluator(c, it.p) is not None, list(_baseFr(c)[1]),
            step if isinstance(step, (int, float)) and not isinstance(step, bool) else None]


def _arcPts(c, k=33):
    """k points of curve c evenly by arc length"""
    from bisect import bisect_right
    S = c.samples; arc = c.arc; tot = arc[-1]; out = []
    for i in range(k):
        d = tot * i / (k - 1)
        j = min(max(bisect_right(arc, d) - 1, 0), len(S) - 2); g = arc[j + 1] - arc[j]
        out.append(S[j].p.clone().lerp(S[j + 1].p, clamp((d - arc[j]) / g, 0, 1) if g > 0 else 0))
    return out


def _mirrorPair(P, x, cx, it, c):
    """the axis across which modifier x (positive side) and modifier `it` (negative side) are mirror images, by their
    curves; else None"""
    from .rows import mirP, mirSide, shareTol
    if x is it or cx is None or c is None or cx is c or bendOf(x.p) != bendOf(it.p) or len(x.profile or []) != len(it.profile or []):
        return None
    if cx.closed != c.closed or len(cx.anchors) != len(c.anchors) or len(cx.samples) < 2 or len(c.samples) < 2 or not cx.arc or not c.arc:
        return None
    tol = shareTol(P, max(cx.arc[-1], c.arc[-1]))
    pa = [a.pos for a in cx.anchors]; pb = [a.pos for a in c.anchors]
    for ax in ('x', 'y', 'z'):
        if mirSide(P, pa, ax, tol) <= 0 or mirSide(P, pb, ax, tol) >= 0:
            continue
        if all(mirP(P, p, ax).distanceTo(q) <= tol for p, q in zip(pa, pb)) and \
                all(mirP(P, p, ax).distanceTo(q) <= tol for p, q in zip(_arcPts(cx), _arcPts(c))):
            return ax
    return None


def _partners(P, it, c):
    """[(modifier, its curve, axis)]: the live Bend Angle modifiers whose decisions `it` may take"""
    if not (bendOf(it.p) > 0) or c is None:
        return []
    out = []
    for x in P.tubes():
        if x.id == it.id:
            continue
        cx = P.items.get(x.src)
        ax = _mirrorPair(P, x, cx, it, c)
        if ax is not None:
            out.append((x, cx, ax))
    return out


def _ringsFit(P, ra, rb, ax, tol):
    """every section of rb holds the mirror images of the points of ra's, and only those (within tol)"""
    from .rows import mirP
    if len(ra) != len(rb):
        return False
    for A, B in zip(ra, rb):
        MA = [mirP(P, p, ax) for p in A]
        if not MA or not B:
            return False
        if any(min(q.distanceTo(p) for p in MA) > tol for q in B) or any(min(q.distanceTo(p) for q in B) > tol for p in MA):
            return False
    return True


def _stashDecisions(P, it, c, sh):
    """the sections p['bendShare'] keeps from the partner converted first, when its edges still match"""
    from .rows import mirSide, nearly, shareTol
    try:
        nr = int(sh['nr']); fr = [float(v) for v in sh['fr']]; edges = [P.items.get(i) for i in sh['edges']]; inp = sh['inp']
    except (KeyError, TypeError, ValueError):
        return None
    if len(fr) < 2 or not edges or any(e is None or getattr(e, 'type', None) != 'curve' or len(e.anchors) != len(fr) for e in edges):
        return None
    t = _withRef(P, it, c)
    if not nearly(inp, _decInputs(P, t, c)):
        return None
    rb = ringsAt(P, t, c, fr, nr)
    if len(rb) != len(fr):
        return None
    tol = shareTol(P, c.arc[-1])
    pa = [a.pos for e in edges for a in e.anchors]; pb = [a.pos for a in c.anchors]
    ra = [[e.anchors[k].pos for e in edges] for k in range(len(fr))]
    for ax in ('x', 'y', 'z'):
        if mirSide(P, pa, ax, tol) > 0 and mirSide(P, pb, ax, tol) < 0 and _ringsFit(P, ra, rb, ax, tol):
            return nr, fr, ('stash', tuple(e.id for e in edges))
    return None


def _decide(P, it, c, seen):
    from .rows import nearly, shareTol
    tol = shareTol(P, c.arc[-1])
    mine = None
    for x, cx, ax in _partners(P, it, c):
        if x.id in seen:
            continue
        nr, fr, _src = bendDecisions(P, x, cx, seen + (it.id,))
        t = _withRef(P, it, c); tx = _withRef(P, x, cx)
        if mine is None:
            mine = _decInputs(P, t, c)
        if nearly(_decInputs(P, tx, cx), mine) and _ringsFit(P, ringsAt(P, tx, cx, fr, nr), ringsAt(P, t, c, fr, nr), ax, tol):
            return nr, list(fr), ('live', x.id)
    sh = it.p.get('bendShare')
    if isinstance(sh, dict):
        got = _stashDecisions(P, it, c, sh)
        if got is not None:
            return got
    nr, fr = _ownDecisions(P, it, c)
    return nr, fr, None


def bendDecisions(P, it, c, seen=()):
    """(frame count, sections, source) of a Bend Angle conversion of `it`: its mirror partner's (source ('live', its id)
    or ('stash', the partner's edge ids)) when it is the negative half of an Apply Symmetry pair, else its own (None)"""
    key = planKey(P, it)
    got = _DEC_CACHE.get(key)
    if got is not None:
        _DEC_CACHE.pop(key); _DEC_CACHE[key] = got
        return got[0], list(got[1]), got[2]
    got = _decide(P, it, c, seen)
    _DEC_CACHE[key] = (got[0], tuple(got[1]), got[2])
    while len(_DEC_CACHE) > _PLAN_CACHE_MAX:
        _DEC_CACHE.pop(next(iter(_DEC_CACHE)))
    return got[0], list(got[1]), got[2]


def _shareKey(P, it):
    """what bendDecisions reads besides `it` itself: the partners' own inputs, the kept partner edges and their rows"""
    if not (bendOf(it.p) > 0):
        return None
    c = P.items.get(it.src)
    if c is None or len(c.samples) < 2 or not c.arc:
        return None
    live = tuple((x.id, ax, planKey(P, x, share=False)) for x, _cx, ax in _partners(P, it, c))
    st = None
    sh = it.p.get('bendShare')
    if isinstance(sh, dict) and isinstance(sh.get('edges'), list):
        es = []
        for i in sh['edges']:
            e = P.items.get(i) if isinstance(i, int) else None
            if e is None or getattr(e, 'type', None) != 'curve':
                es.append((i, None)); continue
            tp = getattr(e, 'bendTape_', None)
            es.append((i, tuple((repr(a.pos.x), repr(a.pos.y), repr(a.pos.z)) for a in e.anchors), tp[1] if tp else None))
        st = tuple(es)
    return live, st


def _stashFor(P, it, c, nr, fr, made):
    """on Convert of `it` (positive half): its sections go to the live negative halves that take its decisions"""
    from .rows import nearly, shareTol
    inp = None
    for y in list(P.tubes()):
        if y.id == it.id:
            continue
        cy = P.items.get(y.src)
        ax = _mirrorPair(P, it, c, y, cy)
        if ax is None:
            continue
        ty = _withRef(P, y, cy)
        if inp is None:
            inp = _decInputs(P, it, c)
        if not nearly(_decInputs(P, ty, cy), inp) or \
                not _ringsFit(P, ringsAt(P, it, c, fr, nr), ringsAt(P, ty, cy, fr, nr), ax, shareTol(P, max(c.arc[-1], cy.arc[-1]))):
            continue
        y.p = {**y.p, 'bendShare': {'nr': int(nr), 'fr': [float(v) for v in fr], 'edges': [e.id for e in made], 'inp': inp}}
        y.dirty = True


def _convertCovered(P, it, deg) -> bool:
    """fork.40: exact one-off Even Loops / Proxy Shell cover check for real Convert (never mutates P)."""
    if not any(x.type in ('even', 'shell') and x.visible is not False and x.mask is not None
               and ((x.type == 'shell' and truthy(getattr(x, 'baked', None)))
                    or (x.type == 'even' and (not x.p or x.p.get('relax') is not True)))
               for x in P.items.values()):
        return False
    try:
        import copy
        from .rows import buildRowTables
        from .scene import settle, spread_changed
        Q = copy.deepcopy(P)
        q_it = Q.items.get(it.id)
        if q_it is None:
            return False
        made, _msg, _info = _convertTube(Q, q_it, bend=deg, want_info=False)
        if not made:
            return False
        settle(Q)
        ctx = buildRowTables(Q)
        if ctx.STALE_CURVES:
            ctx = buildRowTables(Q, changed=sorted(spread_changed(Q, sorted(ctx.STALE_CURVES))), ctx=ctx)
        covered = getattr(ctx, 'BEND_COVERED', ())
        return any(e.id in covered for e in made)
    except Exception:                                              # a failed check must not leave Bend on a covered lock:
        return True                                                # convert at 0°, exactly as fork.36 would


def convertTube(P, it, bend=None):
    """port of convertTube (hair-modeler.clean.html:10100). Convert to the usual workflow: a curve along every profile
    corner (anchors where the source curve has them, plus a few more where it has only a few), closed walls between
    neighbouring corners; with the tip collapsed all curves end in one shared anchor. Corners glued in the profile at a
    section share one anchor there (a common trunk — where they come apart along the lock, the edges fork in a smooth
    Y); edges glued along the whole lock are one edge. Every anchor gets its cross-section (a.sec = k, lockSecs) and
    every edge is `para` (buildRowTables' para branch). The modifier and its source curve are removed.
    fork.40: `bend=None` resolves Bend Angle via `bendOf(it.p)` and `tubePlan` (falling back to 0 when rows marks the
    lock 'off' or when `_convertCovered` detects real Even Loops / Proxy Shell cover); numeric `bend` converts directly
    without calling `tubePlan`.

    Returns (the edge curves or None, the toast). The caller then does what the original does after (6808-6810):
    S.asel = [], S.sel = the edges, S.surfDirty (the row tables), regenConversion when a conversion is pending,
    onSelChange (groups.panelsRendered with the last edge) and commit."""
    made, msg, _info = _convertTube(P, it, bend=bend, want_info=False)
    return made, msg


def _convertTube(P, it, bend=None, want_info=False, dec=None):
    c = P.items.get(it.src)
    if c is None or len(c.samples) < 2 or c.arc is None:           # (!c.arc: an empty array is truthy in JS)
        return None, 'The source curve is missing', None
    if len(c.anchors) < 2:                                          # (ours: one anchor never ended the loop below, none raised)
        return None, 'The source curve needs two anchors or more', None
    n = len(it.profile or [])
    if n < 3:                                                       # (ours: a profile of a file; with none nothing was made and the modifier and its curve went)
        return None, 'The profile needs at least 3 points', None
    if bend is None:
        init_deg = bendOf(it.p)
        if init_deg > 0:
            plan = tubePlan(P, it)
            deg = plan.bend if plan is not None else 0.0
            if deg > 0 and _convertCovered(P, it, deg):             # fork.40: exact Even Loops / Proxy Shell cover check
                deg = 0.0
            if deg > 0:
                ensureTubeRef(P, it)
        else:
            deg = 0.0
    else:
        deg = clamp(float(bend), 0.0, BEND_MAX) + 0.0 if isinstance(bend, (int, float)) and not isinstance(bend, bool) and math.isfinite(bend) else 0.0
        if deg > 0:
            ensureTubeRef(P, it)
    tot = js_or(c.arc[len(c.arc) - 1], 1)
    fr = [c.arc[min(k * 24, len(c.arc) - 1)] / tot for k in range(len(c.anchors))]
    anc = fr                                                       # fork.32: the even grid below can miss the anchors
    while len(fr) < 6:
        nx = [fr[0]]
        for k in range(1, len(fr)):
            nx.append((fr[k - 1] + fr[k]) / 2); nx.append(fr[k])
        fr = nx
    # curls and noise need more anchors to keep their shape: about 8 per turn / wave
    ex = [x for x in activeExtras(P, it) if x.kind != 'mask']
    ev = TA.evaluator(c, it.p)                                     # fork.32
    moved = SUB.moved(it.p)                                        # fork.36: keep each edited stretch and its half steps

    cl = None; nr_used = CONVERT_NR
    if deg > 0:                                                     # fork.40: required sections first, optional within SEC_CAP, bendSections, exact rings
        if dec is None:
            dec = bendDecisions(P, it, c)                           # (a mirrored half: its partner's ring count and sections)
        nrB = dec[0]; fr = list(dec[1])
        F = _frames(P, it, c, nrB, ev)[0]
        cl = [f.p for f in F]
        exact = True
        rings = ringsAt(P, it, c, fr, nrB)
        NR = len(rings)
        nr_used = len(F)
    else:
        if ex:
            s = 0
            for x in ex:
                s = s + (curlTurns(x) * 8 if x.kind == 'curl' else js_or(x.p.get('freq'), 1) * 6)
            need = js_min(160, _js_ceil(s) + 4)
            if need > len(fr):
                fr = [k / (need - 1) for k in range(need)]
        if moved:
            rows = SUB.rows(it.p)
            knots = [0.0] + [r[1] for r in rows]
            if knots[-1] != 1:
                knots.append(1.0)
            # Keep anc over sub knots within 1e-9 when the evaluated rings match: TA.sections only evaluates ev(t), and anc matches TA.evaluator's exact knots.
            tol = 1e-9
            eps = 1e-9 * max(1, P.S.scale)
            must = []
            merged = False

            def add_must(t):
                nonlocal merged
                if t in must:
                    return
                near = [u for u in must if abs(t - u) < tol]
                if near:
                    rs = ringsAt(P, it, c, [t, *near], CONVERT_NR)
                    rt = rs[0]
                    if any(max(p.distanceTo(q) for p, q in zip(rt, ru)) <= eps for ru in rs[1:]):
                        merged = True
                        return
                must.append(t)

            for t in fr:
                if t in (0, 1):
                    add_must(t)
            for t in anc:
                add_must(t)
            for k, (_, t, n0, b0, u0) in enumerate(rows, 1):
                if n0 or b0 or u0:
                    for u in (knots[k - 1], (knots[k - 1] + t) / 2, t):
                        add_must(u)
                    if k + 1 < len(knots):
                        for u in ((t + knots[k + 1]) / 2, knots[k + 1]):
                            add_must(u)
            must.sort()
            gap = (max(fr) - min(fr)) * 0.25 / (len(fr) - 1) if len(fr) > 1 else 0
            room = 160 - len(must)
            if not merged:
                pool = [t for t in fr if all(abs(t - u) >= gap for u in must)]
            if merged or len(pool) > max(0, room):
                gap = max(tol, gap)
                pool = []
                for t in sorted(fr):
                    if all(abs(t - u) >= gap for u in must) and (not pool or t - pool[-1] >= tol):
                        pool.append(t)
                if len(pool) > max(0, room):
                    if room <= 0:
                        fr = must
                    else:
                        spans = []
                        j = 0
                        for a, b in zip(must, must[1:]):
                            while j < len(pool) and pool[j] <= a:
                                j += 1
                            start = j
                            while j < len(pool) and pool[j] < b:
                                j += 1
                            if j > start:
                                spans.append([b - a, pool[start:j], 0])
                        for _ in range(room):
                            best = max((s for s in spans if s[2] < len(s[1])), key=lambda s: s[0] / (s[2] + 1), default=None)
                            if best is None:
                                break
                            best[2] += 1
                        picked = [pts[((2 * i + 1) * len(pts)) // (2 * cnt)] for _, pts, cnt in spans if cnt for i in range(cnt)]
                        fr = sorted((*must, *picked))
                else:
                    fr = sorted((*must, *pool))
            fr = TA.sections(fr, must, ev if ev is not None else (lambda t: TA.DEFAULT), cap=160)
        elif ev is not None:
            fr = TA.sections(fr, anc, ev)
        if truthy(it.p.get('collapse')):
            ts = 1 - clamp(nullish(it.p.get('tipLen'), 0.25), 0.01, 1)
            if all(abs(f - ts) > 0.04 for f in fr):
                fr.append(ts); fr.sort()
        # fork.32: evaluate every section once, including narrow changes between the even rings.
        exact = moved or ev is not None
        rings = ringsAt(P, it, c, fr, CONVERT_NR) if exact else tubeRings(P, it, c, CONVERT_NR)
        NR = len(rings)
        if want_info:
            ex_all = activeExtras(P, it)
            nr_used = extraRings(it, ex_all, CONVERT_NR) if ex_all else CONVERT_NR
            cl = getattr(it, 'cl', None)
            if not cl or len(cl) < 2:
                cl = [f.p for f in _frames(P, it, c, CONVERT_NR, ev)[0]]

    def edgeAt(j, f):
        x = clamp(f, 0, 1) * (NR - 1); i = min(math.floor(x), NR - 2)
        return rings[i][j].clone().lerp(rings[i + 1][j], x - i)

    parent = c.parent
    own = it.p.get('step')                                          # (ours, lot 4.7b item 4: the modifier's own loop step; none: as the original)
    if parent is None:
        # the new group takes the conversion settings (loop step…) of a ticked group, else of any hair group that has
        # them — the plain defaults would give a step from the whole model height
        src = _rootSrc(P)
        g = addItem(P, 'group', None); g.name = c.name + ' lock'
        conv = dict(src.conv) if src is not None else {}
        conv['step'] = own if truthy(own) else projectStep(P)       # ({ ...src.conv, step }: a step of src keeps its place)
        g.conv = conv
        if g.id not in P.settings.convChecked:
            P.settings.convChecked.append(g.id)
        P.gen += 1
        parent = g.id
    elif truthy(own):
        # (ours) the lock gets a group of its own inside the curve's, with the curve's group's settings and this step
        g = addItem(P, 'group', parent); g.name = c.name + ' lock'
        g.conv = {**_peekConv(P, c), 'step': own}
        P.gen += 1
        parent = g.id
    tip = None
    if truthy(it.p.get('collapse')):
        if deg > 0:
            end = F[-1].p.clone()                                   # fork.40: end of the displaced centre line
        else:
            end = _frames(P, it, c, CONVERT_NR, ev)[0][-1].p.clone() if moved else c.samples[-1].p   # fork.36
        tip = newAnchor(P, end)
    # the anchors of every edge at every section k: corners glued in the profile there share one anchor (a common
    # trunk — where they come apart along the lock, the edges fork in a smooth Y)
    K = len(fr)
    A = [[None] * K for _j in range(n)]
    for k, f in enumerate(fr):
        if tip is not None and k == K - 1:
            for j in range(n):
                A[j][k] = tip
            continue
        pr = profAt(it, f)
        for j in range(n):
            if A[j][k] is not None:
                continue
            run = gluedRun(pr, j); a = newAnchor(P, rings[k][j] if exact else edgeAt(j, f))   # fork.32, fork.36
            a.sec = k                                               # cross-section k (lockSecs)
            for i in run:
                A[i][k] = a
    # edges glued along the whole lock are one edge
    keep = []
    for j in range(n):
        if not keep or not all(a is A[keep[len(keep) - 1]][k] for k, a in enumerate(A[j])):
            keep.append(j)
    if len(keep) > 1 and all(a is A[keep[0]][k] for k, a in enumerate(A[keep[len(keep) - 1]])):
        keep.pop()
    made = []
    for j in keep:
        nc = makeCurve(P, parent); nc.name = f'{c.name} edge {j + 1}'
        nc.anchors = A[j]
        if tip is not None:
            tip.sec = K - 1
        nc.para = True                                              # anchor k of every edge — one cross-section (buildRowTables)
        if deg > 0:
            nc.bend = float(deg)                                    # fork.40: Bend Angle of this converted edge
        nc.round = nullish(c.round, NEW_CURVE['round']); nc.fair = nullish(c.fair, NEW_CURVE['fair'])   # 1.0.2 (convertTube, 8974): Roundness / Smoothing of the source curve
        nc.dirty = True
        made.append(nc)
    m = len(made)
    surfs = []
    for j in range(m):
        s = makeSurface(P, made[j], made[(j + 1) % m])
        if s is not None:
            s.p['bulge'] = 0
            if want_info:
                surfs.append(s)
    if deg > 0:
        _stashFor(P, it, c, nrB, fr, made)                          # fork.40: the mirrored half still a modifier keeps these sections
    deleteItem(P, it.id); deleteItem(P, c.id)
    P.gen += 1; P.rev += 1
    glued = any(any(any(i != j and a in y.anchors and a is not tip for i, y in enumerate(made)) for a in x.anchors) for j, x in enumerate(made))
    msg = f'Converted: {m} curves and {m} walls (a closed volume lock)' + (' — glued corners make Y forks' if glued else '')
    info = None
    if want_info:
        edge_of = [next((i for i, q in enumerate(keep) if all(a is b for a, b in zip(A[j], A[q]))), 0) for j in range(n)]
        info = {'fr': fr, 'edge_of': edge_of, 'nr': nr_used, 'surfs': surfs, 'cl': cl}
    return made, msg, info
