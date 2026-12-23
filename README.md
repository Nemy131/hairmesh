# HairMesh (Unofficial Fork)

This repository is an **unofficial fork** of HairMesh 1.2.0, the Blender add-on by Riel for modeling stylized hair
out of curves and walls. It is not an official HairMesh release, and Riel neither made nor endorses it. The fork is
maintained at <https://github.com/Nemy131/hairmesh>.

## What the fork adds

Each item is described in full, with its limits, in [CHANGELOG.md](CHANGELOG.md).

- **Slide along each anchor's own curve** (one anchor since fork.1, several anchors since fork.20). Hold Ctrl during
  a drag or a Move gizmo operation. One anchor works as before. With several, each follows the displacement
  since Ctrl went down and picks its own curve at a fork, switching when another is clearly closer.
  Selected neighbours and anchors that cannot slide stay put. An anchor also stays put if its neighbour
  is attached to a curve through another slide candidate. If none can slide, the ordinary move continues.
  For several anchors, F9 remembers each anchor's final curve. It replays only the last Ctrl slide with
  the Move gizmo. Release Ctrl before confirming and F9 replays only the free move, losing the handle
  changes even for one anchor. An end that came off and returned near its host may stay attached on replay.
- **Symmetric crown deletes** (fork.1): deleting on a symmetric crown removes the mirrored pair as well.
- **3ds Max brush keys** (fork.2): Ctrl+Shift + drag sets a brush's radius and Shift+Alt + drag its hardness. Because of
  this, the Shell brush's lasso erase is now Shift+Ctrl+Alt + drag (it was Shift+Ctrl + drag).
- **3ds Max keys in the Brush sub-tool** (fork.6): in the anchor Brush, Ctrl + drag sets the radius and Shift + drag
  the hardness. Shift+Alt smooths and Ctrl+Shift+Alt inflates a lock (updated in fork.28). The other brushes keep
  the fork.2 keys.
- **Weld Seam** (fork.12): a group's Symmetry joins the two halves on the mirror plane without Apply Symmetry, live and
  in the converted mesh (Weld Distance; off: separate pieces as before).
- **Brush Affect** (fork.8): the anchor Brush can move only the selected groups or only the selected anchors. Selection
  limits it to the selected curves, walls and anchors (walls and anchors: fork.11). All (fork.13) ignores the selection:
  every anchor shown.
- **Brush Mirror** (fork.14): the anchor Brush's Mirror (X / Y / Z) moves the mirrored anchors on the other side too,
  for halves made real by Apply Symmetry or drawn symmetric by hand.
