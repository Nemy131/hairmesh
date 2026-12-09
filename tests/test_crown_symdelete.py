# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of deleting on a symmetric crown (core/crowntool.symDeletePartners,
# symDeletePartnerCurves): the pair of a deleted anchor, the mirror of a deleted crown curve go too. Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_crown_symdelete.py
# HM_EXAMPLE = the Wolfcut .hairmesh (its crown, made symmetric here).
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import crowntool as CT, edit, hairmesh_io as IO  # noqa: E402
from hairmesh.core.crown import crownCurves                         # noqa: E402
from hairmesh.core.curves import rebuild_dirty                      # noqa: E402
from hairmesh.core.selection import Selection                       # noqa: E402

EXAMPLE = os.environ.get('HM_EXAMPLE') or r'D:\work\아무거나\ZN\Stylized HairMesh Creator HTML V1.0.2\Examples\ExampleProject-Wolfcut.hairmesh'
RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def partners(P, anchors):
    """symDeletePartners as (the pairs to add, the pairs held)"""
    out, held = CT.symDeletePartners(P, anchors)
    return [b for _a, b in out], held


def ordered(P, anchors):
    """the delete list as ops_select.delete_selection makes it: each pair right after its anchor"""
    out, _h = CT.symDeletePartners(P, anchors)
    mate = {a.id: b for a, b in out}
    return [x for a in anchors for x in ((a, mate[a.id]) if a.id in mate else (a,))]


def fresh(sym=True):
    P = IO.read_project(EXAMPLE)
    k = P.crowns()[0]
    rebuild_dirty(P)
    if sym:
        msg = CT.crownMakeSymmetric(P, Selection([], []), k, 1)
        rebuild_dirty(P)
        CT.crownSymSync(P)                                          # (the first sync records)
    return P, k


def in_curves(P, aid):
    return any(a.id == aid for c in P.curves() for a in c.anchors)


def pair_map(k):
    pm = {}
    for x, y in k.p['sym']['pairs']:
        pm[x] = y; pm[y] = x
    return pm


def inner_paired(P, k):
    """(anchor, its pair) of a crown curve, inside it (neither end), off the plane"""
    pm = pair_map(k)
    for r in crownCurves(P, k):
        c = r['c']
        for a in c.anchors[1:-1]:
            if a.id in pm and abs(a.pos.x - P.S.center.x) > 1:
                return c, a, P.anchors.get(pm[a.id]) or next(b for h in P.curves() for b in h.anchors if b.id == pm[a.id])
    return None


def mirrored_ok(P, k):
    """every pair whose two anchors are still on curves: mirror images across X = center.x"""
    cx = P.S.center.x; worst = 0.0; half = []
    A = {a.id: a for c in P.curves() for a in c.anchors}
    for x, y in k.p['sym']['pairs']:
        a = A.get(x); b = A.get(y)
        if (a is None) != (b is None):
            half.append((x, y))
        if a is not None and b is not None:
            worst = max(worst, abs(a.pos.x + b.pos.x - 2 * cx), abs(a.pos.y - b.pos.y), abs(a.pos.z - b.pos.z))
    return worst, half


# ---- the pair of an anchor ----
P, k = fresh()
w0, h0 = mirrored_ok(P, k)
check('대칭 크라운 만든 직후 모든 짝이 거울상', w0 < 1e-6 and not h0, f'{w0:.3g}, half {h0[:3]}')
got = inner_paired(P, k)
check('짝이 있는 크라운 커브 내부 앵커 찾음', got is not None)
c, a, b = got
add, held = partners(P, [a])
check('짝 앵커가 함께 삭제 대상', [x.id for x in add] == [b.id] and not held, f'{[x.id for x in add]} vs {b.id}, held {[x.id for x in held]}')
check('짝을 둘 다 고르면 더할 것 없음', partners(P, [a, b]) == ([], []))
edit.deleteAnchors(P, [a] + add, False)
rebuild_dirty(P)
w1, h1 = mirrored_ok(P, k)
check('삭제 후 양쪽 앵커 모두 커브에서 빠짐', not in_curves(P, a.id) and not in_curves(P, b.id))
check('삭제 후 한쪽만 남은 짝 없음, 나머지 거울상 유지', w1 < 1e-6 and not h1, f'{w1:.3g}, half {h1[:3]}')
unp = CT._unpaired(P, k, k.p['sym'])
check('삭제로 짝 없는 앵커가 생기지 않음', not unp, str([x.id for x in unp][:5]))
# the sync after the delete: a remaining pair still drives the other
pm = pair_map(k)
A = {x.id: x for h in P.curves() for x in h.anchors}
x = next(A[i] for i in pm if i in A and pm[i] in A and abs(A[i].pos.x - P.S.center.x) > 1)
y = A[pm[x.id]]
x.pos.y += 3.0
said = []
CT.crownSymSync(P, said)
check('삭제 후에도 남은 짝은 이동이 따라감', abs(y.pos.y - x.pos.y) < 1e-9 and not said, f'{x.pos.y} {y.pos.y} {said}')

