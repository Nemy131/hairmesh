# Changelog

## 1.2.0+fork.47 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.46 and were checked only in Blender 5.3.0.

- **The waiting time counts the Bend Angle surfaces.** Before a long rebuild the status bar gives the time for the locks and
  for the surfaces of the modifiers with a **Bend Angle**: "rebuilding 40 locks and the surface of 12 modifiers (~1.0 s)".
  Before, it counted the locks alone. It also says so when only surfaces are made again.
- **The first Convert says how far it is.** The first step of **Convert**, the longest after opening a file, showed one
  text until it was over. Now the status bar counts its locks and strands about once a second.
- **Tooltips.** Every setting that can be shown has one now (58 more), and so do the choices that had none.
- The meshes and the project's data are the same as in fork.46.

## 1.2.0+fork.46 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.45 and were checked only in Blender 5.3.0.

- **Faster first build and first Convert.** With many strands that have a **Bend Angle**, opening or building a project and
  the first **Convert** take less than half the time, and **Convert** takes over the rows the preview already made. The
  locks and meshes are the same to the last digit. A project without such strands gains little (the Wolfcut example: about 15 %).
- **Clearer waiting and messages.** After the locks, the status bar and the cursor also count the surfaces of the
  modifiers, and an import shows the wait cursor from the start. **Align Anchors** and **Align Anchors to Curve** say
  why they changed nothing. More fields have tooltips.
- The project's data is the same as in fork.45.

## 1.2.0+fork.45 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.44 and were checked only in Blender 5.3.0.

- **Draw a strand in one stroke.** The Draw page has a fourth mode, **Strand**. One drag makes a curve with a Profile
  modifier, and Extras when the preset has some, as one undo step. Before, it took a Freehand stroke, a profile, **Apply**
  and then the radius of each part and the tip.
  - The circle at the cursor is the width of the strand at its widest place. It is the circle of **Lock**, with the same
    keys. During a stroke only **[** and **]** change it.
  - The strand is turned to lie on the head along its whole length; an ear or eyelashes on its way do not turn it over.
    **Distance from Head** counts to its inner side, not to its middle, and each place is lifted by the depth the strand has
    there, so that it does not sink into the head and a thin root stays close to it. Two heads were measured, with the six
    built-in presets, against the same strokes drawn in **Freehand** and given the same modifier:
    - A simple test head, a closed skull shape of 2,560 faces without a face or ears. With six strokes for each preset, none
      of 9,360 points of the strands were inside it. The Freehand ones had 21 % inside.
    - A detailed character head with two-sided faces (25,500 pairs of triangles, back to back). With 320 random strokes on
      its front, sides, back and crown, in five widths, 0.4 % of the points were inside. 292 strands had none; the worst had
      21 %. The Freehand ones had 16 % inside.
  - Which side of the head is out is worked out from its shape, not from the normals in the file. So it also works on heads
    with every face twice, the second time turned, or with a turned shell for an outline. On the character head above it
    is right for all but 10 of 25,500 triangles, which are in the eyes. The first stroke on that head, and the first one
    after each undo, takes 0.1 to 0.2 seconds longer for it.
  - **Smoothing** evens out a shaky stroke, so that the curve gets few anchors and no corners from it. A long, shaky stroke
    on the test head got 4 anchors; in Freehand it got 31. Freehand and its **Simplify** are as before.
  - The ends are not joined to the anchors and curves under them, so strands can lie on each other without moving
    together.
- **Strand presets.** A preset holds a whole strand: its three profiles, thickness, rotation, tip, Bend Angle, the values
  set per anchor and the Extras with their paint. Profile presets hold one cross-section, and Copy Modifier lasts for the
  session and leaves the Extras out.
  - Six are built in: **Diamond Lock**, **Ridge Lock**, **Bangs**, **Side Lock**, **Twintail** and **Wisp**.
  - **Save Strand Preset** keeps your own in the add-on preferences, for every file. **Apply Strand Preset** puts one on all
    selected curves; each strand keeps its width. Both are on the modifier's sheet. Apply is also on
    the Profile page, and Save on the Draw page.
  - The rotation in a preset is relative to the head, so the same preset lies flat anywhere on it. After you move a
    strand's root, apply the preset again to realign it.
  - The Extras of a strand are replaced only when the preset has some.
- The project's data is the same as in fork.44. Strands drawn this way open in earlier versions.

Known limitations:

- A file saved with the Draw page on **Strand** shows no Mode in an earlier version. Draw works there as in **Anchors**, and
  the console shows a warning. Pick another mode before you save, or there.
- A strand is turned to the head when it is drawn and when a preset is applied, not while you edit it. **Paste Modifier**
  copies the rotation as it is.
- **Apply Strand Preset** does not move the curve: on a curve drawn close to the head, a thick preset can reach into it.
- A preset does not hold a **Strand Curve**, which belongs to its own curve. Applying a preset leaves it in place.
- The circle is the width without Extras: Curls, Noise and Thickness can make the strand wider.
- On a detailed head parts of a strand can still go into it (see the numbers above), mostly where the stroke steps onto an
  ear, over the face, or from one part of the head to another behind it. Raise **Distance from Head**, or move its anchors.
- Over hair that is already there, a strand follows the hair, but can go under a lock where the hair has a step.
- A stroke lands only on faces that look towards you, as in Freehand. A head with single faces that look inwards, or some in
  and some out, cannot be drawn on there: the stroke goes through to the far side. In Blender's Edit Mode, select all and
  use **Mesh > Normals > Recalculate Outside**, then click the head's button in the Project tab (**Set Head**) again.
- On a head with a shell for an outline, a stroke is drawn on the skin. Where the shell stands farther off than the strand,
  the strand lies between the skin and the shell. Raise **Distance from Head**, or set a head without the shell.
- The stroke shows as a line; the volume appears when you release. Pen pressure does not change the width.
- With **Symmetry** and **Weld Seam**, a thin strand on the mirror plane can come out of **Convert** with small holes
  (open, non-manifold edges). The same happens to a curve with a Profile modifier drawn in the other modes, also before this
  version. Lower the **Weld Distance**, or turn Weld Seam off.
- Your strand presets are saved with Blender's preferences. Blender does that by itself when you quit; with **Auto-Save
  Preferences** off, use **Save Preferences** in Blender's Preferences window, or they are gone with the session.
- A strand keeps the same number of faces around it up to its tip, also where it gets thin.
- One stroke makes one strand, not a bundle, and Strand sets up no UV maps.

## 1.2.0+fork.44 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.43 and were checked only in Blender 5.3.0.

- **A symmetric crown stays connected when you move, turn or scale it.** Moving its group sideways, or turning it about
  any axis but the one across the head, pulled the middle of the crown back to the head's center while the rest went
  along. The ends of the crown curves then came off the connectors, and Convert lost faces. Now the crown moves as one
  piece, and its mirror plane goes with it.
  - Afterwards the two sides still follow each other: moving an anchor or a handle, deleting, and **Mirror Again** all
    work across the crown's own plane. The crown sheet says when a crown has one.
  - Back in its first place, the crown mirrors across the head's center again. Put back by hand it is seldom there
    exactly: **Mirror Again**, or **Symmetric** turned off and on, then takes the head's center when the crown's own
    plane is no farther from it than 0.1% of the lower connector's length, measured at the anchors of the parting line
    and the lower connector.
  - It works with the crown item selected as well as its group, also when a crown curve was detached before or the
    group holds other locks.
  - Undo, Esc and saving keep the plane. A copy (**Shift+D**) of a crown has no symmetry, as before.
  - Dragging only some of a crown's anchors works as before: the middle ones stay on the plane. When the parting line
    and curves that end on it are dragged together, those ends stay attached too. The exception: anchors that have no
    pair to compare with (those of a curve added on one side, or of the curve whose mirror was detached) do not count
    as left out. When all the others are dragged, the crown moves as a whole and takes its plane along.
  - When a crown curve was detached from the lower connector, or deleted, the anchor it leaves there still follows its
    pair, the root of the mirror curve, and the other way round. Before, it stayed behind with a notice that the curve
    has no mirror. Anchors that really have no pair stay where they are, with that notice, as before.
  - When two symmetric crowns share a middle anchor (their parting lines welded together, then **Mirror Again**), that
    anchor stays on the plane of the crown that was made first.
  - **Symmetry Off** keeps the crown's own plane. Turned on again, the crown mirrors across it, or across the head's
    center when it was moved off that plane in between.
- **Another center.** When the head is replaced, or a project without a head is opened again and its center comes out
  elsewhere, a symmetric crown stays as it is, on its own plane. Before, the first edit pulled its middle to the new
  center.
- **Migrate Hair keeps a crown symmetric.** The crown came in with the pairs and middle anchors of the file it was in, by
  their old numbers: editing one side did not move the other, and an anchor that happened to have one of those numbers
  could be pulled onto the mirror plane. Now they come in under the new numbers, and the crown's own plane with them.

Known limitations:

- The original app and earlier versions do not know a crown's own plane. When a file with a moved or turned symmetric
  crown is edited there, the middle of the crown goes back to the head's center, as before.
- A crown that was turned and is then scaled along one axis only is no longer symmetric. Its curves stay attached, but its
  middle is pulled onto the mirror plane it had, so the shape changes around the parting line. Scale before you turn it,
  scale all axes together, or turn the crown's symmetry off first.
- Of two symmetric crowns that share a middle anchor, move the one made later together with the first: moved alone out
  of its plane, its middle goes back to the plane it had, and its shape changes around the parting line. The ends stay
  attached, so no notice says so.
- A crown that an earlier version already pulled apart is not put together again. Undo there, or attach the ends again.

## 1.2.0+fork.43 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.42 and were checked only in Blender 5.3.0.

- **Convert takes Profile strands and flat locks too, and keeps them.** Curves with a Profile modifier, flat locks,
  volume branches and extruded locks inside the ticked groups (and their unticked sub-groups) now go into the group's
  mesh together with its walls, crowns and patches. Before, each one had to be turned into walls with **Convert to
  Curves & Walls**, which deletes the original.
  - The mesh is the one you get from **Convert to Curves & Walls** on every strand and then **Convert**. The modifiers
    and curves stay in the project, so you can go on editing them and convert again.
  - A pending mesh follows its strands, and a confirmed one is counted as changed after an edit of a strand.
  - **Live** and **Baked** switch the strands with the walls. **Cancel** brings them back.
  - A group with strands alone makes a mesh. The Conversion list shows how many strands a group has.
  - A strand belongs to the group its source curve is in. Strands outside every group are not converted, as with
    walls; the message after Convert says how many there are.
  - A strand of a group that is not converted changes no mesh.
  - **Shift+D** on a converted group: the copy's mesh goes with the copied strands.
  - A strand you drag out of the converted groups is left out by the next Convert, and shown again on Confirm.
  - **Your work on the mesh stays** as with walls (fork.41): after an anchor or a setting of a strand is changed, or the
    group moved, while the vertices and faces are the same ones. Reversing a strand's curve, moving a strand to another
    sub-group so that it is joined in another place, another profile, or a point of the profile added or deleted makes the
    mesh again. The order of the strands within one group does not matter.
