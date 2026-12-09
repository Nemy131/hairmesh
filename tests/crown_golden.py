# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): what the crown's Create and its click make (core/crowntool.createCrown), as a text that
# compares bit for bit — tests/test_crown_dome.py checks the reference crown's path against tests/data/crown_golden.json,
# written from the code before the dome (1.2.0+fork.3):
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/crown_golden.py --write
import json
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from hairmesh.core import crowntool as CT, edit, hairmesh_io as IO  # noqa: E402
from hairmesh.core.curves import rebuild_dirty                      # noqa: E402
from hairmesh.core.selection import Selection                       # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
GOLDEN = os.path.join(HERE, 'data', 'crown_golden.json')
# (the clicked point, the face normal there): None — Create; the top, a side, the back of the example's head
CASES = {'create': None, 'top': ((0.0, 1309.0, -40.0), (0.0, 1.0, 0.0)), 'side': ((161.9, 1066.7, -30.3), (0.8, -0.164, 0.578)),
         'back': ((10.0, 1150.0, -220.0), (0.05, 0.1, -0.99))}


def made(case, sym, head_shown=True):
    """createCrown as ops_crown.make_crown calls it, on a fresh read of the example: every curve of the new crown's
    group (name, connector, anchor ids, positions, attachments) and the crown's parameters, floats as their repr"""
    P = IO.read_project(EXAMPLE)
    rebuild_dirty(P)
    sel = Selection([], [])
    tn = CASES[case]
    target = V3(*tn[0]) if tn else None
    normal = V3(*tn[1]).normalize() if tn else None
    k, msg = CT.createCrown(P, sel, target, normal, sym=sym, head_shown=head_shown, s0=CT.fitStart(P, head_shown),
                            bare=CT.fitSeed(P) if P.head is not None else 1)
    rebuild_dirty(P)
    out = {'msg': msg, 'sel': [list(sel.items), list(sel.anchors)], 'crown': {'part': k.part, 'low': k.low, 'p': json.loads(json.dumps(k.p))},
           'group': P.items[k.parent].name, 'curves': []}
    for c in P.curves():
        if c.parent != k.parent:
            continue
        out['curves'].append({'id': c.id, 'name': c.name, 'conn': c.conn, 'closed': c.closed,
                              'anchors': [[a.id, repr(a.pos.x), repr(a.pos.y), repr(a.pos.z), [a.att.c, repr(a.att.t)] if a.att is not None else None]
                                          for a in c.anchors],
                              'samples': len(c.samples), 'last': [repr(v) for v in (c.samples[-1].p.x, c.samples[-1].p.y, c.samples[-1].p.z)] if c.samples else None})
    return out


def everything():
    return {f'{case}/sym={int(sym)}/head={int(shown)}': made(case, sym, shown)
            for case in CASES for sym in (True, False) for shown in (True, False)}


if __name__ == '__main__':
    data = everything()
    if '--write' in sys.argv:
        os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
        with open(GOLDEN, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        print('written', GOLDEN, len(data), 'cases')
    else:
        with open(GOLDEN, encoding='utf-8') as f:
            want = json.load(f)
        bad = [k for k in sorted(set(want) | set(data)) if want.get(k) != data.get(k)]
        print('same' if not bad else f'DIFFERENT: {bad}')
        sys.exit(1 if bad else 0)