# ---- keep shape ----
P, k = fresh()
c, a, b = inner_paired(P, k)
edit.deleteAnchors(P, [a] + partners(P, [a])[0], True)
rebuild_dirty(P)
w2, h2 = mirrored_ok(P, k)
mc = next(r['c'] for r in crownCurves(P, k) if r['c'] is not c and any(pm_ in {z.id for z in r['c'].anchors} for pm_ in [pair_map(k).get(z.id) for z in c.anchors] if pm_))
s1 = sorted((round(2 * P.S.center.x - s.p.x, 3), round(s.p.y, 3), round(s.p.z, 3)) for s in c.samples)
s2 = sorted((round(s.p.x, 3), round(s.p.y, 3), round(s.p.z, 3)) for s in mc.samples)
dev = max(abs(p[i] - q[i]) for p, q in zip(s1, s2) for i in range(3)) if len(s1) == len(s2) else float('inf')
check('Keep Shape: 짝도 삭제, 두 커브가 거울상', not in_curves(P, b.id) and not h2 and dev < 1e-2, f'dev {dev:.3g}')

# ---- the middle (on the plane): no pair ----
P, k = fresh()
mid = set(k.p['sym']['mid'])
part = P.items[k.part]
ma = next((x for r in crownCurves(P, k) for x in r['c'].anchors if x.id in mid and x not in part.anchors), None) or part.anchors[0]
check('가운데(대칭면) 앵커는 짝 없음', partners(P, [ma]) == ([], []), str(ma.id))

# ---- the lower connector: a pair that roots locks of other groups is held, one only the crown uses goes ----
def outside(P, k):
    mine = {k.low, k.part} | {r['c'].id for r in crownCurves(P, k)}
    return {c.id: [a.id for a in c.anchors] for c in P.curves() if c.id not in mine}


P, k = fresh()
low = P.items[k.low]
pm = pair_map(k)
mine = {k.low, k.part} | {r['c'].id for r in crownCurves(P, k)}


def users(a):
    return [c for c in edit.curvesWith(P, a) if c.id not in mine]


A = {a.id: a for a in low.anchors}
case_held = next((a for a in low.anchors if a.id in pm and pm[a.id] in A and users(A[pm[a.id]])), None)
case_free = next((a for a in low.anchors if a.id in pm and pm[a.id] in A and not users(A[pm[a.id]])), None)
check('연결선 앵커 두 경우를 찾음(짝이 락 뿌리 / 아님)', case_held is not None and case_free is not None, f'{case_held and case_held.id} {case_free and case_free.id}')
add, held = partners(P, [case_held])
check('짝이 다른 그룹 락의 뿌리면 남김', add == [] and [x.id for x in held] == [pm[case_held.id]], f'add {[x.id for x in add]} held {[x.id for x in held]}')
before = outside(P, k)
sel_out = {c.id for c in edit.curvesWith(P, case_held) if c.id not in mine}
edit.deleteAnchors(P, [case_held] + add, False)
after = outside(P, k)
changed = sorted(i for i in before if before[i] != after.get(i) and i not in sel_out)
check('짝을 남기면 반대쪽 락 커브는 그대로', not changed, str(changed[:5]))
P, k = fresh()
A = {a.id: a for c in P.curves() for a in c.anchors}
fa = A[case_free.id]
add, held = partners(P, [fa])
check('짝이 크라운에만 쓰이면 함께 삭제', [x.id for x in add] == [pm[fa.id]] and not held, f'add {[x.id for x in add]} held {[x.id for x in held]}')
before = outside(P, k)
sel_out = {c.id for c in edit.curvesWith(P, fa) if c.id not in mine}
edit.deleteAnchors(P, [fa] + add, False)
after = outside(P, k)
changed = sorted(i for i in before if before[i] != after.get(i) and i not in sel_out)
check('그때도 고르지 않은 크라운 밖 커브는 그대로', not changed and not in_curves(P, pm[fa.id]), str(changed[:5]))

# ---- Keep Shape with anchors of both sides selected (not pairs): the two curves still mirror ----
P, k = fresh()
c, a, b = inner_paired(P, k)
rads = [r['c'] for r in crownCurves(P, k)]
mate = next(h for h in rads if any(z.id == b.id for z in h.anchors))
pm = pair_map(k)
x1 = next(z for z in c.anchors[1:-1] if z.id in pm)
y2 = next(z for z in reversed(mate.anchors[1:-1]) if z.id in pm and pm[z.id] != x1.id)
lst = ordered(P, [x1, y2])
check('양쪽에서 서로 다른 앵커: 짝이 바로 뒤에 붙음', [z.id for z in lst] == [x1.id, pm[x1.id], y2.id, pm[y2.id]], str([z.id for z in lst]))
edit.deleteAnchors(P, lst, True)
rebuild_dirty(P)
cx = P.S.center.x
s1 = sorted((round(2 * cx - s.p.x, 3), round(s.p.y, 3), round(s.p.z, 3)) for s in c.samples)
s2 = sorted((round(s.p.x, 3), round(s.p.y, 3), round(s.p.z, 3)) for s in mate.samples)
dev = max(abs(p[i] - q[i]) for p, q in zip(s1, s2) for i in range(3)) if len(s1) == len(s2) else float('inf')
check('양쪽 교차 선택 Keep Shape도 두 커브가 거울상', dev < 1e-2, f'dev {dev:.3g}')