- **Symmetry: work on the mesh never goes to the mirror image of another part.** A wall or a flat lock in the mirror plane
  has no mirror image. When another one took its place there, with as many vertices, Confirm (fork.41) kept the UV maps and
  weights of the mirrored half on the image of the wrong part. Now the mesh is made again. A symmetric mesh converted by an
  earlier version does not say which parts have an image: at the first Convert and Confirm it stays only if nothing moved.
  The same goes for a wall tied to a lock of another group: when a mirrored edit makes its vertices run from its other end,
  the mesh is made again. Before, the UV maps could stay upside down.
- **Apply Symmetry** makes the mirror of a flat lock, a volume branch or an extruded lock a lock too. Before, the mirror
  was a plain curve, and Convert made nothing of it.
- **Convert to Curves & Walls** by its own button works as before. A converted mesh made from the strand goes on with
  the walls it became. When the strand is hidden and its mesh is shown, the new curves and walls are hidden too; **Live**
  shows them.
- **A curve used twice.** When a wall, a patch, a crown, a guide or another strand uses a strand's source curve, Convert
  keeps both. The button deletes that curve and what hangs on it.
- **Confirm keeps the mesh there was** when everything that was to replace it has no face (all it was made from was
  deleted while pending, or a move cut the ends of a crown's curves off its connectors). The message after Convert and
  Confirm names it. Before, an empty mesh replaced it. A mesh that lost only some of its faces still replaces the earlier one.
- Models without strands give the same meshes and files as fork.42, with three exceptions: a mesh under a Symmetry says in the
  file which vertices have a mirror image, a wall of one row of faces, or whose rows run from its tip, is marked in the mesh's list, and Confirm keeps the mesh there was instead of an empty one (above).

Known limitations:

- A flat lock or volume branch that starts from the anchors of a wall or a crown joins it, so that wall's or crown's
  part of the mesh changes a little around the start, exactly as after **Convert to Curves & Walls**. This holds when
  the lock is in another converted group too: both meshes then meet along the same edge.
- Confirm or Cancel before you save a file for an earlier version or for the original app. They do not know which
  strands a mesh was made from: a mesh still pending there loses its strands at the next edit. In a confirmed mesh only
  the list is lost: click **Live** to show the strands again, and **Convert** makes the mesh anew.
- Converting again after you move, turn or scale a strand can place its loops a little differently, so the mesh is not
  exactly the old one moved. Shape keys keep the direction the turn gave them, also where a strand's profile or a free
  flat lock did not turn with its curve.
- While a conversion is pending, an edit of a strand takes longer than one of a wall: about 1 s in a group of 3 strands and
  2 to 3 s in one of 40. Confirm first, or use smaller groups.
- In rare cases a mesh with very short or overlapping walls or strands keeps its UV maps with some vertices in the wrong
  place after an edit. In a test of 2,986 random models this was 11 of 16,856 kept meshes.
- A file saved by fork.41 or fork.42: the first time you convert again, a mesh with a wall of one row of faces stays only if
  nothing moved.
- After **Shift+D** on a converted mesh, edits of the copy are not counted as changed until you convert it again, as with
  walls.
- A project without a head takes its center and size from the curves each time the file is opened, for walls too. When they
  differ from those of the session before, the first Convert after opening can make the mesh a little differently: a
  strand's section turns, and in most cases the UV maps stay with their part; a flat lock, a wall and now and then a strand
  can face the other way, and then the mesh is made again without the work on it. Later openings change nothing while the
  curves stay as they are. With a head this does not happen.
- With **Symmetry** and **Weld Seam**, a strand on the mirror plane that is thinner than the **Weld Distance** is flattened
  onto the plane, as it was after **Convert to Curves & Walls**. Lower the Weld Distance, or turn Weld Seam off.

## 1.2.0+fork.42 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.41 and were checked only in Blender 5.3.0.

- **Convert: pinched and vanishing strands.** On tight bends and very thin sections, Convert's welds could join a strand
  to itself, leaving edges with three or more faces, or take most or all of its faces. Such a group is now built again
  with smaller weld distances for those strands only. The new mesh is kept only when it is better: walls that were gone
  are back, or there are fewer defects and no kind of them grew. All other meshes are the same as before.
  - The next Convert of a group with such a strand can give another mesh than before, with other vertices and faces.
  - Converting a group with such a strand takes longer, as it is built two to four times.

Known limitations:

- Edges where several locks meet under **Merge Shared Trunks** can still have three or more faces.
- A thin strand that loses up to a quarter of its faces, often near its tip, is not built again.
- Where very thin locks share a trunk, a mesh with much more of the strands back can lack a little that was there, or
  have a few new faces with five or more sides.

## 1.2.0+fork.41 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.40 and were checked only in Blender 5.3.0.

- **Convert and Confirm again keep your work on the mesh.** Confirm used to refill every mesh, even one that came out
  the same, so UV maps, vertex groups and the rest of the work on its vertices and faces were lost. It now compares
  the new result with the mesh in the scene, also after saving and reopening the file.
  - **The same mesh:** left alone. UV maps, vertex groups, attributes, the material slots of the faces, manual shading
    and shape keys stay.
  - **The same vertices and faces, moved:** only the positions are updated. Everything else stays. Shape keys follow:
    the Basis takes the new positions and the other keys keep their difference from it, turned and scaled when all the
    curves were turned or scaled as one. When the mesh or its preview was moved without the curves since the last Convert,
    the keys go back to the curves with it, also when a curve was edited in between. Free custom normals turn too, or give
    way to automatic ones when the mesh changed shape.
    In a symmetric group turned across its mirror plane, by any angle, the keys of the mirrored half stay as they were
    turned by the move and are wrong after the next Confirm.
  - **Other walls, crowns or patches, another order of them, a Container switched, a curve reversed or Width Segments
    moved from one wall to another:** the mesh is made again even with as many vertices and faces, as they belong to other parts now. To see this, each converted mesh now
    says in the project how its walls and curves were laid out. A mesh converted by an earlier version does not: at the
    first Convert and Confirm it stays only if nothing moved.
  - **Different vertices or faces**, edits by hand included: the mesh is made again from the result, as before.
- **Moving a confirmed mesh** with the gizmo, **G**, **R** or **S**, alone or with its group, moves everything on it:
  UV maps, vertex groups, shape keys and custom normals stay, and so do vertices, edges and faces edited by hand. Before,
  all of it was lost, and shape keys held the mesh at its old place.
- **A mesh linked from a library** on a converted object is made local before it is written. Before, it was not updated, or
  Blender crashed.
- **Confirm while the mesh is in Edit Mode** now puts the new result into it when its vertices or faces changed. Before,
  the old shape came back on leaving Edit Mode.

## 1.2.0+fork.40 (unofficial fork, github.com/Nemy131/hairmesh)

- **Existing projects:** Bend Angle defaults to 15° on all Profile modifiers,
  including those saved in older versions. Opening an existing project may
  change the preview of curved strands and the result of their next Convert
  to Curves & Walls. Set **Bend Angle** to **0°** below **Loop Step** in the
  modifier panel to restore the previous behavior. Already converted meshes
  are unchanged.

These changes build on fork.39 and were checked only in Blender 5.3.0.

- **Bend Angle.** Automatically adds loops where a Profile modifier's strand bends sharply, targeting roughly this
  many degrees of centre-line turn between neighbouring loops while leaving gentler stretches close to **Loop Step**.
  - Set **Bend Angle** (0° to 90°, default **15°**, **0°** = off) directly below **Loop Step** on the Profile
    modifier sheet. Setting **0°** keeps the exact fork.39 output.
  - **Preview matches Convert.** A shared plan computes the preview loops, wall faces, winding, painted Extra
    weights and Disc Guide hits from the same conversion and row tables used by **Convert to Curves & Walls**,
    including closed curves, collapsed tips, asymmetric or glued profiles, Curls, Noise and Masks.
  - **Budget and fallback.** Locks keep within a 385-loop cap. Required sections can exceed 160. On Convert,
    original anchors, closure, Collapse, anchor Tilt and Strand Curve points are kept first; Curls, Noise, Tilt and
    Bend sections are added only within the remaining 160-section budget. If mandatory gap checks cannot fit in the
    budget (for instance, very small steps on long curled strands), the lock falls back cleanly to the exact off (0°)
    result and stores `0` on the converted edges.
  - **Scope and interactions.** Applies only to Profile strands (including closed curves) — not wall-built locks,
    Crowns or Patch walls, nor after Convert to locks welded along a shared segment with another lock or opened by
    deleting a wall. It is also off for strands in a group (or below a group) that has non-Relax **Even Loops**, and
    for strands near or welded to a converted **Proxy Shell**'s painted locks (the preview uses a conservative check
    and shows the 0° result; Convert itself checks the real **Proxy Shell** / **Even Loops** cover and converts with
    0° when the new lock is covered). With **Guides**, higher Priority weakens the curvature effect; with **Density**,
    values above 1 take whichever spacing is denser and values below 1 coarsen together (legacy Tip Density is
    evaluated after Tip migration).
  - **Editing and performance.** On edges converted with Bend Angle > 0, Unweld, Detach (group and connector) and
    Split Ends preserve only section markers (`sec`) on new anchors (for a shared anchor, only when every edge using
    it has Bend Angle > 0), and new branch curves from Split Ends do not inherit Bend Angle. Split at Anchor and wall
    cuts carry `para` and Bend Angle; Join and same-piece merges keep it only when both sides match (0 otherwise);
    Duplicate and **Apply Symmetry** copy it. Plans are cached by input fingerprint, `resampleParallel` uses binary
    search, and heavy strands skip mid-drag pause rebuilds and update once on release.

Known limitations:

- Near Even Loops or a Proxy Shell, the preview may still differ from the converted result, as in earlier versions;
  Bend Angle is not applied to strands those sets cover.
- With **Apply Symmetry**, the original and the copy choose their loops independently. In rare cases, when a
  value falls exactly on a rounding boundary, one side can get a slightly different loop count.

## 1.2.0+fork.39 (unofficial fork, github.com/Nemy131/hairmesh)

Checked only in Blender 5.3.0.

