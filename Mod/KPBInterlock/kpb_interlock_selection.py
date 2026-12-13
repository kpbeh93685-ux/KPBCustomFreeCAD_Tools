"""Resolve selected CAD geometry to a plane; no dependence on mouse coordinates."""
import math
import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtWidgets
from kpb_interlock_v07 import frame,plane_points

def references():
    out=[]
    for rec in Gui.Selection.getSelectionEx():
        for name in rec.SubElementNames:
            # Body selection paths may include the tip name; use the resolved subobject.
            sub=rec.Object.getSubObject(name)
            if sub is None:raise ValueError("Cannot resolve "+name)
            out.append((rec.Object,name,sub))
        if not rec.SubElementNames:
            out.append((rec.Object,"",None))
    return out

def plane_face(sub):
    if not isinstance(sub,Part.Face) or not isinstance(sub.Surface,Part.Plane):
        raise ValueError("Select a planar face, not a curved surface.")
    return sub.CenterOfMass,sub.normalAt(0,0)

def straight_edge(sub):
    if not isinstance(sub,Part.Edge) or not isinstance(sub.Curve,Part.Line):
        # FreeCAD may expose straight bounded edges as LineSegment.
        if not isinstance(sub,Part.Edge) or not isinstance(sub.Curve,Part.LineSegment):
            raise ValueError("Select a straight edge.")
    a,b=[v.Point for v in sub.Vertexes]
    if (b-a).Length<1e-8:raise ValueError("Degenerate edge.")
    return a,b-a

def from_selection(method,records):
    if method=="Planar face":
        if len(records)!=1:raise ValueError("Select exactly one planar face.")
        o,n=plane_face(records[0][2]);return frame(o,n)
    if method=="Three vertices":
        if len(records)!=3 or any(not isinstance(x[2],Part.Vertex) for x in records):
            raise ValueError("Ctrl/Cmd-select three non-collinear vertices.")
        return plane_points(*(x[2].Point for x in records))
    if method=="Edge + planar face":
        if len(records)!=2:raise ValueError("Select a straight edge and a planar face.")
        edges=[x[2] for x in records if isinstance(x[2],Part.Edge)]
        faces=[x[2] for x in records if isinstance(x[2],Part.Face)]
        if len(edges)!=1 or len(faces)!=1:raise ValueError("Select one straight edge and one planar face.")
        o,t=straight_edge(edges[0]);f,n=plane_face(faces[0])
        if abs((o-f).dot(n))>1e-5 or abs(t.dot(n))/t.Length>1e-6:raise ValueError("Reference edge must lie in the face plane.")
        return frame(o,n,t)
    if method=="Datum plane / sketch":
        if len(records)!=1 or records[0][1]:raise ValueError("Select one datum plane or planar sketch in the tree.")
        obj=records[0][0]
        if not (obj.isDerivedFrom("PartDesign::Plane") or obj.isDerivedFrom("Sketcher::SketchObject")):
            raise ValueError("Select a datum plane or sketch.")
        p=obj.getGlobalPlacement()
        return frame(p.Base,p.Rotation.multVec(App.Vector(0,0,1)),p.Rotation.multVec(App.Vector(1,0,0)))
    raise ValueError("Choose a geometric reference method.")

def adjusted(p,offset,angle,flip):
    n=p.Rotation.multVec(App.Vector(1,0,0));t=p.Rotation.multVec(App.Vector(0,1,0))
    if angle:n=App.Rotation(t,angle).multVec(n)
    if flip:n=-n
    return frame(p.Base+n*offset,n,t)

def set_fields(fields,p):
    n=p.Rotation.multVec(App.Vector(1,0,0));t=p.Rotation.multVec(App.Vector(0,1,0))
    fields.method.setCurrentText("Origin and normal")
    for e,v in zip(fields.fields,(p.Base,n,t,p.Base+t*10,p.Base+n.cross(t)*10)):
        e.setText(", ".join("%.12g"%x for x in v))

class ReferenceControls(QtWidgets.QGroupBox):
    def __init__(self,dialog,fields,title):
        super().__init__(title)
        self.dialog=dialog;self.fields=fields;self.base=None
        f=QtWidgets.QFormLayout(self)
        self.method=QtWidgets.QComboBox();self.method.addItems(["Planar face","Edge + planar face","Three vertices","Datum plane / sketch"]);f.addRow("Reference",self.method)
        self.pick=QtWidgets.QPushButton("Use viewport selection");self.pick.setAutoDefault(False);f.addRow(self.pick)
        self.label=QtWidgets.QLabel("Select geometry, then click Use viewport selection.");self.label.setWordWrap(True);f.addRow(self.label)
        self.offset=QtWidgets.QDoubleSpinBox();self.offset.setRange(-10000,10000);self.offset.setDecimals(3);self.offset.setSuffix(" mm");f.addRow("Normal offset",self.offset)
        self.angle=QtWidgets.QDoubleSpinBox();self.angle.setRange(-180,180);self.angle.setDecimals(2);self.angle.setSuffix(" deg");f.addRow("Rotate about tangent",self.angle)
        self.flip=QtWidgets.QCheckBox("Flip normal");f.addRow(self.flip)
        self.advanced=QtWidgets.QCheckBox("Show manual coordinates");f.addRow(self.advanced)
        self.advanced.toggled.connect(fields.setVisible);fields.hide()
        self.pick.clicked.connect(self.capture)
        for signal in (self.offset.valueChanged,self.angle.valueChanged,self.flip.toggled):signal.connect(self.update_plane)
        self.method.currentTextChanged.connect(self.reset)
    def reset(self,*args):
        self.base=None;self.label.setText("Select geometry, then click Use viewport selection.")
    def capture(self,*args):
        try:
            rec=references()
            if any(x[0].Document!=self.dialog.body.Document for x in rec):raise ValueError("Reference must be in source document.")
            self.base=from_selection(self.method.currentText(),rec)
            self.label.setText(", ".join(x[0].Label+("."+x[1] if x[1] else "") for x in rec))
            self.update_plane()
        except Exception as e:self.label.setText(str(e))
    def update_plane(self,*args):
        if self.base is None:return
        try:
            set_fields(self.fields,adjusted(self.base,self.offset.value(),self.angle.value(),self.flip.isChecked()))
            self.dialog.show_planes()
        except Exception as e:self.label.setText(str(e))
