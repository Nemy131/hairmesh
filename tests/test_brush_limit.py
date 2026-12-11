# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh) 1.2.0+fork.8: unit tests of the anchor Brush's Affect (core/anchorbrush.py limitAnchors):
# Selection (the original brushAnchors), Selected Groups, Selected Anchors; fork.13: All.
#   "<Blender 5.3>/5.3/python/bin/python.exe" -X utf8 tests/test_brush_limit.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import anchorbrush as AB, edit, groups as G      # noqa: E402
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


def ids(anchors):
    return {a.id for a in anchors}


def aids(*cs):
    return {a.id for c in cs for a in c.anchors}


P = edit.new_project()
g1 = G.createGroup(P, None, 'G1')
g1s = G.createGroup(P, g1.id, 'G1 sub')
g2 = G.createGroup(P, None, 'G2')
c1 = curve(P, g1.id, 0); c2 = curve(P, g1.id, 1); c3 = curve(P, g1s.id, 2)
c4 = curve(P, g2.id, 3); c5 = curve(P, None, 4); c6 = curve(P, None, 5)
w = makeSurface(P, c1, c2)
ALL = edit.anchorList(P)
check('준비: 앵커 18개', len(ALL) == 18, len(ALL))

# ---- Selection: unchanged (brushAnchors) ----
check('Selection, 선택 없음 = 모든 앵커', ids(AB.limitAnchors(P, 'SELECTION', [], [], ALL)) == ids(ALL))
check('Selection, 커브 선택 = 그 커브만', ids(AB.limitAnchors(P, 'SELECTION', [c4.id], [], ALL)) == aids(c4))
check('Selection = brushAnchors 그대로', ids(AB.limitAnchors(P, 'SELECTION', [c1.id, c5.id], [], ALL)) == ids(AB.brushAnchors(P, [c1.id, c5.id], ALL)))
# fork.11: walls and anchors limit Selection too
check('Selection, wall 선택 = 그 wall의 두 커브', ids(AB.limitAnchors(P, 'SELECTION', [w.id], [], ALL)) == aids(c1, c2))
a5 = c5.anchors[1].id
check('Selection, 앵커 선택 = 그 앵커만', ids(AB.limitAnchors(P, 'SELECTION', [], [a5], ALL)) == {a5})
check('Selection, wall + 커브 + 앵커 = 합친 범위', ids(AB.limitAnchors(P, 'SELECTION', [w.id, c4.id], [a5], ALL)) == aids(c1, c2, c4) | {a5})
check('Selection, 커브 + 앵커 = 커브 앵커 + 선택 앵커', ids(AB.limitAnchors(P, 'SELECTION', [c4.id], [a5], ALL)) == aids(c4) | {a5})
check('Selection, 그룹만 선택 = 이전처럼 모든 앵커', ids(AB.limitAnchors(P, 'SELECTION', [g2.id], [], ALL)) == ids(ALL))

# ---- Selected Groups ----
check('Groups, 선택 없음 = 아무것도 없음', AB.limitAnchors(P, 'GROUP', [], [], ALL) == [])
check('Groups, 그룹 선택 = 하위 그룹까지', ids(AB.limitAnchors(P, 'GROUP', [g1.id], [], ALL)) == aids(c1, c2, c3))
check('Groups, 하위 그룹 선택 = 그 하위 그룹만', ids(AB.limitAnchors(P, 'GROUP', [g1s.id], [], ALL)) == aids(c3))
check('Groups, 커브 선택 = 그 커브의 그룹 전체', ids(AB.limitAnchors(P, 'GROUP', [c2.id], [], ALL)) == aids(c1, c2, c3))
check('Groups, 하위 그룹 커브 선택 = 가장 가까운 그룹(하위)만', ids(AB.limitAnchors(P, 'GROUP', [c3.id], [], ALL)) == aids(c3))
check('Groups, 벽 선택 = 벽의 그룹 전체', ids(AB.limitAnchors(P, 'GROUP', [w.id], [], ALL)) == aids(c1, c2, c3), P.parentOf(w))
check('Groups, 앵커 선택 = 그 앵커 커브의 그룹', ids(AB.limitAnchors(P, 'GROUP', [], [c4.anchors[1].id], ALL)) == aids(c4))
check('Groups, 그룹 밖 커브 선택 = 그 커브만', ids(AB.limitAnchors(P, 'GROUP', [c5.id], [], ALL)) == aids(c5))
check('Groups, 두 그룹 = 합집합', ids(AB.limitAnchors(P, 'GROUP', [c1.id, c4.id], [], ALL)) == aids(c1, c2, c3, c4))
check('Groups, 화면에 없는 앵커는 제외(anchor_list 안에서만)', ids(AB.limitAnchors(P, 'GROUP', [g1.id], [], c1.anchors)) == aids(c1))

# ---- Selected Anchors ----
check('Anchors, 선택 없음 = 아무것도 없음', AB.limitAnchors(P, 'ANCHORS', [c1.id], [], ALL) == [])
sel = [c1.anchors[0].id, c4.anchors[2].id]
check('Anchors = 선택한 앵커만', ids(AB.limitAnchors(P, 'ANCHORS', [], sel, ALL)) == set(sel))
check('Anchors, 커브 선택은 무시', ids(AB.limitAnchors(P, 'ANCHORS', [c5.id], sel, ALL)) == set(sel))

check('안내 문구: Groups·Anchors만', set(AB.NOTHING_TO_LIMIT) == {'GROUP', 'ANCHORS'})

# ---- All (fork.13): the selection is ignored, every anchor shown but a disc's rings ----
for label, si, sa in (('선택 없음', [], []), ('커브 선택', [c4.id], []), ('wall 선택', [w.id], []), ('그룹 선택', [g1.id], []),
                      ('앵커 선택', [], [c5.anchors[0].id]), ('전부 섞어 선택', [c1.id, w.id, g2.id], [a5])):
    check(f'All, {label} = 화면의 모든 앵커', ids(AB.limitAnchors(P, 'ALL', si, sa, ALL)) == ids(ALL))
check('All, 화면에 없는 앵커는 제외(anchor_list 안에서만)', ids(AB.limitAnchors(P, 'ALL', [c1.id], [], c4.anchors)) == aids(c4))
ring = curve(P, None, 6); ring.ring = 'disc-x'                     # (a NURBS disc's ring curve: in anchor_list while the disc is selected)
check('All, 디스크 링 앵커는 제외', ids(AB.limitAnchors(P, 'ALL', [], [], ALL + list(ring.anchors))) == ids(ALL))
check('All은 안내 문구 없음(항상 대상 있음)', 'ALL' not in AB.NOTHING_TO_LIMIT)

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
sys.exit(1 if failed else 0)