- **The Brush moves strand anchors.** With a [Strand Curve](docs/tools.md#strand-curve) shown, the anchor Brush
  (**Alt+1**, **Brush: Anchors**) moves its square anchors inside the circle too, with the same Screen / Surface Mode,
  Radius and Hardness, and saves them as strand adjustments, the same as a drag in Select (the root and a closed
  curve's seam stay). A strand anchor under the circle moves by the brush's step once, also when the main anchors
  under the circle move the lock beneath it. **Shift+Alt** smooths strand anchors along the strand curve. **Affect**
  follows the main anchors' rules: Selection with strand anchors selected moves only those (the main anchors stay),
  with main anchors or curves selected no strand anchor, and with only the modifier selected every strand anchor
  shown; All every strand anchor shown; Selected Anchors the selected ones; Selected Groups those of the locks in the
  groups of the selection. Moving many locks' main and strand anchors together costs about 1 to 1.5 ms (2.5 to
  3.5 ms with Curls) per lock and step, after the first step of the stroke. **Mirror** moves the strand anchors of the other side (an Apply Symmetry copy).
  Inflate, shrink and the Handles target leave strand anchors alone; a strand curve whose Use the Adjustments is off
  stays. One stroke is one undo step. The strand curve is now drawn in the Brush sub-tool as well (picked and
  edited in Select as before). The Brush no longer refuses a stroke while strand anchors are selected.

## 1.2.0+fork.38 (unofficial fork, github.com/Nemy131/hairmesh)

Checked only in Blender 5.3.0.

- **Viewport Wireframe sync.** Turning the 3D View overlay **Wireframe** off (the header's Overlays, or the **`** key
  of Max PolyTools) hides the anchors, the curves and the wire of the live and pending preview meshes in every
  HairMesh project of the scene; turning it on shows them again. Previews made while it is off follow it, Live
  Shader's Wire included. **Preferences > Sync with Viewport Wireframe** turns this off.
  - Blender starts with the overlay's Wireframe off, so nothing is hidden until you turn it on and off once.
  - Turning it on shows Anchors and Curves again, even ones you hid in Display yourself.
  - While it is off, Live Shader's **Wireframe** checkbox has no effect.
  - The state is kept with the project's root in the .blend: it survives undo, redo and reopening the file, and an
    undo that brings back the other state follows the overlay again.
- **Brush keys.** While the HairMesh tool is active, **Alt+2** turns the Brush's **Mirror** on or off and **Alt+4**
  switches **Affect** between **Selection** and **All** (from Selected Groups or Selected Anchors it goes to All). A
  running Brush's header follows at once.

## 1.2.0+fork.37 (unofficial fork, github.com/Nemy131/hairmesh)

Checked only in Blender 5.3.0.

- **Brush key.** The Brush sub-tool (the anchor brush) is now on **Alt+1** instead of **M**, so **M** is Blender's
  again while the tool is active. The Profile Editor's own **M** (Select / Brush inside the editor) is unchanged.

## 1.2.0+fork.36 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.35 and were checked only in Blender 5.3.0.

- **Strand Curve.** A sub-curve that follows the centre line of a Profile modifier's lock while the main (source)
  curve stays as it is. It adjusts the shape of the lock after Curls and Noise, section by section.
  - Select a Profile modifier (or its curve) and click **Add Strand Curve** in the **Strand Curve** block of the
    modifier sheet. The anchor count follows the Curls turns and Noise (4 to 32).
  - In Select, selecting that modifier, its Extra, its curve or an anchor of the curve shows the strand curve as a
    teal line with square anchors.
  - Click a square anchor (**Shift** adds, **Ctrl** toggles), drag it, box-select, or use **G**, **R** and **S**
    (with axis locks and typed values) and the gizmo. **A** selects all anchors of the strand curve, **Numpad .**
    frames the selected anchors, **RMB** on the line adds an anchor, and **X** / **Delete** removes anchors (a tip
    anchor is not removed: it goes back to 0).
  - The sheet offers **Anchors** (resamples to a new count), **Use the Adjustments** (off shows the lock without
    them), **Reset Selected**, **Reset All** and **Remove Strand Curve**.
  - An adjustment reaches as far as the neighbour anchors on each side while those are unmoved (up to one anchor
    further once a neighbour has an adjustment of its own), and the root does not move. Adjustments
    stay in place when you cut, join, reverse or extend the main curve. **Convert to Curves & Walls** uses the
    adjusted shape, and **Apply Symmetry** gives the copy a mirrored strand curve as well.
- **Cutting a curve right after an anchor was inserted keeps guide hits in place.** The cut read its position from
  the curve's length before the insertion, so a cut at a quarter of a two-anchor curve counted as its end and a
  guide hit could land on the wrong piece. This also changes where such hits sit on curves without a strand curve.
- A Mask whose **Affects Only** names an Extra that was deleted while hidden now updates the lock at once.
- Limits: the Brush does not move strand anchors yet (next version). While a strand curve is shown, **RMB** on its
  line adds a strand anchor; on a lock without Curls or Noise that line lies on the main curve, so deselect first (**Alt+A**)
  to insert a main anchor there. **Shift+D** cannot duplicate strand anchors.
  **Alt+S** and **Ctrl+T** (thickness and tilt per anchor) act on the main curve's anchors. Changing the turns of
  the Curls can put an adjustment on another coil. The root keeps its direction, so a large sideways move of a strand
  anchor near it can pinch the lock there. With about 24 strand anchors or more, one anchor moved far between unmoved
  neighbours is followed coarsely. Convert reserves sections for the main anchors and the adjusted stretches, which
  can pass the usual 160 sections on a lock with very many of both.

## 1.2.0+fork.35 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.34 and were checked only in Blender 5.3.0.

- **Apply Symmetry mirrors the Extras of a Profile modifier.** The copy's Noise and Curls now wind the other way, so
  the applied half matches the mirrored half the live preview showed. Previously they wound the same way as the
  original. A Twist from an older file that has no angle stored turns the other way too.
- **A copied Mask limits the copied Extras.** The copy's **Affects Only** list now names the Extras of the copy.
  Previously it named the original's Extras, so the copied Mask limited nothing on its own lock.
- The copy stores the opposite direction as negative values: the Curls' turns per quarter, Noise's **Spread
  Outwards** and Twist's **Angle at 100%**. Their sliders show the size and keep the direction when you edit them,
  even through zero.
- Locks you did not apply, and halves applied before this version, keep exactly the same surface. The original app and
  earlier forks wind an applied copy the right way, but they draw its Curls with fewer rings and convert them with
  fewer sections, so the coils can look coarse there.

## 1.2.0+fork.34 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.32 and were checked only in Blender 5.3.0.

- In **Select**, hold **Ctrl+Shift** to see the brush circle and the Bezier handles of selected curves,
  walls, anchors or a NURBS disc. Release the keys to hide the preview.
- **LMB drag** brushes only their handle tips under the circle, even if you start on an anchor or another curve.
  Anchors stay put. Radius, Hardness, Mode and Mirror work as in Brush. **Affect** is ignored and stays unchanged.
- Release the keys mid-drag and the stroke continues until you release LMB. **Esc** ends the stroke and keeps
  the edit. Each drag is one **HairMesh Handle Brush** undo step. Select and the selection order stay the same.
- A click without a drag changes nothing and adds no undo step. With no anchors in the selection,
  **Ctrl+Shift + LMB drag** still paints the selection. **Ctrl** alone and **Shift** alone work as before.
- With a selection that gives anchors, Ctrl+Shift + click / drag is now this handle brush, so use **Ctrl** alone (without Shift) for what Ctrl + click did before: detaching welded anchors, sliding connected anchors, adding or removing a NURBS disc in the Groups list, and painting the selection.

## 1.2.0+fork.32 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.31 and were checked only in Blender 5.3.0.

- **Thickness and tilt per anchor.** Select anchors on a curve with a Profile modifier. **Alt+S** multiplies the
  thickness there and **Ctrl+T** turns the profile around the curve. Drag or type a value. With no anchors
  selected, a selected curve, modifier or group changes the whole lock.
  - **Profile at the Anchor** on the anchor sheet shows the values and sets them on every selected anchor.
    **Reset** there and **Reset All** on the modifier sheet restore the defaults.
  - Values vary smoothly between anchors. They stay when you insert, delete, weld, split, cut or copy, and the
    tilt mirrors with Symmetry. **Copy Modifier** carries them to another curve.
  - **Convert to Curves & Walls** keeps them and adds sections where the profile turns, aiming for at most
    45 degrees per section and stopping at 160 sections.
- **Twist the Profile is an amount.** In the Curls it runs from 0 to 100% instead of on or off. **Twist Start** sets
  where along the lock the turning begins, and **Curl Twist** on the anchor sheet sets the share at each anchor.
  **Rotation in Spiral** offsets the angle, as before.
- Hair that uses none of this keeps exactly the same surface. The original app and earlier forks ignore the new
  values: they show the lock without the changes at the anchors, a partial twist as 100% and its start at the root.
- Cancelling a right-click insertion after dragging now restores the curve immediately. Previously the dragged
  shape stayed until the next edit and **Convert to Curves & Walls** used it.

## 1.2.0+fork.31 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.30 and were checked only in Blender 5.3.0.

- **Edit Profile** and **Edit Profiles** fit the available viewport space. **Ctrl+Wheel** resizes the frames,
  **Move** repositions the window and **Home** restores the automatic layout. Both editors remember the
  same relative size and position without adding undo steps.
- Clicking outside the frames keeps the editor open and preserves the selection. Drag from outside to
  box-select points. Use **Enter** or **×** to close the editor, or **Esc** in Select.
- Start a brush stroke outside a frame when the circle reaches it. The nearest frame keeps the stroke.
  Adjust the brush radius and hardness anywhere in the viewport away from the window buttons.
- Opening the editor from the HairMesh pop-up closes the pop-up, which used to stay open over the frames.
- Opening the editor from the sidebar now aligns clicks with the drawn points. In a split or quad view,
  the frames appear only in the view where you opened them.

## 1.2.0+fork.30 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.29 and were checked only in Blender 5.3.0.

- **Drag rows in the HairMesh Outliner.** Drag the name of a curve, wall, modifier or group onto a group row to
  move it into that group, or onto the project row at the top for the root level. It works in the **O** pop-up and in
  the sidebar (N). Dragging a selected row takes the whole selection. Any other row leaves the selection behind.
  - While you drag, the bar over the list and the status bar say what moves and where. Rows that can take it are raised
    and the one under the pointer is blue. The wheel scrolls. **Esc** or a right click cancels.
  - The result is the same as **Cut** and **Paste**: walls go with their curves and the live meshes and collections
    follow. A drop is one undo step and leaves what you cut on the clipboard.
  - Clicks, **Shift** and **Ctrl** clicks and the double click to rename work as before. Names take four more pixels at 100% scale.
  - A drag stays in the list it started in. Scroll with the wheel. The list doesn't scroll at its edges, and a closed
    group opens only after the drop.

## 1.2.0+fork.29 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.28 and were checked only in Blender 5.3.0.

- In **Edit Profile** and **Edit Profiles**, drag from empty space to box-select points across frames.
  **Shift** adds points and **Ctrl** subtracts them.
- **G** moves the selection across frames. **R** and **S** rotate and scale around each frame's selection
  centre. Glued points stay together. Use **X** or **Y** for an axis, **Ctrl** to snap, **Shift** for
  precision or type a value.
- **M** switches to the profile brush. Drag to move points or hold **Shift+Alt** to smooth them.
  The editor remembers its own radius and hardness. Each changed transform or stroke takes one undo step.
- If the editor misses a mouse release or another window takes focus, it confirms the drag so far.
  **Ctrl+drag** separates glued points even when they're selected together.

## 1.2.0+fork.28 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.27 and were checked only in Blender 5.3.0.

- **Ctrl+Shift + LMB drag** brushes Bezier handles for one stroke with either Brush setting. Hold
  **Ctrl+Shift** to preview the tips. Releasing the keys mid-drag keeps the stroke on handles.
  **Inflate** moves to **Ctrl+Shift+Alt + LMB drag** with Anchors. Other brushes keep their radius shortcut.
- **Handles Follow** turns and stretches frozen Bezier handles when you brush **Anchors**, drag anchors
  in **Select** (including after right-click insertion), use the **Move gizmo** or press **G**.
  Neighbouring anchors can adjust their handles even when they stay in place.
  - **Follow: Handles** under **Mirror** in the Brush panel is the same option as **Handles Follow**
    under **Drag on Head** in the Viewport tab. It is on by default.
    Turn it off to keep each frozen handle's direction and length. **F9** changes only the current
    gizmo or G move. The Brush checkbox dims for **Handles**, and all handle strokes skip this setting.
  - Every move starts from the handles at the press. Returning the anchors to their starting positions
    restores the original offsets. Aligned handles stay aligned and corners keep their angle.
  - At a Y junction the branch handle follows the passing curve without flipping sides. Hand-made kinks
    from earlier versions remain until you use **Recalculate Handles**.
  - An anchor usually keeps its offsets when every neighbour on every curve through it moves with it.
    Like an automatic end, a curve end aims at its neighbour's facing handle and turns when it turns.
    With Roundness or Smoothing, a single frozen side follows the opposite automatic handle.
    Moving a whole curve preserves its shape, though handles can adjust at a stationary branch.
  - Ctrl slides keep their own shape. Free movement resumes from the slid handles. Rotate, Scale,
    Align, Position fields and both Extrude tools are unchanged.

## 1.2.0+fork.27 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.26 and were checked only in Blender 5.3.0.

- **Live Shader.** In **Viewport**, pick a mesh in **Shader From** and turn on **Live Shader** to preview
  the hair in Material Preview with that mesh's node material and Geometry Nodes modifiers. The scene shares
  one set of material copies across Live groups. The source and converted meshes keep their own materials.
  - **Hair Color** changes the preview. Turning Live Shader back on keeps the color for the same source.
    A different source starts with its own color. **Update From Source** takes a fresh copy and keeps the hair color.
    The preview keeps working if you remove the source. **Wireframe** shows the Live wires over the shader.
  - Group colors are hidden while Live Shader is on. Turn on **One Smoothing Group** too for smoother toon
    shading borders. A shell outline modifier doubles each group's evaluated geometry and can slow down editing.
  - Turning Live Shader off restores the previous view if you left it in Material Preview. After reopening the file,
    turning it off leaves the view in Material Preview.
- The weight brush temporarily switches Material Preview to Solid even when Live Shader is off.
- A group color no longer replaces a material you put in a Live mesh's first slot.
- Set Head and New Project refuse a Live mesh as the head.

## 1.2.0+fork.26 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.25 and target Blender 5.3.0.

- **One Smoothing Group.** The new checkbox in **Viewport** and **Conversion** smooths every face and clears
  sharp edges on Live meshes and on pending and confirmed Convert meshes. It is off by default for flat shading.
  - New and rebuilt meshes follow the setting. Walls that share no vertices keep a visible border. The option leaves the geometry unchanged.

## 1.2.0+fork.25 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.24 and were checked only in Blender 5.3.0.

- **Brush: Handles.** The Brush sub-tool has a new **Brush** row, **Anchors** or **Handles**, above Mode. With
  **Handles**, LMB drag moves the Bezier handle tips inside the circle in the drag direction, softer towards its rim.
  The anchors themselves stay where they are. Mode, Affect, Mirror, Radius and Hardness work as for Anchors.
  - Only a handle whose tip is inside the circle moves (Screen: on screen; Surface: in 3D around the touched
    point). An anchor inside the circle whose tips are outside it is not touched.
  - The handle on the other side stays on one line with the moved one and keeps its length, as when a handle dot is
    dragged (fork.9). An anchor that is a corner (its handles not on one line, made with Shift in fork.9) stays a
    corner: only the handle under the brush moves.
  - Brushed anchors are frozen as with the handle dots: Smoothness, Roundness and Smoothing leave their handles alone
    until **Recalculate Handles**. Moving the anchor later carries its handles.
  - Welded trunks share the brushed handle; at a Y junction the passing curve and the branch each keep their own.
    Symmetric crown pairs follow. With **Mirror** on, the partner anchor's matching handle moves by the mirrored
    step. On the mirror plane, a handle along the plane slides in it, and the two handles of an anchor that mirror
    each other move together along the axis. A partner without the matching segment is left alone.
  - Each stroke is one undo step, **HairMesh Handle Brush**. **Esc** during a stroke keeps it, as with Anchors.
    A click without a drag changes nothing.
  - Before a stroke, the handles near the circle are drawn (white, orange when frozen); the ones a press would move
    are yellow. During a stroke the moved handles and their mirrored partners are yellow.
  - Shift+Alt, Shift+Ctrl and Ctrl+Alt do nothing with Handles. Ctrl drag and Shift drag still set the radius and
    the hardness, so a one-sided (corner) edit is the Shift drag of a handle dot in Select.
  - Limits: a handle of length 0 (Smoothness 0) has no direction and is not brushed. Anchors attached to a brushed
    curve follow the new curve, as with any edit of that curve.

## 1.2.0+fork.24 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.23 and fix the remaining review findings of the Patch tool. They were checked only in
Blender 5.3.0.

- **Patch bulge keeps its side after reopening.** In a project without a head, the frame is refitted to the hair
  on every open, which could flip a patch's winding and bulge. A patch made without a head now stores the
  centre it faces away from. Older patches, and patches brought in by Migrate, store the centre they get when
  opened. Projects with a head save as before.
- **Bulge range.** Bulge stays between -1 and 1, as in the sheet and with Ctrl+Wheel, including values set
  through the API. A saved value outside that range opens clamped. NaN or infinity is a format error. A patch
  whose bulge would push a vertex beyond single precision gets no mesh.
- **Welding pinches a patch.** A weld that makes a patch boundary pass the same anchor twice, such as welding
  middle anchors of two opposite sides, now deletes the patch as other broken boundaries do (Ctrl+Z restores
  it). Before, the patch stayed and converted, but **Edit Patch** refused it. Such a patch saved by an earlier
  build opens without a grid in Live or Convert.
- **Apply Symmetry.** A mirrored patch bulges to the mirrored side even when its plane passes through the
  centre it is oriented from. The mirror's **Flip** is set to match at that moment; after moving both halves,
  check it again.
- **Long boundaries.** The loop search no longer fails with a recursion error on boundaries of many hundreds of
  anchors. The patch it finds is unchanged.
- **Duplicate.** A duplicated converted mesh keeps its source patches and crowns, as it keeps its source walls.
  Converting the original group again still keeps the copy's mesh.
- **Files.** **Match Walls** and **Flip** must be true or false (or 1 / 0) in a project file.
- **Live preview.** Rebuilding the row tables no longer recomputes the wall match of every patch. A patch still
  follows a wall whose grid changes.

## 1.2.0+fork.23 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.22 and were checked only in Blender 5.3.0.

- **Esc keeps attached ends consistent.** Cancelling a drag or a gizmo move now also restores what an
  attached end remembers about its host curve. Before, an end that came off during the drag and was put
  back by Esc could jump along its host at the next edit of that curve, such as deleting the host's last
  anchor.

## 1.2.0+fork.22 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.20 and were checked only in Blender 5.3.0.

- **Tip Fade Offset.** On the wall's Shape sheet, just below **Bulge Fade (Tip)**, set how much of the lock
  stays flat from the free tip before the bulge fades in. At 0 the fade starts at the tip. The slider dims
  when Bulge Fade (Tip) is 0. The offset applies to the Second Surface too. Segments to Curves, Thicken and
  Unite Locks keep it, and wall presets save it. An offset plus tip fade above 1 also keeps the root end from
  reaching the full bulge. Presets saved before fork.22 still apply and leave the wall's offset as it is; presets
  saved from fork.22 on carry the offset, so an older build (fork.21 or earlier) does not read them.

## 1.2.0+fork.20 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.19 and were checked only in Blender 5.3.0.

- **Slide along each anchor's own curve.** Hold Ctrl during a drag or a Move gizmo operation. With several
  anchors, each follows the displacement from where Ctrl went down and picks its own curve at a fork.
  Selected neighbours and anchors that cannot slide stay put. An anchor also stays put if its neighbour
  is attached to a curve through another slide candidate. If none can slide, the ordinary move continues.
  One anchor works as before. For several anchors, F9 remembers the final curve for each sliding anchor.
  With the Move gizmo, F9 uses the free move up to the last Ctrl press and omits earlier slides. Releasing
  Ctrl before confirming leaves only the free move on replay, without the handle changes, even for one anchor.
  An end that came off and returned near its host may stay attached on replay.

## 1.2.0+fork.19 (unofficial fork, github.com/Nemy131/hairmesh)

These changes build on fork.18 and were checked only in Blender 5.3.0. See the [tool guide](docs/tools.md)
for the full controls.

- **Anchor Transform.** Enter an absolute X, Y or Z in World or Root Local space. Selected free anchors move
  by the same offset. The fields are read-only when the last selected anchor is attached.
- **Align Anchors.** Choose Last Selected, Average, Minimum or Maximum and click an axis in Transform.
  Attached anchors count toward the target and follow their curves. Shared anchors move once.
- **Junction Preview.** In Rotate Junction, scroll through Automatic and pairs of eligible open directions.
  Cyan marks the smooth pair on the live preview. Click or press Enter to keep it, or Esc to cancel.
- **Check Topology.** Inspect visible Live meshes for seam gaps, inconsistent winding, bad joins, distorted
  quads, possible overlaps and mirror mismatches. Open edges are counted separately. Overlap checks cover
  coincident faces and coplanar convex overlaps. Click a result to frame its sources. Recheck after edits.
- **Relax Brush.** Enable Relax (Pin Boundaries) on Even Loops to reuse its mask. Paint to redistribute
  interior loops with all four wall borders and division counts fixed. Esc cancels the current stroke.
- **Brush Mirror warnings.** With overlays on, hover before painting. An orange X marks a missing partner.
  A magenta diamond warns that a hidden partner will move. A square marks that partner when in view.
- **Copy Profile / Paste Profile.** Transfer Start, Middle and End sections for this session. Existing
  modifiers keep Radius, Rotation, tip settings and Loop Step. New modifiers use the usual Apply defaults.
- **Choose Alignment Curve.** Project anchors or use Even Spacing in selection order along a visible HairMesh
  curve. Both use Root Local distances and skip attached anchors and points that drive the reference.
  Choose the curve again after reopening the file.
- **Diamond.** Apply a four-point profile with a central ridge and a thickness of 35% of its width.
  A saved Diamond preset remains available separately from the built-in shape.
- **Wall presets.** Save settings from the last selected wall in the current scene and apply them to selected
  walls. Each wall keeps its curves, group and type. Junction fade transfers only between junction walls.

## 1.2.0+fork.18 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.17 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Match Walls** is on by default. The Patch sheet and tool header show the effective **(matched)** counts.
  Turn it off to edit the stored counts. Live follows the group's wall borders. Convert uses the open edges left
  after tapering, welding and sewing, skipping edges with two faces and those reserved for **Weld Seam**.
  When opposite walls have different counts, Convert splits edges on the coarser wall, which can create n-gons
  there. The patch stays all quads.
- **Weld Distance** now saves immediately and refreshes the live mirror when the distance changes.
- **Patch editing.** Split Ends keeps corners that follow a branch together. Esc in Edit Patch preserves external
  welds. Closed curves keep the chosen arc through edits and reloads. Splitting inside a side still deletes the patch.
- **Patch limits.** Four-sided grids and matched three-sided grids adjust interior vertices to correct folds. If a fold remains, the grid is
  omitted. Rows and Columns each accept 1–128. Projects with saved counts outside that range cannot be loaded.

## 1.2.0+fork.17 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.16 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Merge Shared Trunks in the live preview.** A group with **Merge Shared Trunks** on (the default) now closes, in the
  live preview and before any Convert, the thin gap that opens between two locks running along curves welded only at
  their anchors. The facing edge vertices of the two locks are moved together within the group's **Merge Distance**
  (Auto: a quarter of the loop step); only positions change, so the faces, clicks and selection stay as they were, and
  the mirrored half of a group with Symmetry follows. A move that would fold a face, turn it sharply, pull it inward or
  lay it over the other lock's face is skipped, so locks that already overlap are left as they were; lock tips are never
  moved. A gap that stays open is wider than the merge distance (raise it, or Pick it on the gap) or has no vertex
  facing another across it. Changing the checkbox or the distance refills the preview at once. Untick it and the
  preview is exactly as before; Convert's result is unchanged.

## 1.2.0+fork.16 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.15 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Patch (Quad Grid).** A new item that fills a region bounded by 3 or 4 sides of curves, welded at the corners, with
  a grid of quads (a 3-sided patch is all quads too). Select the curves around the region and choose **Patch (Quad
  Grid)** in the Walls / Lock menu: the Patch tool starts with default counts; the wheel sets the columns, Shift + wheel
  the rows, Ctrl + wheel the bulge (±0.05), F flips it, a click on an anchor of the loop adds or removes a corner
  (curve junctions always stay corners; a patch keeps 3 or 4. Two curves meeting at both ends start with no patch: the
  first click on a middle anchor makes a 3-sided patch, the second a 4-sided one, on the same curve or one on each),
  Enter / Space / right click confirms in one undo step and Esc cancels without leaving one. Other keys are ignored
  while the tool runs; zoom with Ctrl + middle mouse or numpad + / −. A selected patch has a sheet with Rows, Columns,
  Bulge, Flip (applied to every selected patch) and **Edit Patch**. Patches are saved with the project, follow their curves through edits, Apply Symmetry and Duplicate,
  and go into their group's mesh at Convert. Known limits: a side next to a wall joins it only at the corners when
  their subdivisions differ; splitting a side curve at a middle anchor deletes the patch; a bulged patch on the
  symmetry plane mirrors into a lens at Convert, like walls.

## 1.2.0+fork.15 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.14 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Bulge Fade (Tip).** The wall sheet has a **Bulge Fade (Tip)** slider (0 by default = no fade, so existing walls
  look the same) giving the share of the lock length, measured from the free tip, over which the bulge fades smoothly
  to 0. The tip is the end of the wall's two curves at their last anchors (Reverse Direction changes it); if the two
  curves run in opposite directions the lock's reference direction decides, and a crown-rooted wall fades at the end
  opposite the root. It works with Bulge Fade (Root) and Bulge Fade (Junction) (their factors multiply) and applies to
  the Second Surface as well. It is saved with the project, copied by Segments to Curves and kept on Unite Locks' new
  junction walls; it is dimmed when Width Segments is 0 and there is no Second Surface, or when Bulge is 0. With
  several walls selected it applies to all of them.

