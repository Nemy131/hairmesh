# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.34: Select's Ctrl+Shift handle brush.
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_select_handle_brush.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB, brush as BR, edit, groups as G   # noqa: E402
from hairmesh.core.duplicate import makeDisc                         # noqa: E402
from hairmesh.core.walls import makeSurface                         # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, parent, x):
    c = edit.makeCurve(P, parent)
    for k in range(3):
        c.anchors.append(edit.newAnchor(P, V3(x, k, 0)))
    c.dirty = True; P.gen += 1
    return c


P = edit.new_project()
g = G.createGroup(P, None, 'G')
a, b, c = [curve(P, g.id, x) for x in range(3)]
w = makeSurface(P, a, b)
ALL = edit.anchorList(P)
sel = [a.anchors[0].id, c.anchors[2].id]
check('One curve', set(AB.limitAnchors(P, AB.SELECTED, [b.id], [], ALL)) == set(b.anchors))
check('Wall', set(AB.limitAnchors(P, AB.SELECTED, [w.id], [], ALL)) == set(a.anchors + b.anchors))
check('Anchors only', {p.id for p in AB.limitAnchors(P, AB.SELECTED, [], sel, ALL)} == set(sel))
check('Group only', AB.limitAnchors(P, AB.SELECTED, [g.id], [], ALL) == [])
check('Nothing selected', AB.limitAnchors(P, AB.SELECTED, [], [], ALL) == [])
disc = makeDisc(P, V3(5, 5, 5), V3(0, 1, 0), 0.4, 0.2)
ring_anchors = {p.id for i in disc.rings for p in P.items[i].anchors}
ALL2 = edit.anchorList(P, [disc.id])
got = AB.limitAnchors(P, AB.SELECTED, [disc.id], [], ALL2)
check('NURBS disc gives its ring anchors only', got and {p.id for p in got} == ring_anchors, len(got))
tube = edit.addItem(P, 'tube', g.id, {'src': b.id, 'profile': [], 'p': {}, 'dirty': True})
check('Profile modifier only', AB.limitAnchors(P, AB.SELECTED, [tube.id], [], ALL2) == [])
check('Group and profile modifier only', AB.limitAnchors(P, AB.SELECTED, [g.id, tube.id], [], ALL2) == [])
check('Only visible anchors', AB.limitAnchors(P, AB.SELECTED, [w.id], [], b.anchors[1:]) == b.anchors[1:])
check('All still ignores the selection', AB.limitAnchors(P, 'ALL', [b.id], [], ALL) == ALL and len(ALL) == 9)

check('Ctrl+Shift', BR.selectHandleKeys(True, True, False))
check('Ctrl alone', not BR.selectHandleKeys(False, True, False))
check('Shift alone', not BR.selectHandleKeys(True, False, False))
check('Ctrl+Shift+Alt', not BR.selectHandleKeys(True, True, True))
check('Ctrl+Shift+OS', not BR.selectHandleKeys(True, True, False, True))


def idle(t, v, expected, shift=True, ctrl=True, alt=False):
    result = BR.selectHandleIdle(t, v, shift, ctrl, alt)
    check(f'{t} {v} -> {expected}', result == expected, result)


idle('MOUSEMOVE', 'NOTHING', 'keep')
idle('INBETWEEN_MOUSEMOVE', 'NOTHING', 'keep')
idle('MOUSEMOVE', 'NOTHING', 'end', shift=False, ctrl=False)
idle('LEFT_SHIFT', 'RELEASE', 'end', shift=False)
idle('LEFT_CTRL', 'PRESS', 'keep')
idle('LEFTMOUSE', 'PRESS', 'keep')
idle('Z', 'PRESS', 'end')
idle('Z', 'RELEASE', 'keep')
idle('RIGHTMOUSE', 'PRESS', 'end')
idle('WHEELUPMOUSE', 'PRESS', 'end')
idle('TIMER', 'NOTHING', 'keep', shift=False, ctrl=False)
idle('TIMER_REPORT', 'NOTHING', 'keep', shift=False, ctrl=False)
idle('NONE', 'NOTHING', 'keep', shift=False, ctrl=False)
idle('WINDOW_DEACTIVATE', 'NOTHING', 'end')
idle('LEFT_ALT', 'PRESS', 'end', alt=True)

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
sys.exit(1 if failed else 0)