- **Bulge Fade (Tip)** (fork.15): wall Shape slider (0 = no fade) fading the bulge smoothly to 0 towards the free tip
  (end opposite the crown root, or at the curves' last anchors), including on the Second Surface.
- **Tip Fade Offset** (fork.22) keeps a share of the lock flat from the free tip before the bulge fades in.
  At 0 the fade starts at the tip. The slider dims when Bulge Fade (Tip) is 0.
- **Patch (Quad Grid)** (fork.16): fill a region bounded by 3 or 4 sides of curves with a quad grid; an interactive tool
  (wheel: columns, Shift+wheel: rows, Ctrl+wheel: bulge, click anchors: corners), a sheet to edit it later, and Convert.
- **Merge Shared Trunks in Live** (fork.17) closes small gaps between neighbouring locks in the preview.
- **[Match Walls](docs/tools.md#patch-quad-grid)** (fork.18) makes patch grids follow wall borders by default.
  Convert joins matching open edges after shaping and welding the walls.
- **Bezier handles** (fork.9): select an anchor and drag its handle dots. The opposite handle stays aligned; Shift
  moves one side only (a corner). Edited handles stay frozen until Recalculate Handles.
- **Brush: Handles** (fork.25): in the Brush sub-tool, choose **Handles** to brush the Bezier handle tips under the
  circle while the anchors stay put. The opposite handle stays in line. Mirror and Affect work as for Anchors.
  Hold **Ctrl+Shift** to preview the tips and drag with LMB to brush handles for one stroke without
  changing the Brush row (fork.28).
- **Select: Handle Brush** (fork.34) lets you hold **Ctrl+Shift** in Select to preview the selection's Bezier
  handles. Drag with LMB to brush just their tips under the circle. Anchors and the selection stay in place.
  If the selection gives no anchors, the same drag paints the selection.
- **[Handles Follow](docs/tools.md#handles-follow)** (fork.28) keeps arcs smooth when you brush **Anchors**,
  drag in **Select**, use the **Move gizmo** or press **G**. Frozen handles turn and stretch on moved
  anchors and their neighbours. Moving a whole curve preserves its shape. An anchor usually keeps its
  offsets when all its neighbours move with it, including across welded branches. Like an automatic end,
  a curve end aims at its neighbour's facing handle and turns with it. With Roundness or Smoothing,
  a single frozen side follows the opposite automatic handle. **Follow: Handles** under **Mirror** in
  the Brush panel and **Handles Follow** under **Drag on Head** in the Viewport tab control the same
  option, on by default. Turn it off to keep the original handle directions and lengths.
  **F9** changes just that gizmo or G move. Rotate, Scale, Align, Position fields and Extrude are unchanged.
- **[Profile editor](docs/tools.md#profile-editor)** (fork.29) lets you drag a box across Start, Middle and End
  and use **G**, **R** or **S** to move, rotate or scale the selected points. Press **M** to brush or smooth
  a single frame. The same tools work on the Profile page before you apply a modifier.
  In fork.31 the editor fits the available viewport space. Use **Ctrl+Wheel** to resize it, drag **Move**
  to reposition it or press **Home** to reset both. Start a box or brush stroke outside a frame without
  closing the editor. Press **Enter** or click **×** to finish.
- **[Drag in the Outliner](docs/tools.md#drag-rows-onto-a-group)** (fork.30): drag a curve, wall, modifier or group onto
  a group row to move it there, or onto the project row for the root level. It works in the **O** pop-up and the sidebar.
- **[Thickness and tilt per anchor](docs/tools.md#profile-page-and-sheet)** (fork.32): select anchors on a curve with a Profile
  modifier, then use **Alt+S** for the thickness and **Ctrl+T** for the tilt. The anchor sheet shows the values.
  **Twist the Profile** in the Curls is an amount now, with its own start along the lock and a share per anchor.
- **[Strand Curve](docs/tools.md#strand-curve)** (fork.36): a sub-curve along a Profile modifier's lock. Click
  **Add Strand Curve** on the modifier sheet, then drag its square anchors in Select to shape the lock after Curls
  and Noise without touching the main curve. The anchor Brush moves them too (fork.39).
- **[Bend Angle](docs/tools.md#bend-angle)** (fork.40): automatically adds loops where a Profile modifier's strand
  bends sharply, targeting the turn in degrees between neighbouring loops (below **Loop Step**, default 15°, 0° =
  off; preview matches Convert).
- **[Convert with strands](docs/workflow.md#strands)** (fork.43): Convert takes Profile strands and flat locks as they
  are. The originals stay, so you can go on editing them.
- **[Symmetric crowns move whole](docs/tools.md#crown)** (fork.44): move, turn or scale a symmetric crown's group and it
  stays connected, with its mirror plane going along.
- **[Strands in one stroke](docs/tools.md#strand-mode)** (fork.45): in Draw > **Strand**, one drag makes a curve with its
  Profile modifier, as wide as the circle at the cursor and lying flat on the head.
- **[Strand presets](docs/tools.md#strand-presets)** (fork.45): save a whole strand (profiles, thickness, rotation, tip and
  Extras) and use it again in any file. Six are built in.
- **One Smoothing Group** (fork.26): a checkbox in the Viewport and Conversion tabs that smooths every face of the
  Live and converted meshes, like smoothing group 1 in 3ds Max. Off by default.
- **Live Shader** (fork.27) previews hair with another mesh's EEVEE material and Geometry Nodes outline.
  In **Viewport**, pick the body in **Shader From**, turn on **Live Shader** and adjust **Hair Color**.
  Turn on **One Smoothing Group** too for smoother toon shading borders.
- **Brushes follow the pointer** (fork.10): in a quad view (PolyTools' split view) or a Floating Viewport window, the
  brush moves to the 3D View under the pointer.
- **Shape sliders for several walls** (fork.3): Width Segments, Bulge, Segment Offset, Spread from Center,
  Bulge Fade (Tip) (fork.15) and Tip Fade Offset (fork.22) change every selected wall. The other wall settings
  still change the last selected wall only.
- **Crown Dome** (fork.4): with Click Creates set to Dome, clicking the head adds a dome of anchors and curves that
  stands just off the surface. Closed curves also stay closed through Apply Symmetry and Duplicate, and a right click
  on their last stretch inserts an anchor.
- **Fork housekeeping** (fork.5): no updates through Blender, Blender's built-in icons in place of the HairMesh logo,
  and paint selection that follows a closed curve across its seam.
- **Dome preview** (fork.7): before the click, the dome it would make is drawn under the pointer (its curves and rim),
  following the Crown page's Radius, Height, Curves and Symmetric.

### Editing tools in 1.2.0+fork.19

- **Anchor Transform** shows the last selected anchor in World or Root Local space. Type a coordinate to
  move the selection, or use **Align X / Y / Z** to line up free anchors. **Choose Alignment Curve** lets
  you project them onto a HairMesh curve or space them evenly along it.
- In **Rotate Junction**, start **Junction Preview** and scroll through smooth pairs. **Check Topology**
  highlights issues on visible Live meshes. Click a result to frame the area and select its sources.
- **Relax Brush** evens out interior loops while keeping wall borders fixed. With **Brush Mirror** and
  overlays on, hover before painting to see missing or hidden mirror partners.
- **Copy Profile** and **Paste Profile** transfer cross-sections while preserving strand settings.
  Try **Diamond** for a ridged strand. Use **Save Wall Preset** and **Apply Wall Preset** to reuse
  wall settings across a scene.

See the [tool guide](docs/tools.md) for controls and the [changelog](CHANGELOG.md) for limits.
These additions were checked only in Blender 5.3.0.

## Installing

The fork needs Blender 5.1 or newer (its own tests ran on Blender 5.3). It publishes no release files, so you build
the package yourself from this repository:

1. Download or clone the repository.
2. In a terminal, from the repository's folder, make an output folder and build into it (the build does not make
   the folder itself):

   ```
   mkdir dist
   blender --command extension build --source-dir hairmesh --output-dir dist
   ```

   This writes `dist/hairmesh-<version>.zip`. If `blender` is not on your PATH, give the full path of the program;
   in PowerShell a quoted path needs `&` in front, for example
   `& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --command extension build --source-dir hairmesh --output-dir dist`.
   (`docs/extensions/` holds the original HairMesh 1.2.0 package, not this fork: do not install that one.)
3. Install that zip from Blender's preferences: the Get Extensions page has an **Install from Disk…** entry in the
   menu behind the ⌄ button at its top right.

Things to know:

- The fork keeps the add-on id `hairmesh`. Installed from disk into the same repository (User Default) as a HairMesh
  1.2.0 installed from disk, it replaces it, and the official zip installed there later replaces the fork. A HairMesh
  installed from another repository is a separate copy: remove it, so that only one is enabled.
- Blender does not update the fork. To get a newer build, pull the repository and build and install again.
- If you once clicked **Enable Updates** in the original HairMesh, its repository is still listed in Get Extensions
  and keeps offering the official version there; installing from it puts the official HairMesh back. Remove it under
  Get Extensions > Repositories if you want only the fork; the fork's Updates box points it out.

## Reporting problems

Please report problems with the fork at <https://github.com/Nemy131/hairmesh/issues>, not to the original HairMesh
project: its author does not support this fork.

## Documentation

The pages under [`docs/`](docs/) include the original HairMesh documentation and additions for this fork.
Some links and update instructions still refer to the original project. Follow [Installing](#installing)
above for this fork.

## Credits

HairMesh ports **Stylized HairMesh Creator** by **catarackta** (<https://catarackta.netlify.app/>) to Blender, and
HairMesh itself is the work of **Riel**. See [CREDITS.md](CREDITS.md) for the full credits and the permissions given.

## License

- Code: GPL-3.0-or-later, see [LICENSE](LICENSE).
- Documentation and media: see [ASSETS-LICENSE.md](ASSETS-LICENSE.md). This README is the fork maintainer's own text
  (see the fork note there); the pages under `docs/` are the original's, with additions from this fork.
- Name and logo: see [TRADEMARKS.md](TRADEMARKS.md). The fork does not use the HairMesh logo; it shows Blender's
  built-in icons instead.
