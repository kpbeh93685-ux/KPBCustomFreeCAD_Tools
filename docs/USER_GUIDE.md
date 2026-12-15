# User guide

## Adaptive Mesh

Select a planar face or one closed planar edge loop; optionally select a perpendicular thickness edge. Activate Generate adaptive mesh. Preview before confirming.

| Operation | Purpose |
|---|---|
| Perforate source | Cut openings through a copy of the selected solid. |
| Separate panel | Generate a new extruded patterned panel. |
| Fill frame (fused) | Generate material inside an existing opening and join the frame. |
| Fill frame (separate) | Generate a separate nominal-fit insert. |

For a planar frame with several holes, select the face and choose the target opening. The largest dominant opening is normally preferred; other openings stay empty. Select the target explicitly if needed. Nominal-fit inserts do not include manufacturing clearance automatically.

| Parameter | Meaning |
|---|---|
| Pattern | Honeycomb, square, diamond, circular, triangular or slotted. |
| Opening | Hexagon across flats; square or diamond side; circle diameter; triangle side; slot width (length three times width). |
| Wall / web width | Nominal in-plane material between openings, not extrusion depth. |
| Additional perimeter | Solid material reserved inside the outline. Zero can suit fused frame filling. |
| Thickness | Depth perpendicular to the boundary; follow the detected thickness or enter it manually. |
| Rotation | Pattern angle in the selected plane. |
| Centre | Area centroid, bounding-box centre or preselected vertex. |
| Phase | Centre an opening or offset the pattern. |
| Boundary treatment | Trim partial openings or retain complete cells only. |
| Minimum fragment | Area filter: value squared, not a minimum printable ligament width. |
| Reverse direction | Switch the extrusion direction. |

The generator opens in the native Tasks panel. Preview validates the geometry; OK reuses it if the source and settings are unchanged. Auto-update when source changes is off by default for new meshes. Existing objects retain their saved AutoUpdate value. With AutoUpdate disabled, edit the source and use Rebuild selected mesh before export. Rebuild and Create independent mesh copy support the planar, multi-surface and cylindrical mesh types; reference reassignment remains planar-only. Check UpdateStatus/Report or Status before exporting. Cached paused or stale geometry is not necessarily current.

## Cylindrical mesh

Select one outer analytic cylindrical side face of a uniform hollow wall. The tool detects radius, depth and angular span. Choose Perforate source or Separate shell, pattern, opening, web and solid rim. Full loops adjust horizontal spacing to close the seam. Seam angle changes circumferential phase. Partial cylinders require zero seam angle. Use complete openings; wrapped circle and slot outlines are approximated.

## Multi-surface mesh

Select adjacent outer side walls on a prismatic shell, including vertical chamfer or cylindrical fillet faces. For a complete side loop, select optional planar top/bottom faces as well, or enable ends in the dialog. Inside faces are not targets.

- Opening and web: nominal dimensions on the exterior developed surface.
- End/perimeter rim: material at axial ends and open strip ends.
- Corner reinforcement: total reserved solid strip across adjacent wall faces; zero permits openings to cross folds.
- Wall thickness / follow inferred: use the actual nominal wall thickness. Nonconcentric matched fillets may have variable local thickness.
- Pattern phase: shift the entire wrapped pattern by a percentage of horizontal pitch.
- Minimum fragment: discard very small clipped openings by area.
- Include upper/lower end: perforate existing solid ends or fill open ends with fused mesh.
- End-cap rim: additional material within the end region.
- Open-end depth: zero follows side thickness; positive values affect new inserts only.
- End rotation: rotate individually centred end patterns, independently from the side pattern.

The side rim can increase automatically to protect the floor, lid and cap connections. End patterns do not align continuously across every edge. Check Status before exporting.

## Interlocking tools

Start with copies of simple compatible bodies. Use the command's selection instructions and preview before creation. The planar paired joint command expects opposed rectangular mating regions; the split command uses a body and split parameters. Spatial and enclosure commands extend the workflows to supported orientations and orthogonal wall layouts. Automatic Interlock uses selected wall surfaces. Inspect enclosure joints checks actual panel geometry.

- Finger count: number of repeating mating features.
- Depth: nominal engagement distance.
- Clearance: intentional separation at mating surfaces; not a guarantee of printed fit.
- Minimum material: geometry guard against thin features, not a structural certification.
- Corner compensation / dogbone relief: local relief options where supported.
- Joint style: finger, corner finger, sliding dovetail, tongue and groove or experimental snap hook where offered.

For supported orthogonal enclosures, the wall thickness field is a fallback: broad inner faces may establish a different thickness for each panel. Wall-attached additions remain with their owning panel. Full-length corner columns containing recognised axial through-bores can become alternating closed knuckles on both adjacent walls. The original diameter and axis are retained, including offset bores. Inspect the exploded preview for the reported interlocking screw axes and verify actual screw engagement. An uninterrupted internal mitre is not expected around these knuckles. Blind bores and arbitrary bridging supports are not covered by this workflow.

Cylindrical interlock requires a complete uniform hollow cylinder without additional bosses or caps. Split position is an axial percentage; fingers are distributed around the circumference. Clearance is nominal at the mid-wall; both parts update from the lower section driver. Inspect fit and assembly path.

## Adaptive Placement Array

Select/capture a source and its reference, then add target references using the docked editor. Use the provided mode and position hints to control orientation, spacing and per-instance adjustments. Preview and check all linked instances before creating the array. Retain the source and check reference validity when editing it.

For native feature patterns, select compatible Part Design features in one Body, capture reference locations and inspect the preview. Native point patterns and supported rotated feature chains use FreeCAD features rather than creating arbitrary copies of the entire solid. Check the resulting Body tip, location groups and excluded targets. Do not assume every dress-up or reference arrangement is supported.

## Practical checks

Use a small test piece to establish actual printing clearance. Inspect solid validity, intersections, remaining web thickness, minimum features, support requirements and orientation. Do not assume a successful Boolean operation implies mechanical adequacy.