## 1.2.0+fork.14 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.13 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Brush Mirror.** The anchor Brush (D pop-up > Brush, under Affect) has a **Mirror** checkbox and an axis (X, Y,
  Z), off and X by default. With it on, every anchor the stroke moves also moves its mirror partner: the anchor
  nearest its mirror image across the plane through the head center, within 0.5 % of the project's scale, by the
  mirrored step. It works on halves that are separate curves (after Apply Symmetry, or drawn symmetric by hand); a
  group's live Symmetry and a symmetric crown already followed. Anchors on the plane slide in it only; the partners
  move whatever the Affect and also when hidden; an anchor with no partner moves alone. With both sides under the
  circle each pair gets the mean of the two steps, so it stays symmetric. Smooth, inflate and shrink are mirrored too.
  A fainter blue circle shows the other side, and the header says "Mirror X". Off: as before.

## 1.2.0+fork.13 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.12 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Brush Affect: All.** The anchor Brush's **Affect** (D pop-up > Brush, under Mode) has a fourth choice, **All**:
  the stroke moves every anchor shown in the viewport, whatever is selected (curves, walls, anchors, groups or
  nothing), so a curve no longer has to be deselected to brush its neighbours. Not the ring anchors of a NURBS disc,
  as with nothing selected. What a group's display mode hides (an Auto group while another is selected) is not shown
  and stays out. The brush header shows "All". The saved Affect of older files and settings is unchanged.

