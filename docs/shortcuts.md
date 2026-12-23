# Shortcuts

This page is generated from the add-on's code. Every key is editable in
Edit > Preferences > Add-ons > HairMesh, where each one can also be restored to its default.

Only **Shift+Alt+H** is global. The rest work only while the HairMesh tool is active. Many of them are contextual: they
act on HairMesh only in the situation the When column gives, and leave the key to Blender otherwise.

## Global

| Key | When | Action | What it does |
|---|---|---|---|
| Shift+Alt+H | Object Mode, tool on or off | Toggle HairMesh Tool | Switch to the HairMesh tool |

## While the tool is active

The Action column is the name in the list of shortcuts in the preferences.

| Key | When | Action | What it does |
|---|---|---|---|
| 1 | Any sub-tool | HairMesh Select Sub-tool | Select: select and move anchors and curves |
| 2 | Any sub-tool | HairMesh Draw Sub-tool | Draw: draw a curve on the head — each click places an anchor, Enter finishes |
| 3 | Any sub-tool | HairMesh Scissors Sub-tool | Scissors: drag a line across curves to cut them, or cut a wall in two |
| C | Any sub-tool | Circle Select | Select anchors and curves with a circle: the circle follows the cursor |
| K | Any sub-tool | HairMesh Scissors Sub-tool | Scissors: drag a line across curves to cut them, or cut a wall in two |
| Esc | Guides > Pencil, a loop being drawn | Cancel the Pencil Loop | Drop the pencil loop |
| Enter | Guides > Pencil, a loop being drawn | Close the Pencil Loop | Close the pencil loop into a NURBS disc |
| Esc | Edges, with edges selected | HairMesh Deselect Edges | Deselect the edges |
| Esc | Any other sub-tool | HairMesh Select Sub-tool | Select: select and move anchors and curves |
| LMB | Draw | Draw HairMesh Curve | Draw a hair curve: in Anchors each click places an anchor on the head, Enter or right click finishes, Esc finishes and goes back to Select |
| Ctrl+LMB | Draw | Draw HairMesh Curve | Draw a hair curve: in Anchors each click places an anchor on the head, Enter or right click finishes, Esc finishes and goes back to Select |
| LMB | Scissors > Curve | HairMesh Scissors | Drag a line across the selected curves to cut them |
| LMB | Scissors > Wall | HairMesh Wall Cut | Click a wall, then put the cut on it like a curve — from one of its curves, over the wall, to its other curve |
| LMB | Scissors > Split Ends | Split Ends | Split the end of the curve under the cursor: from there to its tip it becomes two branches, a new curve sharing its trunk |
| LMB | Guides > Line or NURBS Disc | HairMesh Guides | Drag a line across the selected curves, click on the hair or draw a loop |
| LMB | Guides > Pencil | HairMesh Guide Pencil | Hold the left button and draw a loop around the hair |
| LMB | Edges | HairMesh Pick Edge | Pick an edge of a converted mesh |
| LMB Double-Click | Select, on a curve | HairMesh Curve Anchors (Double Click) | Double click a curve: select all its anchors |
| LMB | Select | HairMesh Select | Select anchors and curves of the HairMesh project: click an anchor and drag it |
| Ctrl+Shift held, LMB Drag | Select, curves (walls, anchors, a NURBS disc) selected | HairMesh Select: Handle Brush Keys (on Left / Right Ctrl and Shift) | Brush only the Bezier handle tips of the selection under the circle; nothing selected: paints the selection as Ctrl+LMB Drag |
| LMB | Crown | HairMesh Crown | Click on the head where the whorl should be to build a crown there |
| RMB | On a curve | Insert HairMesh Anchor | Insert an anchor where the right button hits a curve and drag it |
| RMB | Off a curve, not in Draw or the Scissors | Insert HairMesh Anchors Along a Line | Drag a line with the right button from empty space: an anchor goes in wherever it crosses a curve, the shape kept |
| B | Anchors selected | HairMesh Anchor Smoothness | Set the smoothness of the selected anchors: hold B and drag with the left button, 200 px = 100 % |
| Backspace | Something of HairMesh selected | Delete HairMesh Selection | Delete the selected anchors, else the selected curves |
| X | Something of HairMesh selected | Delete HairMesh Selection (Ask) | Delete the HairMesh selection after a short question: the selected anchors, else the selected items |
| Delete | Something of HairMesh selected | Delete HairMesh Selection (Direct) | Delete the HairMesh selection at once: the selected anchors, else the selected items |
| H | Something of HairMesh selected | HairMesh Hide Selected | Hide the selected items, as their eye in the HairMesh Outliner does |
| Shift+H | Something of HairMesh selected | HairMesh Hide Unselected | Hide what is not selected, as the eye in the HairMesh Outliner does |
| Alt+H | Something of HairMesh hidden | HairMesh Reveal Hidden | Show everything hidden with the eye of the HairMesh Outliner, H or Shift+H |
| Ctrl+H | Something of HairMesh selected, or an isolation or Solo on | Isolate Selected | Show only the selection, the eyes left as they are |
| Ctrl+Shift+H | Something of HairMesh selected, or an isolation or Solo on | Isolate Group | Show only the group of the selection, the eyes left as they are |
| Ctrl+Alt+H | Something of HairMesh selected, or an isolation or Solo on | Isolate Selected with Head | Show only the selection and the head, the eyes left as they are |
| A | Any sub-tool | HairMesh Select All | Select everything of the HairMesh shown, one kind at a time: all the anchors shown, then all the curves, then all the walls, and round again |
| Alt+A | Something of HairMesh selected | HairMesh Deselect All | Clear the HairMesh selection |
| G | Select, something of HairMesh selected | HairMesh Move Selection | Move the HairMesh selection — anchors, or the curves, walls and groups selected: follows the mouse on the view plane |
| R | Select, something of HairMesh selected | HairMesh Rotate Selection | Turn the HairMesh selection about the median point of the selected anchors, or the center of the selected items: the angle about it on the screen |
| S | Select, something of HairMesh selected | HairMesh Scale Selection | Scale the HairMesh selection about the median point of the selected anchors, or the center of the selected items: the distance to it on the screen |
| Alt+S | Select, something of HairMesh selected | HairMesh Profile Thickness | Multiply the thickness of visible Profile modifiers at the selected anchors |
| Ctrl+T | Select, something of HairMesh selected | HairMesh Profile Tilt | Turn the profile around the curve at the selected anchors |
| E | Select, an end anchor of a curve selected | HairMesh Extrude Curve | Extrude the curve from the selected end anchor: a new anchor on the first or the last anchor follows the mouse as with G |
| E | Select, a wall or its two curves selected (no anchor) | HairMesh Extrude Wall | Thicken the lock of the selected wall: its two curves are copied, the copies follow the mouse along the wall's normal and the walls that close the volume are made |
| W | Something of HairMesh selected | HairMesh Move Gizmo | Show the Move gizmo on the selection — anchors, curves, walls or a group |
| No default key | Something of HairMesh selected | HairMesh Rotate Gizmo | Show the Rotate gizmo on the selection — anchors, curves, walls or a group |
| No default key | Something of HairMesh selected | HairMesh Scale Gizmo | Show the Scale gizmo on the selection — anchors, curves, walls or a group |
| Shift+D | Something of HairMesh selected | Duplicate HairMesh Selection | Duplicate the selected curves, walls and groups |
| F | Something of HairMesh selected: two or more curves (fewer: says why; crossing in an X: the pie) | Create HairMesh Wall | Create a wall between the selected curves: two curves a wall, more open walls in selection order |
| Alt+F | Something of HairMesh selected: three or more curves | Create HairMesh Volume Lock | Create a Volume Lock from the selected curves: walls in selection order, the last back to the first |
| Numpad Period | Something of HairMesh selected | HairMesh Frame Selection | Frame the HairMesh selection: the selected anchors, else what is inside the selected curves, walls and groups |
| P | A group selected last | HairMesh Parent to Last Selected Group | Put the selected curves, walls and groups into the group selected last: one undo step |
| Shift+P | Items inside a group selected | HairMesh Unparent to Root | Take the selected curves, walls and groups out of their groups, to the root level: one undo step |
| Shift+RMB | Any sub-tool | HairMesh Pie | Open the pie |
| D | Any sub-tool | HairMesh Menu | Open the pop-up |
| Q | Any sub-tool | HairMesh Sub-tool Pie | Open the pie |
| O | Any sub-tool | HairMesh Outliner | Open the pop-up |
| 4 | Any sub-tool | HairMesh Guides Sub-tool | Guides: guide lines — drag a line across curves, place a NURBS disc or draw one with the pencil |
| 5 | Any sub-tool | HairMesh Crown Sub-tool | Crown: place the whorl on the head, the parting, the connector and the crown curves |
| Alt+1 | Any sub-tool | HairMesh Brush Sub-tool | Brush: move, smooth, inflate or shrink the anchors under a circle |
| Alt+2 | Any sub-tool | Context Toggle | Brush: turn Mirror on or off |
| Alt+4 | Any sub-tool | Context Toggle Values | Brush: switch Affect between Selection and All (Selected Groups or Selected Anchors go to All); with strand anchors selected, Selection moves only them |
| V | Any sub-tool | HairMesh Edges Sub-tool | Edges: pick edges of a converted mesh and turn the path into curves |
| 6 | Any sub-tool | HairMesh Modifiers Tab | Open the HairMesh Menu on the Modifiers tab: Profile, Extra and Topology, with any sub-tool |

