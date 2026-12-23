# Workflow

This page walks through the whole flow, task by task. New to HairMesh? Start with [Getting Started](getting-started.md).
Keys are listed in [Shortcuts](shortcuts.md); the sub-tools are described in [Tools](tools.md).

All of this happens with the HairMesh tool active (**Shift+Alt+H**, Object Mode). Most actions are in two places:

- the **HairMesh Menu** (**D**), whose Selection tab shows the settings and actions of what you selected;
- the **pie** (**Shift+RMB**), which changes with the selection.

The **?** below the tabs of the HairMesh Menu shows a short How To for the sub-tool or page you are on.

## The idea

1. **Curves** run over the head along the hair.
2. **Walls** stretch between neighboring curves. A row of walls is a **lock**.
3. **Convert** turns the locks of the ticked groups into a quad mesh with evenly spread loops. Profile strands and flat
   locks go into it as well.
4. You keep editing the curves and convert again. The curves, walls and strands are the source; the meshes are the
   result.

## Curves

**Draw.** Press **2** and click along the head; **Enter** finishes the curve. Or switch the Draw page to **Freehand** and
drag strokes. In **Strand** (fork.45) a stroke becomes a strand with volume at once
([One stroke, one strand](#one-stroke-one-strand)). The Draw page (D, Selection tab, with Draw active) also sets where
new curves go (**New Curves Go To**, **Change Group**) and whether new anchors are **Smooth** or **Sharp**.

**Select and move.** In Select (**1**), click an anchor or a curve. **Shift+click** adds. Drag a box to select anchors.
Double-click a curve to select all its anchors. Drag an anchor to move it; hold **Shift** to slide it along the curve,
**Alt** to follow the head surface. **G**, **R** and **S** move, rotate and scale the selection.

**Shape.** With curves selected, the Selection tab has **Roundness**, **Smoothing** and **Even Out Anchors**, plus
**Reverse**, **Optimize** and **Recalculate**. With anchors selected, set their **Smoothness**, or hold **B** and drag.

**Add and remove anchors.** Right-click a curve to insert an anchor there. **Delete Anchors, Keep Shape** removes anchors
without changing the curve's shape.

**Cut.** The Scissors (**3** or **K**) cut curves along a stroke, or cut a wall in two along a new curve.

**Brush.** The Brush (**Alt+1**) moves, smooths, inflates or shrinks the anchors under a circle.

## Walls

Select two or more curves, then open **Walls / Lock** in the Shift+RMB pie (the same items are in the **Walls** block
of the curve sheet in the Selection tab):

- **Create Wall** (or **Walls Between N Curves (Open)**) stretches walls between the curves, in selection order.
- **Volume Lock from N Curves (Closed)** also closes the last curve back to the first: a lock with volume.
- **Fill the Hole Between These Curves** fills a hole bounded by welded curves.
- **Create Average Curve** adds a curve halfway between two curves.
- **Merge Anchors at Identical Places** joins anchors that sit on the same spot.

Click a wall to select it. Its sheet has:

- **Bulge** (how far the wall bows out) and **Bulge to the Other Side**;
- **Width Segments**, with **Segment Offset** and **Spread from Center** when there are more;
- **Clean Topology**, for straight, even loops across the wall;
- **Second Surface**, a second wall between the same two curves with its own settings (needs a Bulge);
- **Segments to Curves**, which turns the segment lines into real curves.

Bulge only shapes a wall with Width Segments of 1 or more.

The Shift+RMB pie of a wall also selects its curves.

## Conversion

Press **D** and open the **Conversion** tab.

1. **Tick** the groups to convert in the list. **Tick Top Groups** makes one mesh per top group; **Tick Every Group**
   makes one mesh per group; **Uncheck All** clears the ticks. A new group starts ticked.
2. Set the sliders: **Loop Step**, **Deviation**, **Fix Sharp Angles**, **Loop Direction**, **Tips**, **Relax**,
   **Merge Shared Trunks**. They edit the ticked groups. The line above them says what Convert makes and which groups
   the sliders edit.
3. Click **Convert**. The new meshes appear in orange. This is a preview: change the sliders and it follows. Press
   **Esc** during a long conversion to stop it without changing anything.
4. Click **Confirm** to keep the meshes, or **Cancel** to drop them. When a new mesh has no faces at all, Confirm keeps the
   earlier one and says so.

A group's own sheet (select the group in the Outliner) has the same sliders under **Conversion — This Group Only**,
plus **Convert This Group**, **Match Project** for the loop step, and **Container** (sub-groups inside are converted
each on its own).

### Strands

Since fork.43, Convert also takes the **strands** in the ticked groups: curves with a Profile modifier, flat locks, volume
branches and extruded locks. They go into the group's mesh with the walls, crowns and patches, and the originals stay
in the project. You do not need **Convert to Curves & Walls** first; the mesh is the same.

- A strand belongs to the group of its source curve. One outside every group is not converted: drag its curve into a
  group in the Outliner. The message after Convert says how many were left out.
- Hidden Extras do not count, as in the live preview.
- A flat lock or volume branch that starts from the anchors of a wall or a crown joins it, as after **Convert to Curves &
  Walls**: that part of the wall or crown changes a little around the start. A lock in another group does so only when
  its group is converted too.
- A strand you drag out of the converted groups stays in the mesh until the next **Convert**, which leaves it out;
  **Confirm** shows it again.
- If something else uses the strand's curve (a wall, a patch, a crown, another strand), both are converted.
- **Convert to Curves & Walls** on a hidden strand whose mesh is shown hides the new curves and walls too. Click **Live** to
  see them.
- After you move, turn or scale a strand, its loops can sit a little differently in the new mesh. A strand's profile keeps
  facing away from the project's axis and a free flat lock keeps its side, so after a turn that they do not follow, shape
  keys keep the direction the turn gave them.
- **Shift+D** on a converted mesh: edits of the copy are not counted as changed until you convert it again, as with walls.
- **Apply Symmetry** on a flat lock or volume branch that starts from a wall outside the symmetric group: when that wall has
  no mirror, the mirrored lock is a free one, without the common trunk.
- **Confirm** or **Cancel** before you save a file for an earlier version or for the original app: a mesh still pending
  loses its strands there at the next edit.

### Live and Baked

- **Live**: the walls, curves and strands are shown, the converted meshes hidden.
- **Baked**: the converted meshes are shown, the walls, curves and strands they came from hidden.

The buttons are next to Convert, in the tool header, and in the Shift+RMB pie with nothing selected.

### Editing after a conversion

A confirmed mesh stays as it is when you edit the curves or strands. The Conversion tab then says how many meshes changed. Click
**Convert** again: only those meshes are rebuilt, and **Confirm** replaces the old ones.

**Confirm** updates the existing mesh object, so its name, modifiers, materials and collection stay. What else stays
depends on the result (since fork.41):

- **The same mesh:** nothing is touched. UV maps, vertex groups, attributes, the material slots of the faces, shading
  and shape keys stay.
- **The same vertices and faces, moved:** only the positions are updated and the rest stays. Shape keys follow: the
  Basis takes the new positions and the other keys keep their difference from it. When all the curves were rotated or
  scaled as one, the keys usually turn and scale with them. In a symmetric group turned across its mirror plane, even by
  a small angle, this is right only for the half the curves make: the keys of the mirrored half come out wrong. Free custom normals turn too, or are removed when
  the mesh changed shape.
- **Different vertices or faces:** the mesh is made again. UV maps, vertex group weights, attributes, the material slots
  of the faces, manual shading, seams and shape keys are lost.
- **Different walls, crowns or patches, or another order of them** in the Outliner: the mesh is made again too, even with
  as many vertices and faces as before, because each vertex may now belong to another wall. Switching
  a group's **Container** does the same when it changes that order, and so does reversing a curve or changing the
  **Width Segments** of a wall.
- **Strands** (since fork.43) follow the same rule: reversing a strand's curve, another profile, or a point of the profile
  added or deleted makes the mesh again. Moving a point of the profile keeps your work, unless the point comes nearer to
  where another one was. So does moving an anchor. The order of the strands within one group does not matter, but moving one
  to another sub-group makes the mesh again when the strand is joined in another place. **Convert to Curves & Walls** on a
  strand of a confirmed mesh makes the mesh again at the next Convert.
- **Symmetry:** a wall or a flat lock in the mirror plane has no mirror image. When another one takes its place there, the mesh is
  made again (since fork.43), because the mirrored half now belongs to another part. A symmetric mesh converted before
  fork.43 does not say which parts have an image: the first time, it stays only if nothing moved.
- **A project without a head** takes its center and size from the curves each time the file is opened. The first Convert after
  opening can then turn a strand's section a little, or make a flat lock, a wall or now and then a strand face the other way; in the second case
  the mesh is made again. Later openings change nothing while the curves stay as they are.
- **A mesh converted before fork.41** does not say which vertex came from where. The first time, it stays only if nothing
  moved; otherwise it is made again. The same holds for a mesh of fork.41 or fork.42 that has a wall of one row of faces.

**Confirm** takes vertices or faces you edited by hand back to the converted result.

Moving a confirmed mesh with the gizmo, **G**, **R** or **S**, alone or with its group, keeps all your work, edits by hand
included: the vertices, the shape keys and the custom normals move together. If you moved the mesh alone, **Convert** and
**Confirm** put it back on its curves, and the shape keys with it, even if you edited the curves too. A preview you moved
alone is confirmed where you left it and goes back at the next **Convert**. A mesh turned in another way, with Edit Mode or
Object > Apply, goes back too, but its shape keys keep the direction that edit gave them.

## Groups and the Outliner

![The HairMesh Outliner: the project, the head, a group with its two curves, its wall and its converted mesh (hidden)](img/outliner.png)
<!-- claims outliner: groups=1 curves=2 walls=1 confirmed=1 view=live -->

Groups organize the hair and decide what becomes one mesh. Press **O** to open the HairMesh Outliner. It lists the
project, the head, and the groups as a tree. Inside each group: its curves, the walls in the column beside them (a wall
shows by its default name, **Surface 1**, **Surface 2**…), and its converted meshes (dimmed while hidden). The same tree
is at the top of the HairMesh tab of the sidebar (N).

- **Select:** click a name. **Shift+click** adds. **Ctrl+click** a group selects what is inside it. The Outliner is
  where you select a group.
- **Show or hide:** the eye of each row.
- **Curves mode:** **Auto** (curves and anchors show only while you work inside the group), **Show**, or **Hide**.
- **Color:** the swatch of a group colors its curves and meshes.
- **Conversion:** the tick of a group.
- **Move:** drag the name onto a group row, or onto the project row for the root level
  ([Tools](tools.md#drag-rows-onto-a-group)). Or use **Cut** and **Paste**, the arrow icon that appears on a group row the selection can move into, or **Move to
  Group** in the menus. **P** puts the selection
  into the group selected last; **Shift+P** takes it out to the root level.
- **Rename:** **F2**, a double-click on the name, or the name field of the bar.
- **New Group**, **Delete**, **Expand / Collapse All** are in the bar.

You can also make a group with **New Group** in the Shift+RMB pie (nothing selected) or in the Selection tab. With a
group selected, the pie offers **New Sub-group**, **Rename Group...**, **Delete Group** and **Move to Group**.

### Hiding

**H** hides the selected items, **Shift+H** hides the rest, **Alt+H** shows everything HairMesh hid. They use the same
eye as the Outliner.

## Guides

Guides steer the loops of the conversion. Press **4** for the Guides sub-tool and pick a mode:

- **Line:** select curves first, then drag a line across them. The loops pass through the crossings. With nothing
  selected, it crosses every visible curve.
- **NURBS Disc:** click on the hair. A ring goes around the head at that height, and the curves through it get a guide
  loop. **Create NURBS Disc** makes one around the selected curves (or all the hair).
- **Pencil:** hold the left button and draw a loop around the hair. It closes when you get back to the start, or press
  **Enter**. **Esc** cancels.

Select a guide to edit **Influence Radius**, **Blend**, **Loop Density** and **Priority**. A disc also has **Outer
Radius**, **Inner Radius** and **Reset Deformations**. Click a ring of a disc in Select and move, rotate or scale it with
G, R, S or the gizmo. Without a guide selected, the page shows **Settings for New Guides**.

**Guide Opacity** (Viewport tab) sets how strongly guides show.

## Crowns

A crown builds the hair around the whorl and the parting. Press **5** for the Crown sub-tool.

1. Click on the head where the whorl should be. Or click **Create Crown** to fit one on the top of the head.
2. **Symmetric (New Crowns)** makes new crowns mirror across the head's center. When you move, turn or scale the
   whole crown later, its mirror plane goes with it (since fork.44).
3. Drag the end of a lock curve onto a connector. All connectors show while you drag, with a green dot where the anchor
   would attach. Release to open the Attach pie.
4. **Ctrl+drag** slides an attached anchor along its connector; **Ctrl+click** detaches it.

With a crown selected, the Shift+RMB pie selects its **Parting Line**, **Lower Connector** or **Crown Curves**, adds a
**+ Crown Curve**, switches symmetry, and sets **Rings** (0 takes the value from the loop step).

(Fork:) On the side of the head, set **Click Creates** to **Dome** and click: a small dome of curves is made there,
standing out of the head (a top anchor, 8 curves down to a closed rim on the head). Set **Radius**, **Height** and
**Curves** before the click; **Walls** makes its surface. Drag its anchors to shape it, and drag lock ends onto its rim
to attach them. With **Symmetric (New Domes)** on, the other side of the head shows its mirror (the group's Symmetry)
— unless the dome reaches the head's middle, where the message says it has no Symmetry.

## Symmetric hair

Model one side and let the group mirror it. The mirror plane goes through the head center.

1. **Turn on the Symmetry.** Select the group, press **D**, and in the **Selection** tab open the group's **Symmetry**
   block. Tick the box in its header and pick the **Axis**. Groups inside this group are mirrored too.
2. **Watch the mirror.** The mirrored half shows live while you edit: its curves, guides, walls and profile tubes, in
   the same colors. It is only a view: it cannot be clicked or selected, and it follows every edit, Ctrl+Z and
   Ctrl+Shift+Z. Untick the box and it goes away.
3. **Put the center anchors on the plane.** Anchors that should meet their mirror (the roots at the parting, the
   middle of a bang) must lie exactly on the plane. Select them, press **Shift+RMB** and choose **Weld / Split /
   Curves** > **Snap to Mirror Plane**. Only the coordinate along the axis changes. The same action is in the
   **Weld / Split / Curves** block of the anchors' sheet.
4. **Convert, then Confirm.** The group's mesh has both halves. Like the original app, Convert does not weld them:
   the vertices on the plane are doubled. A group converted inside a group above it (for example after **Tick Top
   Groups**) is mirrored in the mesh by the Symmetry of that group; the **i** of the Symmetry block says so.
5. **Weld the seam.** Select the confirmed mesh, press **Tab** for Edit Mode, select all (**A**), and use Blender's
   **Mesh > Clean Up > Merge by Distance**. The snapped anchors make the two halves meet exactly, so a small distance
   is enough.

**Apply Symmetry** (same block) turns the mirrored half into real curves and walls now, in a new group named
"<group> mirror", and turns the Symmetry off. Anchors on the plane stay shared between both halves; an anchor off the
plane becomes two, one on each side. A Profile modifier is copied with its Extras: the copy's Noise and Curls wind the
other way, and a Mask on the copy limits the copied Extras (fork.35).

## Duplication

**Duplicate.** **Shift+D** duplicates the selected curves, walls and groups. Duplicate is also in the **Transform**
block of the sheets.

## Welds and junctions

**Weld.** Drag an anchor and release it near another anchor. A pie opens:

- **Weld Anchors into One**, or **Don't Weld**;
- when the start of one curve meets the end of another: **Reverse <curve>, then Weld** or **Join into One Curve**.

The **Weld / Split / Curves** submenu of the anchor pie (also a block of the anchor sheet) has more:
**Create Curve Between the Anchors**, **Create Curve Through the Anchors**, **Optimize Selected Anchors**, **Split Curve
at the Anchor**, **Unweld from**, **Rotate Junction**, and **Zip the Curves** (the curves through a shared anchor become
one trunk above or below it). **Ctrl+click** a welded anchor of a selected curve to unweld it.

**Junctions.** Select locks that run into each other and click **Unite Locks (Y / X Junction)** (Walls / Lock menu, or
the curve and wall sheets). Their facing edges become one common trunk and new walls close the inner sides: a Y from
the root, an X in the middle.

## Modifiers

Press **6** (or **Modifiers** in the Q pie) to open the HairMesh Menu on its **Modifiers** tab. It has three pages.

### Profile: sweep a shape along a curve

1. Draw a curve and select it.
2. Pick a profile in the preset menu: **Quad**, **Trapezoid**, **Triangle**, **Circle**, **Half Circle**, or one you
   saved.
3. Click **Apply**.

The surface follows the curve as you edit it. Select the modifier to edit it:

- **Start**, **Middle** and **End**, each with its own profile, **Radius** and **Rotation** (three profiles along the
  lock), with **= Start Profile** / **= Middle Profile** to copy one onto the next;
- **Edit Profiles** opens the profile editor on the three;
- **Collapse the Tip** and **Tip Length**;
- **Auto Radius**, **Loop Step** (0 uses the group's), **Bend Angle** (fork.40, default 15°, 0° turns it off — see [Tools](tools.md#bend-angle));
- **Copy Modifier** / **Paste Modifier**;
- **Convert to Curves & Walls**, which turns it into ordinary curves and walls and deletes the modifier. **Convert** does not
  need it ([Strands](#strands)).

On the Profile page, the icons next to the preset menu open the profile editor (**Edit Profile**), save the profile as
a preset of your own (**Save Preset...**, the new-preset icon; it does not apply anything) and **Delete Preset**. Saved
presets live in the add-on's preferences. The check mark, **Apply**, sweeps the page's profile along the selected
curves: each gets a Profile modifier, and only then does its sheet show its own **Start**, **Middle** and **End**
profiles. Until a modifier is selected, a line on the page reminds you: "Apply, then edit Start, Middle, End".

### One stroke, one strand

*(Fork, 1.2.0+fork.45.)* Draw a strand with its volume, instead of drawing a curve and then giving it a profile:

1. Press **2** and set **Mode** to **Strand** on the Draw page (D).
2. Pick a **Strand Preset**: **Diamond Lock**, **Ridge Lock**, **Bangs**, **Side Lock**, **Twintail**, **Wisp**, or one you
   saved.
3. Set the width of the circle with **[** and **]**, or **F**.
4. Drag from the root to the tip and release. The strand is as wide as the circle and lies flat on the head.

It is a curve with a Profile modifier like any other: move its anchors, edit its sheet, add Extras, and **Convert** takes
it as it is ([Strands](#strands)). Its ends are not joined to what lies under them, so you can draw strands over each other.

When a strand looks right, click **Save Strand Preset** on its modifier's sheet. The preset holds its profiles, thickness,
rotation, tip and Extras, and every file can use it. **Apply Strand Preset** puts one on all selected curves, and each strand
keeps its own width. After you move a strand's root to another part of the head, apply its preset again to lay it flat
there. See [Strand presets](tools.md#strand-presets).

### Extra: mask, thickness, twist, noise, curls

Extras sit on top of a Profile modifier. Select the modifier (or its curve) and click one of the five **+** icons:
**Mask**, **Thickness**, **Twist**, **Noise** or **Curls**.

The page lists the Extras of the modifier, like Blender's modifier stack: click one to make it active, use its eye to
switch it off, its X to delete it.

Mask, Thickness and Twist are painted with the **weight brush**. Turn on the brush button of the active Extra and paint
on the surface:

- **Mask:** LMB paints, **Ctrl** erases, **Shift** smooths.
- **Thickness:** LMB paints, **Ctrl** inverts, **Ctrl+Alt** erases, **Shift** smooths.
- **Twist:** LMB twists one way, **Ctrl** the other way, **Ctrl+Alt** erases, **Shift** smooths.

**Clear** on the sheet erases all the paint. Noise and Curls are set with their sliders, not painted.

### Topology: cap, fill, density, even loops, proxy shell

These act on the locks of a whole group and its sub-groups. Pick **Cap**, **Fill**, **Density**, **Even** or **Shell**, set the values for the
new item, and click **Add … to <group>**.

- **Cap** closes the ends of closed locks (a Volume Lock, or two curves with a Second Surface). It shows on the walls
  now and is built into the mesh on conversion.
- **Fill** (Fill Holes) previews walls over the gaps between the curves of a group that no wall covers. Check the
  preview, then click **Convert to Walls** on its sheet.
- **Density** gives more (or fewer) loops only where you paint it. Add it, set **Density**, then paint with the
  **Density Brush**. The loops update when you release.
- **Even Loops** tidies a crooked stretch: where you paint it with the **Even Loops Brush**, the loops are spaced
  evenly and run parallel to each other. **Strength** sets how strongly.
- **Proxy Shell** gives a lock straight, even loops over a stretch full of dents, grooves or forks. Paint the stretch
  with the **Shell Brush** (or a lasso: Shift + drag), then click **Convert to Shell**. **Equal Spacing** and **Edge
  Falloff** set how the shell's rings are spread and how softly it lets go at the ends.

Each item has an eye that switches it off.

## Importing a .hairmesh file

**File > Import > HairMesh Project (.hairmesh)** opens a project from the original app or one saved by HairMesh: curves,
groups and the head. The scale is automatic by default.

To bring the hair of another `.hairmesh` into the project you already have, use **File > Import > HairMesh: Migrate
Hair (.hairmesh)**, or **Migrate Hair from .hairmesh...** in the Project tab.

Want an example? See [Try the example project](getting-started.md#try-the-example-project). It does not ship with the
add-on.

## The project lives in the .blend

The project is kept inside the `.blend` file. Save the `.blend` and everything comes back when you open it. The curves,
the live walls and the meshes are rebuilt from the project.

The **Project** tab of the HairMesh Menu also writes `.hairmesh` files: **Save .hairmesh** writes back to the file the
project came from, **Save .hairmesh As...** writes a new one. It also has **Set Head**, **Import .hairmesh...** and
**New Project...**.