## 1.2.0+fork.12 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.11 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Weld Seam for a group's Symmetry.** The mirrored half was a separate piece, in the live preview and in the
  converted mesh: the two halves met on the mirror plane but were not joined, unless Apply Symmetry made the curves
  real. The group's Symmetry block now has **Weld Seam** (on by default, also for projects saved before) and
  **Weld Distance** (0 = automatic: a tenth of the loop step). Every vertex within that distance of the plane goes
  onto it and is shared by both halves (welded to its own mirror image only); a face whose vertices are all welded is
  not mirrored. The live preview of a modifier (tube) keeps its own mirrored vertices. Off: as before.

## 1.2.0+fork.11 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.10 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Brush Affect: Selection now follows walls and anchors too.** The anchor Brush's Selection mode limited the stroke
  to the selected curves (or NURBS disc) only; with walls or anchors selected it moved every anchor under the circle.
  Now a selected wall limits it to the anchors of its two curves, and selected anchors to those anchors. Curves, walls,
  discs and anchors selected together add up. With nothing selected (or only a group), every shown anchor, as before.

## 1.2.0+fork.10 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.9 (below) and the fix in this entry. It installs over HairMesh 1.2.0 (same id).

- **Brushes in a quad view and in other windows.** A brush (the anchor Brush, the Extras', Density, Even Loops,
  Shell, Extrude / Offset / Glue, and the Draw > Lock width circle) worked only in the 3D View region it started in.
  In a quad view (Blender's Toggle Quad View, 3ds Max PolyTools' split view) the other three quarters did not paint,
  and a second window with a 3D View (PolyTools' Floating Viewport, Window > New Window) did not paint at all. Now
  the brush follows the pointer: moving over another quarter, another 3D View or another window moves the brush
  there, with its settings. It never moves in the middle of a stroke, a radius / hardness drag or a lock being drawn.

## 1.2.0+fork.9 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.8 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Edit an anchor's Bezier handles in the viewport.** In the Select sub-tool (and Crown), the selected anchors show
  their handles: a line from the anchor to a dot for each neighbouring anchor (white: automatic; orange: edited by
  hand). Drag a dot to change the handle's direction and length.
  - **Aligned** (default, 3ds Max's Bezier): the handle on the other side turns to stay on one line, keeping its
    length. **Shift** while dragging (Max's Bezier Corner) moves only the dragged handle, which makes a corner; Shift
    can be pressed and let go during the drag.
  - **Esc** or the right button puts everything back. A click on a dot that moves nothing changes nothing.
- **Edited handles stay as they are.** The first drag freezes the anchor: every handle it has keeps its place (the
  shape does not change), and from then on moving or rotating the anchor carries its handles with it. **Smoothness**
  (B + drag, the slider) leaves that anchor at 1, and the curve's **Roundness** and **Smoothing** do not change its
  handles. **Recalculate Handles** makes it automatic again. A weld or a join that recalculates the handles around
  it leaves such an anchor as it is. Edits that keep the curve's shape by refitting the handles next to them (Delete
  Anchors, Keep Shape on a neighbour, inserting an anchor next to it, Ctrl-sliding it along its curve) still rewrite
  them, as they rewrite any frozen handle.
- A handle of length 0 (an anchor with Smoothness 0, a sharp corner) lies on its anchor and cannot be grabbed: raise
  the Smoothness first. A click on a dot that does not pass Blender's drag threshold changes nothing.
- **Curves that share the anchor.** Each handle belongs to the stretch from the anchor to one neighbour. Curves welded
  along that stretch get the same handle, so they stay one curve. At a Y junction the curve passing through and the
  branch ending there have their own handles (dragging the passing curve's handle does not turn the branch's). Where welded curves part, the aligned drag also keeps the other curve
  smooth through the anchor. On a closed curve the first and last anchors have two handles as any other.
- **Symmetric crowns.** On a symmetric crown, the mirrored anchor gets the mirrored handles. An anchor on the middle
  line has no mirror, so its handles are not copied.
- Not editable here: the points of a NURBS disc, the crown connectors, and junction and edge curves (they follow the
  curves they run along). Only the handles of up to 100 selected anchors are shown.
- **Files.** An edited anchor is saved with Smoothness 1 and its handles as frozen handles, which HairMesh 1.2.0
  reads too, so the shape is the same there. The mark that keeps Smoothness off it is a new key that 1.2.0 ignores: in
  1.2.0 its Smoothness can be changed again.
- Live walls and Convert use the curves as drawn, so they follow the edited handles.

## 1.2.0+fork.8 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.7 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Brush: Affect.** The anchor Brush (Draw > Brush, M) has a new **Affect** row under Mode, in the D pop-up's Brush page:
  - **Selection** (default): as before. With curves or a NURBS disc selected, only their anchors move; with nothing
    selected, every anchor shown.
  - **Selected Groups**: only the anchors of the groups of the selection. A selected group counts with its nested
    groups; a selected curve, wall or anchor counts as the group right above it (a curve outside any group: that
    curve alone).
  - **Selected Anchors**: only the selected anchors.
  - With Selected Groups or Selected Anchors and nothing that fits selected, the stroke moves nothing and the status
    bar says why. The brush header shows the Affect when it is not Selection.

## 1.2.0+fork.7 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.6 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **Dome preview under the cursor.** In the Crown sub-tool with Click Creates set to Dome, the dome a click would make
  is drawn under the pointer as it moves over the head (light blue lines: its curves and rim, and with Symmetric its
  mirror on the other side). Changing Radius, Height, Curves or Symmetric on the Crown page redraws it at once. It is
  not drawn over an anchor (a click there selects) or off the head, and it changes nothing in the project.
- The preview is the dome as placed, before the click's slower steps: its walls are not shown, and where a curve or a
  wall would cut into the head the made dome stands a little higher than the preview. For a dome that almost touches
  the head's middle, whether its group gets Symmetry is decided on the made dome, so the preview's mirror may differ.
- After the view is turned or zoomed, or the project is edited, the preview hides until the pointer moves again (the
  click is made under the pointer, not where the preview was). Holding Ctrl or Alt hides it too (the click would not
  make a dome then). Over the toolbar or the N panel it stays where it was, so Radius, Height and Curves can be tried
  on it.
- On a dense head, where working the preview out takes longer than 30 ms, it stays where it was while the pointer
  moves and follows once the pointer rests.

## 1.2.0+fork.6 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.5 (below) and the change in this entry. It installs over HairMesh 1.2.0 (same id).

- **3ds Max keys in the Brush sub-tool.** In the anchor Brush (Draw > Brush, M), **Ctrl + left drag** up / down sets
  the radius and **Shift + left drag** up / down the hardness, as the owner's 3ds Max does. The circle stays where the
  button went down, releasing keeps the value, and Esc or the right button puts it back. Nothing is painted.
- Because of this, the Brush's **inflate** moves from Ctrl + drag to **Shift+Ctrl + drag**, and its **smoothing** from
  Shift + drag to **Shift+Alt + drag**. Ctrl+Alt + drag still shrinks.
- Only the Brush sub-tool changes. The Extras' brushes, Density, Even Loops, Shell, Extrude / Offset / Glue and the
  Draw > Lock width keep the fork.2 keys (Ctrl+Shift / Shift+Alt + left drag).

## 1.2.0+fork.5 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.4 (below, in their own sections) and the fixes in this entry. It installs over HairMesh 1.2.0 (same id).

- **No updates through Blender.** The add-on's preferences no longer have **Enable Updates**: it added the original
  HairMesh repository to Get Extensions, which offers the official HairMesh (same id) in place of this fork. The Updates box now
  says that this unofficial fork is not updated through Blender and that new builds are at github.com/Nemy131/hairmesh.
  A repository added before stays in Get Extensions until you remove it there (Repositories, top right, **–**); the
  Updates box says so when it finds one.
- **Built-in icons instead of the HairMesh logo.** The tool's toolbar icon is Blender's curve Draw icon, and the menu,
  the header, the sidebar and the pies' HairMesh Menu slot show Blender's Curves icon. The original logo is not part of this fork's build.
- **Paint selection across a closed curve's seam.** Painting the last stretch of a closed curve (a dome's rim, from its
  last anchor back to the first) now also selects a curve welded along it, and painting that curve selects the closed
  one, as the right-click insert already found them. Other open curves, and a disc's rings, select as before.

- The README is new, written for the fork (what it adds, how to build and install it, where to report problems).

## 1.2.0+fork.4 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 to +fork.3 (below, in their own sections) and the ones in this entry. It installs over HairMesh 1.2.0 (same id).

- **Crown sub-tool: Dome.** The Crown page has **Click Creates: Crown / Dome**. With **Dome**, a click on the head makes
  a small dome of curves there, standing out of the head and turned to the head at that place (the reference crown is
  never turned, so on the side of the head it ran through the head): one anchor at the top, **Curves** (8, 4 to 16)
  curves from it down to a closed rim that lies on the head, each with one anchor in the middle. 17 anchors for 8
  curves, in a new group "Dome N". **Radius** (8 % of the model size) and **Height** (1 = half a sphere) set its size,
  **Walls** (on) makes a wall between each curve and the next, all the way round, so the dome shows as a surface and
  converts to a mesh. **Symmetric (New Domes)** turns the Symmetry of the dome's group on (its mirror shows on the
  other side), unless the dome reaches the head's middle (its mirror would overlap it; the message says so).
  **Repeat Last** makes the same dome again at the same place.
  A dome is a group of ordinary curves, not a crown: drag its anchors, attach lock ends to its rim, use the group's
  Symmetry and Apply Symmetry as on any curve. Where a curve or a wall of a new dome would run inside the head, its
  anchors are raised out (checked at the curves' samples and across the walls, along the dome's axis); in a hollow or
  under an overhang (beside the eye, under the chin) where that is not enough, the message says so. With fewer than 7 curves the walls get 2 width segments, so that
  the rim stays open when converted. **Create Crown** and a click with **Click Creates: Crown** make what they made
  before.
  Known limits: **Recalculate Handles** on a dome's curve puts the automatic handles back, which bend its end along the
  rim (undo it); with a wall of the dome deleted, its mesh rows are an ordinary lock's again and may start a little
  beside a rim anchor; the mirror shown by the group's Symmetry is not checked against the other side of the head;
  the walls are checked along lines close to the mesh they make, not on that mesh itself; deleting a rim anchor with
  Keep Shape next to the rim's first and last anchors fits the two sides of that seam apart (as for an open end).
