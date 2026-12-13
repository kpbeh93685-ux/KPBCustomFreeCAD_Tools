"""Run with FreeCAD's Python and both KPB module directories on sys.path.
Alternatively execute this file from the FreeCAD Python console in a disposable session.
No documents or production data are modified.
"""
import FreeCAD as App
import Part
from kpb_mesh_core import geometry, PATTERNS
from kpb_multisurface_core import generate,strip,end_face,classify_selection
from kpb_cylindrical_core import mesh,interlock
V=App.Vector
def valid(s):
    assert s.isValid() and len(s.Solids)==1
plate=Part.makeBox(60,40,3)
face=max(plate.Faces,key=lambda f:f.CenterOfMass.z)
for pattern in PATTERNS:
    out,_=geometry(face,V(0,0,-1),3,plate,pattern=pattern)
    valid(out)
    assert out.Volume<plate.Volume
    print("PASS planar",pattern)
tube=Part.makeCylinder(25,30).cut(Part.makeCylinder(22,30))
face=next(f for f in tube.Faces if isinstance(f.Surface,Part.Cylinder) and f.Surface.Radius>24)
out,_=mesh(face,tube,opening=10)
valid(out)
a,b,_=interlock(face,tube)
valid(a);valid(b)
assert a.common(b).Volume<1e-4
print("PASS cylindrical mesh and joint")
def rounded(w,h,L,R,o=V()):
    b=Part.makeBox(w,h,L,o)
    return b.makeFillet(R,[e for e in b.Edges if len(e.Vertexes)==2 and abs(abs((e.Vertexes[1].Point-e.Vertexes[0].Point).z)-L)<1e-5])
s=rounded(40,45,35,3).cut(rounded(34,39,35,3,V(3,3,3))).removeSplitter()
sides=[f for f in s.Faces if max(v.Point.z for v in f.Vertexes)-min(v.Point.z for v in f.Vertexes)>34.999]
rows,z,w,h,closed,d=strip(sides,s)
faces=sides+[end_face(rows,z,s,True),end_face(rows,z,s,False)]
idx,top,bottom,_,_=classify_selection(faces,s)
assert top and bottom and len(idx)==8
out,_=generate([faces[i] for i in idx],s,opening=10,top=top,bottom=bottom)
valid(out)
print("PASS rounded multisurface and both end caps")