Over the viewport and the sidebar (N):

| Key | When | Action | What it does |
|---|---|---|---|
| F2 | Any sub-tool | Rename HairMesh Item | Rename the selected item: F2 in the viewport and over the N panel while the tool is active, a double click on its name in the outliner, the name field of the outliner's bar |

Over the names in the [HairMesh Outliner](tools.md#the-hairmesh-outliner-o), in the pop-up and the sidebar:

| Key | When | Action | What it does |
|---|---|---|---|
| LMB | A name | Select HairMesh Item | Select the item: Shift adds or takes out, Ctrl on a group selects what is inside it |
| LMB Double-Click | A name | Rename HairMesh Item | Rename the item |
| LMB Drag | A name | Move HairMesh Items | Drop it on a group row to move it into the group, on the project row for the root level. A selected row takes the whole selection |
| Wheel | During the drag | Scroll | Scroll the list |
| Esc / RMB | During the drag | Cancel | Leave everything where it was |

## Sub-tools

These keys switch sub-tools directly, without opening a pie. In the Q pie each sub-tool has a direction instead, and the numpad number the pie shows beside it ([Tools](tools.md#switching-sub-tools)).

| Key | Sub-tool | What it does |
|---|---|---|
| 1 | Select | Select and move anchors and curves |
| 2 | Draw | Draw a curve on the head — each click places an anchor, Enter finishes |
| 3 | Scissors | Drag a line across curves to cut them, or cut a wall in two |
| 4 | Guides | Guide lines — drag a line across curves, place a NURBS disc or draw one with the pencil |
| 5 | Crown | Place the whorl on the head, the parting, the connector and the crown curves |
| Alt+1 | Brush | Move, smooth, inflate or shrink the anchors under a circle |
| V | Edges | Pick edges of a converted mesh and turn the path into curves |

## In a modal

While a modal runs, the status bar shows its keys. These are the same lists.

### Draw: placing anchors

| Key | Action |
|---|---|
| LMB | Place Anchor |
| Enter / RMB | Finish Curve |
| Esc | Finish, Back to Select |

### Draw: Freehand stroke

| Key | Action |
|---|---|
| LMB | Release: Finish Stroke |
| Esc | Cancel Stroke |
| MMB | Navigate |

### Draw: Strand stroke

*(Fork, 1.2.0+fork.45.)* Between strokes the width keys of Lock work too: **F**, **Ctrl + right drag** and
**Ctrl+Shift + left drag** ([Lock Width](#brush-radius-and-hardness-lock-width-f)).

| Key | Action |
|---|---|
| LMB | Release: Finish Strand |
| [ / ] | Width |
| Esc | Cancel Stroke |
| MMB | Navigate |

### Select: dragging anchors

| Key | Action |
|---|---|
| Shift | Slide Along Curve |
| Ctrl | Slide Along Its Own Curve (fork, one or more anchors) |
| Alt | Follow Head Surface |
| Esc | Cancel |

*(fork: Ctrl)* Start the drag first. One anchor still follows the cursor. With several, each follows the
mouse displacement from Ctrl and picks its own curve at a fork, switching when another is clearly closer.
Selected neighbours on any curve and anchors that cannot slide stay put. An anchor also stays put beside
an end attached to a curve through another slide candidate. If none can slide, the normal drag continues.

### Select: sliding along a connector

| Key | Action |
|---|---|
| LMB Drag | Slide Along the Connector |
| Ctrl | Click: Detach |
| Esc | Cancel |

### Select: smoothness (B)

| Key | Action |
|---|---|
| B + LMB Drag | Smoothness |
| B | Release: Confirm |

### Circle Select (C)

| Key | Action |
|---|---|
| LMB | Select |
| Shift+LMB | Deselect |
| Wheel / + / - | Radius |
| MMB | Navigate |
| RMB / Esc | Exit |

### Move, Rotate, Scale (G, R, S)

| Key | Action |
|---|---|
| LMB / Enter | Confirm |
| RMB / Esc | Cancel |
| X / Y / Z | Axis (Twice: Local) |
| Shift+X / Y / Z | Plane |
| Digits | Type a Value |
| Ctrl | Snap |
| Shift | Precision |

### Strand Curve anchors

In **Select**, while a Profile modifier's [Strand Curve](tools.md#strand-curve) is shown:

| Key | Action |
|---|---|
| LMB / Shift+LMB / Ctrl+LMB | Select a square anchor (Shift adds, Ctrl toggles) |
| LMB Drag | Move the selected strand anchors |
| LMB Drag (empty space) | Box-select strand anchors |
| G / R / S | Move, rotate or scale the selected strand anchors (with axis locks, typed values and the gizmo) |
| A | Select all anchors of the strand curve (press again for main anchors) |
| Numpad Period | Frame the selected strand anchors |
| RMB on the line | Insert a strand anchor there (up to 48) |
| X / Delete | Remove the selected strand anchors (a tip anchor returns to 0 instead) |
| Shift+D | Notice only (strand anchors cannot be duplicated) |

In the **Brush** sub-tool (**Alt+1**, **Brush: Anchors**), LMB drag also moves the strand anchors inside the circle and
**Shift+Alt** smooths them (fork.39; see [Brush](tools.md#brush)).

### Profile Thickness and Tilt (Alt+S, Ctrl+T)

With no anchors selected, a curve, Profile modifier or Extra targets the whole lock. A group targets all its
curves, including those in its subgroups. The header shows the factor or angle and the number of anchors.

| Key | Action |
|---|---|
| Move | Move away from the selection center to thicken, or around it to turn. Start near the center and drag right to thicken or turn |
| Digits / point | Type a factor (Alt+S) or degrees (Ctrl+T). Minus changes the sign of the tilt. Backspace removes the last character |
| Ctrl | Snap in steps of 0.1 or 5°. After Ctrl+T, release Ctrl and press it again to snap |
| Shift | Move at a tenth of the speed |
| MMB / wheel | Navigate the view and continue from the current value |
| LMB / Enter / Numpad Enter | Confirm |
| RMB / Esc | Cancel |

### Gizmo handles

| Key | Action |
|---|---|
| LMB Drag | Move the Handle |
| Ctrl | Uniform Scale / Slide Along Its Own Curve (fork, one or more anchors) |
| Shift | 0.1 Steps / Slide Along Curve |
| RMB / Esc | Cancel |

*(fork: Move)* The same Ctrl rules apply in 3D. For several anchors, **F9** remembers each sliding anchor's
final curve. F9 uses the free move up to the last Ctrl press and skips earlier slides. Release Ctrl before
confirming and F9 repeats only the free move, losing the handle changes even for one anchor. An end that
came off and returned near its host may stay attached on replay.

### Scissors: Curve

| Key | Action |
|---|---|
| LMB Drag | Cut the Selected Curves |
| RMB | Pick a Curve |
| Shift | Add |
| Esc | Cancel |

### Scissors: Wall

| Key | Action |
|---|---|
| LMB | Place the Cut |
| Enter | Cut |
| Esc | Cancel |

### Guides: Line

| Key | Action |
|---|---|
| LMB Drag | Make a Guide Line |
| LMB | Select a Guide |
| Esc | Cancel |

### Guides: NURBS Disc

| Key | Action |
|---|---|
| LMB | Place a NURBS Disc |
| LMB | On a Guide: Select It |
| Esc | Cancel |

### Guides: Pencil

| Key | Action |
|---|---|
| LMB Drag | Draw the Loop |
| Enter | Close the Loop |
| Esc | Cancel |

### Crown

| Key | Action |
|---|---|
| LMB | Release on the Head: Create the Crown |
| Esc | Cancel |

### Patch (fork)

| Key | Action |
|---|---|
| Wheel | Columns |
| Shift+Wheel | Rows |
| Ctrl+Wheel | Bulge |
| F | Flip |
| LMB | Anchor: Corner |
| Enter / Space / RMB | Confirm |
| Esc | Cancel |

The wheel sets the columns while the Patch tool runs: zoom with Ctrl+MMB drag or numpad + / −.

### Brush

| Key | Action |
|---|---|
| [ / ] | Radius |
| F | Radius |
| Shift+F | Hardness |
| Ctrl+Shift+LMB Drag | Radius (Brush sub-tool since fork.6 uses Ctrl+LMB Drag instead) |
| Shift+Alt+LMB Drag | Hardness (Brush sub-tool since fork.6 uses Shift+LMB Drag instead) |
| Ctrl+RMB Drag | Both |
| Esc | Exit |

### Brush: painting: Mask

| Key | Action |
|---|---|
| LMB | Paint the Mask |
| Ctrl | Erase |
| Shift | Smooth |

### Brush: painting: Thickness

| Key | Action |
|---|---|
| LMB | Paint the Intensity |
| Ctrl | Inverted |
| Ctrl+Alt | Erase |
| Shift | Smooth |

### Brush: painting: Twist

| Key | Action |
|---|---|
| LMB | Paint the Twist |
| Ctrl | The Other Way |
| Ctrl+Alt | Erase |
| Shift | Smooth |

### Brush: painting: Density

| Key | Action |
|---|---|
| LMB | Paint the Density |
| Ctrl | Erase |
| Shift | Smooth |

### Brush: painting: Even Loops

| Key | Action |
|---|---|
| LMB | Paint Even Loops |
| Ctrl | Erase |
| Shift | Smooth |

### Brush: painting: Proxy Shell

| Key | Action |
|---|---|
| LMB | Paint the Stretch |
| Ctrl | Erase |
| Shift+LMB Drag | Lasso |
| Shift+Ctrl+Alt+LMB Drag | Lasso Erase |

### Brush: painting: Anchors

| Key | Action |
|---|---|
| LMB | Drag the Anchors |
| Shift+Alt | Smooth |
| Ctrl+Shift+LMB Drag | Handles for one stroke (also works with Handles selected) |
| Ctrl+Shift+Alt+LMB Drag | Inflate |
| Ctrl+Alt | Shrink |
| Ctrl+LMB Drag | Radius |
| Shift+LMB Drag | Hardness |

### Brush: painting: Extrude

| Key | Action |
|---|---|
| LMB | Extrude |
| Ctrl | Erase |
| Shift | Smooth |

### Brush: painting: Offset

| Key | Action |
|---|---|
| LMB | Move the Edge In |
| Ctrl | Out |
| Ctrl+Alt | Erase |
| Shift | Smooth |

### Brush: painting: Glue

| Key | Action |
|---|---|
| LMB | Glue the Top |
| Ctrl | Erase |
| Shift | Smooth |

### Brush: radius and hardness: Radius (F)

| Key | Action |
|---|---|
| Move | Set the Radius |
| Ctrl | Snap |
| Shift | Precision |
| LMB / Enter | Keep It |
| RMB / Esc | Put It Back |

### Brush: radius and hardness: Hardness (Shift+F)

| Key | Action |
|---|---|
| Move | Set the Hardness |
| Ctrl | Snap |
| Shift | Precision |
| LMB / Enter | Keep It |
| RMB / Esc | Put It Back |

### Brush: radius and hardness: Both (Ctrl + right drag)

| Key | Action |
|---|---|
| Move | Set Radius and Hardness |
| RMB | Release: Keep Them |
| Esc | Put Them Back |

### Brush: radius and hardness: Radius (Ctrl+Shift + left drag)

| Key | Action |
|---|---|
| Move | Up / Down: Set the Radius |
| LMB | Release: Keep It |
| RMB / Esc | Put It Back |

### Brush: radius and hardness: Hardness (Shift+Alt + left drag)

| Key | Action |
|---|---|
| Move | Up / Down: Set the Hardness |
| LMB | Release: Keep It |
| RMB / Esc | Put It Back |

### Brush: radius and hardness: Lock Width (F)

| Key | Action |
|---|---|
| Move | Set the Width |
| Ctrl | Snap |
| Shift | Precision |
| LMB / Enter | Keep It |
| RMB / Esc | Put It Back |

### Brush: radius and hardness: Lock Width (Ctrl + right drag)

| Key | Action |
|---|---|
| Move | Set the Width |
| RMB | Release: Keep It |
| Esc | Put It Back |

### Brush: radius and hardness: Lock Width (Ctrl+Shift + left drag)

| Key | Action |
|---|---|
| Move | Up / Down: Set the Width |
| LMB | Release: Keep It |
| RMB / Esc | Put It Back |

### Edges: box

| Key | Action |
|---|---|
| Release | Deselect the Edges in the Box |
| Esc | Cancel |

### Profile editor

#### Select

| Key | Action |
|---|---|
| LMB | Select a point or clear selection on empty space inside a frame |
| LMB Drag | Move points or start a box inside or outside the frames |
| Shift | Extend / Snap |
| Ctrl | Subtract / Split |
| G / R / S | Transform |
| M | Brush |
| RMB | Add inside a frame |
| Double-Click / X | Delete |
| Ctrl+Wheel over the editor | Resize frames |
| Drag Move | Reposition window (Esc or RMB cancels) |
| Home | Restore automatic size and position |
| Enter / Esc / × | Exit |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |

#### Move, Rotate, Scale

| Key | Action |
|---|---|
| X / Y | Axis (G / S) |
| Ctrl | Snap |
| Shift | Precision |
| 0–9 / . / - / Backspace | Value |
| LMB / Enter | Confirm |
| RMB / Esc | Cancel |

#### Brush

| Key | Action |
|---|---|
| LMB Drag | Move points in the nearest frame the brush touches |
| Shift+Alt+LMB | Smooth in that frame |
| Ctrl+LMB / [ / ] | Radius, even outside the frames |
| Shift+LMB | Hardness, even outside the frames |
| M / Esc | Select |
| G / R / S | Transform |
| RMB | Add inside a frame |
| X | Delete |
| Ctrl+Wheel over the editor | Resize frames |
| Drag Move | Reposition window (Esc or RMB cancels) |
| Home | Restore automatic size and position |
| Enter / × | Exit |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |
