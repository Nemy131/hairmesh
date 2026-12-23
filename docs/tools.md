# Tools

HairMesh is one tool in the Object Mode toolbar, with sub-tools inside it. This page says what each sub-tool, menu and
pie is for. For the order of work, see [Workflow](workflow.md). For every key, see [Shortcuts](shortcuts.md).

Turn the tool on with **Shift+Alt+H** in Object Mode. Pressed again, it goes back to the tool you
used before. The **Tool: on** / **Tool: off** button of the Project panel in the HairMesh tab of the sidebar does the
same. Its header shows the sub-tools as icons, the HairMesh Menu, the
project, **Set Head** (once a head is set, it shows **Head:** and the head's name), **Convert** and, once there are meshes, **Live** and **Baked**.

## Switching sub-tools

![The Q pie with the sub-tools](img/subtool-pie.png)

Press **Q** for the sub-tool pie. Click an item, or press the number the pie shows beside it on the numpad:

| Direction | Numpad | Item |
|---|---|---|
| Left | 4 | Select |
| Right | 6 | Draw |
| Bottom | 2 | Scissors |
| Top | 8 | HairMesh Menu |
| Top left | 7 | Guides |
| Top right | 9 | Crown |
| Bottom left | 1 | Modifiers: the HairMesh Menu on its Modifiers tab |
| Bottom right | 3 | More Tools: Brush, Edges, HairMesh Outliner |

<!-- claims subtool-pie: pie.W=Select pie.E=Draw pie.S=Scissors pie.N="HairMesh Menu" pie.SE="More Tools" -->

Without opening the pie, these keys switch directly (the number row, not the numpad):

| Key | Sub-tool |
|---|---|
| 1 | Select |
| 2 | Draw |
| 3 or K | Scissors |
| 4 | Guides |
| 5 | Crown |
| 6 | Modifiers (the HairMesh Menu on its Modifiers tab) |
| M | Brush |
| V | Edges |

The icons in the tool header switch sub-tools too. **Esc** goes back to Select from most sub-tools.

## Select

For picking and moving anchors, curves, walls, guides, crowns and converted meshes.

- **Click** selects; **Shift+click** adds; a **box** selects anchors; a click in empty space clears the selection.
- **A** (**HairMesh Select All**) goes round what is shown: every anchor, then every curve, then every wall, then the
  anchors again (a kind with only some selected is completed first; a kind with nothing shown is skipped); the status
  bar says what the next **A** does. Never the scene's objects while the tool is active. **Alt+A** clears the selection.
- **Double-click** a curve to select its anchors (again: the curve).
- **Drag an anchor** to move it or the selected anchors. Hold **Shift** to slide one anchor along another
  curve or **Alt** to follow the head surface. [Handles Follow](#handles-follow) adjusts frozen handles
  on the moved anchors and their neighbours in all three cases.
- *(Unofficial fork)* Hold **Ctrl** while dragging one anchor to slide it along **its own** curve: it stays between the
  anchors before and after it, and the curve keeps its shape. An end anchor slides inward only, along its last segment
  (the curve gets shorter, back out as far as where it was). Let go of Ctrl to move it freely again from where it is;
  **Esc** puts it back. A Ctrl held from the click on (Ctrl+click toggles the selection) works once it is let go and
  pressed again. Shift wins when both are held and it has caught a curve. The handles around the anchor become
  frozen handles, as with **Delete, Keep Shape**, so the curve's Smoothing no longer changes them. On an anchor shared
  by curves that part there, it slides along the curve the cursor follows; welded curves running together move as one,
  and a curve that leaves the others at the anchor stays smooth through it (a kink made on purpose stays). An end
  attached to another curve, a point of a NURBS disc, the curves of a crown (and an anchor next to a crown connector's
  end), the root of a lock started from anchors, a curve passing the same anchor twice and an anchor where curves leave
  in more than one direction besides its own curve do not slide this way; on an anchor with Smooth at 0 the shape is
  kept only approximately. The same key works with the Move gizmo.
- *(fork: several anchors)* Start dragging the selection, then hold **Ctrl**. Each anchor follows the mouse
  displacement from its own position when Ctrl went down. At a fork each picks the nearest curve through it
  and stays on that curve until another is clearly closer. With one anchor the cursor still picks the point directly.
  - Select two neighbours on any curve, including a welded branch, and both stay where Ctrl found them.
    This also holds for a whole selected curve.
  - Anchors that cannot slide stay put. An anchor also stays put if its neighbour is attached to a curve
    through another slide candidate, including a branch from that candidate. Attached ends still follow their hosts.
  - The header counts the anchors that can slide. If none can, the ordinary drag continues.
- **Hold Ctrl+Shift** to see the [brush](#brush) circle and the Bezier handles of selected curves, walls,
  anchors or a NURBS disc (fork.34). **LMB drag** moves only the selected handle tips under the circle.
  Anchors stay put. The brush uses Radius, Hardness, Mode and Mirror and ignores **Affect** without changing it.
  If the selection gives no anchors, **Ctrl+Shift + LMB drag** paints the selection as **Ctrl + LMB drag** does.
  With a selection that gives anchors, Ctrl+Shift + click / drag is now this handle brush, so use **Ctrl** alone (without Shift) for what Ctrl + click did before: detaching welded anchors, sliding connected anchors, adding or removing a NURBS disc in the Groups list, and painting the selection.
- *(Unofficial fork)* **Drag a handle dot** of a selected anchor to edit its Bezier handle. Each selected anchor
  (up to 100) shows a line and a dot towards each neighbouring anchor: white while automatic, orange once edited.
  The handle on the other side stays on one line with the dragged one, keeping its length (3ds Max's Bezier); hold
  **Shift** to move only the dragged handle and make a corner (Max's Bezier Corner). **Esc** or the right button puts
  it back. The first drag freezes the anchor's handles. By default, Move and the [Anchors Brush](#brush)
  turn and stretch them as the curve changes. **Smoothness** stays at 1 on the anchor, and **Roundness** and
  **Smoothing** leave its handles alone until **Recalculate Handles** (a shape-keeping
  edit next to it, such as Delete, Keep Shape on a neighbour or a Ctrl slide, still refits them). Curves welded along a
  stretch share its handle; at a Y junction the passing curve and the branch have their own (each is dragged on its
  own); where welded curves part,
  the other curve is kept smooth too. On a symmetric crown the mirrored anchor follows. A dot lying on its anchor on
  screen is the anchor's click (a handle of length 0, Smoothness 0, cannot be grabbed: raise the Smoothness first). Disc points, crown connectors and junction or edge curves show no handles.
- **Right-click a curve** to insert an anchor there. Keep dragging to move it. **Handles Follow** uses
  the shape just after insertion as its starting point.
- **Drag with the right button from empty space** to draw a line: an anchor goes in wherever it crosses a selected
  curve (every shown curve when none is selected), and the shape stays. The new anchors become the selection. A plain
  right click still opens Blender's context menu, when you let go. It works in every sub-tool except Draw and
  Scissors.
- **B + drag** sets the smoothness of the selected anchors.
- **C** is Circle Select.
- **G**, **R**, **S** (**Move Selection**, **Rotate Selection**, **Scale Selection**) move, rotate and scale the
  selection (anchors, curves, walls or groups). Converted meshes in the
  selection move with it. X, Y and Z lock an axis; type a value; **Esc** cancels.
- **E** extrudes a curve from its selected first or last anchor: a new anchor follows the mouse as with **G**. Click
  confirms; **Esc** or right-click takes it away. Several selected ends grow together. An end shared with another curve
  does not extrude: the status bar says why. To weld the new anchor to another curve, drop it on an anchor of that
  curve: the weld pie opens, as with a drag.
- **E** on a wall (or on its two curves) gives a flat lock its thickness: the two curves are copied, the copies follow
  the mouse along the wall's normal, and the walls that close the lock are made. Anchors the two curves share, like a
  pointed tip, stay shared, so the lock thins to the tip. **X**, **Y**, **Z** lock an axis and **Alt** follows the head,
  as with **G**; **Esc** leaves nothing behind. It works on a lock of two curves and one wall.
- **Extrude Curve** is the same action in **Weld / Split / Curves** (see below).
- **H** hides the selection, **Shift+H** hides everything else, **Alt+H** shows it all again. The actions are
  **Hide Selected**, **Hide Unselected** and **Reveal Hidden**. They use the eye of the HairMesh Outliner, and they are
  in **Object > HairMesh** too.
- **Ctrl+H** shows only the selection (a wall keeps its two curves, an anchor the curves holding it), **Ctrl+Shift+H**
  only the group of the selection, **Ctrl+Alt+H** the selection and the head. The eyes stay as they are, and nothing
  goes into the undo history: it is a state of the view, and the same key shows everything again. New curves drawn
  with nothing selected go into the isolated group. The buttons **Isolate**, **Group** and **With Head** are in the
  Viewport tab; while the view is isolated they become **Show Everything**, and the top of the viewport says what is shown.
- **Solo** (Viewport tab) shows only the group you work in, and switches to another group when you select something in
  it. Any of the three isolate keys switches it off.
- **F** creates walls between the selected curves without the pie: two curves get a wall, more curves open walls in
  the order you selected them; curves crossing in an X open the pie, which offers both ways. **Alt+F** makes a Volume
  Lock from three or more curves.
- **Numpad .** (**Frame Selection**) frames the selection; with nothing of HairMesh selected it is Blender's View Selected.

**Drag on Head** (Viewport tab) makes dragged anchors follow the head surface all the time.

### Handles Follow

In fork.28, **Handles Follow** is on by default under **Drag on Head** in the **Viewport** tab.
The [Brush](#brush) panel shows the same option as **Follow: Handles** under **Mirror**. Turn it off
to carry frozen handles with their anchors at their original angles and lengths.

Drag in Select, use **G** or the **Move gizmo**, or brush **Anchors**. Frozen handles turn with the
curve and change length with their segments, including at stationary neighbours. Each move uses the
shape at the press, so moving back restores the original handles. This also works with **Drag on Head**,
mirrored crown partners, attached ends and lock roots that follow other anchors.

An anchor usually keeps its offsets when all its neighbours on every curve through it move by the
same amount. Two cases depend on handle directions as well. Like an automatic end, a curve end
aims at its neighbour's facing handle and turns when that handle turns. With **Roundness** or
**Smoothing**, a single frozen side follows the automatic handle on the opposite side.

Moving a whole curve preserves its shape. If it branches into a stationary curve, the shared anchor can still adjust, as automatic
handles do. The same rule applies to welded curves and selections of walls or groups.

**Ctrl** slides along the anchor's own curve and fits the handles itself. When you release Ctrl,
free movement starts from the handles the slide left behind. **Handles Follow** leaves handle edits,
connector slides, **Rotate**, **Scale**, **Align**, **Align to Curve**, **Position X / Y / Z** and
both **Extrude** tools unchanged.

### Anchor position (unofficial fork)

Select anchors and open **Selection → Anchors → Transform** in the HairMesh menu or N sidebar.
**X / Y / Z** show the last selected anchor in Blender units. Choose **World** for scene coordinates or
**Root Local** for coordinates relative to the HairMesh root, before its scale, rotation and translation.
The gizmo's Local Axes and axis locks only affect the gizmo.

Enter an absolute coordinate to move all selected free anchors by the same offset. Shared anchors move once.
Attached anchors follow their supporting curves. If the last selected anchor is attached, the fields are
read-only. Select a free anchor last to edit the selection. World edits require an invertible root transform.

### Align anchors (unofficial fork)

With at least two anchors selected, choose **Align To** in the same **Transform** block and click **Align X**,
**Align Y** or **Align Z**. The chosen axis uses **World** or **Root Local** from **Position**. The other
two coordinates stay unchanged. **Last Selected**, **Average**, **Minimum** and **Maximum** use each
selected anchor once, including attached points. Only free anchors move. To align to an attached point,
select it last and choose **Last Selected**. The reference values are sampled before moving the anchors.

For a symmetry seam, use **Snap to Plane** in this block. It uses the group's mirror plane independently
of the position space and alignment target. The same command remains available in the anchor pie.

### Align anchors to a curve (unofficial fork)

Select anchors in the order you want them placed. In **Selection > Anchors > Transform**, open
**Choose Alignment Curve** and pick a visible HairMesh curve by name and ID. The menu uses ordinary
curves, including closed ones. Guide items and disc rings cannot serve as the reference.
The menu follows the group's **Curves & Anchors** display mode and the current selection. If the
reference disappears in **Auto** or **Hide**, switch the group to **Show** before aligning.

- **Project** moves each eligible anchor to the nearest point on the reference.
- **Even Spacing** needs at least two eligible anchors. It follows selection order along the curve by
  arc length, including both ends on an open curve. A closed curve uses its start only once.

Both operations use **Root Local** distances regardless of the Position setting. The reference curve's
own anchors, attached anchors and disc ring anchors are skipped. Points that drive the reference through
attachments or shared tangents also stay in place. Shared anchors move once and stay shared.
The choice belongs to the current project in memory. Choose again after reopening the file or when
Undo replaces the project. Moving the anchors is a single undo step.

### The gizmo

Press **W** for the Move gizmo on the selection. The **Gizmo** menu (bottom right of the Shift+RMB pie, when the
selection can move) and the **Transform** block of the sheets also have the **Rotate Gizmo** and the **Scale Gizmo**,
**World Axes** or **Local Axes**, **Lock X / Y / Z**, and **Duplicate**. A lock hides the handles of its axis, so the
gizmo never moves along it. While dragging a handle, **Ctrl** scales uniformly and **Shift**
gives finer steps. *(fork: Move)* **Ctrl** slides one anchor as before. With several anchors the same rules as
in Select apply, using the gizmo displacement and the nearest point in 3D. Converted meshes stay where Ctrl
found them during the slide. Shift takes priority. Let go of Ctrl to put the selection back under the gizmo.

For the Move gizmo and **G**, change **Handles Follow** in **F9** to adjust just that move. If you used
**G** with **Alt** to follow the head, F9 replays the move on the view plane.

For several anchors, **F9** remembers the final curve for each sliding anchor. Keep Ctrl down when confirming
to replay the free move up to the last Ctrl press and the slide that followed. F9 skips earlier slides. If you
release Ctrl before confirming, F9 repeats only the free move and loses the changes to the handles, even for
one anchor. If an attached end came off and moved back near its host before Ctrl went down, F9 may treat it
as still attached.

## Draw

For drawing new curves on the head. Press **2**.

The Draw page (HairMesh Menu, Selection tab) sets:

- **New Curves Go To**: the group that gets the next curve, with **Change Group**;
- **New Anchors**: **Smooth** or **Sharp**;
- **Mode**: **Anchors**, **Freehand**, **Lock** or **Strand** (fork.45).

In Anchors and Freehand, the first and the last point of a curve join what they fall on: over an anchor the end welds
into it, and over the body of a curve it is attached to that curve, as when you drag an end there. Before you click,
the anchor lights up, or the curve shows with a dot where the end will sit. Hold **Ctrl** to place the point without
joining it.

### Anchors mode

Each click places an anchor on the head. A ghost line follows the cursor. **Enter** or a right-click finishes the
curve; **Esc** finishes it and goes back to Select. Off the head, the anchor goes on a plane facing the view.

### Freehand mode

![A Freehand stroke becoming a curve](img/freehand.gif)

Drag a stroke. When you release, it becomes one curve. **Esc** during a stroke cancels it. Between strokes you can
navigate, undo and open pies as usual.

Freehand has three more settings:

- **Project On**: **Surface** lands on what is nearest to the camera (the head or a mesh), to add a layer over the
  hair; **Head** lands on the head alone, to draw close to the skull. It needs a visible head.
- **Distance from Head**: how far the finished curve sits off the surface.
- **Simplify**: fewer anchors and a smoother curve.

To join two strokes with a wall, select both, then **Walls / Lock** in the Shift+RMB pie.

### Lock mode

Draws a flat lock: a flat ribbon of hair. The curve you draw is its middle line, and the circle at the cursor is its
width: **[** and **]**, **F**, **Ctrl+Shift + left drag** up / down (as in 3ds Max) or **Ctrl + right drag** change it.
The page shows **Width** and **Starts**, which says how the next lock starts:

- **Free**: with no anchors selected, a lock of its own;
- **Between 2 Anchors**: with two anchors of other curves selected, a lock between them;
- **Branch From N Anchors**: with three or more selected, a volume branch.

Its sheets are described under [Flat Lock and Volume Branch](#flat-lock-and-volume-branch).

### Strand mode

*(Fork, 1.2.0+fork.45.)* Drag a stroke. When you release, it becomes a strand with volume: a curve with a Profile
modifier, and Extras when the preset has some. That is one undo step, and the new curve is selected. During the stroke you
see its line; the strand appears when you release. **Esc** during a stroke cancels it.

The circle at the cursor is the width of the strand at its widest place, measured at the depth of the middle of the
stroke. What Extras such as Curls or Thickness add is not counted in it. Between strokes the keys of Lock change it:
**[** and **]**, **F**, **Ctrl+Shift + left drag** up / down or **Ctrl + right drag**. During a stroke only **[** and **]**
do, and the width you release with counts. Lock and Strand share the same **Width**.

The page has:

- **Strand Preset**: what the strand looks like (see [Strand presets](#strand-presets)), with icons to save one and to
  delete one of your own;
- **Width**: the circle, in pixels;
- **Project On**: as in Freehand;
- **Distance from Head**: how far the inner side of the strand sits off the surface. In Freehand it is the curve that sits
  there; here the curve goes farther out by the depth of the profile, more where the strand is thick and less at a thin root or
  tip, so that its inner side does not sink into the head;
- **Smoothing**: evens out a shaky stroke. Higher values smooth more and round off tight turns. The two ends stay where
  you drew them.

**New Anchors** and **New Curves Go To** count as in the other modes.

The strand is turned so that it lies on the head. The modifier has one rotation each for the start, the middle and the end;
they are set so that the profile faces away from the surface along the whole strand as well as it can. An ear or eyelashes
on its way do not turn it over. Where the strand hangs away from the head, it keeps about the turn of the last place before
it that is close to the head, counted from the root. Without a head, or when the whole strand is far from it, the profile is
not turned.

The head may have every face twice, the second time turned, or an inverted shell for an outline. With single faces, they
have to look outwards: a stroke goes through a face that looks away from you and lands on the far side
([A stroke goes through the head](troubleshooting.md#a-stroke-goes-through-the-head)).

On a head with a face and ears, a part of a strand can still go into the surface, mostly where the stroke steps onto an ear
or over the edge of a part to another one behind it. Raise **Distance from Head**, or move the anchors there.

The ends of a strand are **not joined** to the anchors and curves under them, also without **Ctrl**. Strands lie on top of
each other, and a joined end would move with the strand below. To join one, drag its end anchor in Select.

## Scissors

For cutting. Press **3** or **K**. The header and the page have three modes.

- **Curve:** pick curves (click, or select them before), then drag a line across them. A pie asks how: **Split into Two
  Curves**, **Split, Delete the Upper Part**, or **Split, Delete the Lower Part**. The shape is kept. A wall between
  two cut curves is cut too (cut the whole lock and it stays a lock); a wall with only one of its curves cut is deleted.
- **Wall:** click the wall to cut. Click one of its curves where the cut starts, click on the wall to add anchors, and
  click its other curve to end the cut. Press **Enter** (or Shift+RMB > **Cut**) to split the wall in two along a new
  curve. **Backspace** removes the last anchor; **Esc** cancels. The page and the pie have the same three actions:
  **Cut the Wall** (it says how many anchors the new curve has), **Remove the Last Anchor** and **Cancel**.
- **Split Ends:** click a curve and, from there to its tip, it splits into two branches (a Y: the new curve shares the
  trunk). A preview shows both branches under the pointer. The circle at the cursor is the **Spread** (the field of the
  page), in screen pixels: it sets how far the two ends move apart. Change it with **[** and **]**, with **F**, or with
  **Ctrl + right drag**. The right button picks a curve, as in the Curve mode.

## Guides

For steering the loops of the conversion. Press **4**. Three modes:

- **Line:** drag a line across the selected curves (none selected: every visible one).
- **NURBS Disc:** click on the hair for a ring around the head at that height. **Create NURBS Disc** makes one around the
  selected curves.
- **Pencil:** hold the left button and draw a loop around the hair. **Enter** closes it, **Esc** cancels.

The page shows the sheet of the selected guide (Influence Radius, Blend, Loop Density, Priority; for a disc, the ring
radii and **Reset Deformations**), or **Settings for New Guides**. The Shift+RMB pie of a guide line has
**Select Crossed Curves**. **Delete Guide** (the sheet and the pie) removes only that guide: the curves stay, and the locks it
shaped are rebuilt without it.

The **Groups** block of a guide sheet is its **Guide Group List**. **Exclude Listed** makes the guide leave the listed
groups alone; **Only Listed** makes it shape only them (an empty list: every lock). **Exclude a Group** (or **Add a
Group (Only)**) adds a group the guide crosses, and the X beside a name takes it off. In the HairMesh Outliner, the
power button of a guide (**Guide On / Off**) switches its effect on the loops off without deleting it; on a group, it
does the same for every guide inside. With a ring of a disc selected, its pie has **Select the Disc**.

## Crown

For the hair around the whorl and the parting. Press **5**.

- Click on the head where the whorl should be, or click **Create Crown**.
- **Symmetric (New Crowns)** mirrors new crowns across the head's center.
- (Fork:) **Click Creates** chooses what a click on the head makes: **Crown** (the reference crown, as above) or
  **Dome**. A dome is a small dome of curves standing out of the head at the clicked point, turned to the head there —
  for the side of the head, where the reference crown runs through it. It has one anchor at the top, **Curves** (8)
  curves from it down to a closed rim lying on the head, each with an anchor in the middle. **Radius** is a share of
  the model size, **Height** is in radii (1 = half a sphere), **Walls** makes a wall between each curve and the next
  all the way round. **Symmetric (New Domes)** turns the Symmetry of the dome's group on, unless the dome reaches the
  head's middle. The dome is a group "Dome N" of ordinary curves, not a crown: edit it as any curves; a lock's end
  attaches to its rim. Its curves and walls are kept out of the head; in a hollow (beside the eye, under the chin) the
  message says when part of it is still inside. **Create Crown** always makes the reference crown.
- Drag a lock curve's end onto a connector to open the Attach pie: **Attach to the Connector** (the item names the
  connector) or **Don't Attach**. **Ctrl+drag** slides an attached anchor; **Ctrl+click** detaches it. The anchor pie
  has the same as **Detach from the Connector** for an anchor attached to a connector.

The Shift+RMB pie of a crown selects its **Parting Line**, **Lower Connector** and **Crown Curves**, and has **+ Crown
Curve**, **Delete Crown**, symmetry and **Rings**. **+ Crown Curve** adds a curve in the middle of the widest gap
between the crown curves, shaped like its neighbors.

**Symmetric** (the sheet and the pie) opens a pie at the pointer to choose which half is copied onto the other:
**Left (+X) → Right (−X)** or **Right (−X) → Left (+X)**. After that, moving an anchor on either side moves its pair.
(Fork:) Deleting does too: an anchor's pair, a crown curve's mirror curve and the same end of the mirror of an end
attached to a connector go with it. A point of the lower connector whose pair roots locks of other groups keeps that
pair; the status bar says so.
With the symmetry on, the button is **Symmetry Off** in the pie, and **Mirror Again** (in the sheet) copies one half onto
the other once more, for curves you added on one side.
(fork.44:) Move, turn or scale the whole crown and it stays connected: its mirror plane goes with it, and both sides go
on following each other across that plane. To do so, select its group (or the crown) and use **G**, **R**, **S** or the
gizmo. The [Brush](#brush) is not for this: in a perspective view it moves near and far anchors by different amounts, so
the middle of the crown stays where it is and only the two sides move. The sheet says when the crown has its own plane;
back in its first place it mirrors across the head's center again. A turned crown scaled along one axis only is not
symmetric any more: its middle is pulled onto the plane it had. A crown moved while its symmetry is off mirrors across
the head's center when you turn **Symmetric** on.
To put a moved crown back exactly on the head's center: when it is almost there (its plane is no farther off than 0.1% of
the lower connector's length), press **Mirror Again**. When it is farther, turn **Symmetry Off**, move and turn the crown
until its parting line is about in the middle of the head, and turn **Symmetric** on. That move must take the parting
line off its old plane by at least 1% of the lower connector's length; for a crown nearer than that, move it aside first,
before you turn the symmetry off.

## Brush

For reshaping many anchors at once. Press **Alt+1**, or More Tools in the Q pie.

**Brush** (fork.25), the first row: **Anchors** (as below) or **Handles**. With **Handles**, LMB drag moves the
Bezier handle tips inside the circle in the drag direction, softer toward its rim, and the anchors stay put. The
handle on the other side stays on one line and keeps its length (a corner anchor stays a corner). Brushed anchors
keep their handles, as after dragging a handle dot (see [Select](#select)), until **Recalculate Handles**. Mode,
Affect, Mirror, Radius and Hardness work as for Anchors. Ctrl+Shift + LMB drag also moves handles.
Shift+Alt, Ctrl+Alt and Ctrl+Shift+Alt do nothing with **Handles**. The handles
near the circle are drawn, yellow for the ones a press would move. A handle of length 0 cannot be brushed. The rest
of this section is about **Anchors**.

- **LMB drag:** the anchors under the circle follow, softer toward its rim.
- Hold **Ctrl+Shift** to preview handles. **Ctrl+Shift + LMB drag** brushes them for one stroke (fork.28).
  You can release the keys mid-drag. The Brush row stays on **Anchors** and **Handles Follow** has no effect on this stroke.
  **Ctrl+Shift + LMB drag** also works from [Select](#select) on the selected curves (fork.34).
- **Shift+Alt:** smooth. **Ctrl+Shift+Alt:** inflate the lock. **Ctrl+Alt:** shrink it.
- **Mode**: **Screen** moves everything inside the circle; **Surface** moves only the hair nearest the touched point.
- **[** and **]** or **F** change the radius, **Shift+F** the hardness, **Ctrl + right drag** both.
- As in 3ds Max: **Ctrl + left drag** changes the radius and **Shift + left drag** the hardness. Drag up for
  bigger or harder, down for smaller or softer; the circle stays where you pressed, and releasing the button keeps the
  value (**Esc** or the right button puts it back). Nothing is painted. (Fork.6: this Brush only. The other brushes
  (the Extras', Density, Even Loops, Shell, Extrude / Offset / Glue) keep **Ctrl+Shift + left drag** for the radius and
  **Shift+Alt + left drag** for the hardness, and Ctrl+Shift + left drag sets the width in Draw > Lock.)
  With **Emulate 3 Button Mouse** on (Preferences > Input), Blender may treat Alt + left drag as the middle button.
  Alt combinations including **Ctrl+Shift+Alt** (inflate), **Shift+Alt** (smooth), **Ctrl+Alt** (shrink)
  and the Shell's lasso erase may never reach the brush. For hardness in other brushes, use Shift+F.

With curves, walls (their two curves), anchors or a NURBS disc selected, only those anchors move (walls and anchors: fork.11). **Esc** goes back to Select.

**Strand anchors** (fork.39). The square anchors of a [Strand Curve](#strand-curve) shown (select its Profile
modifier, an Extra, its curve or an anchor of it) move with the Brush as well, with the same Mode, Radius and
Hardness. The result is saved as a strand adjustment, the same as a drag in Select: the root stays, the end anchor of a
closed curve stays on the seam, and an adjustment reaches as far as the neighbour anchors. A strand anchor under the
circle moves by the brush's step once, also when the main anchors under the circle move the lock beneath it; the
strand anchors outside the circle follow the main curve as before. **Shift+Alt** smooths a strand anchor towards its
neighbours on the strand curve (the root for the first one; the tip stays). Inflate, shrink and the **Handles**
target leave strand anchors alone. **Affect** takes strand anchors by the same rules as main anchors:

- **Selection**: with strand anchors selected, only those move, and the main anchors stay. With main anchors,
  curves, walls or a NURBS disc selected, the strand anchors stay. With only the Profile modifier or an Extra
  selected, every strand anchor shown inside the circle moves, and the main anchors inside it too (as before). This
  holds with **Brush** set to **Anchors**; the **Handles** target works on the main anchors' handles as before.
- **All**: every strand anchor shown inside the circle, with every main anchor shown.
- **Selected Anchors**: only the selected strand anchors.
- **Selected Groups**: the strand anchors of a lock whose curve is in the groups of the selection.

A strand curve whose **Use the Adjustments** is off stays. **Mirror** pairs strand anchors with the strand
anchors of the other side (the copy **Apply Symmetry** made), as it pairs main anchors.

In a quad view or with more than one 3D View or window (3ds Max PolyTools' split view and Floating Viewport), the
brush goes with the pointer to the 3D View it is over (fork.10).

**Affect** (fork.8), under Mode: **Selection** works as above. **Selected Groups** moves only the anchors of the
groups of the selection (a selected group with its nested groups, or the group right above a selected curve, wall or
anchor). **Selected Anchors** moves only the selected anchors. With nothing that fits selected, these two move nothing.
**All** (fork.13) ignores the selection: every anchor shown in the viewport moves (not a NURBS disc's ring), whatever
is selected; curves a group's display mode hides are not shown and stay out. The header shows the Affect when it is not
Selection. **Alt+4** (fork.38) switches Affect between **Selection** and **All**; from **Selected Groups** or
**Selected Anchors** it goes to **All**. With strand anchors selected, **Selection** moves only them and **All** moves
every anchor shown, strand and main (fork.39, see Strand anchors above).

**Mirror** (fork.14), under Affect: a checkbox and an axis (**X**, **Y**, **Z**; off and X by default; **Alt+2**,
fork.38, turns it on or off). With it on,
painting one side also moves the anchors on the other side: for each anchor the stroke moves, the anchor nearest its
mirror image across the plane through the head center (within 0.5 % of the project's scale) moves by the mirrored step.
This is for halves that are separate curves: the ones Apply Symmetry made real, or curves made symmetric by hand. (A
group whose Symmetry is on needs no Mirror: its mirrored half is drawn from the real one and follows already; on a
symmetric crown the paired anchors follow as well.)

- Pairs are mutual: two anchors are partners when each is the one nearest the other's mirror image, so no anchor
  follows two. Two anchors just either side of the plane are a pair.
- An anchor on the mirror plane (nearer its own mirror image than any other anchor is, within that distance) slides
  in the plane only.
- The mirrored anchors move whatever the Affect, also when they are hidden or not selected. An anchor with no anchor
  at its mirror image moves alone. A NURBS disc's ring anchors are never mirror partners.
- With both sides under the circle, each pair gets the mean of the two steps, so a symmetric pair stays symmetric
  (a sideways drag across the middle cancels out).
- Smooth (Shift+Alt), inflate (Ctrl+Shift+Alt) and shrink (Ctrl+Alt) are mirrored too.
- A fainter blue circle shows where the other side is painted (at the depth of the head center). The header shows
  "Mirror X" (or Y, Z) while it is on.

With **Show Overlays** enabled, hover over the viewport before starting a Mirror stroke.
An **orange X** marks a target without a mirror partner. A **magenta diamond** marks a target
whose hidden partner will move as well. A **magenta square** shows that partner's position
when it falls inside the view. The counts cover all eligible anchors under **Affect**, including
those outside the circle. An unselected but visible partner is not hidden. The marks disappear
during the stroke and return after release. The check leaves visibility and pairing unchanged.

**Follow: Handles** under **Mirror** is the same [Handles Follow](#handles-follow) option as in Viewport (on by default since fork.28).
With **Brush** set to **Anchors**, frozen
Bezier handles turn with the curve and stretch or shorten with their segment. This keeps smooth arcs smooth
and preserves hand-shaped corners. Handles at neighbouring anchors follow even if **Affect** keeps those
anchors in place. At a Y junction the branch handle turns with the passing curve without flipping sides.
To clear an old kink, select the anchor and use **Recalculate Handles**. Turn **Handles Follow** off
to keep each frozen handle's angle and length. The Brush header then shows **Follow Off**.
The Brush checkbox dims when you switch to **Handles**.

## Edges

For making curves from the edges of a converted mesh. Press **V**, or More Tools in the Q pie.

- **Click** picks an edge; **Shift+click** adds.
- **Double-click** picks the edge loop, up to a fork.
- **Ctrl+click** takes an edge off; **Ctrl+drag** takes off a box.
- **Ctrl+Shift+click** picks the shortest path from the last edge.
- **Path → Curve** (page or Shift+RMB pie) turns the path into a curve.
- **Deselect** (page or pie) drops the picked edges.

**Esc** deselects the edges, then goes back to Select.

## Modifiers tab and the profile editor

Press **6** to open the HairMesh Menu on the **Modifiers** tab, with any sub-tool. It has three pages: **Profile**,
**Extra** and **Topology**. See [Workflow](workflow.md#modifiers) for what each one does.

### Profile page and sheet

On the Profile page, pick a preset and click **Apply** (**Apply to N Curves** with several curves selected). It sweeps
the profile along the selected curves, and each gets a Profile modifier. The icons beside the preset menu are **Edit
Profile**, **Save Preset...** (kept in the add-on preferences) and **Delete Preset**.

Choose **Diamond** for a flat, four-point strand with a central ridge. Its thickness is 35% of its width
before the modifier's Radius and Rotation are applied. Use **Apply** to sweep it along the selected curves.

If you already saved a preset named Diamond, the menu distinguishes **Diamond (User)** and
**Diamond (Built-in)**. Existing files keep using the saved user preset. A missing user preset falls
back to Quad. Selecting the built-in stores a separate choice that follows the file across computers.
To customize the built-in, save a copy under a different name.

The sheet of a Profile modifier has:

- **Start**, **Middle** and **End**, each with **Radius** and **Rotation**. **= Start Profile** and **= Middle
  Profile** (Same Profile) make that part's profile the same as the one before it;
- **Collapse the Tip** and **Tip Length**, **Loop Step**, and **Bend Angle**;
- **Auto Radius**: sets the radius from the width of the existing locks (or the curve length);
- **Copy Modifier** and **Paste Modifier**: the paste puts the copied profile and settings on the selected curves (a
  curve without a modifier gets one). **Paste Modifier** is also on the sheet of a curve while one is copied;
- **Save Strand Preset** and **Apply Strand Preset** (fork.45): the whole strand as a preset, kept in the add-on
  preferences ([Strand presets](#strand-presets));
- **Copy Profile** copies just the Start, Middle and End cross-sections. Select one or more curves or Profile
  modifiers and click **Paste Profile** on the curve or modifier sheet. Each existing modifier keeps its Radius,
  Rotation, Collapse the Tip, Tip Length, Loop Step and Bend Angle. Curves without a modifier use the defaults from **Apply**.
  The profile and full modifier clipboards are independent and last for the session.
- **Convert to Curves & Walls**: makes a curve along every corner of the profile and walls between them, and deletes
  the modifier and its source curve. Use it to edit the walls themselves: **Convert** takes the strand as it is
  ([Strands](workflow.md#strands));
- **Delete Modifier**, and in the pie **Its Curve**, which selects the source curve.

**Thickness and tilt per anchor**. In Select, pick anchors on a curve with a Profile modifier. **Alt+S** multiplies
each anchor's thickness and **Ctrl+T** adds to its tilt. Thickness scales the radius and tilt adds to the rotation,
including the effects of Extras. On the anchor sheet, **Profile at the Anchor** shows the last selected anchor's
values. Enter a value to set it on all selected anchors, or use the icons beside **Thickness** and **Tilt** to
start a drag. With Curls, **Curl Twist** sets the local share of the twist. **Reset** restores the selected anchors
to 1×, 0° and 100%. The modifier sheet shows how many anchors have changes and offers **Reset All**.

Values follow the anchors and vary smoothly between them. An inserted anchor without a value of its own keeps
the value it shows when you change its neighbours' values or delete those neighbours. When you move anchors,
the value is interpolated again at the anchor's new position. **Copy Modifier** carries the values over by
distance along the curve as a fraction of its length. **Convert to Curves & Walls** adds sections where the tilt
turns, aiming for at most 45° per section. It stops adding sections for tilt at 160 in total, so larger turns
can remain.

### Strand presets

*(Fork, 1.2.0+fork.45.)* A profile preset is one cross-section. A **strand preset** is a whole strand without its curve:

- the Start, Middle and End profiles, and the thickness and rotation of each;
- **Collapse the Tip** and **Tip Length**, **Bend Angle**, and **Loop Step** when the strand has its own;
- the thickness, tilt and Curl Twist set per anchor, by their place along the curve;
- the Extras (Mask, Thickness, Twist, Noise, Curls) with their paint, their order and their eyes, and which of them each
  Mask affects.

It does not hold the curve itself, a [Strand Curve](#strand-curve) or the strand's size. Lengths are kept as a share of
the strand's width, so a preset looks the same on a thin and on a wide strand.

**Built in:** **Diamond Lock**, **Ridge Lock**, **Bangs**, **Side Lock**, **Twintail** and **Wisp**. None of them has Extras.
They cannot be deleted. A preset of your own may have the name of a built-in one: the menu then marks it with **(User)**.

**Save.** Select a strand (its modifier or its curve; with several, the last one counts) and click **Save Strand Preset**
on the modifier's sheet, or the save icon on the Draw page in Strand mode. Enter a name. Turn on **Overwrite Existing**
only when you want to replace a preset with the same name. Your presets are kept in the add-on preferences, not in the
.blend, so every file can use them. Blender saves its preferences when you quit; with **Auto-Save Preferences** off, use
**Save Preferences** in the Preferences window. Strands you already made do not change when you overwrite or delete a preset.

**Use.** Pick one on the Draw page and draw, or put it on curves you already have with **Apply Strand Preset**, on the
modifier's sheet, or on the Profile page when no modifier's sheet is shown. It works on all selected curves in one undo step:

- a curve without a modifier gets one, with the width **Auto Radius** gives;
- a strand keeps its width, and takes everything else from the preset;
- its Extras are replaced only when the preset has some. Otherwise they stay as they are;
- its Strand Curve stays, and so does its own Loop Step when the preset has none;
- the curve does not move. On a curve drawn close to the head, a thick preset can reach into it.

**Rotation is relative to the head.** A preset remembers how the profile is turned from the surface of the head, not from
the curve. The same preset therefore lies flat on the top, on the sides and at the back. The turn is worked out when you
draw or apply. After you move the root of a strand far, it can stand at an angle: apply the preset again and it is
realigned. **Paste Modifier** works as before and copies the rotation as it is.

### Bend Angle

**Bend Angle** (fork.40) sits directly below **Loop Step** on the Profile modifier sheet (0° to 90°). It adds loops
automatically where the strand bends sharply, aiming for roughly that angle of centre-line turn between neighbouring
loops while leaving gentler stretches close to **Loop Step**. The live preview and **Convert to Curves & Walls**
share the same plan, so the preview shows the exact loop count, wall faces, winding and Disc Guide hits that Convert
produces.

- **Default and existing projects.** Bend Angle defaults to **15°**, including on Profile modifiers saved in older
  versions (which have no stored value). Set **Bend Angle** to **0°** to turn it off and restore the previous
  behaviour. Already converted meshes, and locks converted in older versions, are unchanged.
- **Budget and fallback.** Convert reserves required sections first, then adds sections along tight bends until
  the total reaches 160. Required sections alone can exceed 160. Each lock has a 385-loop cap.
  When a lock cannot fit mandatory loop spacing within that budget
  (for example, very fine steps on long curled strands), it falls back to the off (**0°**) result.
- **Where it applies.** Bend Angle applies only to Profile strands (including closed curves). It does **not** apply
  to wall-built locks, Crowns or Patch walls. After **Convert to Curves & Walls**, it also stops applying to the
  whole lock if the lock shares a welded segment (two or more consecutive anchors) with another lock, if a wall is
  deleted so the tube opens, or if **Even Loops** or a **Proxy Shell** covers even part of the lock (a Relax-only
  **Even Loops** item still allows Bend Angle). There is no post-Convert Bend Angle slider; edits on converted edges
  (Unweld, Detach, Split, Join with matching angles, Duplicate and **Apply Symmetry**) carry the angle and section
  markers along.
- **Density and Guides.** With a **Guide**, higher **Priority** weakens the curvature effect (not strictly
  proportionally). With **Density**, values above 1 use whichever spacing is denser, and values below 1 coarsen the
  loops together.

### Strand Curve

A **Strand Curve** (fork.36) is a sub-curve that follows the centre line of a Profile modifier's lock. The main
(source) curve stays untouched while the sub-curve adjusts the lock's shape after **Curls** and **Noise**,
section by section.

![A Profile modifier's strand curve: the teal line and its square anchors](img/strand-curve.png)

**Make it.** Select a Profile modifier (or its curve) and open the **Strand Curve** block on the modifier sheet,
below the Extra list and above **Convert to Curves & Walls**. Click **Add Strand Curve**. The starting number of
anchors follows the **Curls** turns and **Noise** (4 to 32). You can resample the count between 2 and 48 with
**Anchors** on the sheet.

**Show it.** The strand curve appears in **Select** and in the [Brush](#brush) (fork.39), and is picked and edited
in **Select**. Selecting the Profile modifier, one of its Extras, its source curve or an anchor of that curve draws the
strand curve as a teal line with square anchors.

Dragging a single strand anchor to the right reshapes the stretch between its neighbours:

![Before](img/strand-before.png)

![After dragging one anchor](img/strand-after.png)

**Edit it.** While the strand curve is shown in **Select**:

- **Click** a square anchor to select it (**Shift+click** adds, **Ctrl+click** toggles), **drag** it to move it, or
  **box-select** several anchors.
- **G**, **R** and **S** move, rotate and scale the selected strand anchors, with axis locks (**X / Y / Z**), typed
  values and the **gizmo**.
- **A** selects all anchors of the strand curve; pressing **A** again moves on to the main anchors.
- **Numpad .** frames the selected strand anchors.
- **RMB on the line** inserts an anchor there, up to 48 anchors in total. If the click is too close to an existing
  anchor, a notice appears and nothing is added.
- **X** or **Delete** removes the selected strand anchors. A tip anchor is not removed: it returns to 0 instead.

If **Use the Adjustments** is turned off, strand anchors cannot be moved and a notice explains why.

![The Strand Curve block on the modifier sheet](img/strand-sheet.png)

**Sheet.** Once a strand curve exists, the **Strand Curve** block on the modifier sheet shows **Anchors** (resamples
the sub-curve to 2–48 anchors), **Use the Adjustments** (turn off to see the lock without the adjustments), the
count of selected strand anchors, **Reset Selected**, **Reset All** and **Remove Strand Curve**.

**Rules.**

- An adjustment reaches as far as the neighbour anchors on each side while those are unmoved. Once a neighbour
  has an adjustment of its own, the change can reach one anchor further, much smaller.
- The root anchor does not move. On a closed curve, the end anchor sits on the seam and does not move either.
- Adjustments stay in place when you cut, join, reverse or extend the main curve.
- **Convert to Curves & Walls** uses the adjusted shape.
- **Apply Symmetry** gives the mirrored copy a mirrored strand curve as well.

**Limits.**

- The [Brush](#brush) moves strand anchors only with **Brush** set to **Anchors**: inflate and shrink leave them
  alone (fork.39). Its Mirror warnings (the orange X and the magenta marks) are for main anchors only.
- When the Brush moves main anchors and strand anchors together, each step reads the moved locks' frames again: about
  1 to 1.5 ms per lock without Extras and about 2.5 to 3.5 ms per lock with Curls, measured on the steps after the
  first (the press itself costs more), in Blender 5.3.0 on the test PC. A circle over twenty locks with Curls costs
  some 50 to 70 ms a step; use a smaller circle, or **Selected Anchors**, to keep it light.
- **Shift+D** cannot duplicate strand anchors and shows a notice instead.
- While a strand curve is shown, **RMB** on its line adds a strand anchor. On a lock without **Curls** or **Noise**
  the line lies on the main curve: to insert a main anchor there, deselect first (**Alt+A**).
- **Alt+S** and **Ctrl+T** (thickness and tilt per anchor) act on the main curve's anchors.
- Changing the turns of **Curls** can place an existing adjustment on another coil; the sheet shows the same notice.
- The root keeps its direction. A large sideways move of a strand anchor near the root can pinch the lock there,
  more so when the strand anchors are close together: use a smaller move, or an anchor further from the root.
- The lock follows the strand curve ring by ring. With many strand anchors (about 24 or more), one anchor moved far
  between unmoved neighbours is followed coarsely; moving its neighbours a little as well gives a smoother lock.
  Extras that add rings (Noise, Curls) make it finer.
- **Convert to Curves & Walls** reserves sections for the main anchors and the adjusted stretches of the strand
  curve. Convert merges nearby required sections only when their profile rings match. At a sharp fold, two
  sections can sit almost at the same point along the curve and still face different directions.

### Profile editor

Open it with the **Edit Profile** icon on the Profile page, or **Edit Profiles** on the sheet of a Profile modifier. It
draws one frame over the viewport for the page's profile, or three (Start, Middle, End) for a modifier.

#### Window

The editor fits the space between the toolbar and sidebar in the view where you open it. It starts near
the bottom. Both the single profile and the three profiles share these window settings (fork.31).

- Use **Ctrl+Wheel** over a frame, the gap between frames or the top row to resize the frames.
  Without **Ctrl**, the wheel always controls the view. **Ctrl+Wheel** does too outside the editor or during a
  drag or transform.
- Drag **Move** at the upper right. Release to keep the position, or press **Esc** or **RMB** to return
  to the previous position. **Enter** keeps the position and closes the editor.
- Press **Home** between edits to restore automatic size and placement. Blender remembers your relative
  size and position in the add-on preferences. Window changes leave the undo and redo history intact.
- Click **×** or press **Enter** to close the idle editor in either mode. **Esc** exits from Select.
  Clicking elsewhere keeps the editor open. Close it before using the sidebar or another editor.

#### Select

- Click a point to select it. It turns orange and gets a white ring. **Shift+click** adds or removes a point.
  Click empty space in a frame to clear the selection. A click outside the frames keeps the selection.
- Drag from empty space to **box-select** points across any number of frames (fork.29). Hold **Shift** when
  you start to add points or **Ctrl** to subtract them. You can start outside the frames, including in a gap
  or above a frame away from the buttons. **Esc** or **RMB** restores the previous selection.
- Drag a selected point to move the selection in its frame. **Shift** snaps to a 0.05 grid. In a modifier,
  neighbouring points stick together within 8 frame pixels. **Ctrl+drag** pulls the point you press away from
  its glued neighbours even when all of them are selected. Other selected points in the same frame move along.
- Double-click a point to delete it. In both Select and Brush, **X** or **Delete** removes the selected points
  or, with none selected, the point under the pointer. Right-click near an edge to add and select a point.
  A modifier adds or removes the matching point in all three frames. Each profile keeps at least three points.

#### Move, Rotate, Scale (fork.29)

Press **G** to move the selection by the same amount across frames. **R** rotates and **S** scales around
the selection's centre in each frame. Glued neighbours count as one point. Select at least two separate
points in one frame to rotate or scale. The centre closest to the pointer when you press the key controls
the angle or distance. The whole selection stops together at the bounds.

- **X** or **Y** limits a move or scale to that axis. Press it again to release the axis or the other key to switch.
- Hold **Shift** for one-tenth speed. **Ctrl** snaps moves to 0.05, rotations to 5° and scale factors to 0.1.
- Type a distance, angle in degrees or scale factor. A move without an axis uses X for typed distances.
  **Minus** toggles the sign and **Backspace** removes a character. The header shows the applied value
  and your input in brackets, so you can see when the selection reached a bound.
- **LMB** anywhere or **Enter** confirms and keeps the editor open. **RMB** or **Esc** cancels.

#### Brush (fork.29)

Press **M** to switch between Select and Brush. Start in a frame or just outside it. From outside, the brush
uses the nearest frame the circle touches. It stays with that frame for the whole stroke and leaves the
selection alone. The inner circle marks full strength. The effect fades towards the outer circle.
The circle dims when it reaches no frame. You can still adjust the radius and hardness there.

- **LMB drag** moves points according to their distance from the pointer at the press.
- **Shift+Alt + LMB drag** smooths points under the moving circle towards the midpoint of their neighbours.
  Glued neighbours move together. Only a point drag in Select snaps to a nearby neighbour.
- Drag up or down with **Ctrl+LMB** to change radius or **Shift+LMB** to change hardness. **[** and **]**
  shrink and grow the radius. The editor remembers its own settings until Blender closes.
- Release to keep the stroke or adjustment. **Esc** or **RMB** cancels it. **G**, **R** and **S** still
  transform the selection between strokes.

In both modes, **Ctrl+Z** and **Ctrl+Shift+Z** undo and redo edits with their selections. Each changed
transform or stroke takes one step. Selecting points takes none.

**Esc** cancels a box selection, transform, brush stroke or change to radius or hardness. During a point
drag, **Esc** closes the editor and keeps the move. When idle, **Esc** returns from Brush to Select or
closes the editor from Select.

Switching to another window ends a window move, point drag, box selection, brush stroke or change to radius or hardness
as if you had released the mouse button. **G**, **R** and **S** continue. If something else changes
the points you're moving, the editor keeps that change and drops your move. Resizing the viewport during
an edit cancels the unfinished edit. If the modifier disappears or the view becomes too small to show
the editor, click either mouse button to exit.

### Extras and the weight brush

On the Extra page, the **+** icons add **Mask**, **Thickness**, **Twist**, **Noise** or **Curls** to the selected
modifier. The list below works like Blender's modifier stack: click a row to make that Extra active, use the eye to
switch it off, the X to delete it (**Delete Extra**). The **+** icons are **Add Extra**.

Under **Curls > Shape**, **Thickness** scales the lock inside the spiral. **Twist the Profile** sets how much the
cross-section turns with each coil (0% keeps its direction, 100% follows every turn). **Twist Start** sets where
turning begins (0% at the root). **Rotation in Spiral** offsets the angle along the lock without moving the spiral.
A **Mask** that weakens the Curls also weakens **Rotation in Spiral**.

The sheet of a Mask has **Affects Only**, a list of the Extras the mask works on: **Add to the List** adds one, the X
beside a name takes it out, and an empty list means all of them. **Clear** sets the whole mask to 0, **Fill** to 100%,
and **Invert** turns every weight to 100% minus itself.

The brush button paints the active Extra (Mask, Thickness or Twist). With it on, the page shows **Mode**, the strength,
**Radius** and **Hardness**. LMB paints, **Shift** smooths, and **Ctrl** / **Ctrl+Alt** erase or invert depending on
the Extra (see [Shortcuts](shortcuts.md)). The radius and hardness keys are the Brush's (see [Brush](#brush)), Ctrl+Shift
/ Shift+Alt + left drag included. The paint shows on the live mesh in Solid view. If you start in Material Preview,
the weight brush switches that view to **Solid** with **Color** set to **Attribute**. When you finish, it restores
each setting you left unchanged. Saving while painting stores your view settings and lets you continue painting.

The brush stays on until you press **Esc**, click its button again, or change the page, tab or sub-tool.

### Topology page

Click **Check Topology** here or in **Sidebar (N) > HairMesh > Topology Check** with Live Preview on.
The check reads visible Live meshes. Open edges are counted separately so an intentional opening can stay open.
Each color marks a different check.

- **Seam gap** (red) compares boundaries within a group. It checks walls that share a curve, wall ends with
  the same pair of anchors, a patch side along a wall, and two patch sides covering the same curve run.
- **Winding** (orange) flags neighboring faces that traverse their shared edge in the same direction.
- **Bad join** (pink) flags abnormal connections such as three faces sharing an edge.
- **Distorted quad** (yellow) flags a longest-to-shortest edge ratio over 40, a corner of about 3 degrees
  or less, a fold or a concave corner.
- **Possible overlap** (purple) flags coincident faces and partial overlaps between simple convex faces
  in the same plane. Intersections between faces in different planes are outside this check.
- **Mirror mismatch** (cyan) checks reflected face positions for walls, patches and tubes that Live Preview
  duplicates by symmetry.

Use the arrows to browse results. **Show Overlays** draws the current page of up to eight issues.
Click an issue to frame it and select its HairMesh items and source curves. Undo restores the selection.
Use **X** to clear the report. Run the check again after editing, changing visibility, undoing or reopening a file.

Pick **Cap**, **Fill**, **Density**, **Even** or **Shell**, set the values for the new item and click **Add Cap**, **Add Fill
Holes**, **Add Density**, **Add Even Loops** or **Add Proxy Shell** (the button names the group it adds to). The sheet of each item:

- **Cap**: **Fill** (**Quads**, **Collapse to a Point** or **Fewest Triangles**), **Start (Root)**, **End (If Open)**,
  **Size**, **Segments** and **Roundness**;
- **Fill Holes**: **Also Between Open Curves**, **Bulge**, and **Convert to Walls**, which turns the previewed walls
  into real ones;
- **Density**: the **Density** value, the **Density Brush** and **Clear Mask**;
- **Even Loops**: the **Strength**, the **Even Loops Brush** and **Clear Mask**;
- **Proxy Shell**: **Equal Spacing**, **Edge Falloff**, the **Shell Brush**, **Convert to Shell** and **Clear Mask**;
  once converted, **Back to Painting**. A group can hold several shells, one per stretch: select one in the HairMesh
  Outliner (O) to see its settings on the Shell page.

### Density brush and Even Loops brush

On the Topology page, a Density item has its own **Density Brush**: LMB adds density, **Ctrl** erases, **Shift**
smooths. The loops are rebuilt when you release. **Clear Mask** removes the painted mask; the Density does nothing
until it is painted again.

An Even Loops item has the **Even Loops Brush**, with the same keys: where it is painted, the loops of the group's
locks are spaced evenly along every curve and run parallel to each other. The painted mask shows on the curves, dark
teal (weak) to light green (full).

### Relax Brush

In **Modifiers > Topology > Even**, enable **Relax (Pin Boundaries)** before clicking **Add Relax**.
To reuse a painted mask, select the group's existing Even Loops item and enable the same option on its sheet.
Both modes use one modifier per group. Switching modes preserves the mask and the sheet's Strength.

Use **Relax Brush** to paint along the source curves. **Ctrl** erases and **Shift** smooths the mask.
Release the mouse to rebuild the wall and record one undo step. The brush redistributes interior loop
positions while keeping all four wall boundaries and the division count fixed. A wall with no interior
vertices stays unchanged. Press **Esc** during a Relax stroke to discard that stroke and leave the brush.
Earlier strokes remain. With mixed Even Loops and Relax targets, cancellation covers both in that stroke.

### Shell brush

A Proxy Shell item has the **Shell Brush**: LMB paints the walls of the stretch the shell covers, **Ctrl** erases,
**Shift** + drag draws a lasso and paints every wall inside it when you release, **Shift + Ctrl + Alt** + drag erases
inside the lasso (Shift + Ctrl + drag alone changes the radius, as in 3ds Max). **Paint Through (Hidden Walls Too)**
paints the walls hidden from the view as well. The painted stretch shows in magenta. **Convert to Shell** (it needs a mask of 50% or more) makes the shell: the lock takes its loops from
a simple tube pulled over that stretch, shown as a cyan stocking. **Back to Painting** turns it back into its mask.

## The HairMesh Menu (D)

![The HairMesh Menu on the Selection tab, two curves selected](img/menu.png)
<!-- claims menu: selected_curves=2 subtool=SELECT -->

Press **D**. The top row has the sub-tools, the HairMesh Outliner, and **Undo** / **Redo** (Ctrl+Z does not reach
Blender while a pop-up is open). The tabs on the left:

- **Selection:** the page of the active sub-tool (Draw, Scissors, Guides, Crown, Brush, Edges) and the sheet of what
  is selected: anchors, curves, a wall, a group, a guide, a crown, a mesh. With nothing selected: **New Group**.
- **Modifiers:** Profile, Extra and Topology.
- **Conversion:** the ticked groups, the sliders, **Convert**, **Confirm**, **Cancel**, **Live**, **Baked**.
- **Viewport:** **Live Preview** (with **Rebuild Live Preview** beside it: it rebuilds the walls' preview now),
  **Live Shader**, **One Smoothing Group**, **Drag on Head**, **[Handles Follow](#handles-follow)**,
  **X-Ray**, **Anchors** and **Curves** (an eye and an opacity each: hidden, none is drawn or
  clicked, the selected ones neither), **Isolate**, **Group**, **With Head** and **Solo**, and **Guide Opacity**.
- **Project:** the project's file, **Set Head**, **Save** / **Save As...**, **Import...**, **New...**, **Migrate Hair
  from .hairmesh...**.

**Viewport Wireframe** (fork.38): turning the 3D View overlay **Wireframe** off (the header's Overlays, or the **`**
key of Max PolyTools) hides **Anchors** and **Curves** and the wire of the live and pending preview meshes; turning it
on shows them again. Previews made while it is off have no wire. **Sync with Viewport Wireframe** in the add-on's
Preferences turns this off. Blender starts with the overlay's Wireframe off, so nothing is hidden until you turn it on
and then off. Turning it on shows Anchors and Curves again, even ones you hid in Display yourself. While it is off,
Live Shader's **Wireframe** checkbox has no effect.

**Live Shader** (fork.27) lets you model hair with the body's EEVEE shading. In **Viewport > Shader From**,
pick a mesh in the scene, then click **Live Shader**. The current 3D View switches to Material Preview.
All Live groups use copies of the first node material and the Geometry Nodes modifiers, including the outline.
Group colors are hidden until you turn Live Shader off. **Hair Color** changes the copy when the shader exposes
an unlinked Base Color or Color input. Turning Live Shader off and back on keeps your hair color for the same
source. If you turn it on with a different source, the hair starts with that mesh's color.
**Wireframe** shows the edges. **Update From Source** refreshes the copies and keeps the hair color.
Removing the source leaves the preview working. Pick another mesh to update it.
Converted meshes keep their own materials. A shell outline modifier doubles the geometry Blender evaluates for
each group, so dragging can take longer. Turn on **One Smoothing Group** too for smoother toon shading borders.
Undoing the switch to Live Shader leaves the 3D View in Material Preview.
Turning Live Shader off restores the previous view if you stayed in Material Preview. After reopening the file,
turning it off leaves the view in Material Preview. Checked only in Blender 5.3.0.

**One Smoothing Group** (fork.26) is the same checkbox in **Viewport** and **Conversion**. It is off by default
for flat shading. Turn it on to smooth every face and clear sharp edges, like assigning smoothing group 1 in
3ds Max. The change applies immediately to Live meshes and to both pending and confirmed Convert meshes.
Turning it off makes every face flat again. Walls that share no vertices keep a visible border. The switch does not join vertices or change the geometry.

The **?** below the tabs shows the How To of the current sub-tool or page; click it for the full text.

Settings are grouped in blocks you can open and close. A dimmed control explains why in its tooltip, or in the **i** at
the right of its block's title.

The same menu is in **Object > HairMesh** as a plain list, and many sheets are in the **HairMesh** tab of the sidebar
(N).

### The Conversion tab

For the order of work, see [Workflow](workflow.md#conversion). What each control is:

- **Tick Top Groups** ticks only the top groups: one mesh per tree, the sub-groups merged into it. **Tick Every
  Group** ticks every group: one mesh each. **Uncheck All** ticks none, and the sliders then edit the project defaults.
  **Expand / Collapse All** opens every group of the list, or closes them all when they are all open.
- Each row has a tick and an **Only This Group** button, which ticks that group alone.
- **Loop Step** is the distance between neighboring loops. The icon beside it, **Loop Step from Object Height**, takes
  the height of the active Blender object as the loop step.
- **Loop Direction** sets the direction of the loops: 0 is horizontal (aligned across locks), 1 is perpendicular to
  the lock. Steep parts stay aligned across locks either way.
- **Detail Proxy** is a checkbox, on by default. Where a lock has detail on it (a dent, a groove, curves forking inside
  it), the loops are placed as on the simple tube around the detail and carried over to the detailed curves, so they no
  longer run in chevrons along it. Untick it to get the loops of older versions. It is also in a group's sheet.
- **Merge Shared Trunks** is a checkbox. Where locks run along welded curves (a common trunk), it welds their
  coincident vertices and removes the double walls. *(Fork, 1.2.0+fork.17.)* The live preview follows it too, before
  any Convert: where two locks meet along curves welded only at their anchors and a thin gap opens between them, the
  facing edge vertices of the two locks are moved together so the gap closes (only the positions change; the faces,
  clicks and selection stay as they were, and the mirrored half of a group with Symmetry follows). Moves that would
  fold or sharply turn a face, or lay it over the other lock's face, are skipped, so locks that already overlap stay as
  they were. A gap that stays open is wider than the merge distance (raise **Merge Distance** or **Pick** it on the
  gap) or has no vertex facing another across it (Convert, which also fills holes, may still close it). Untick it and
  the preview shows the walls as before.
- **Merge Distance** is how far apart the vertices of such locks may lie to be welded into one. Convert and the live
  preview read it only with Merge Shared Trunks on; when nothing reads it now, the field is dimmed and its tooltip says why. **Auto** sets it back to a quarter of the loop step.
  **Pick** starts a circle at the cursor in the 3D View: click to set the distance to the circle's diameter, measured
  where it is. Ctrl+wheel and Ctrl + right drag change the circle's size; **Esc** or the right button cancels.
- **Match Project** (in a group's sheet, beside its Loop Step) recalculates that group, and the groups inside it, with
  the project's loop step. It is dimmed when they already have it.

### Sheets of the Selection tab

The Selection tab shows a sheet for the last selected item, in blocks you can open and close:

- **Anchors:** the count, **Delete Anchors**, **Delete Anchors, Keep Shape**, **Shape** (**Smoothness**, and
  Recalculate Handles as an icon), **Weld / Split / Curves** (see [below](#weld--split--curves)), **Flat Lock at the
  Anchor** for the anchors of a flat lock, and **Transform**.
- **A curve:** its name and group, **Move to Group** and **Delete Curve**, **Shape** (**Roundness**, **Smoothing**,
  **Even Out Anchors**, **Reverse Direction**, **Optimize Anchors**, **Recalculate All Anchors**, and **Merge
  Coincident Anchors** with two or more curves), **Walls** (the wall items of the Walls / Lock menu, **Unite Locks**,
  and a "Drives:" line naming the walls these curves drive), and **Transform**. A curve with a Profile modifier has a
  button to its sheet, **Its Modifier**. The sheet of a flat lock also has the [Flat Lock](#flat-lock-and-volume-branch)
  block.
- **A wall:** its name, its group and the curves it joins, **Move to Group**, **Delete Wall**, **Unite Locks** when
  the selection has locks that run into each other, and **Shape**: **Bulge**, **Width Segments**, **Segment Offset**,
  **Spread from Center**, **Bulge Fade (Tip)** *(Fork, 1.2.0+fork.15: share of the lock length from the free tip over
  which the bulge fades to 0; 0 = no fade, positive values below 0.02 act like 0.02. The tip is the end at the two
  curves' last anchors — Reverse Direction changes it, opposite curves follow the lock's reference direction, and a
  crown-rooted wall fades opposite the root. Multiplies with Root and Junction fades, applies to the Second Surface, is
  copied by Segments to Curves and kept by Unite Locks, and is dimmed when Width Segments is 0 without a Second Surface
  or when Bulge is 0)*, **Tip Fade Offset** *(Fork, 1.2.0+fork.22: share of the lock length kept flat from the free
  tip before the bulge fades in. At 0 the fade starts at the tip. At 1 the whole lock stays flat; with offset plus tip fade above 1 the root end
  does not reach the full bulge either. Thicken, Segments to Curves and Unite Locks keep it. The slider dims
  when Bulge Fade (Tip) is 0 or cannot shape the wall)*, **Bulge to the Other Side**, **Clean Topology**, **Second Surface** and,
  with width segments, **Segments to Curves**. See [Workflow](workflow.md#walls).
  *(Fork, 1.2.0+fork.2:)* with several walls selected the sheet shows the last selected wall, under a line "N walls
  selected: Width Segments, Bulge, Offset, Spread and the tip fade apply to all". **Width Segments**, **Bulge**, **Segment Offset**,
  **Spread from Center**, **Bulge Fade (Tip)** and **Tip Fade Offset** then set all of them at once (one undo step). If their values differ
  the line says so, and the next change sets every wall to the new value. The same holds for the pie's Bulge and Width
  Segments. The Second Surface checkbox and sliders, **Bulge Fade (Root)**, **Bulge Fade (Junction)** and Bulge to the
  Other Side still act on the last wall only.
- **A group:** see below.

#### Wall presets

Select a wall and click **Save Wall Preset** on its sheet. Enter a name such as Bangs, Sides or Back.
With several walls selected, the last selected wall supplies the settings. Enable **Overwrite Existing**
only when you want to replace a preset with the same name. Presets belong to the current scene and
are saved in its .blend file.

Select the destination walls, open **Apply Wall Preset** and click a name. One undo step covers all
changed walls. A preset includes width segments, offset, spread, bulge, direction, root and tip fades, tip fade offset,
Clean Topology and the Second Surface switch and settings. Junction fade transfers only between two
junction walls. *(Fork, 1.2.0+fork.22:)* presets saved before fork.22 leave the wall's Tip Fade Offset unchanged. Each wall keeps its own curves, group and wall type.

#### Group sheet

- The name, the color swatch, **Clear Color** (it only shows while the group has a color of its own) and the eye.
  A color covered by a group above says "Color from <group>" beside a dimmed swatch. The color shows on the group's
  curves and on its live walls (gray mixed half and half with it), unless you put your own material in a live wall's
  first slot: that material stays. On the converted meshes it is the object color:
  set **Viewport Shading > Color** to **Object** to see it. Their materials stay yours, and so does an object color
  you give them.
- **New Sub-group**, **Rename...**, **Delete**.
- The group the item lives in, and **Move to Group**: it lists the root level and every group, and clicking one runs
  Move Selection to Group. At its top are **Parent to Last Selected Group (P)** and **Unparent to Root (Shift+P)**,
  dimmed when the selection does not fit.
- **Detach** (Detach from Neighboring Groups) gives the curves of this group that are welded to curves of other groups
  anchors of their own there. Welds inside the group stay. It is dimmed when there is nothing to detach.
- **Separate X Junctions (N)** cuts the locks of the group across at every X junction that has walls across it, where
  curves cross or welded strands swap partners. The walls above and below become separate locks, their loops built
  independently, joined only at the cut. The curves stay whole; the new walls run on edge curves that follow them. N is
  how many such junctions there are. The button only shows when there is one.
- **Recalculate Glued Locks (N)** shows when two or more locks of the group are welded to each other. Curves that wander
  off a shared stretch and come back are welded onto it, then every pair of facing walls is replaced from the fork, as
  with Unite Locks.
- **Display**: **Curves** (Auto, Show or Hide) and **Free Curves**.
- **Conversion — This Group Only**: **Convert This Group** (a group converted with a group above shows **Converted with
  a Group Above**, dimmed), **Loop Step** with **Match Project**, the sliders, **Detail Proxy**, **Merge Shared Trunks**
  and **Container**. These edit this group alone.
- **Symmetry** (closed by default): the checkbox in the header, **Axis** (X, Y or Z) and **Apply Symmetry**. The
  mirrored half shows live while you edit, and goes into the mesh on Convert. A group converted inside a group above
  it (for example after **Tick Top Groups**) goes into that group's mesh, which is mirrored by that group's Symmetry;
  the **i** of the block says so. **Apply Symmetry** makes it real,
  editable curves and walls now, in a group named "<group> mirror" right after this one, and turns the Symmetry off. It
  is dimmed while the Symmetry is off. Put the anchors that must meet their mirror on the plane first, with **Snap to
  Mirror Plane**.
  **Weld Seam** (fork.12, on by default) joins the two halves on the plane without Apply Symmetry, in the live preview
  and in the converted mesh: each vertex within **Weld Distance** of the plane (0 = automatic, a tenth of the loop
  step) goes onto the plane and is shared with its mirror image. Off: the mirrored half is a separate piece.

#### Flat Lock and Volume Branch

The curve sheet of a flat lock has a block named **Flat Lock**, or **Volume Branch (N Anchors)** for a branch. To make
one, use the Lock mode of [Draw](#lock-mode).

- **Profile Smoothing** and **Tip**.
- On a flat lock (not a branch), three sections for the ribbon. **Extrude** pushes the ribbon out (orange), **Offset**
  moves the extruded edges in (orange) or out (blue), and **Glue** closes the top face of the extrusion (green; at 100%
  its two edges become one, a Y profile). Each has a **Brush** button and **Clear**, which removes what you painted.
  The paint shows as color on the ribbon. **Depth**, **Invert** and **Fade to Tip** shape the extrusion. Offset has its
  own **Fade to Tip**. While a brush runs, its **Strength** (**Intensity** for Offset) shows. They are dimmed until
  Extrude is painted; the **i** says why.
- **Convert to Curves & Walls** turns the lock into curves along the edges of the ribbon (and of its extrusion) and
  walls between them, and deletes the middle curve. **Plain Curve** drops the lock and keeps its curve as an ordinary
  curve. Both are also in **Walls / Lock** with a flat lock selected. **Convert** takes the lock as it is
  ([Strands](workflow.md#strands)).

The anchor sheet of a flat lock has **Flat Lock at the Anchor**: **Width** (the whole width of the ribbon there) and
**Rotation**. At the root of a lock started from anchors both are dimmed, because its shape follows those anchors.

## The Shift+RMB pie

Press **Shift+RMB** for a pie that matches the selection. The HairMesh Menu is always at the top right. With something
selected, Delete is at the bottom, and the Gizmo menu is at the bottom right when the selection can move.

- **Anchors:** Delete Anchors, Delete Anchors, Keep Shape, Recalculate Handles, Duplicate, Smoothness, and **Weld /
  Split / Curves**.
- **Curves:** Reverse Direction, Optimize Anchors, Delete, Roundness / Smoothing / Even Out, Move to Group, and **Walls
  / Lock**.
- **A wall:** select its curves, Delete Wall, Bulge, Width Segments, Flip, Clean, and **Walls / Lock**.
- **A group:** New Sub-group, Rename Group..., Delete Group, Visible and Curves mode, Move to Group, Conversion.
- **A converted mesh:** Confirm / Cancel (while pending) or Live / Baked, Delete Mesh, Convert, Select Source Group.
- **A guide, a disc, a crown, a modifier, a Cap / Fill / Density:** their own actions and values.
- **Nothing selected:** New Group, Convert, Live Preview, the Live / Baked switch, Drag on Head, Save .hairmesh, and
  the HairMesh Outliner. While a conversion is pending, Cancel and Confirm take the place of Live Preview and the
  switch. Without a project: Import .hairmesh and New Project.

Items that do not apply leave their direction empty. Selections that a click cannot give at once (the curves of a wall,
the curves a guide crosses, the parts of a crown, the disc of a ring) are in this pie.

### Weld / Split / Curves

The south-west item of the anchor pie. The **Weld / Split / Curves** block of the anchor sheet has the same actions
with shorter names. An item that does not apply is left out of the pie; in the sheet it is dimmed, and its tooltip says
why.

- **Create Curve Between the Anchors**: with exactly two anchors selected. The
  new curve is welded to both, and shares the trunks of the curves it joins.
- **Create Curve Through the Anchors (N)**: with two or more. A free curve through them in the
  order you picked them, welded to nothing.
- **Select Lock Curves (N)** (the pie only): selects every curve of the lock the anchors belong to. It is left out
  when it would select nothing new.
- **Extrude Curve**: the same as **E**. Dimmed where no selected anchor can grow (a middle anchor, a welded end); the
  tooltip says why.
- **Snap to Mirror Plane**: puts the selected anchors exactly on the symmetry plane, so Apply Symmetry keeps them
  shared between both halves. Only the coordinate along the axis changes. The plane is the one of the Symmetry of the
  anchor's group (or of a group above it); with no Symmetry, the head center's X. It is dimmed when every selected
  anchor already lies on the plane. In **Transform**, the button reads **Snap to Plane**.
- **Separate Zones at This X**: only when the last selected anchor is an X junction with walls across it. The walls
  above and below become separate locks, joined only at the cut. The curves stay whole, and the new walls run on edge
  curves that follow them.
- **Optimize Selected Anchors**: removes selected anchors one by one while the curves keep their shape. The ends,
  junctions and attached anchors stay.
- **Split Curve at the Anchor**: splits every curve that runs through the last selected
  anchor in two there. It shows only where a curve runs through the anchor, not ends there.
- **Unweld from**: a submenu with the curves that share the last selected anchor. Choosing one gives that curve an
  anchor of its own there (**Unweld Anchor**); the other curves stay welded to each other. **Ctrl+click** on a welded
  anchor of a selected curve does the same.
- **Rotate Junction**: for a junction with three or more directions. Pick the curve that passes smoothly through it;
  the others leave along its tangent. **Automatic** goes back to the automatic tangents.
  Choose **Junction Preview** to start at the current setting and scroll the wheel over the 3D View to try
  each distinct pair and Automatic. Cyan marks the smooth pair, orange the other branches. Automatic shows
  all branches in orange. The live mesh follows each choice. Click or press Enter to keep it in one undo
  step. Press Esc or right-click to cancel. The original menu choices still apply immediately.
  Preview only highlights open curves that use the junction tangent. It needs two eligible directions.
  If a previous choice includes a closed direction, preview starts at Automatic. Cancel restores that choice.
- **Detach from the Connector**: for an anchor attached to a crown connector.
- **Zip the Curves**: only when two or more curves run through the last selected anchor on one side of it. Pick
  **Above the Anchor** or **Below the Anchor** (with how many curves; a side with fewer than two is dimmed), then
  **The Averaged Position** or one of the curves. On that side every curve then runs through the same anchors out to
  one shared end: the averaged line, with as many anchors as the curve with the most, or the chosen curve's own run.
  A curve that branched off a zipped run moves its branch onto the nearest anchor of the trunk. In the block, the
  button reads **Zip**.
- **Detect Fill Outline Here**, at the end after a line (see below). When **Zip the Curves** applies, it takes this
  place.

### Walls / Lock

The south-west item of the curve and wall pies. The **Walls** block of the curve sheet has the wall-making items. The
menu follows the selection:

- With two or more curves: **Create Wall** (two curves) or **Walls Between N Curves (Open)**; **Wall Between Exactly
  These Two Curves** when the curves have trunks; **Volume Lock from N Curves (Closed)** (three or more);
  **Fill the Hole Between These Curves** (**Fill Hole** in the rows of the HairMesh Menu); **Patch (Quad Grid)**
  *(Fork, 1.2.0+fork.16: see [Patch (Quad Grid)](#patch-quad-grid) below)*; **Create Average Curve** (two curves); **Merge Anchors at Identical Places**.
  Two curves joined in an X start with **Create Walls Around the X** (a wall per zone, the curves stay whole) and **One
  Wall Through the X**.
- **Guide Line (Drag Across the Curves)** switches to the Guides sub-tool in its Line mode, with the curves still
  selected.
- **Unite Locks (Y / X Junction)** when the selection has two locks that run into each other.
- The walls the selected curves drive, one button each, named after the wall (**Select Wall**).
- **Select Lock Curves (N)**.
- With a flat lock selected: **Convert to Curves & Walls** and **Plain Curve**.
- With a wall selected: its name and its two curves, then **Select** and the curve's name for each curve, and **Select
  Both Curves** (these run Select Wall Curves), **Segments to Curves** when the wall has width segments, **Delete
  Wall**, **Select Lock Curves** and **Unite Locks**.

### Patch (Quad Grid)

*(Fork, 1.2.0+fork.16.)* A Patch fills a region bounded by 3 or 4 sides of curves, welded at the corners (for example
the hairline on top, a curve down to the ear and a left edge), with a grid of quads. It has its own **Rows**,
**Columns**, **Bulge**, **Flip** and **Match Walls**, is saved with the project, follows its curves when you edit them, and goes into
its group's mesh at Convert.

**Making one.** Select the curves around the region and choose **Patch (Quad Grid)** in the Walls / Lock menu or the
Walls block of the curve sheet. The Patch tool starts with default counts (from the side lengths and the project's
loop step); the header shows the sides, rows × columns and the bulge, and the status bar the keys:

| Key | Action |
|---|---|
| Wheel | Columns + / − (a 3-sided patch: by 2) |
| Shift+Wheel | Rows + / − |
| Ctrl+Wheel | Bulge ± 0.05 (−1 to 1) |
| F | Flip (the faces and the bulge the other way) |
| LMB on an anchor of the loop | Add or remove a corner |
| Enter / Space / RMB | Confirm: the whole creation or edit is one undo step (an edit that changed nothing leaves none); the selection stays as it was, with the patch added |
| Esc | Cancel: a new patch is removed, an edited one gets its old values back; no undo step is left |

The middle mouse, the trackpad and the numpad keep navigating the view while the tool runs; as the wheel sets the
columns, zoom with Ctrl + middle-mouse drag or numpad + / −. Every other key and click over the viewport is ignored
until you confirm or cancel (the sheet's fields too: they say to finish the tool first).

**Corners.** The loop anchors show as small dots and the corners as larger rings. Every place where the loop passes
from one curve to another is always a corner (clicking it says so); a click on a middle anchor of a curve adds a corner
there, a click on such a corner removes it. A patch has 3 or 4 corners: a fifth is refused, and a corner cannot be
removed below 3. Two curves that meet at both ends (an arch over a base) have only 2 corners, so the tool starts with no
patch: the first click on a middle anchor makes a 3-sided patch, the second a 4-sided one. The two anchors may be on the
same curve or one on each. Adding or removing a corner sets the rows and columns to their defaults again. On a closed
curve the patch remembers which arc each side follows, including after inserting anchors, reversing the curve
or reloading the project. Older patches without a saved direction start with the shorter arc.

**Counts.** Rows and Columns each take a whole number from 1 to 128. A project with a saved patch count outside
this range will fail to load. Reduce oversized counts in the version that saved the project before opening it here.

**3 sides.** A 3-sided patch is all quads: three blocks meeting at one inner point. Its columns must be even, at least
2 and fewer than twice the rows; the wheel steps the columns by 2 and stops at these limits.

**Editing later.** Select the patch (click its grid). Its sheet in the Selection tab (and the N panel's Patch panel)
shows **Rows**, **Columns**, **Bulge**, **Flip** and **Match Walls**, each an undo step and applied to every selected patch (a 3-sided
patch the value does not suit is left as it was, with a message), and **Edit Patch**, which starts the Patch tool again
on it.

**Match Walls** *(fork.18)* is on by default. In Live, a patch side follows the vertices of a wall along the
same curve in its group. The tool header and Patch sheet show the effective **Rows (matched)** or **Columns
(matched)**. That count is locked in the sheet and the wheel cannot change it. Turn off **Match Walls** to use
and edit the stored counts again. A 3-sided patch skips a match that would break its count rules.

**Convert** uses the actual wall borders in the same output mesh after tapering, welding and sewing. Only open
edges can join. Edges with two faces, including the closed borders of a wall with a **Second Surface**, and edges
reserved for **Weld Seam** on the symmetry plane stay separate from the patch. Counts can therefore differ from
Live. When opposite borders have different counts, the patch uses the larger count. Convert inserts vertices
along the coarser border so the edges meet. This can leave n-gons on the wall. The patch itself stays all quads.

**Editing the boundary.** Scissors > **Split Ends** keeps a patch when its corner follows the connected branch.
Separating the curves at a corner or splitting a curve strictly inside a patch side deletes the patch. So does
a weld that pinches its boundary, such as welding middle anchors of two opposite sides into one *(fork.24)*.
Ctrl+Z restores the patch. Esc in **Edit Patch** cancels the tool's changes and preserves welds made outside the
tool.

**Known limits.** Four-sided patches and matched three-sided patches move interior vertices to correct folds. If
a fold remains, Live and Convert omit the grid. Try moving a corner or changing the counts. A bulged patch
whose boundary lies on the symmetry plane can form a lens when Convert mirrors it.

### Weld pie, and other pies that open by themselves

- **Weld pie:** drop a dragged anchor near another one. **Weld Anchors into One**, or **Don't Weld** to leave it where
  it is. When the start of one curve meets the end of another, the pie also has **Reverse <curve>, then Weld** and
  **Join into One Curve**: the curve that ends there goes on with the other one's anchors, and the other one is gone.
- **Attach pie:** a lock curve's end dropped near a crown connector. See [Crown](#crown).
- **Cut pies:** the Scissors' Curve mode asks how to split; the Wall mode's pie holds the cut. See
  [Scissors](#scissors).

### Detect Fill Outline Here

In the Shift+RMB pie opened over the 3D View: with nothing selected it takes the east direction while there is no
Live / Baked switch to show (no converted mesh yet), and it is the last item of **Weld / Split / Curves** and of
**Walls / Lock**. It lights up the outline under the pointer in light blue: two curves, or a hole in the walls. A
confirmation pie opens with **Cancel** at the west and **Fill the Highlighted Outline** at the east, and filling is
one undo step. The outline goes away however the pie closes.

## The HairMesh Outliner (O)

Press **O** for the project tree: head, groups, curves, walls and everything else, with eyes, curves mode, colors and
conversion ticks. It is where you select a group. See [Workflow](workflow.md#groups-and-the-outliner).

- **The bar:** the name field of the selected item (type to rename it), **Expand / Collapse All**, **Reveal in
  HairMesh Outliner** (opens the groups down to the selected item), **Move Up** and **Move Down** (one row among the items
  of the group: a curve among the curves, a wall among the walls), **New Group**, **Cut** and **Paste** (to move items into another group) and
  **Delete**. **Move Up** and **Move Down** are also in the **Move to Group** menu of the group and curve pies. In the pop-up it also has **Undo** and **Redo**. A filter field and a summary line are under the rows.
- **The columns of a group row:** the loop step, the **Group Curves Mode** button (it goes Auto, Show, Hide and back to
  Auto), the color swatch, the Container tag, the power button **Guide On / Off** (only while a guide, or a group
  holding guides, is in the list), the conversion tick, the arrow that moves the selection into the group (it becomes
  **Paste** while something is cut) and the eye.
- The eye of a wall hides that wall alone in the live mesh. The eye of the head hides the head object too.

### Drag rows onto a group

![Dragging a modifier onto the group Twintail in the pop-up](img/outliner-drag.png)

Drag the name of a curve, wall, modifier or group onto a group row to move it into that group. The project row at the
top takes it to the root level. This works the same in the **O** pop-up and in the sidebar (N) (fork.30).

- Dragging a selected row moves the whole selection. Dragging any other row moves that item and leaves the
  selection as it is.
- While you drag, the bar over the list and the status bar say what moves and where. Raised rows can take it and the one
  under the pointer is blue. Dimmed rows can't: the group the items are already in, a group inside itself, the head and
  everything that isn't a group.
- Turn the wheel to scroll a long list. **Esc**, a right click or letting go anywhere else cancels.
- The result is the same as **Cut** and **Paste**, as one undo step. For example, drag a modifier into a group with
  **Symmetry** on to mirror it with the rest of that group. Curves and the walls between them go together.
- A small shake during a click still counts as a click. With Blender's default mouse settings the drag
  starts after a little less than half a row.
- The drag stays in the list it started in: you can't carry a row from the pop-up to the sidebar. The list doesn't
  scroll by itself at its edges. A closed group takes the drop and then opens. In a project with more than 8,192 items
  the rows past that number only take clicks.
