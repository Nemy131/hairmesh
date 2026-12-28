# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""The converted meshes in Blender (3.7): one Mesh object per mesh item of the project, "<group> mesh", in the group's
collection beside "<group> live", refilled from the model like the live preview (sync, called by live.update: every
operator). The model is the source: a mesh item's data lives in the project (session.py keeps the coordinates in
their own datablock) and the object shows it; an object whose item is gone is taken down, a missing one is made again.

Preview vs. converted, always told apart on screen (the manual test before 3.7: "I clicked Convert and thought
nothing happened, the mesh came out exactly over the live walls"): a pending mesh is orange with its wireframe
("HairMesh Preview"), a confirmed one a light hair tone without it ("HairMesh Mesh"); the walls and curves a
conversion converted are hidden by it (the original's startConversion), and the tool draws a banner at the top of the
viewport (banner, drawn by draw.py).

While a conversion is pending, every edit rebuilds the pending meshes, from the curves settled, but only the ones whose
signature changed (conversion.meshSignature over the grid revisions of live.py): follow_conversion. A declared
difference (docs/features-adicionadas.md, 3.7): the original's regenConversion runs at the end of some ops only, before
the frame rebuilds the curves the op left dirty, and not at all after others."""
import json
import weakref
import time
from math import copysign

import bpy

from ..core import conversion as CONV
from ..core import crown as CR
from ..core import edit
from ..core.meshdata import clean_mesh
from ..core.names import unique_names
from ..core.strandmesh import StrandBuilder, through
from . import errorlog, naming, session, slow, wire_sync
from .coords import to_blender
from .smoothing import apply_smoothing, option_on

MAT_PREVIEW = 'HairMesh Preview'
MAT_MESH = 'HairMesh Mesh'
COLOR_PREVIEW = (1.0, 0.42, 0.08, 1.0)                              # orange: not confirmed yet
COLOR_MESH = (0.86, 0.80, 0.70, 1.0)                                # a light hair tone: converted
MADE_KEY = 'hairmesh_mesh_made'                                     # on the root: the mesh item ids sync made an object for (JSON list)
last_regen = {}                                                     # root name -> (seconds, meshes rebuilt) of the last follow_conversion (tests, reports)


STAMPS = ('hairmesh_type', 'hairmesh_id', 'hairmesh_root', 'hairmesh_token', 'hairmesh_group', 'hairmesh_group_id', 'hairmesh_pending', 'hairmesh_sym', 'hairmesh_name', 'hairmesh_obname',
          'hairmesh_model_name')


def mesh_objects(root, clean=True):
    """the "<group> mesh" objects of this root made by the 3.7 flow, by mesh item id (an object of the earlier
    Convert, without the token stamp, is the user's now and left alone). A copy made by Shift+D carries the same
    stamps: the object named as the model last named it is ours, the others lose the stamps (the user's objects now).
    `clean` False: only look (the draw handler, the picking — nothing of bpy.data changes outside an operator)."""
    found = {}
    for o in bpy.data.objects:
        if o.get('hairmesh_type') == 'mesh' and 'hairmesh_token' in o and (o.parent == root or o.get('hairmesh_root') == root.name):
            found.setdefault(o.get('hairmesh_id'), []).append(o)
    out = {}
    for iid, obs in found.items():
        mine = next((o for o in obs if o.name == o.get('hairmesh_obname')), obs[0])   # (hairmesh_obname: the name the object had when sync last named it)
        out[iid] = mine
        for o in obs if clean else ():
            if o is not mine:
                for k in STAMPS:
                    if k in o:
                        del o[k]
    return out


TINT_KEY = 'hairmesh_tint'                                          # the object colour the add-on gave a converted mesh (lot 1.3b, F2)
WHITE = (1.0, 1.0, 1.0, 1.0)


def object_tint(ob, P, m):
    """the group's colour as the mesh object's colour (baseColor 862; Viewport Shading > Color > Object shows it), its
    materials left the user's; a colour the user gave the object stays: only the one the add-on put is followed"""
    from .live import base_color, group_tint
    css = group_tint(P, m.parent)
    want = (*base_color(css), 1.0) if css else WHITE
    now = tuple(ob.color)
    put = tuple(ob[TINT_KEY]) if TINT_KEY in ob else WHITE
    if any(abs(a - b) > 1e-5 for a, b in zip(now, put)):
        return                                                      # (the user's colour)
    if any(abs(a - b) > 1e-6 for a, b in zip(now, want)):
        ob.color = want
    if TINT_KEY not in ob or any(abs(a - b) > 1e-6 for a, b in zip(put, want)):
        ob[TINT_KEY] = list(want)


def _material(name, color):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.diffuse_color = color                                    # the Solid view's colour (Material colour type, the default)
        m['hairmesh_material'] = True
    return m


def _put(me, data):
    """the geometry of a mesh item into an empty mesh, as Blender takes it (validate may still drop or change a face)"""
    verts, faces, _kept = clean_mesh([to_blender(p) for p in data.pos], [list(f) for f in data.faces])
    me.from_pydata(verts, [], faces)
    me.validate()


def _fill(me, data, scene=None):
    if me.is_editmode:                                              # fork.41 (from_pydata refuses it, and the old shape came back on leaving Edit Mode)
        new = bpy.data.meshes.new('HairMesh refill')
        try:
            _put(new, data)
            apply_smoothing(new, option_on(scene))
            _load_edit(me, new)
        finally:
            bpy.data.meshes.remove(new)
        return
    me.clear_geometry()
    _put(me, data)
    me.update()
    apply_smoothing(me, option_on(scene))


def _load_edit(me, src, key=None):
    """fork.41: the edit mesh of `me` made again from the mesh `src`, Edit Mode kept (what is written to a mesh is lost
    on leaving it). `key`: the index of the active shape key, whose shape Edit Mode shows"""
    import bmesh
    bm = bmesh.from_edit_mesh(me)
    bm.clear()
    bm.from_mesh(src, use_shape_key=key is not None, shape_key_index=key or 0)
    bmesh.update_edit_mesh(me, destructive=True)


def _coords(points):
    """the coordinates of vertices or of a shape key: (n, 3), float64 holding the float32 values as they are"""
    import numpy as np
    out = np.empty(len(points) * 3, np.float32)
    points.foreach_get('co', out)
    return out.reshape(-1, 3).astype(np.float64)


def _topology(me):
    """(edge count, where each face starts, the vertices of the faces). The faces being equal, the count tells an edge
    the user added or removed"""
    import numpy as np
    starts = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get('loop_start', starts)
    corners = np.empty(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', corners)
    return len(me.edges), starts, corners


def _as_mesh(data):
    """(topology, coordinates) of what _fill makes of the data, through the same clean_mesh and validate, in float32"""
    new = bpy.data.meshes.new('HairMesh compare')
    try:
        _put(new, data)
        return _topology(new), _coords(new.vertices)
    finally:
        bpy.data.meshes.remove(new)


def _same_faces(me, topology):
    import numpy as np
    return all(np.array_equal(a, b) for a, b in zip(_topology(me), topology))


def _at(me, co):
    """whether the vertices are at `co`, the Basis too (with shape keys it is what shows)"""
    import numpy as np
    return np.array_equal(_coords(me.vertices), co) and (me.shape_keys is None or np.array_equal(_coords(me.shape_keys.reference_key.data), co))


def _own(ob):
    """the mesh of the object, about to be written: a copy of this file first when it is a library's (read only)"""
    if not ob.data.is_editable:
        ob.data = ob.data.copy()
    return ob.data


def _change(ob, change):
    """change(mesh) on the mesh of the object, Edit Mode kept (the caller ran update_from_editmode). There it is made on
    a copy, which the edit mesh is loaded from: the attributes cannot be read while it is open. False: not written"""
    me = _own(ob)
    if not me.is_editmode:
        change(me)
        me.update()
        return True
    shown = next((o for o in bpy.data.objects if o.data == me and o.mode == 'EDIT'), ob)   # (the active key is the object's: another may share the mesh)
    copy = me.copy()
    try:
        change(copy)
        _load_edit(me, copy, shown.active_shape_key_index if me.shape_keys is not None else None)
    finally:
        bpy.data.meshes.remove(copy)
    return ob.update_from_editmode()


def _place(me, co, turn):
    """the vertices and the Basis go to `co`; the other shape keys keep their offsets from the Basis, times `turn`"""
    import numpy as np
    if me.shape_keys is not None:
        old = _coords(me.shape_keys.reference_key.data)
        for k in me.shape_keys.key_blocks:                          # (the Basis too: its offsets are zero)
            k.data.foreach_set('co', (co + (_coords(k.data) - old) @ turn).astype(np.float32).ravel())
    me.vertices.foreach_set('co', co.astype(np.float32).ravel())


def _normals(me, turn):
    """the free custom normals (directions in the space of the mesh) times `turn`; None: taken away, the normals are
    automatic again. The other kind (INT16_2D) is relative to the faces and follows them by itself"""
    import numpy as np
    at = me.attributes.get('custom_normal')
    if at is None or at.data_type != 'FLOAT_VECTOR' or (turn is not None and np.array_equal(turn, np.eye(3))):
        return
    if turn is None:
        me.attributes.remove(at)
        return
    n = np.empty(len(at.data) * 3, np.float32); at.data.foreach_get('vector', n)
    n = n.reshape(-1, 3) @ turn
    size = np.linalg.norm(n, axis=1, keepdims=True)
    at.data.foreach_set('vector', (n / np.where(size > 0, size, 1)).astype(np.float32).ravel())


FLOAT_NOISE = 8 * 2.0 ** -23                                        # (the coordinates are float32)


def _invertible(m):
    """not flattened: a scale of 0 is made 1e-6 on its axis (edit.gizmoMatrix), and the way back from there is noise"""
    import numpy as np
    return bool(np.isfinite(m).all()) and np.linalg.cond(m) < 1e5


def _turned(old, new):
    """the 3x3 matrix that takes the vertices `old` to `new` ((n, 3), float64) when one turn or scale explains the whole
    move (a group's curves moved as one), else the identity. First a turn with one scale, which a flat mesh gives too
    (a mirrored one comes out as half a turn: they are the same there); then a scale along axes, only from enough
    vertices with some depth: its part across a flat mesh would be noise. It is a symmetric matrix; a slant or a
    flattening is an edit of the curves"""
    import numpy as np
    same = np.eye(3)
    if len(old) < 4:
        return same
    tol = FLOAT_NOISE * max(np.abs(old).max(), np.abs(new).max())
    a = old - old.mean(0); b = new - new.mean(0)
    if np.abs(a - b).max() <= tol or np.abs(b).max() <= tol:        # (moved only; all on one point)
        return same
    size = np.linalg.svd(a, compute_uv=False)
    if size[1] < 100 * tol * len(old) ** 0.5:                       # (all on a line: the turn about it is unknown)
        return same
    u, s, vt = np.linalg.svd(a.T @ b)
    flip = np.array([1.0, 1.0, np.sign(np.linalg.det(u @ vt))])
    m = (u * flip) @ vt * ((s * flip).sum() / (a * a).sum())        # (row vectors: a @ m = b)
    if np.abs(a @ m - b).max() <= tol:
        return m
    if len(old) >= 8 and size[2] >= 1e-2 * size[0]:
        m = np.linalg.lstsq(a, b, rcond=None)[0]
        scales = np.linalg.svd(m, compute_uv=False)
        if np.abs(a @ m - b).max() <= tol and np.abs(m - m.T).max() <= 1e-3 * scales[0] and scales[2] >= 1e-3 * scales[0]:
            return m
    return same


def _miss(old, new, turn):
    """how far `turn` leaves the vertices `old` from `new`, wherever the whole is"""
    import numpy as np
    return np.abs((old - old.mean(0)) @ turn - (new - new.mean(0))).max()


def _axes(e):
    """the 3x3 of a Mat4 of the model (its elements `e`) as Blender's, for row vectors; float64 (Matrix is float32)"""
    import numpy as np
    from .ops_gizmo import AXES
    axes = np.array(AXES)[:3, :3]
    return (axes @ np.array(e, np.float64).reshape(4, 4).T[:3, :3] @ axes.T).T


def _way(old, new, was, now):
    """the 3x3 matrix for the offsets of the shape keys when the model's vertices go from `old` to `new`. `was` and `now`:
    how far the drags had taken each from its curves (MeshItem.away): back to the curves, as the curves turned by
    themselves since (_turned), and away again. Known, not guessed from the shapes: an edit of the curves changes them too"""
    import numpy as np
    same = np.eye(3)
    was, now = (same if e is None else _axes(e) for e in (was, now))
    back = np.linalg.inv(was) if _invertible(was) else same         # (flattened: no way back)
    turn = _turned(old @ back, new @ np.linalg.inv(now)) if _invertible(now) else same
    return back @ turn @ now


def _keep(ob, data, was=None, away=None, moves=True):
    """fork.41: whether the object can show `data` without a refill, so that what the user put on its mesh stays (UV
    maps, vertex groups, attributes, material slots of the faces, shading, shape keys). What _fill would make is compared
    with the mesh as it is now: nothing to remember between sessions, and an edit by hand is seen. The same: nothing is
    touched. The same vertices and faces, moved (`moves` False: no): only the coordinates are written; the Basis takes them
    and the other shape keys keep their offsets from it, turned and scaled as the model was (_way) from `was`, the item
    the mesh shows, to `data`, `away` from its curves (unknown: from the mesh as it is). Free custom normals turn with it,
    or go when no turn explains the move. Anything else, or any doubt: False, the caller refills"""
    import numpy as np
    me = ob.data
    if data is None or not isinstance(me, bpy.types.Mesh):
        return False
    try:
        if me.is_editmode and not ob.update_from_editmode():        # (the edits so far live in the edit mesh only)
            return False
        if len(me.vertices) != len(data.pos):                       # (neither clean_mesh nor validate drops a vertex)
            return False
        if me.shape_keys is not None and any(len(k.data) != len(me.vertices) for k in me.shape_keys.key_blocks):   # (a script changed the mesh under its keys)
            return False
        topology, new = _as_mesh(data)
        if not _same_faces(me, topology):
            return False
        same = _at(me, new)
        if not moves or same and (was is None or was.away is None and away is None):
            return same
        now = _coords(me.vertices if me.shape_keys is None else me.shape_keys.reference_key.data)
        turn = _turned(now, new) if was is None else _way(_as_mesh(was.data)[1], new, was.away, away)
        if same and np.abs(turn - np.eye(3)).max() < 1e-9:
            return True
        whole = _miss(now, new, turn) <= FLOAT_NOISE * max(np.abs(now).max() * np.linalg.norm(turn, 2), np.abs(new).max())

        def change(me):
            _place(me, new, turn)
            _normals(me, np.linalg.det(turn) * np.linalg.inv(turn).T if whole and _invertible(turn) else None)   # (the sign: a mirror turns the faces over)
        return _change(ob, change)
    except Exception as e:                                          # (the refill, as before)
        errorlog.record('meshes: keep')
        print(f'HairMesh mesh {ob.name!r}: {e!r}')
        return False


def _drag(ob, was, data, matrix):
    """fork.41: the matrix of a drag on the mesh itself, with its shape keys and custom normals: what the user made of it,
    its vertices and faces included, moves along. A mesh that was the model's (`was`) takes the coordinates of the new
    `data`, so that nothing adds up over many drags. False: not done"""
    import numpy as np
    me = ob.data
    if not isinstance(me, bpy.types.Mesh):
        return False
    try:
        if me.is_editmode and not ob.update_from_editmode():
            return False
        topology, old = _as_mesh(was)
        exact = _same_faces(me, topology) and _at(me, old)
        new = _as_mesh(data)[1] if exact else None
        turn = np.array(matrix.to_3x3(), np.float64)

        def change(me):
            me.transform(matrix, shape_keys=True)                   # (never turns the faces over: as the model, edit.bakeMeshes)
            if exact:
                _place(me, new, np.eye(3))
            _normals(me, np.eye(3) * np.sign(np.linalg.det(turn)) if _invertible(turn) else None)   # (a mirror: on the side of the faces, as automatic ones)
        return _change(ob, change)
    except Exception as e:
        errorlog.record('meshes: drag')
        print(f'HairMesh mesh {ob.name!r}: {e!r}')
        return False


def dragged(root, P, baked):
    """fork.41: the release of a drag moved these items (edit.bakeMeshes), before its live.update: the objects of the
    confirmed ones move by the same matrix (_drag). An object that did not show the item as it was before the drag is left
    to sync, as a preview is"""
    from .ops_gizmo import blender_matrix
    obs = mesh_objects(root, clean=False)
    done = []
    for b in baked:
        m, ob = b.mesh, obs.get(b.mesh.id)
        if ob is None or m.pending or ob.get('hairmesh_pending'):
            continue
        if b.token and ob.get('hairmesh_token') == b.token and ob.data not in done and _drag(ob, b.data, m.data, blender_matrix(b.matrix)):
            ob['hairmesh_token'] = m.token
            done.append(ob.data)                                    # (two objects given the same mesh: moved once)


def sync(context, root, P, commit=True):
    """the mesh objects follow the mesh items: made, refilled (token), recolored (pending or not), shown or hidden
    (the item's eye and its groups'), named and placed in the group's collection; the others taken down"""
    from .convert_op import collection_of_group
    existing = mesh_objects(root)
    root_col = next((c for c in bpy.data.collections if c.get('hairmesh_root') == root.name), None) or context.scene.collection
    items = [m for m in CONV.meshes(P) if m.data is not None]
    # an item whose object this sync made and that is gone from the file: the user deleted it with Blender's own
    # delete (X, the outliner) — that deletes the mesh (lot 3.7-estab: it came back at the next edit). Seen here,
    # inside the next operator: nothing of the add-on may write the model from a handler. The ids made are kept on
    # the root (MADE_KEY), so an undo brings them back with the objects.
    if commit and deleted_by_user(root, P, existing):              # (not in a look that may still be dropped: live.update(commit=False))
        session.save_project(root, P)
        items = [m for m in CONV.meshes(P) if m.data is not None]
    elif not commit:                                                # (the look leaves them gone: the next saved edit deletes their items)
        made = set(json.loads(root.get(MADE_KEY) or '[]'))
        items = [m for m in items if m.id not in made or m.id in existing]
    # the objects of items that are gone first (lot 3.7-estab: Convert with a conversion pending replaced the items,
    # and the new objects, made before the old ones went, came out "Bang_01 mesh.001"): one of the same group is
    # taken over by the group's new item (the same name and place; the data kept when the token is the same — the
    # reused meshes of Convert again), the others removed
    ids = {m.id for m in items}
    spare = {}
    for iid in [i for i in existing if i not in ids]:
        ob = existing.pop(iid)
        spare.setdefault(ob.get('hairmesh_group_id', -1), []).append(ob)
    for m in items:
        if m.id not in existing and spare.get(m.parent if m.parent is not None else -1):
            ob = spare[m.parent if m.parent is not None else -1].pop(0)
            ob['hairmesh_id'] = m.id
            existing[m.id] = ob
    for obs in spare.values():
        for ob in obs:
            _remove(ob)
    # the names first: a confirmed mesh that a pending one will replace gives its name up while pending (and gets it
    # back on Cancel); the ones giving a name up before the ones taking one
    names = unique_names(P, naming.held_by_others(root))            # (3.7b: the meshes of groups that share a name: "X mesh", "X (2) mesh"; 3.8a: or one held elsewhere)
    base = {m.id: names.get(m.id, m.name) for m in items}
    want_name = {m.id: object_name(P, m, names) for m in items}
    moves = [(m, existing[m.id]) for m in items if m.id in existing and existing[m.id].get('hairmesh_name') != want_name[m.id]]
    for m, ob in sorted(moves, key=lambda x: want_name[x[0].id] == base[x[0].id]):
        old = ob.get('hairmesh_model_name')                         # the item's own name in the model when the object was last named
        if old is None:
            old = (ob.get('hairmesh_name') or '').removesuffix(' (replaced)')   # (an object named before 3.7b)
        renamed = old != m.name                                     # the item renamed in the model: the model's name (not a " (2)" that moved, 3.7b)
        if renamed or ob.name == ob.get('hairmesh_obname'):         # else only "(replaced)" or the suffix: a name the user gave stays
            ob.name = want_name[m.id]
            ob['hairmesh_obname'] = ob.name
            me = ob.data
            if me is not None and me.is_editable and me.get('hairmesh_data') and me.users == 1 and bpy.data.meshes.get(ob.name) is None:
                me.name = ob.name                                   # (the data gives its name up too: the next "Fringe mesh" data not ".001")
        ob['hairmesh_name'] = want_name[m.id]; ob['hairmesh_model_name'] = m.name
    for m in items:
        ob = existing.pop(m.id, None)
        if ob is not None and ob.name not in context.scene.objects:   # an orphan: made anew
            _remove(ob)
            ob = None
        try:
            if ob is None:
                me = bpy.data.meshes.new(want_name[m.id])
                me['hairmesh_data'] = True                          # (ours: removed when nothing uses it any more)
                ob = bpy.data.objects.new(want_name[m.id], me)
                ob.parent = root
                ob['hairmesh_type'] = 'mesh'; ob['hairmesh_id'] = m.id; ob['hairmesh_root'] = root.name; ob['hairmesh_token'] = ''
                ob['hairmesh_name'] = want_name[m.id]; ob['hairmesh_obname'] = ob.name; ob['hairmesh_group_id'] = m.parent if m.parent is not None else -1
                ob['hairmesh_model_name'] = m.name
                collection_of_group(root_col, m.parent).objects.link(ob)
            if ob.get('hairmesh_token') != m.token:
                # fork.41: a confirmed mesh whose data changed (a drag that `dragged` could not follow) keeps what the
                # user put on it when it can; no token: new, or adopt already found that it cannot
                kept = ob.get('hairmesh_token') and not m.pending and not ob.get('hairmesh_pending') and _keep(ob, m.data)
                if not kept:
                    _own(ob)
                    if ob.data.shape_keys is not None:              # (keys of the old vertices: the new geometry has other ones)
                        ob.shape_key_clear()
                    with slow.part('mesh object refilled', m.name):
                        _fill(ob.data, m.data, context.scene)
                    if ob.data.is_editmode:
                        ob.update_from_editmode()
                ob['hairmesh_token'] = m.token
            elif m.pending or ob.get('hairmesh_pending'):
                # Reused previews and Confirm still follow the option. After Confirm, keep
                # manual shading edits until the next refill or explicit option change.
                apply_smoothing(_own(ob), option_on(context.scene))
            # what the model says is applied when it CHANGES (the item made, confirmed, renamed, moved): a confirmed
            # mesh is the user's deliverable — the material, the name, the collection they give it stay
            g = P.items.get(m.parent)
            ob['hairmesh_group'] = g.name if g is not None else ''; ob['hairmesh_sym'] = bool(m.symBaked)
            pend = bool(m.pending)
            if ob.get('hairmesh_pending') != pend:
                mat = _material(MAT_PREVIEW, COLOR_PREVIEW) if pend else _material(MAT_MESH, COLOR_MESH)
                mats = ob.data.materials
                if pend or all(s is None or s.get('hairmesh_material') for s in mats):
                    mats.clear(); mats.append(mat)
                else:                                               # (lot 1.1d: the materials the user gave stay; only the orange one goes)
                    for k, s in enumerate(mats):
                        if s is not None and s.name == MAT_PREVIEW and s.get('hairmesh_material'):
                            mats[k] = mat
                ob.show_wire = pend and wire_sync.wire_allowed(root)   # fork.38: off while the overlay's Wireframe is off
                ob.hide_select = pend                               # a preview is not a deliverable yet
                ob['hairmesh_pending'] = pend
            object_tint(ob, P, m)
            hide = not edit.isVisible(P, m)
            if ob.hide_viewport != hide:
                ob.hide_viewport = hide
            gid = m.parent if m.parent is not None else -1
            if ob.get('hairmesh_group_id') != gid:                  # the mesh moved to another group (or was just made)
                want = collection_of_group(root_col, m.parent)
                if want.name not in [c.name for c in ob.users_collection]:
                    for c in list(ob.users_collection):
                        c.objects.unlink(ob)
                    want.objects.link(ob)
                ob['hairmesh_group_id'] = gid
        except Exception as e:                                      # one mesh must not take the others down
            errorlog.record('meshes: sync')
            print(f'HairMesh mesh {m.name!r}: {e!r}')
    have = mesh_objects(root)
    alive = {m.id for m in CONV.meshes(P)}
    # (an item made before keeps its place until deleted_by_user takes it: a look with commit=False saw its object gone)
    now = json.dumps(sorted({m.id for m in items if m.id in have} | (set(json.loads(root.get(MADE_KEY) or '[]')) & alive)))
    if root.get(MADE_KEY, '[]') != now:
        root[MADE_KEY] = now
    _purge_data()


def adopt(context, root, P, pairs):
    """lot 1.1d (item 4): at Confirm, a pending mesh item takes the object of the confirmed mesh it replaces
    ({pending id: confirmed item}, conversion.adoptions) — the modifiers, the materials, the name and the collection the
    user gave it stay. fork.41: made from the same walls, crowns and patches laid out in the same way (conversion.sameSources)
    and with the geometry the object has, its mesh is left alone (UV maps, vertex groups, attributes, the faces' material
    slots, shape keys and shading stay); when only the coordinates differ, only they are written and the shape keys
    follow: _keep. Otherwise the next sync refills it (_fill: the token no longer matches; the geometry is new, so shape
    keys go, and what lives on the old vertices and faces is lost).
    The preview object goes. Called inside the Confirm operator, before live.update. The new item may be another
    group's (a sub-group's mesh replaced by its parent's): the name follows it unless the user gave one (hairmesh_model_name
    is the replaced item's), and the object moves to the new group's collection unless the user put it in another"""
    from .convert_op import collection_of_group
    existing = mesh_objects(root)
    root_col = next((c for c in bpy.data.collections if c.get('hairmesh_root') == root.name), None) or context.scene.collection
    for new_id, was in pairs.items():
        old, new = existing.get(was.id), existing.get(new_id)
        if old is None or new is None or new_id not in P.items:
            continue
        _remove(new)
        old['hairmesh_id'] = new_id
        m = P.items[new_id]                                         # (MADE_KEY: the new id is there since the preview; sync drops the old one)
        shows = was.token and old.get('hairmesh_token') == was.token   # fork.41: (the object is what the replaced item says)
        same = CONV.sameSources(m, was)                             # (None: `was` is older and does not say: only what did not move at all is safe)
        kept = m.token and same is not False and _keep(old, m.data, was if shows else None, m.away, moves=same is not None)
        old['hairmesh_token'] = m.token if kept else ''
        if old.name != old.get('hairmesh_obname'):
            old['hairmesh_model_name'] = m.name                     # (a name the user gave stays: sync renames only an item renamed in the model)
        gid = m.parent if m.parent is not None else -1
        if old.get('hairmesh_group_id', -1) != gid:
            ours = collection_of_group(root_col, old.get('hairmesh_group_id', -1) if old.get('hairmesh_group_id', -1) != -1 else None)
            if [c.name for c in old.users_collection] != [ours.name]:
                old['hairmesh_group_id'] = gid                      # (the user's collection: sync leaves it there)


def deleted_by_user(root, P, existing=None):
    """the mesh items whose object sync made and that Blender's own delete removed since: deleted from the model
    (called by session.save_project, the end of every operator that changes the model, and by sync). Returns them."""
    made = set(json.loads(root.get(MADE_KEY) or '[]'))
    if not made:
        return []
    if existing is None:
        existing = mesh_objects(root)
    gone = [m for m in CONV.meshes(P) if m.data is not None and m.id in made and m.id not in existing]
    if gone:                                                        # (an object of ours this root no longer finds — unparented, the root renamed — is not deleted)
        ours = {o.get('hairmesh_id') for o in bpy.data.objects if o.get('hairmesh_type') == 'mesh'}
        gone = [m for m in gone if m.id not in ours]
    for m in gone:
        edit.deleteItem(P, m.id)
        print(f'HairMesh: {m.name} deleted (its object was deleted)')
    if gone:
        root[MADE_KEY] = json.dumps(sorted(made - {m.id for m in gone}))
        _purge_data()
    return gone


def _purge_data():
    for me in [me for me in bpy.data.meshes if me.users == 0 and me.get('hairmesh_data')]:
        bpy.data.meshes.remove(me)                                  # (the data of an object Blender's delete removed)
    for name in (MAT_PREVIEW, MAT_MESH):                            # (the orange one once everything is confirmed; the grey one once Blender's delete took the
        mat = bpy.data.materials.get(name)                          # last confirmed mesh and deleted_by_user purged its data: seed 2 of the stress)
        if mat is not None and mat.get('hairmesh_material') and mat.users == 0:
            bpy.data.materials.remove(mat)
    from .live import purge_rib_material
    purge_rib_material()                                            # (1.1f: the ribbons' one, when Blender's delete took the last live mesh holding it)


def object_name(P, m, names=None):
    """the name of a mesh item's object: the item's ("<group> mesh"), applied when it changes (a name the user gives
    the object stays); while a pending mesh replaces it, "<group> mesh (replaced)" — Blender's names are unique, and
    the new one must not come out "<group> mesh.001" (lot 3.7-estab). Groups that share a name (3.7b): the mesh takes
    its group's Blender name, "<group> (2) mesh" (core/names.py)"""
    n = (names if names is not None else unique_names(P)).get(m.id, m.name)
    if P.conv and m.id in (P.conv.get('replaced') or ()):
        return f'{n} (replaced)'
    return n


def _remove(ob):
    me = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if me is not None and me.users == 0:
        bpy.data.meshes.remove(me)


def tables(root, P):
    """the row tables of the session (incremental: live.row_tables) with every wall's grid revision current"""
    from . import live
    live.grids(root, P)
    return session.state(root, P)['rows'].T


_strands = {}                                                       # root name -> StrandBuilder (fork.43)


def strand_builder(root):
    """fork.43: the builder of the meshes with strands (core/strandmesh.py), cleared for the model as it is now: kept per
    root for its history, which makes the update of a pending conversion after an edit cheap. The caller clears it
    again when its meshes are built"""
    return _strands.setdefault(root.name, StrandBuilder()).clear()


def signatures(root, P):
    """the signature each mesh data was built with, by the data's token (lot 3.7-estab: by token and not by mesh id, so
    a data an undo brought back is matched with what IT was built from, never with what a later build of the same item
    was)"""
    st = session.state(root, P)
    return st.setdefault('mesh_sig', {})


RECENT = 64                                                         # the meshes built lately kept for Convert to reuse (per root)
_recent = {}                                                        # root name -> {(group, walls, crowns, signature): (data, symBaked, token, srcOrder)}, oldest first


def _recent_key(m, sig):
    return (m.parent, tuple(m.srcSurfs or ()), tuple(m.srcCrowns or ()), tuple(m.srcPatches or ()), sig, *([tuple(m.srcStrands)] if m.srcStrands else []))   # fork.16, fork.43


def remember(root, P, ms):
    """the signature of each mesh as it was just built (or reused); the data kept among the recent builds (lot
    3.7-estab: Cancel, or Ctrl+Z of a Convert, took the meshes away, and Convert again built all 14 from scratch)"""
    st = session.state(root, P)
    rev = st.get('grid_rev') or {}
    sigs = signatures(root, P)
    recent = _recent.setdefault(root.name, {})
    made = st.get('baked') or {}
    fps = st.setdefault('mesh_fp', {}); memo = {}
    for m in ms:
        made.pop(m.token, None)                                     # (a build gave it: what was baked, or came in a file, has its signature from now on)
        (st.get('baked_fp') or {}).pop(m.token, None)
        sig = CONV.meshSignature(P, m, rev, memo)
        sigs[m.token] = sig
        fps[m.token] = _content_signature(st, P, m, memo)
        if sig is not None and m.data is not None:
            k = _recent_key(m, sig)
            recent.pop(k, None)
            recent[k] = (m.data, m.symBaked, m.token, m.srcOrder)
    while len(recent) > RECENT:
        recent.pop(next(iter(recent)))


_fresh = {}                                                         # root name -> (weakref to P, (P.rev, P.gen), tokens): the meshes just built, the model as it was then


def just_built(root, P, ms):
    """Convert, after writing the project and before its live.update: these meshes are what the model gives now —
    until the model changes (P.rev / P.gen move on; another P after an undo)"""
    _fresh[root.name] = (weakref.ref(P), (P.rev, P.gen), {m.token for m in ms})


BAKING = 'baking'                                                   # (a baked token whose release's live.update has not run yet)


def baking(root, P, ms):
    """4.0 (D4.11): the release of a drag baked these meshes (edit.bakeMeshes); before its live.update. The baked
    data is kept by follow_conversion through that update (the original's release calls no regenConversion,
    4643-4660), whatever the update does to the model (P.rev / P.gen), and gets no signature (mesh_sig): Convert never
    reuses it (reuser), out_of_date never vouches for it."""
    b = session.state(root, P).setdefault('baked', {})
    for m in ms:
        b[m.token] = BAKING


def baked(root, P):
    """after the release's live.update: each baked data remembers the signature of its walls as they are now (the
    grids the update rebuilt), so a pending baked mesh stays where it was moved through what changes nothing of its
    walls (the eye of another group, a rename, Live / Baked) and is rebuilt from the curves by an edit of them (ours:
    the original's regenConversion rebuilds every pending mesh at any edit, docs/features-adicionadas.md, 4.0)"""
    st = session.state(root, P)
    b = st.get('baked') or {}
    rev = st.get('grid_rev') or {}
    by = {m.token: m for m in CONV.meshes(P)}
    for tok, v in list(b.items()):
        if v == BAKING:
            m = by.get(tok)
            b[tok] = CONV.meshSignature(P, m, rev) if m is not None else None
            st.setdefault('baked_fp', {})[tok] = _content_signature(st, P, m) if m is not None else None


def _content_signature(st, P, m, memo=None):
    """lot 1.1e (issue #4): the signature of mesh m with each wall's grid named by what it was computed from (live.py's
    grid_fp: the fingerprint of its lock's tables and the wall itself) instead of its revision. The revisions are
    counters of this session: Ctrl+Z then Ctrl+Shift+Z computes the grids of the walls in between again, equal, under
    new numbers, and the signature by revision no longer matches although nothing of the walls changed. None when a
    wall's grid has no fingerprint (its lock built without the history): unknown"""
    return CONV.meshSignature(P, m, st.get('grid_fp') or {}, memo)


def _walls_changed(st, P, m, then, then_fp):
    """(changed, the signature by revision now): whether what mesh m is built from differs from when the signatures
    `then` (by revision) and `then_fp` (by content) were taken — the same revisions, or else the same content, is
    unchanged; neither known, or both differing, is changed"""
    now = CONV.meshSignature(P, m, st.get('grid_rev') or {})
    if then is not None and now is not None and then == now:
        return False, now
    if then_fp is not None and then_fp == _content_signature(st, P, m):
        return False, now
    return True, now


def changed(root, P, m):
    """whether mesh m would come out different now: its signature differs from the one it was built with (True when
    either is unknown — except for a mesh built since the model last changed: the live.update right after Convert
    rebuilt the example's mesh, whose crown gives no signature, a second time for nothing: 1 s, item 4 of the manual
    test of 3.7b). A baked data (4.0): unchanged while its walls are as they were when it was baked."""
    f = _fresh.get(root.name)
    if f is not None and f[0]() is P and f[1] == (P.rev, P.gen) and m.token in f[2]:
        return False
    st = session.state(root, P)
    b = st.get('baked')
    if b and m.token in b:
        v = b[m.token]
        if v == BAKING:
            return False
        differs, now = _walls_changed(st, P, m, v, (st.get('baked_fp') or {}).get(m.token))
        if not differs and now is not None:
            b[m.token] = now                                        # (the same walls under new revisions: compared by number from here on)
        return differs
    sigs = signatures(root, P)
    differs, now = _walls_changed(st, P, m, sigs.get(m.token), (st.get('mesh_fp') or {}).get(m.token))
    if not differs and now is not None:
        sigs[m.token] = now
    return differs


def out_of_date(root, P):
    """ours: the confirmed meshes an edit has touched since they were made (known only for the meshes made or
    checked in this session: the others are not claimed)"""
    st = session.state(root, P)
    sigs = signatures(root, P)
    out = []
    for m in CONV.meshes(P):
        if m.pending or sigs.get(m.token) is None:
            continue
        if _walls_changed(st, P, m, sigs[m.token], (st.get('mesh_fp') or {}).get(m.token))[0]:
            out.append(m)
    return out


def follow_conversion(context, root, P, save=True):
    """regenConversion (14259) after an edit, for the pending meshes whose signature changed; writes the project when
    one was rebuilt and `save` (live.update's commit). Returns the meshes rebuilt."""
    if not P.conv:
        return []
    from .live import held
    t0 = time.perf_counter()
    T = tables(root, P)
    before = {iid: (m.data, m.symBaked, m.token, m.srcOrder, m.away) for iid in P.conv['entries'] if (m := P.items.get(iid)) is not None}
    with slow.part('pending meshes rebuilt (regenConversion)') as what:
        strands = strand_builder(root)                              # fork.43
        waits = held(root.name)                                     # (a drag whose rebuild waits for the release: the strands too)
        rebuilt = CONV.regenConversion(P, T, CR.crownData, lambda m: not (waits and through(P, m)) and changed(root, P, m), strands)
        strands.clear()
        # a mesh that came out the very same (a crown's, rebuilt at every edit: no signature says what crownData
        # reads; one whose walls' grids were computed again equal) keeps its data and token: nothing to refill or write
        same = [m for m in rebuilt if m.id in before and _same_data(before[m.id][0], m.data) and before[m.id][1] == m.symBaked]
        for m in same:
            m.data, m.symBaked, m.token = before[m.id][:3]
        if same:
            remember(root, P, same)
        # fork.43: but what it says of its walls may be new (a strand made walls by its button): written, or an undo and a
        # file opened again bring the old names back, and the next Convert takes the mesh for one of other walls
        said = [m for m in same if (m.srcOrder, m.away) != before[m.id][3:]]
        rebuilt = [m for m in rebuilt if m not in same]
        what[0] = ', '.join(m.name for m in rebuilt) or 'none'
    if rebuilt:
        remember(root, P, rebuilt)
    if save and (rebuilt or said):
        session.save_project(root, P)
    last_regen[root.name] = (time.perf_counter() - t0, len(rebuilt))
    return rebuilt


def _same_data(a, b):
    if a is None or b is None or a.faces != b.faces or len(a.pos) != len(b.pos):
        return False
    for p, q in zip(a.pos, b.pos):
        if p.x != q.x or p.y != q.y or p.z != q.z:
            return False
        if copysign(1.0, p.x) != copysign(1.0, q.x) or copysign(1.0, p.y) != copysign(1.0, q.y) or copysign(1.0, p.z) != copysign(1.0, q.z):
            return False                                            # (-0.0 and 0.0: bit for bit)
    return True


def reuser(root, P):
    """for Convert: reuse(new mesh) -> the data of an earlier mesh of the same group, made from the same walls, whose
    signature is the one the new mesh has now (the incremental reconversion), else None. The earlier meshes are
    captured here, before startConversion cancels a pending conversion; the signatures are read at each call (the
    grid revisions are current only once the tables were built)."""
    by_group = {}
    for m in CONV.meshes(P):
        if m.data is not None:
            by_group.setdefault(m.parent, []).append(m)
    stats = {'reused': 0, 'built': 0}

    def reuse(new):
        recent = _recent.get(root.name, {})
        if not by_group.get(new.parent) and not any(k[0] == new.parent for k in recent):
            stats['built'] += 1
            return None                                             # (no mesh of this group to compare with: the signature would say nothing)
        rev = session.state(root, P).get('grid_rev') or {}
        sigs = signatures(root, P)
        sig = CONV.meshSignature(P, new, rev)
        for old in by_group.get(new.parent, ()):
            if (sig is not None and old.srcSurfs == new.srcSurfs and list(old.srcCrowns or ()) == list(new.srcCrowns or ())
                    and list(old.srcPatches or ()) == list(new.srcPatches or ()) and list(old.srcStrands or ()) == list(new.srcStrands or ())   # fork.16, fork.43
                    and sigs.get(old.token) == sig):
                stats['reused'] += 1
                return old.data, old.symBaked, old.token, old.srcOrder
        got = recent.get(_recent_key(new, sig)) if sig is not None else None
        if got is not None:
            stats['reused'] += 1
            return got
        stats['built'] += 1
        return None
    return reuse, stats


def banner(P):
    """the line the tool draws at the top of the viewport about the meshes (pure): (text, kind) or None —
    kind 'preview' (orange), 'baked', 'live'"""
    if P is None:
        return None
    if P.conv:
        n = len(P.conv['entries'])
        return (f'CONVERSION PREVIEW · {n} mesh{"" if n == 1 else "es"} (orange) · Confirm or Cancel: D > Conversion', 'preview')
    ms = CONV.meshes(P)
    if not ms:
        return None
    view = CONV.viewOf(P)
    n = len(ms)
    what = f'{n} converted mesh{"" if n == 1 else "es"}'
    if view == 'baked':
        return (f'BAKED · {what} shown, {"walls, curves and strands" if any(m.srcStrands for m in ms) else "walls and curves"} hidden · Live: D > Conversion', 'baked')
    if view == 'live':
        return (f'LIVE · {what} hidden · Baked: D > Conversion', 'live')
    return (f'{what}, some shown · Live / Baked: D > Conversion', 'live')
