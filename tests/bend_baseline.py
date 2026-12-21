# SPDX-License-Identifier: GPL-3.0-or-later
"""Baseline of Bend Angle 0 (fork.40): with `bend` = 0 on the modifier every output must stay bit for bit what fork.39
(origin/main 99e809a) made — the rings, the preview's loops, the converted curves, the row tables after Convert, the
saved file and the file read back and saved again. Written by running this file on a copy of fork.39 (where the `bend`
key is not read at all). The unit test (test_bend_density) compares every float bit for bit (float.hex).

    python -X utf8 tests/bend_baseline.py                (prints "same")
    python -X utf8 tests/bend_baseline.py --write        (only on fork.39 code)"""
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))

from tube_baseline import CASES as TUBE_CASES, SHAPES, digest, lock as _lock, points  # noqa: E402
from hairmesh.core import curves, hairmesh_io as IO, rows, tube  # noqa: E402
from hairmesh.core import tubeanchor as TA, tubesub as SUB  # noqa: E402
from hairmesh.core.scene import settle  # noqa: E402

DATA = Path(__file__).with_name('data') / 'bend_zero_baseline.json'
SHAPES.setdefault('hook', [(0.0, 2.0, 0.0), (0.0, 1.0, 0.0), (0.05, 0.6, 0.0), (0.5, 0.45, 0.0), (0.6, 0.9, 0.1)])
CASES = {**TUBE_CASES,
         'hook_circle': dict(shape='hook', profile='Circle', step=0.08),
         'hook_dev0': dict(shape='hook', step=0.06),
         'curl_fine': dict(shape='bend', step=0.05, extras=(('curl', {'follow': True}, False),))}
EDITS = ('tilt', 'moved')


def lock(case, bend=0):
    kw = dict(CASES[case])
    P, c, t = _lock(**kw)
    if case == 'hook_dev0':
        P.groups()[0].conv = {**(P.groups()[0].conv or {}), 'dev': 0}
    if bend is not None:
        t.p = {**t.p, 'bend': bend}
    return P, c, t


def edited(P, c, t, how):
    if how == 'tilt':
        t.p = TA.edited(c, t.p, [c.anchors[1].id], s=1.3, r=82, f=0.35)
    elif how == 'moved':
        p = SUB.made(P, t, 4)
        t.p = SUB.placed(p, {1: (0.05, -0.02, 0.01), 2: (-0.03, 0.04, 0.0)})
    t.dirty = True


def table(P, made):
    settle(P)
    T = rows.buildRowTables(P).T
    return [points(T[e.id].rows) if T.get(e.id) is not None else None for e in made]


def outputs(case, how=None, bend=0):
    out = {}
    P, c, t = lock(case, bend)
    if how:
        edited(P, c, t, how)
    out['rings'] = digest([points(R) for R in tube.tubeRings(P, t, c, tube.TUBE_NR)])
    fs = tube.tubeRows(P, t)
    out['rows'] = digest([float(x).hex() for x in fs] if fs else None)
    P, c, t = lock(case, bend)
    if how:
        edited(P, c, t, how)
    made, msg = tube.convertTube(P, t)
    out['convert'] = digest([msg, [[points([a.pos for a in k.anchors]), [getattr(a, 'sec', None) for a in k.anchors]] for k in made or ()]])
    curves.rebuild_dirty(P)
    out['tables'] = digest(table(P, made or ()))
    text = IO.project_file_text(P)
    out['save'] = digest(text)
    Q = IO.load_project_text(text)
    out['reload'] = digest(IO.project_file_text(Q))
    return out


def everything(bend=0):
    got = {k: outputs(k, None, bend) for k in CASES}
    for how in EDITS:
        for k in ('bend_quad', 'hook_circle'):
            got[f'{k}+{how}'] = outputs(k, how, bend)
    return got


if __name__ == '__main__':
    got = everything()
    if '--write' in sys.argv:
        DATA.write_text(json.dumps(got, indent=1) + '\n', encoding='utf8')
        print('written', DATA)
    else:
        want = json.loads(DATA.read_text(encoding='utf8'))
        bad = [f'{k}.{w}' for k in want for w in want[k] if got.get(k, {}).get(w) != want[k][w]]
        print('same' if not bad and set(got) == set(want) else 'DIFFERENT ' + ', '.join(bad))
