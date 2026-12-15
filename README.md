# CADlighten – Auto Pocketing for Autodesk Fusion

Automatic lightening pockets for flat plates, like the Onshape Lighten / Part Lighten
FeatureScripts, but in Fusion.

## Install

1. Unzip so you have a folder named `CADlighten` containing `CADlighten.py`.
2. In Fusion: **Utilities > Add-Ins > Scripts and Add-Ins** (Shift+S).
3. Click **+** next to *My Add-Ins* > **Script or add-in from device**, pick the `CADlighten` folder.
4. Select it, click **Run**, and tick **Run on Startup**.

The **Pocket** button appears in **Solid > Modify**.

## Use

1. Select the flat face of the plate (usually the top face).
2. Pick a pattern: **Triangle**, **Hexagon**, **Square / Diamond** (set angle 45 deg for diamond),
   or **Sketch ribs only**.
3. Set cell size, rib width, edge margin, hole margin and corner radius.
4. Optional: select **sketch lines as ribs**. Each line becomes a rib centreline (Onshape
   Lighten style). They work on their own or on top of a pattern, e.g. to tie a floating
   bolt boss into the grid.
5. Click OK. You get one CADlighten timeline group: the pocket sketch, the cut and the corner fillets,
   named with the pocket count and the mass removed.

| Setting | What it does |
| --- | --- |
| Cell size | Triangle side length / hexagon centre spacing / square size |
| Rib width | Width of material left between pockets |
| Edge margin | Solid border along the outside edge and around non-round cut-outs |
| Hole margin | Solid ring around every round hole |
| Corner radius | Pocket corner fillet. Use at least your cutter radius; 0 = sharp |
| Pattern angle / shift | Rotate or slide the grid (Advanced) |
| Min pocket size | Smaller pockets are left solid (Advanced) |
| Cut through / depth | Through-all, or blind pockets of a set depth (Advanced) |
| Preview | Live preview while you change settings (can be slow on big plates) |

To redo a plate, delete the CADlighten timeline group and run it again.

## How it works

`pocket_core.py` is pure Python (no Fusion imports). It draws the offset of the plate
outline, a ring around each hole and the edges of every rib into one sketch. Fusion
splits that sketch into profiles. Each profile is tested with exact distance checks
against the edges, holes and ribs, and every point on its boundary is checked again
before it is cut, so a pocket can never eat into a margin. If a pocket would leave a
hole boss floating with no rib attached, that pocket is left solid and reported.

## Known limits (v0.2)

- Not parametric: if the plate changes, delete the group and run again.
- Rib sketch lines should be in the same component as the plate.
- Thin necks: a boss that barely touches a rib is kept, but may be weak. Check
  bosses near rib ends.
