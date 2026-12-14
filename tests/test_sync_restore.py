# SPDX-License-Identifier: GPL-3.0-or-later
# Fork (Nemy131/hairmesh): unit tests of crowntool.syncSnapshot / syncRestore (the Esc of a drag or the gizmo puts back
# what the frame step moved). Pure Python, no bpy:
#   "<Blender 5.3>/5.3/python/bin/python.exe" tests/test_sync_restore.py
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hairmesh.core import crowntool as CT, edit, model as M          # noqa: E402
from hairmesh.core.curves import rebuild_dirty                      # noqa: E402
from hairmesh.core.vec3 import V3                                   # noqa: E402

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append((bool(ok), name))
    print('PASS' if ok else 'FAIL', name, '|', detail, flush=True)


def curve(P, pts):
    c = edit.makeCurve(P, None)
    for p in pts:
        c.anchors.append(edit.newAnchor(P, V3(*p)))
    c.dirty = True
    P.gen += 1
    return c


def xyz(v):
    return None if v is None else (round(v.x, 9), round(v.y, 9), round(v.z, 9))


def state(a):
    return (xyz(a.pos), None if a.att is None else (a.att.c, round(a.att.t, 9)), xyz(a.attPos), a.attSig)


def scene():
    """a host curve from x = -1 to x = 1 through 0 and a strand whose first end sits on it at half its length (x = 0)"""
    P = edit.new_project()
    h = curve(P, [(-1, 0, 0), (0, 0, 0), (1, 0, 0)])
    d = curve(P, [(0, 0, 0), (0, -1, 0.2), (0.1, -2, 0.3)])
    end = d.anchors[0]
    end.att = M.Attachment(c=h.id, t=0.5)
    rebuild_dirty(P); CT.frameSync(P); rebuild_dirty(P)
    return P, h, end


def delete_last(P, h):
    """the host's last anchor deleted (Delete in the Select tool: the data part, then the frame step)"""
    edit.deleteAnchors(P, [h.anchors[-1]], False)
    rebuild_dirty(P); CT.frameSync(P); rebuild_dirty(P)


def test_came_off_then_esc():
    # control: nothing dragged, the host's last anchor deleted — the end is read again where it is (x = 0, the new end)
    P0, h0, e0 = scene()
    first = state(e0)
    delete_last(P0, h0)
    want = state(e0)
    check('대조군: 호스트 마지막 앵커 삭제 뒤 붙은 끝 X = 0', e0.att is not None and abs(e0.pos.x) < 1e-9, f'X = {e0.pos.x:.6f}')

    # a drag pulls the end off its host (the frame step of every move: att, attPos and attSig cleared), then Esc
    P, h, end = scene()
    check('시작 상태가 대조군과 같음', state(end) == first and end.attSig is not None)
    snap = CT.syncSnapshot(P)
    end.pos.y += 5; end.pos.x += 0.3
    rebuild_dirty(P); CT.frameSync(P); rebuild_dirty(P)
    check('드래그 중: 붙은 끝이 떨어짐(att·attSig 없음)', end.att is None and end.attSig is None)
    CT.syncRestore(P, snap); rebuild_dirty(P)
    check('Esc 직후: 위치·부착·attPos·attSig 원상복구', state(end) == first, f'{state(end)} / {first}')
    delete_last(P, h)
    check('Esc 뒤 호스트 편집: 대조군과 같은 결과', state(end) == want, f'{state(end)} / {want}')
    check('Esc 뒤 호스트 편집: 붙은 끝 X = 0 (-0.5로 튀지 않음)', abs(end.pos.x) < 1e-9, f'X = {end.pos.x:.6f}')


def test_slid_then_esc():
    # the end slid along its host in the drag (the frame step reads its fraction again: t and attSig rewritten), then Esc
    P0, h0, e0 = scene()
    first = state(e0)
    delete_last(P0, h0)
    want = state(e0)
    P, h, end = scene()
    snap = CT.syncSnapshot(P)
    end.pos.x = -0.4
    rebuild_dirty(P); CT.frameSync(P); rebuild_dirty(P)
    check('드래그 중: 붙은 끝이 호스트를 따라 미끄러짐', end.att is not None and abs(end.att.t - 0.3) < 1e-6, f't = {end.att.t if end.att else None}')
    CT.syncRestore(P, snap); rebuild_dirty(P)
    check('Esc 직후(미끄러진 끝): 원상복구', state(end) == first)
    delete_last(P, h)
    check('Esc 뒤 호스트 편집(미끄러진 끝): 대조군과 같은 결과', state(end) == want, f'{state(end)} / {want}')


test_came_off_then_esc()
test_slid_then_esc()

fails = [n for ok, n in RESULTS if not ok]
print(f'SUMMARY 통과 {len(RESULTS) - len(fails)} / 실패 {len(fails)}')
sys.exit(1 if fails else 0)