- **Closed curves** (a dome's rim, a loop made by Edges to Curves): **Apply Symmetry** and **Duplicate** keep the copy
  closed (it came out open, its last stretch gone), and a right click on the last stretch of a closed curve (from its
  last anchor back to the first) puts the anchor in (it was made but left out of the curve; a disc's rings excepted).

## 1.2.0+fork.3 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with the additions of 1.2.0+fork.1 and +fork.2 (below and in their own sections) and the one in this entry. It installs over HairMesh 1.2.0 (same id).

- With **several walls selected**, the sliders of the wall sheet's Shape block (**Width Segments**, **Bulge**,
  **Segment Offset**, **Spread from Center**) change all of them, in one undo step (before, only the last selected
  wall changed). The sheet shows the value of the last selected wall and says "N walls selected: Width Segments, Bulge, Offset and Spread apply to all",
  with "(values differ, shown: the last wall)" when the walls do not all have the same values; the next change then
  sets every wall to the new value. Anything that is not a wall in the selection is left alone, one wall behaves as
  before. The same holds for the pie's Bulge and Width Segments. The Second Surface checkbox and sliders, the bulge fades and
  Bulge to the Other Side still act on the last wall only.

## 1.2.0+fork.2 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: 1.2.0+fork.1 with one more addition. It installs over HairMesh 1.2.0 (same id).

- **Brush radius and hardness as in 3ds Max**: hold **Ctrl+Shift** and drag with the left button to change the radius,
  **Shift+Alt** and drag for the hardness (3ds Max's Paint Deformation keys). Drag up for bigger or harder, down for
  smaller or softer; the circle stays where you pressed, the release keeps the value, Esc or the right button puts it
  back, and nothing is painted. In every brush that has a radius (the anchor Brush, the Extras' Mask / Thickness / Twist,
  Density, Even Loops, Shell, Extrude / Offset / Glue), and Ctrl+Shift + left drag sets the width in Draw > Lock. The
  keys of before stay: [ ] and F (radius), Shift+F (hardness), Ctrl + right drag (both).
- The **Shell brush's lasso erase** moved from Shift+Ctrl + drag to **Shift+Ctrl+Alt** + drag (Shift+Ctrl + drag is the
  radius now). Shift + drag still paints inside a lasso.
- With Emulate 3 Button Mouse on, Blender may take the Alt + left drag keys as the middle button: Shift+F still sets
  the hardness.

## 1.2.0+fork.1 (unofficial fork, github.com/Nemy131/hairmesh)

This is not an official HairMesh release: a fork of 1.2.0 with these additions. It installs over HairMesh 1.2.0 (same id).

- Hold **Ctrl** while dragging one anchor (Select, or right-click Insert Anchor) to slide it along its own curve. It
  stays between the anchors before and after it, and the curve keeps its shape as it was when Ctrl went down: the
  segment on the side the anchor moves into is that segment cut exactly where the anchor lands, the other one (now
  spanning the anchor's old place) is fitted to the two it replaces, and the handles nearby become frozen handles, as
  with Delete, Keep Shape. An end anchor slides inward only, along its last segment (the curve gets shorter; it goes no
  farther out than where it was). Let go of Ctrl and the drag goes on freely from there; Esc puts everything back; one
  undo step. Released while sliding, the anchor neither welds nor attaches. A Ctrl already held when the drag starts
  (Ctrl+click toggles the selection) does nothing until it is let go and pressed again.
- The same with the **Move gizmo** on one anchor: Ctrl while dragging the move handles (the gizmo's Ctrl only ever
  acted on Scale). Shift wins there when both are held (in Select, Shift wins only once it has caught a curve). Unlike
  Select, letting go of Ctrl puts the anchor back under the gizmo, as letting go of Shift always did. Adjust Last
  Operation has an Own Curve option for it, set only when Ctrl is still down at the release; it replays the last Ctrl
  stretch only (an end detached before it, or a Shift slide before it, is not replayed).
- Not for an end attached to another curve (it already slides along that curve), the points of a NURBS disc, junction
  and edge curves, the curves of a crown or an anchor next to a crown connector's end, the root of a lock started
  from anchors, a curve passing the same anchor twice, anchors on top of each other, or an anchor where curves leave
  in more than one direction besides its own curve. Where a curve leaves the others at the anchor toward one anchor,
  it stays smooth through it (or keeps its kink, if it had one on purpose). On an anchor with Smooth at 0 (a sharp
  corner) the shape is kept only approximately.
- On a symmetric crown, deleting now deletes both sides. Deleting an anchor (Backspace, Delete, X, or "delete, keep shape") also deletes its pair on the other side, so the remaining anchors stay paired and keep moving together. Deleting a crown curve also deletes its mirror curve, and deleting the end of a crown curve that is attached to a connector also deletes the same end of the mirror curve. With anchors of both sides selected, "delete, keep shape" treats both curves in the same order, so they still mirror. The status bar and X's question say how many go on the other side. A point of the lower connector whose pair is the root of locks of other groups keeps that pair, so those locks stay on the crown; the status bar says how many were kept. Anchors in the middle (on the plane) and crowns that are not symmetric are not affected. Before, only the selected side went: the pair stayed on the other side with no mirror, as in the web app.

## 1.2.0

Keys that changed (all of them can still be changed in Edit > Preferences > Add-ons > HairMesh):

- **F** now creates walls between the selected curves, and **Alt+F** a Volume Lock. **Frame Selection moved from F to Numpad .** (with nothing of HairMesh selected it is still Blender's View Selected). If you had changed its shortcut, your key stays. With nothing of HairMesh selected, F is Blender's again, so another add-on's F keeps working.
- **A** goes round what is shown: all the anchors, then all the curves, then all the walls, then the anchors again.
- **R** and **S** turn and scale the selected anchors about their median point (the point between them), as in Blender; before, about the last anchor selected. The gizmo sits on that point too.
- In **Circle Select (C)**, the middle mouse button now turns, pans (Shift) and zooms (Ctrl) the view as everywhere else, and the circle stays on; **Shift + left drag** deselects (the middle button no longer does).
- **E** on a wall (or its two curves) thickens the lock; E on an end anchor still extends the curve.
- In **Draw**, hold **Ctrl** to place a point without joining it to what is under it.

What you will notice:

- Display (Viewport tab): an eye and an opacity for the anchors and for the curves; hidden, none is drawn or can be clicked.
- A group's color now shows on its live walls, and on its converted meshes as the object color (Viewport Shading > Color > Object); the mesh materials stay yours.
- Isolate: Ctrl+H shows only the selection, Ctrl+Shift+H only its group, Ctrl+Alt+H the selection with the head; the same key shows everything again. Solo (Viewport tab) keeps only the group you work in on screen.
- Move Up and Move Down in the HairMesh Outliner change the order of items among their siblings.
- Zip the Curves (anchor pie, Weld / Split / Curves): the curves through a shared anchor become one trunk above or below it, onto their averaged position or onto one of them.
- Even Loops (Modifiers > Topology > Even): paint where the loops of a group are spaced evenly and run parallel, with its own brush and Strength.
- Proxy Shell (Modifiers > Topology > Shell): paint a stretch of a lock with the Shell Brush or a lasso (Shift + drag), then Convert to Shell: the lock takes its loops from a simple tube pulled over it there, with Equal Spacing and Edge Falloff.
- Create Crown on a head at Blender's usual scale (metres) made a crown many times the head's size and froze Blender, also with the head hidden; the crown now fits the head at any scale, and on a head at the scale of the web app, shaped like the example's, it is the app's crown.
- Density and Even Loops brushes: Paint Through (in the brush settings, off by default) paints the locks hidden from the view too.
- Proxy Shell: the cyan skin and rings of a converted shell now show whole over their lock from any angle, instead of in patches.
- Dragging the root of a lock onto an anchor of a crown welds it there, as on any other curve; during the drag the status bar says what releasing does (weld over an anchor, attach over a curve). Releasing the tip of a curve no longer attaches it to a crown whose eye is off.
- A symmetric crown makes the same topology on both halves of its mesh, so the two sides mirror vertex for vertex.
- Apply Symmetry on a group whose lock is welded on a symmetric crown welds the mirrored half on the crown's anchors on the other side, so it follows the crown when the crown is edited. Where a mirrored root finds no anchor of the crown on the other side (a crown that is not Symmetric, or a Symmetric one whose connector got roots on one side after it was made symmetric), the status bar says how many came off and how to keep them on: Mirror Again from the lock's side, then Apply again; when the roots that came off are on both sides of the crown, no side of Mirror Again keeps them all on, and it says to weld them by hand. Apply Symmetry on the crown's own group says nothing of the kind: its connectors are copied with the group.
- Apply Symmetry no longer duplicates a curve or a wall lying in the mirror plane: the mirrored half uses the same one, and so does the live mirror.
- With the tool active, **A** selects everything of HairMesh shown, one kind at a time: every anchor shown, then every curve shown, then every wall shown, and round again; when only some of a kind are selected, A first selects the rest of that kind, and a kind with nothing shown is skipped. The status bar says what was selected and what the next A does. It no longer selects the scene's objects. **Alt+A** still clears the selection.
- **S** (and the gizmo's Scale and Rotate) on a single anchor no longer starts a transform that changes nothing: it says why, and a click on the gizmo's dimmed Scale or Rotate says why and leaves it off.
- The distance at which a dragged anchor welds, and the size from which a drag counts as a box selection, follow Preferences > Interface > Resolution Scale, like the other click distances.
- Tips (Point / Gradual) is dimmed, with the reason in its "i", where Gradual changes nothing: in a group's sheet when its locks are open, and in the Conversion tab when none of the ticked groups has a closed lock (Volume Lock) of 4 columns or more with a pointed tip. The mesh does not change.
- An error while dragging an anchor (Select, Insert Anchor) or a line of Guides, Scissors or Edges puts everything back as Esc does.
- Box Select and Circle Select take only the anchors and curves you can see, as in Blender: what is behind the head or another lock is left out, unless Blender's X-Ray is on. A still selects everything shown.
- A click on a wall picks it from any angle, also a wall lying on the head, and no longer picks a wall hidden behind the inside of the head (seen through the neck); with Backface Culling on, the inside of the head hides nothing.
- Proxy Shell: the blue rings and lines of a converted shell follow its skin: over their own lock from any angle, over the skin, and still hidden behind the other locks and the head.
- Proxy Shell: a stroke far from a converted shell no longer rebuilds the locks around it nor the shell's own rings, so its release takes about as long as without a shell; the shell is rebuilt only when its lock, its painting, its group's conversion, undo and redo, or opening the file change it.
- New Project with the active mesh as the head, and Set Head, make the head a child of the HairMesh root, where it stays: moving, turning or scaling the root now takes the head along, as it already did for an imported project. A head that already has a parent (a rig) keeps it.
- Attach a curve's end to any curve, not only to a crown connector: drag the end and release it on the body of a curve, away from its anchors (released on an anchor, it welds as before). The curve that holds it gets no anchor and keeps its shape; the end follows it when it changes, slides along it when dragged, and comes off when dragged away (Ctrl + click, or Detach from the Curve in the anchor's pie, also detaches it). Released over a curve that cannot hold it (a junction curve, a disc's ring, a curve hanging on the end, the live mirror image of a curve), it stays where it was and the status bar says why; an end that is also an anchor of a crown connector or of a junction curve does not attach either, and when released over a curve that would have held it, the status bar says to unweld it first. The new curve leaves the end in its own direction, without the hook a weld in the middle of a curve makes. Ends attached to a crown connector no longer become anchors of the connector, and there is no Attach pie: the release attaches.
- Apply Symmetry keeps attached ends attached: the mirrored end is attached on the other side (on the mirrored copy of the curve, the same curve when it lies in the mirror plane, or the curve through the mirrored point), in whatever order the groups are applied. When a group's ends are attached to curves of a group whose Symmetry is still on, Apply Symmetry asks first and applies both groups at once (one Ctrl + Z takes both back): an end is never attached to the live mirror. A curve lying in the mirror plane is its own mirror, so ends attached to it (the centre curve of a crown) do not make its group apply too. Repeat Last (Shift + R) does not apply the holding groups without asking: it says to use the Apply Symmetry button. When there is no curve on the other side, the status bar says so.
- Cutting, extending, reversing, joining or editing the anchors of a curve that holds an attached end keeps the end where it is, or lets it go where it was, with the usual notice, when the curve no longer passes by it (deleting the anchor of a bend, with or without Keep Shape; cutting away the part it was on); deleting the curve lets the end go, where it was.
- When the head on screen and the project's head no longer match (the head moved, or the root moved without it), the tool header says so and how to align them: Set Head again, or move the head back. Files saved before are not changed when opened; they only get the notice.
- **F** creates walls between the selected curves without the pie: two curves get a wall, more curves open walls in the order you selected them; curves crossing in an X open the pie. **Alt+F** makes a Volume Lock from three or more curves. With something of HairMesh selected that makes no wall, the status bar says why; with nothing of HairMesh selected, the key is Blender's.
- **Frame Selection moved from F to Numpad .** (Blender's View Selected key; with nothing of HairMesh selected it is still Blender's). If you had changed its shortcut in the preferences, your key stays.
- **E** on a wall (or its two curves) gives a flat lock its thickness in one gesture: the two curves are copied and follow the mouse along the wall's normal, and the walls that close the lock are made; a pointed tip stays one tip.
- Draw: a curve's first and last point join what they fall on. Over an anchor the end welds into it; over the body of a curve it is attached to it. Only curves and anchors drawn on screen count: a curve its group's Auto mode hides does not take the end. The anchor or the curve lights up before you click, as when you drag an end. Hold **Ctrl** to place the point without joining.
- **R** and **S** on selected anchors turn and scale them about their median point, as Blender's Median Point, and the gizmo sits there; before (and in the original app) they turned about the last anchor selected. A single anchor still says it does not turn or scale. **G** does not change.
- Circle Select (C): the middle mouse button navigates the view (turn, Shift: pan, Ctrl: zoom) with the circle still on, and the next stroke selects in the view as it is now; Shift + left drag deselects; the wheel still changes the radius.
- Clicking the head's name in the HairMesh Outliner no longer gives an error: the head is not part of the HairMesh selection, so its name is a plain label.

## 1.1.1 (2026-11-15)

What you will notice:

- Group Symmetry now shows the mirrored half live while you edit, as in the original; before, it appeared only after Convert.
- Snap to Mirror Plane (anchor pie): puts the selected anchors exactly on the symmetry plane, so Apply Symmetry keeps them shared between both halves.

## 1.1.0 (2026-11-14)

What you will notice:

- Measures show in Blender's unit: the loop step, Merge Distance, the radii, the amplitude, the flat lock's width and the cap's Size read in cm or m as set in Scene > Units (3 significant digits), and so do Match Project and the loop step columns; the value saved in the project does not change.
- Updates from Blender: Edit > Preferences > Add-ons > HairMesh > Enable Updates adds the HairMesh repository to Get Extensions (with Allow Online Access on); Blender checks it at start-up, and Refresh Remote (Get Extensions, the drop-down menu at the top right) checks it at once. The Updates box says when a newer version is listed. Blender updates only a copy installed from that repository: a copy installed from the zip needs to be installed again from it once.
- A baked mesh survives Ctrl+Z and Ctrl+Shift+Z: after undo and redo, Live and Baked keep the same mesh instead of rebuilding it (#4).
- A baked crown mesh is no longer rebuilt on every update; it is rebuilt when the crown changes (#5).
- Reveal Hidden (Alt+H) says what the Live / Baked view hides, and where to change it, when that is all that is hidden, instead of "Nothing of the HairMesh is hidden" (#6).
- The eye of the head in the HairMesh Outliner now hides the head object too; before, the head stayed on screen.
- Symmetry block: the switch is a checkbox in the block header, which stays visible when the block is closed; inside, Axis (X Y Z) and Apply Symmetry take only the width they need.
- Project tab: the line with the folder of the file no longer breaks into two lines when the path is long.
- Flat locks and volume branches (Draw > Lock): draw a flat ribbon of hair with a width at every anchor, or start from two anchors of other curves for a lock between them, or from three or more for a branch. Width, rotation, Profile Smoothing and Tip in the curve and anchor sheets; Extrude, Offset and Glue brushes paint the ribbon (shown as colour on it); Convert to Curves & Walls and Plain Curve turn it into ordinary curves. Files that carry flat locks open with their ribbons in place.
- X junctions: Separate Zones at This X (anchor pie, More) and Separate X Junctions (N) (group sheet) cut the walls across an X and run the new walls on edge curves; the walls menu of two curves in an X offers Create Walls Around the X first. Edge curves follow the curves they run along.
- Scissors > Split Ends: click a curve and it splits from there to its tip into two branches; the Spread field and `[` `]` / F (or Ctrl + right drag) set the reach, and a preview shows both branches under the pointer.
- Detect Fill Outline Here (Shift+RMB pie): lights up the outline under the pointer (two curves, or a hole in the walls) and a confirmation pie (W Cancel, E Fill) fills it.
- Drag the right mouse button across empty space to insert anchors where the line crosses the selected curves (a plain right click still opens the context menu on release); Select Lock Curves (N) in the Shift+RMB pies; with a NURBS disc selected, Ctrl + click an item to add or remove its group in the disc's Groups list.
- Duplicate now copies a flat lock; welding skips the anchors of a flat lock; the walls menu follows the order of the 1.0.2; the anchor colour in Draw no longer counts a shared anchor of an edge curve; the Groups list of a guide only takes groups it offers; the right mouse button of the Scissors picks a curve in Split Ends too; Delete (keep shape) on an anchor of three curves keeps all three shapes; a lock with Extrude whose tip is welded to its root no longer fails.
- Files with flat locks or X-junction edge curves are no longer reported as "newer tools, kept": both are edited here now.
- If you had remapped the Shift+RMB pie key, set it again in Preferences > Keymap (the item is now "HairMesh Pie", `hairmesh.pie`).
- Tests: the stress judge for baked meshes checks every previewed mesh against a conversion from scratch, through undo and redo (#8, #9).
- Detail Proxy (Conversion tab, between Relax and Merge Shared Trunks; also in a group's sheet): where a lock has detail on it (a dent, a groove, curves forking inside it), the loops are placed as on the simple tube around the detail and carried over to the detailed curves, so they no longer run in chevrons along the detail. It is on by default, so the mesh of an older project changes when it is rebuilt; untick the box to get the previous loops.
- Files of 1.0.3 with Even Loops and Proxy Shell are read, applied and kept: both shape the loops where they are painted, show in the HairMesh Outliner with an eye and Delete, and their sheet says what they do or why they do nothing. There are no tools to create, paint or sculpt them yet.
- Files of 1.0.3 keep their display settings (the `view` block) and the Detail Proxy switch when saved again.
- Dragging an anchor, changing a group's Conversion values, duplicating or hiding an Even Loops or Proxy Shell now rebuilds every lock the item reaches, so Convert gives the same mesh as a rebuild from scratch.
- The root of a flat lock that follows an anchor of a symmetric crown now moves the opposite root too.
- A paragraph in a sheet that takes two lines is no longer cut with "...".
- Turning the HairMesh tool on takes the HairMesh meshes, live walls and curves out of Blender's selection, so a baked mesh no longer shows two selection outlines; other objects stay selected (#7).
- Object > HairMesh lists actions only (sub-tools, Convert, Confirm, Cancel, Live, Baked, Hide Selected, Hide Unselected, Reveal Hidden, the HairMesh Menu and the Outliner); sliders and sheets stay in the pop-up and the N panel. With no project, Convert, Confirm, Cancel, Live and Baked are dimmed.
- The ribbon of a flat lock is drawn as one flat purple surface, the same on both sides, with no lines across it, and it also shows with the tool off; Width and Rotation (and the other sliders of the lock) move it while you drag.
- The pointer over the circles (brushes, Draw > Lock width, Split Ends, the Merge Distance Pick, Ctrl + drag in Select) is Blender's paint cross, never hidden.
- Junction and border curves show only while selected, as in the original; their anchors stay.
- Deleting one ring of a NURBS disc takes its effect off at once, as when the file is reopened.
- An anchor line that crosses nothing usable no longer leaves an empty undo step.
- Detect Fill Outline's 3 px tie follows the interface scale.
- Merge Shared Trunks is a checkbox, like Detail Proxy.
- Deleting an anchor that leaves a separated curve says that curve was deleted too.
- Sheets of the HairMesh Menu and of the N panel, reviewed as a whole: every field has its name on the left and its value on the right, one value per row; buttons are as wide as their text; buttons of one family are joined and separate actions stand apart; on / off options are checkboxes; measures show 2 decimals (4 in a project of small units; more can still be typed). The pies, the menus and the keys are as they were.
- E now extrudes a curve: with the first or the last anchor of a curve selected (Select sub-tool), E adds a new anchor there that follows the mouse like G (X / Y / Z, typed values, Ctrl, Shift, Alt); click or Enter confirms, Esc or right click removes it. Several selected ends grow together. When the selection cannot be extruded (a middle anchor, a welded end, a service curve, an attached root), the status bar says why. Also in the anchor's Weld / Split / Curves menu and sheet (Extrude Curve). To weld the new anchor to another curve, drag it onto an anchor of that curve and release there: the weld pie opens, as with G. Extending an edge of a lock made by Convert of a modifier makes it an ordinary lock; a line in the status bar says so.
- The Move gizmo key is now W (it was E). If you had remapped either key, check both in Preferences > Keymap.
- Sheets: a row of buttons always has the standard space above and under it when the row next to it is a row of fields, a block header or another row of buttons (the name row of a group sheet no longer touches New Sub-group / Rename... / Delete), in the HairMesh Menu and in the N panel, narrow or wide.
- Flat Lock block: each brush and its Clear line up with the Depth field, in the same columns; the brush button says Brush, beside its name (Extrude, Offset, Glue) in the column of names.
- "X-Ray" is spelled as in Blender everywhere.
- "Loops Horiz ↔ Perp" is now "Loop Direction"; its tooltip says what 0 and 1 do.
- Shortcuts panel (N): instead of a read-only list of the keys, one button, Edit Shortcuts in Preferences..., opens the HairMesh page of the preferences, where the keys are listed and edited.
- The Project panel no longer shows a "Loop step" label over the Conversion values.
- The Hide mode of a group's curves in the HairMesh Outliner (Auto / Show / Hide) shows Blender's closed eye instead of a no-entry sign, which read as Delete.
- One circle on the screen: the Merge Distance Pick started while Split Ends, a brush or the Lock width shows its circle hides that circle until the Pick ends, and the Pick gets the clicks; the circle below comes back after.
- Pick and Auto of Merge Distance, when dimmed (nothing reads the distance yet), only say why when clicked: no eyedropper, no new value, no undo step.
- A project with an FBX head saves the head as the original writes it (base64), so the original opens the file with its head.
- A curve made and selected by a sub-tool shows its sheet: after Draw (a curve, a flat lock), the anchor line (a right drag across curves), Split Ends, a wall cut, Duplicate, Convert to Curves & Walls or Extrude Curve from a sheet, the Selection block under the sub-tool's page in the D opens.
- After a click on the Draw's Mode in the D (and on a tab or sub-tool that ends a brush, the Lock width or Split Ends), the other buttons of the row no longer change the value when the pointer only passes over them.

Known limitations:

- Deleting a project's root with Blender's own delete (for example A, then X in Object Mode) leaves the project's live previews on screen, larger than the head and with no parent. They are removed at the next HairMesh action that updates a preview (for example New Project or Import .hairmesh). This is expected, not a bug.

## 1.0.4

What you will notice:

- Deleting the last confirmed mesh with Blender's own Delete no longer leaves an unused "HairMesh Mesh" material in
  the file; Ctrl+Z brings the meshes back with their material.
- Alt+H while a preview is up no longer reveals the confirmed mesh the preview replaces (when it was already hidden
  before Convert), so a group never shows two meshes at once. The meshes a preview replaces stay hidden until Confirm
  or Cancel, and Alt+H now says so when that is all that is hidden.

## 1.0.3

What you will notice:

- Profile editor: dragging a selected point now moves every selected point of that frame by the same amount, as in
  Blender. Dragging a point that is not selected selects it alone and moves it alone (with Shift, it is added to the
  selection and the whole selection moves). The selection stops at the edge of the frame without changing its shape,
  Shift still snaps the point under the pointer, and one drag is one Ctrl+Z.
- Conversion: switching to Baked while a preview is up and then pressing Cancel no longer leaves walls showing under a
  converted mesh that only partly covered the previewed group (a parent group's mesh, when a sub-group alone was
  converted): the mesh stays shown and its walls stay hidden.

## 1.0.2

What you will notice:

- Profile editor: a click now selects a point (it turns orange and gets a white ring until you click again);
  Shift+click adds it to or takes it out of the selection, a click on nothing inside a frame deselects, and X or Delete
  delete the selected points from the three profiles in one edit. With nothing selected they still delete the point
  under the pointer. Ctrl+Z and Ctrl+Shift+Z give the selection back with each edit. Before, a click did not select
  anything, so X had nothing to delete. (#2)
- Modifiers > Profile: Save Preset has the new-preset icon and Apply a check mark, and the tooltips say what each one
  does: Save Preset keeps the profile in the preferences without applying it, and Apply gives each selected curve a
  Profile modifier whose sheet has its own Start, Middle and End profiles. With no modifier selected, a line says
  "Apply, then edit Start, Middle, End". (#3)
- R on a single anchor no longer starts a rotation that turns nothing: the status bar says "Rotate needs 2 or more
  anchors: one anchor turns about itself". With a frozen handle on the anchor, or two or more anchors, R works as
  before. (#1)

## 1.0.1

What you will notice:

- Scissors > Wall: the double click that deletes an anchor of a cut is now Blender's own double click, so it
  follows Preferences > Input > Double Click Speed and Drag Threshold like every other double click.
- A wall cut in progress ends when you pick another tool in the toolbar or hide HairMesh in the workspace (Filter
  Add-ons). Before, the cut kept taking the clicks of the other tool.
- Scissors > Wall in the sidebar, with one wall selected while another tool is active, now switches to the HairMesh
  tool before the cut starts.
- The add-on's Website link (Edit > Preferences > Add-ons > HairMesh) opens the HairMesh repository.
- HairMesh is installed from the zip (Edit > Preferences > Get Extensions > the drop-down menu at the top right >
  Install from Disk). It is not on extensions.blender.org, so Blender does not update it by itself: install the new
  zip the same way.

Nothing else changes: the profile editor still deletes a point with a double click, the sliders still rebuild once
when you let them go, and the shortcuts, their list in the preferences and Restore Defaults stay as they were.

## 1.0.0

First release, a port of Stylized HairMesh Creator 1.0.1 by catarackta. Requires Blender 5.1 or later.

- Draw curves over a head, freehand or point by point; walls stretch between neighboring curves to form locks.
- Convert locks to clean quad meshes, with the same result as the original, and keep editing the curves afterwards.
- Guides, crowns, Y and X junctions, weld points, symmetry and duplication.
- Modifiers: tube, mask, thickness, twist, noise, curls, fill and density, with brushes for density and twist.
- Three profiles, a profile editor and presets; Extras with a weight brush.
- Brush and Edges tools, scissors, caps, and an Outliner of the project.
- Import of `.hairmesh` files. The project lives in the `.blend` file.
- One global shortcut (Shift+Alt+H); every shortcut can be edited in the preferences.
