"""Synthetic regression inputs only. Run with FreeCAD Python and both Mod paths."""
import FreeCAD as App
import Part
from kpb_interlock_surface import KEYS, cached_surface_joint
from kpb_interlock_universal import finished_enclosure, infer_panel_thicknesses
from kpb_interlock_enclosure import MODES
from kpb_interlock_v07 import validate_parts
import kpb_mesh_core as mesh
from kpb_mesh_tasks import PreviewCache

V = App.Vector
# Unequal lid thickness and a corner column with an offset axial bore.
source = Part.makeBox(70, 60, 60).cut(Part.makeBox(60, 50, 48, V(5, 5, 6)))
for x in (5, 58):
    for y in (5, 48):
        source = source.fuse(Part.makeBox(7, 7, 48, V(x, y, 6)))
for x in (6.75, 63.25):
    for y in (6.75, 53.25):
        source = source.cut(Part.makeCylinder(1.25, 60, V(x, y, 0)))
source = source.removeSplitter()
assert source.isValid() and len(source.Solids) == 1
ts = infer_panel_thicknesses(source, {k: 5. for k in KEYS})
assert all(abs(t - (6. if k[0] == 2 else 5.)) < 1e-6 for k, t in ts.items()), ts
for mode in ("Butt", "Mitre 45 degrees"):
    parts, info = finished_enclosure(source, 5, 25, .2, .8, MODES[0], 0, .2, .4, mode)
    validate_parts(source, parts)
    records = info["reinforcement"]["protected_bores"]
    assert len(parts) == 6 and len(records) == 4
    for b in records:
        assert abs(b["diameter_mm"] - 2.5) < 1e-6
        assert len({k["owner"] for k in b["knuckles"]}) == 2
    print("PASS offset screw bores", mode, flush=True)

# Verify one-shot prepared mesh reuse, pause and manual rebuild.
doc = App.newDocument("KPBRegressionMesh")
try:
    src = doc.addObject("Part::Feature", "Plate")
    src.Shape = Part.makeBox(40, 30, 3)
    doc.recompute()
    names = ["Face%d" % (i+1) for i, f in enumerate(src.Shape.Faces) if f.normalAt(0, 0).z > .99]
    settings = dict(Pattern="Honeycomb", Opening=8., WallWidth=1.2, Perimeter=2.,
                    Rotation=0., Centre="Area centroid", Phase="Cell centre",
                    BoundaryTreatment="Trim cells", MinFragment=1.,
                    OutputMode="Perforate source", ReverseDirection=False,
                    FollowSelectedThickness=True, TargetOpeningIndex=0)
    cache = PreviewCache()
    calls = [0]
    def calculate():
        calls[0] += 1
        f = mesh.reference_shapes(src, names)[0]
        return mesh.geometry(f, V(0,0,-1), 3., mesh.source_shape(src))
    result = cache.calculate(src, names, lambda: dict(settings), calculate)
    assert cache.calculate(src, names, lambda: dict(settings), calculate) is result
    assert calls == [1]
    obj = doc.addObject("Part::FeaturePython", "AdaptiveMesh")
    proxy = mesh.MeshFeature(obj, src, names, 3., settings)
    obj.AutoUpdate = False
    proxy._prepared = cache.prepared(src, names, result)
    original = mesh.geometry
    def unexpected(*args, **kwargs):
        raise AssertionError("Geometry should not be recalculated")
    mesh.geometry = unexpected
    try:
        doc.recompute([obj])
        assert obj.UpdateStatus.startswith("Current") and obj.Shape.isValid()
        assert abs(obj.Shape.Volume - result[0].Volume) < 1e-6
        obj.touch(); doc.recompute([obj])
        assert obj.UpdateStatus.startswith("Paused")
    finally:
        mesh.geometry = original
    proxy._force_update = True; obj.touch(); doc.recompute([obj])
    assert obj.UpdateStatus.startswith("Current")
    src.Shape = Part.makeBox(42, 30, 3)
    assert not mesh.same_stamp(cache.entry[0], mesh.source_stamp(src))
    print("PASS prepared mesh reuse, pause, manual rebuild, cache invalidation", flush=True)
finally:
    App.closeDocument(doc.Name)
