# SPDX-License-Identifier: GPL-3.0-or-later
"""Baseline of the Profile modifier's output with no per-anchor value (fork.32): the rings, the preview's loops and the
converted curves of a set of locks, written from the code BEFORE the per-anchor thickness and tilt. The unit test
compares every float bit for bit (float.hex), so a modifier without per-anchor values cannot change.

The 'symmetry' digests of noise, curl, curl_thin, curl_follow, curl_still and curl_masked are from fork.35, after the
fix of Apply Symmetry (the copy of Noise and Curls now turns the other way). Every other digest is from 3894239.

In fork.40 lock() sets `bend` to 0 when omitted so these digests continue to test the fork.39 (explicit Bend Angle 0) path.

Do not run --write from 3894239 any more: it would bring back the six digests of the wrong copies.

    python -X utf8 tests/tube_baseline.py                (prints "same")"""
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hairmesh.core import curves, edit, symmetry, tube
from hairmesh.core.vec3 import V3

DATA = Path(__file__).with_name('data') / 'tube_anchor_baseline.json'
SHAPES = {
    'two': [(0.3, 2.0, 0.1), (0.9, 0.2, 0.4)],
    'bend': [(0.2, 2.0, 0.0), (0.7, 1.8, 0.3), (1.1, 1.1, 0.2), (0.8, 0.5, -0.1), (1.0, -0.2, 0.3)],
    'long': [(0.1 + 0.15 * i, 2.0 - 0.3 * i, 0.4 * (-1) ** i * 0.5) for i in range(9)],
}


def lock(shape, profile='Quad', closed=False, extras=(), **p):
    """(P, curve, modifier) of one lock in a group"""
    P = edit.new_project()
    g = edit.addItem(P, 'group', None)
    c = edit.makeCurve(P, g.id)
    c.anchors = [edit.newAnchor(P, V3(*q)) for q in SHAPES[shape]]
    c.closed = closed
    curves.rebuild_dirty(P)
    t = tube.newTube(P, c, tube.builtinProfile(profile))
    t.p = {**t.p, 'bend': 0, **p}
    for kind, xp, mask in extras:
        x = tube.newExtra(P, t, kind)
        x.p = {**x.p, **xp}
        if mask:
            n = len(x.mask)
            x.mask = [((i * 7) % 11 - 5) / 10 for i in range(n)]
    return P, c, t


CASES = {
    'two_quad': dict(shape='two'),
    'bend_quad': dict(shape='bend', r0=0.2, r1=0.12, r2=0.05, rot0=20, rot1=-35, rot2=80),
    'bend_open_tip': dict(shape='bend', profile='Circle', collapse=False, rot2=170),
    'long_tri': dict(shape='long', profile='Triangle', rot1=45, tipLen=0.4),
    'closed': dict(shape='bend', closed=True, collapse=False),
    'noise': dict(shape='bend', extras=(('noise', {'freq': 3}, False),), rot0=15),
    'curl': dict(shape='bend', extras=(('curl', {'smooth': 0.4, 'shrink': 0.5}, False),)),
    'curl_thin': dict(shape='bend', extras=(('curl', {'thin': 0.8, 'follow': True}, False),)),
    'curl_follow': dict(shape='bend', extras=(('curl', {'follow': True, 'phase': 40, 'spin': -25}, False),), rot1=30),
    'curl_still': dict(shape='long', extras=(('curl', {'follow': False, 'phase': -70, 'spin': 15}, False),)),
    'curl_masked': dict(shape='long', extras=(('mask', {}, True), ('curl', {'follow': True, 'phase': 120, 'spin': 60}, False))),
    'paint': dict(shape='long', extras=(('thick', {}, True), ('twist', {'deg': 120}, True)), rot2=30),
}


def digest(v):
    return hashlib.sha256(json.dumps(v).encode()).hexdigest()


def points(ps):
    return [[q.x.hex(), q.y.hex(), q.z.hex()] for q in ps]


def outputs(case):
    """{what: digest} of everything the modifier makes"""
    out = {}
    P, c, t = lock(**CASES[case])
    out['rings'] = digest([points(R) for R in tube.tubeRings(P, t, c, tube.TUBE_NR)])
    m, _w = tube.rebuildTube(P, t)
    out['mesh'] = digest([points(m.pos), m.faces])
    rows = tube.tubeRows(P, t)
    out['rows'] = digest([float(x).hex() for x in rows] if rows else None)
    P, c, t = lock(**CASES[case])
    made, msg = tube.convertTube(P, t)
    out['convert'] = digest([msg, [[points([a.pos for a in k.anchors]), [getattr(a, 'sec', None) for a in k.anchors]] for k in made]])
    P, c, t = lock(**CASES[case])
    g = P.groups()[0]
    g.sym = {**(g.sym or {}), 'on': True, 'axis': 'x'}
    symmetry.applySymmetry(P, g)
    curves.rebuild_dirty(P)
    out['symmetry'] = digest([[points(R) for R in tube.tubeRings(P, k, P.items[k.src], 24)] for k in P.tubes()])
    return out


if __name__ == '__main__':
    got = {k: outputs(k) for k in CASES}
    if '--write' in sys.argv:
        DATA.write_text(json.dumps(got, indent=1) + '\n', encoding='utf8')
        print('written', DATA)
    else:
        print('same' if got == json.loads(DATA.read_text(encoding='utf8')) else 'DIFFERENT')
