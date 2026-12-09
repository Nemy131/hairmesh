# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): the two fork additions together on the Wolfcut example — the slide along an anchor's own
# curve (core/ownslide.py) and the delete that follows a symmetric crown's pairs (core/crowntool.symDeletePartners).
# Pure Python, no bpy:  "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_fork_interplay.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import crowntool as CT, edit, hairmesh_io as IO, ownslide as OS   # noqa: E402
from hairmesh.core.crown import crownCurves                         # noqa: E402
from hairmesh.core.curves import rebuild_dirty                      # noqa: E402
from hairmesh.core.selection import Selection                       # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def ordered(P, anchors):
    out, _h = CT.symDeletePartners(P, anchors)
    mate = {a.id: b for a, b in out}
    return [x for a in anchors for x in ((a, mate[a.id]) if a.id in mate else (a,))]


def sym_state(P, k):
    A = {a.id: a for c in P.curves() for a in c.anchors}
    cx = P.S.center.x; worst = 0.0; half = []
    for x, y in k.p['sym']['pairs']:
        a = A.get(x); b = A.get(y)
        if (a is None) != (b is None):
            half.append((x, y))
        if a is not None and b is not None:
            worst = max(worst, abs(a.pos.x + b.pos.x - 2 * cx), abs(a.pos.y - b.pos.y), abs(a.pos.z - b.pos.z))
    return worst, half


P = IO.read_project(EXAMPLE)
k = P.crowns()[0]
rebuild_dirty(P)
CT.crownMakeSymmetric(P, Selection([], []), k, 1)
rebuild_dirty(P)
CT.crownSymSync(P)
mine = {k.low, k.part} | {r['c'].id for r in crownCurves(P, k)}
pairs = {i for pr in k.p['sym']['pairs'] for i in pr}

# 1. no anchor with a pair can slide: a slide never moves one side of the crown alone
A = {a.id: a for c in P.curves() if c.id in mine for a in c.anchors}
sliding = [i for i in pairs if i in A and OS.can_slide(P, A[i])]
check('대칭 크라운의 짝 앵커는 슬라이드 대상 아님', not sliding, str(sliding[:5]))

# 2. a slide on a lock outside the crown, then a delete with pairs on the crown: neither touches the other
lock = None
for c in P.curves():
    if c.id in mine or c.ring or c.junc or len(c.anchors) < 4:
        continue
    a = c.anchors[len(c.anchors) // 2]
    if c in OS.can_slide(P, a):
        W = OS.open_window(P, c, a)
        if W is not None and not W.bad:
            lock = (c, a, W)
            break
check('크라운 밖 락 커브에서 슬라이드할 앵커 찾음', lock is not None)
c, a, W = lock
OS.place(P, W, W.s0 * 0.6)
rebuild_dirty(P)
CT.frameSync(P)
after_slide = ([x.id for x in c.anchors], {i: (o.in_ and o.in_.toArray(), o.out and o.out.toArray()) for i, o in c.ovr.items()}, a.pos.toArray())
w0, h0 = sym_state(P, k)
check('슬라이드 뒤에도 크라운 짝은 거울상', w0 < 1e-6 and not h0, f'{w0:.3g} {h0[:3]}')
inner = next((x for r in crownCurves(P, k) for x in r['c'].anchors[1:-1] if x.id in pairs and abs(x.pos.x - P.S.center.x) > 1), None)
edit.deleteAnchors(P, ordered(P, [inner]), True)
rebuild_dirty(P)
CT.frameSync(P)
now = ([x.id for x in c.anchors], {i: (o.in_ and o.in_.toArray(), o.out and o.out.toArray()) for i, o in c.ovr.items()}, a.pos.toArray())
check('크라운 짝 삭제가 슬라이드한 락 커브를 바꾸지 않음', now == after_slide)
w1, h1 = sym_state(P, k)
check('짝 삭제 뒤 크라운 대칭 유지', w1 < 1e-6 and not h1, f'{w1:.3g} {h1[:3]}')

# 3. deleting with keep shape next to the slid anchor, then sliding again: the slide still opens
nb = c.anchors[c.anchors.index(a) + 1]
if nb is not c.anchors[-1] and len(edit.curvesWith(P, nb)) == 1:
    edit.deleteAnchors(P, ordered(P, [nb]), True)
    rebuild_dirty(P)
    W2 = OS.open_window(P, c, a) if c in OS.can_slide(P, a) else None
    check('Keep Shape 삭제 뒤 같은 앵커 다시 슬라이드 가능', W2 is not None and not W2.bad, str(W2 and W2.bad))
    if W2 is not None and not W2.bad:
        OS.place(P, W2, W2.s0 * 0.5)
        rebuild_dirty(P)
        check('다시 슬라이드 후 커브 샘플 정상', len(c.samples) >= 2 and all(abs(s.p.x) < 1e9 for s in c.samples))

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
for n in failed:
    print('  failed:', n)
sys.exit(1 if failed else 0)