# ---- an end attached to a connector (no pair): the same end of the mirror curve ----
P, k = fresh()
rads = [r['c'] for r in crownCurves(P, k)]
att = next(((h, z) for h in rads for z in (h.anchors[0], h.anchors[-1]) if z.att is not None and z.id not in pair_map(k)
            and CT._mirrorCurve(P, k, *CT._symCrowns(P)[0][1:], h, rads) is not None), None)
check('연결선에 붙은 끝점이 있는 크라운 커브 찾음', att is not None)
if att is not None:
    h, z = att
    mh = CT._mirrorCurve(P, k, *CT._symCrowns(P)[0][1:], h, rads)
    i = h.anchors.index(z)
    add, held = partners(P, [z])
    check('붙은 끝점은 거울 커브의 같은 끝점이 짝', [x.id for x in add] == [mh.anchors[i].id] and not held, f'{[x.id for x in add]} vs {mh.anchors[i].id}')
    n0 = len(crownCurves(P, k))
    edit.deleteAnchors(P, ordered(P, [z]), False)
    rebuild_dirty(P)
    n1 = len(crownCurves(P, k))
    check('붙은 끝점 삭제는 양쪽 크라운 커브에 같이 반영', n1 in (n0, n0 - 2), f'{n0} -> {n1}')

# ---- pairs that name what is not the crown's now, or that disagree: nothing added ----
P, k = fresh()
mine = {k.low, k.part} | {r['c'].id for r in crownCurves(P, k)}
lock = next(c for c in P.curves() if c.id not in mine and not c.ring and len(c.anchors) >= 3)
la = lock.anchors[1]
c, a, b = inner_paired(P, k)
k.p['sym']['pairs'].append([la.id, a.id])                           # (a stale id read from a file, now a lock's anchor)
check('크라운 밖 앵커는 오래된 짝이 있어도 짝 없음', partners(P, [la]) == ([], []))
check('짝이 둘로 엇갈린 앵커는 짝 없음', partners(P, [a]) == ([], []), str([x.id for x in partners(P, [a])[0]]))
mid = list(k.p['sym']['mid'])
k.p['sym']['pairs'].append([mid[0], b.id])
check('가운데에도 있는 앵커는 짝 없음', partners(P, [P.anchors[mid[0]]] if mid[0] in P.anchors else []) == ([], []))

# ---- both mirror curves given: nothing more ----
P, k = fresh()
rads = [r['c'] for r in crownCurves(P, k)]
pairs_c = [(h.id, CT.symDeletePartnerCurves(P, [h.id])) for h in rads]
both = next(((x, v[0]) for x, v in pairs_c if v), None)
check('거울 커브 둘 다 고르면 제3의 커브를 더하지 않음', both is not None and CT.symDeletePartnerCurves(P, list(both)) == [])

# ---- a crown that is not symmetric: nothing added ----
P, k = fresh(sym=False)
cc = crownCurves(P, k)[0]['c']
check('대칭이 아닌 크라운은 짝 없음', partners(P, cc.anchors[1:-1]) == ([], []) and CT.symDeletePartnerCurves(P, [cc.id]) == [])

# ---- a crown curve: its mirror goes too ----
P, k = fresh()
c, a, b = inner_paired(P, k)
mates = CT.symDeletePartnerCurves(P, [c.id])
mate = next((r['c'] for r in crownCurves(P, k) if any(z.id == b.id for z in r['c'].anchors)), None)
check('크라운 커브의 거울 커브를 찾음', mate is not None and mates == [mate.id], f'{mates} vs {mate.id if mate else None}')
check('거울 커브를 둘 다 고르면 더할 것 없음', CT.symDeletePartnerCurves(P, [c.id, mate.id]) == [])
n0 = len(crownCurves(P, k))
for i in [c.id] + mates:
    edit.deleteItem(P, i)
rebuild_dirty(P)
w3, h3 = mirrored_ok(P, k)
check('크라운 커브 삭제 후 양쪽 모두 사라지고 대칭 유지', len(crownCurves(P, k)) == n0 - 2 and not h3 and w3 < 1e-6, f'{n0} -> {len(crownCurves(P, k))}, half {h3[:3]}')
# every crown curve has exactly one mirror (but those in the middle)
P, k = fresh()
rads = crownCurves(P, k)
seen = {}
for r in rads:
    ms = CT.symDeletePartnerCurves(P, [r['c'].id])
    seen[r['c'].id] = ms
sym_ok = all(len(v) <= 1 and (not v or seen.get(v[0]) == [cid]) for cid, v in seen.items())
check('크라운 커브의 거울 관계가 서로 대응', sym_ok and any(seen.values()), str({a_: v for a_, v in list(seen.items())[:6]}))

failed = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(failed)} / 실패 {len(failed)}')
for n in failed:
    print('  failed:', n)
sys.exit(1 if failed else 0)
