import os
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets
from pivy import coin
from kpb_interlock_geometry import oriented, bounds, angled_split, seam
from kpb_interlock_core import create, create_split, make_extended, split_pair, STYLES
ICON=os.path.join(os.path.dirname(__file__),"interlock.svg")
COMMAND="KPB_Interlock"
SPLIT="KPB_SplitInterlock"
TOOLBAR="KPB Interlock"

class JointView:
    def __init__(self,v): v.Proxy=self
    def getIcon(self): return ICON
    def dumps(self): return None
    def loads(self,state): pass

def selection(count=2):
    records=Gui.Selection.getSelectionEx()
    if len(records)!=count: raise ValueError("Select "+str(count)+" bodies, or two mating tip faces.")
    bodies=[]; faces=[]
    for rec in records:
        obj=rec.Object
        if obj.isDerivedFrom("PartDesign::Body"):
            body=obj
        else:
            body=obj.getParentGeoFeatureGroup()
            if not body or not body.isDerivedFrom("PartDesign::Body") or body.Tip!=obj:
                raise ValueError("Select the Body or a face on its current tip.")
        if body.Tip is None: raise ValueError("Body has no solid tip.")
        subs=list(rec.SubElementNames)
        if subs:
            if count==1:
                bodies.append(body); continue
            if len(subs)!=1 or not subs[0].startswith("Face") or not subs[0][4:].isdigit():
                raise ValueError("Select exactly one planar Face on each current tip.")
            faces.append(int(subs[0][4:]))
        bodies.append(body)
    if len(set(o.Name for o in bodies))!=count or (faces and len(faces)!=count):
        raise ValueError("Select distinct bodies; use either two faces or two bodies.")
    return bodies,tuple(faces) if faces else None

def selected_bodies(count=2):
    return selection(count)[0]

class Preview:
    def __init__(self):
        self.graph=Gui.activeDocument().activeView().getSceneGraph()
        self.root=coin.SoSeparator()
        self.pickstyle=coin.SoPickStyle(); self.pickstyle.style=coin.SoPickStyle.UNPICKABLE
        self.graph.addChild(self.root)
        self.closed=False
    def clear(self):
        if not self.closed: self.root.removeAllChildren()
    def close(self,*args):
        if not self.closed:
            self.graph.removeChild(self.root); self.closed=True
    def line(self,points):
        sep=coin.SoSeparator(); mat=coin.SoMaterial(); mat.diffuseColor.setValue(1.,.6,.1)
        style=coin.SoDrawStyle(); style.lineWidth=3
        coords=coin.SoCoordinate3(); coords.point.setValues(0,len(points),[tuple(p) for p in points])
        lines=coin.SoLineSet(); lines.numVertices.setValue(len(points))
        pick=coin.SoPickStyle(); pick.style=coin.SoPickStyle.UNPICKABLE
        for node in (pick,mat,style,coords,lines): sep.addChild(node)
        self.root.addChild(sep)
    def mesh(self,shape,color,offset):
        vertices,triangles=shape.tessellate(.15)
        sep=coin.SoSeparator()
        mat=coin.SoMaterial(); mat.diffuseColor.setValue(*color); mat.transparency=.25
        coords=coin.SoCoordinate3(); coords.point.setValues(0,len(vertices),[tuple(v+offset) for v in vertices])
        mesh=coin.SoIndexedFaceSet()
        ids=[n for t in triangles for n in (*t,-1)]
        mesh.coordIndex.setValues(0,len(ids),ids)
        pick=coin.SoPickStyle(); pick.style=coin.SoPickStyle.UNPICKABLE
        for node in (pick,mat,coords,mesh): sep.addChild(node)
        self.root.addChild(sep)

class JointDialog(QtWidgets.QDialog):
    def __init__(self,a,b=None,faces=None):
        super().__init__(Gui.getMainWindow())
        self.a=a; self.b=b; self.faces=faces
        self.saved=[(o,o.Visibility) for o in (a,b) if o is not None]
        self.preview=Preview(); self.finished.connect(self.restore); self.finished.connect(self.preview.close)
        self.setWindowTitle("KPB Interlock 0.8.2 - "+("Split body" if b is None else "Joint"))
        form=QtWidgets.QFormLayout(self)
        form.addRow(QtWidgets.QLabel(("Source: "+a.Label) if b is None else "Tabs: "+a.Label+" | Slots: "+b.Label))
        if faces: form.addRow(QtWidgets.QLabel("Selected mating faces: "+str(faces)))
        self.style=QtWidgets.QComboBox()
        self.style.addItems([x for x in STYLES if b is not None or x!="Corner finger"])
        form.addRow("Joint style",self.style)
        if b is None:
            self.axis=QtWidgets.QComboBox(); self.axis.addItems(["X","Y","Z"])
            self.position=QtWidgets.QDoubleSpinBox(); self.position.setRange(5,95); self.position.setValue(50); self.position.setSuffix(" %")
            form.addRow("Split axis",self.axis); form.addRow("Position in bounding box",self.position)
            self.angle=QtWidgets.QDoubleSpinBox(); self.angle.setRange(-180,180); self.angle.setSuffix(" deg"); self.angle.setDecimals(1)
            form.addRow("Cut rotation around Z",self.angle)
        self.count=QtWidgets.QSpinBox(); self.count.setRange(1,50); self.count.setValue(5)
        self.depth=self.mm(.1,1000,3); self.clear=self.mm(0,5,.2); self.minwall=self.mm(.1,10,.8)
        form.addRow("Number of tabs",self.count)
        form.addRow("Tab depth",self.depth); form.addRow("Clearance per side / end",self.clear)
        form.addRow("Local minimum feature",self.minwall)
        self.note=QtWidgets.QLabel(""); self.note.setWordWrap(True); form.addRow(self.note)
        self.status=QtWidgets.QLabel(""); self.status.setWordWrap(True); form.addRow(self.status)
        self.validate_button=QtWidgets.QPushButton("Check geometry"); self.validate_button.setAutoDefault(False); self.validate_button.clicked.connect(self.validate_pair); form.addRow(self.validate_button)
        self.viewmode=QtWidgets.QComboBox(); self.viewmode.addItems(["Exploded","Assembled","Original / cutting plane"]); form.addRow("Preview mode",self.viewmode)
        self.spread=self.mm(0,500,6); form.addRow("Exploded offset",self.spread)
        self.preview_button=QtWidgets.QPushButton("Preview joint"); self.preview_button.setAutoDefault(False); self.preview_button.clicked.connect(self.show_joint); form.addRow(self.preview_button)
        if b is None:
            for signal in (self.axis.currentIndexChanged,self.position.valueChanged,self.angle.valueChanged): signal.connect(self.show_plane)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept_checked); buttons.rejected.connect(self.reject); form.addRow(buttons)
        self.style.currentTextChanged.connect(self.style_changed); self.style_changed(self.style.currentText())
        if b is None: self.show_plane()
    def accept_checked(self):
        if self.validate_pair(): self.accept()
    def mm(self,lo,hi,value):
        w=QtWidgets.QDoubleSpinBox(); w.setRange(lo,hi); w.setDecimals(2); w.setSingleStep(.05); w.setValue(value); w.setSuffix(" mm"); return w
    def style_changed(self,style):
        self.count.setEnabled(style!="Tongue and groove")
        notes={"Finger":"Actual rectangular mating area; body outlines may differ. Insert along seam normal.",
        "Corner finger":"Panel edge against perpendicular face; set depth equal to receiver thickness for through slots.",
        "Sliding dovetail":"Assemble along the shorter seam dimension. Requires an accessible end.",
        "Tongue and groove":"One centred tongue, with local side and end walls.",
        "Snap hook (experimental)":"Geometry screening only; flex, stress, support and print orientation are NOT validated. Increase depth to reduce nominal strain."}
        self.note.setText(notes[style]); self.status.clear()
    def values(self): return self.count.value(),self.depth.value(),self.clear.value(),self.style.currentText(),self.minwall.value()
    def calculate(self):
        if self.b is None:
            return angled_split(self.a.Tip.Shape,self.axis.currentIndex(),self.position.value()/100,*self.values(),self.angle.value())
        return make_extended(self.a.Tip.Shape,self.b.Tip.Shape,*self.values(),self.faces)
    def restore(self,*args):
        self.preview.clear()
        for o,v in self.saved:o.Visibility=v
    def show_plane(self,*ignored):
        if self.b is not None: return
        try:
            self.restore()
            axis=self.axis.currentIndex(); self.angle.setEnabled(axis!=2)
            if axis==2 and self.angle.value()!=0:
                self.angle.blockSignals(True); self.angle.setValue(0); self.angle.blockSignals(False)
            q,r=oriented(self.a.Tip.Shape,self.angle.value())
            bb=bounds(q); u,v=[i for i in range(3) if i!=axis]
            x=bb[axis][0]+self.position.value()/100*(bb[axis][1]-bb[axis][0])
            pts=[]
            pad=max(1.,.04*max(h-l for l,h in bb))
            for i,j in ((0,0),(1,0),(1,1),(0,1),(0,0)):
                a=[0.]*3; a[axis]=x
                a[u]=bb[u][i]+(pad if i else -pad); a[v]=bb[v][j]+(pad if j else -pad)
                pts.append(r.multVec(App.Vector(*a)))
            self.preview.line(pts)
            self.status.setText("Orange outline: cutting plane at current position.")
        except Exception as e: self.status.setText(str(e))
    def show_joint(self,*ignored):
        try:
            self.restore()
            if self.viewmode.currentText()=="Original / cutting plane":
                if self.b is None:self.show_plane()
                return
            x,y=self.calculate()
            if self.b is None:
                axis=self.axis.currentIndex(); r=App.Rotation(App.Vector(0,0,1),self.angle.value())
                vec=[0.]*3; vec[axis]=1.; direction=r.multVec(App.Vector(*vec))
            else:
                axis,sign,*rest=seam(self.a.Tip.Shape,self.b.Tip.Shape,faces=self.faces)
                vec=[0.]*3; vec[axis]=sign; direction=App.Vector(*vec)
            spread=self.spread.value() if self.viewmode.currentText()=="Exploded" else 0.
            for o,v in self.saved:o.Visibility=False
            self.preview.clear()
            self.preview.mesh(x,(.25,.65,.9),direction*(-spread))
            self.preview.mesh(y,(.95,.65,.22),direction*spread)
            self.status.setText("Exploded preview (offset only; not an assembly simulation). Click Check geometry or OK to validate.")
        except Exception as e:
            self.restore()
            if self.b is None: self.show_plane()
            self.status.setText("Preview failed: "+str(e))
    def validate_pair(self,*ignored):
        try:
            x,y=self.calculate()
            self.status.setText("Valid solids; no final volumetric overlap. Local geometry checks only.")
            return True
        except Exception as e:
            self.status.setText(str(e)); return False

class JointCommand:
    def GetResources(self):
        return {"Pixmap":ICON,"MenuText":"Interlocking joint","ToolTip":"Create complementary joints in two selected Part Design bodies"}
    def IsActive(self):
        try: selected_bodies(); return True
        except ValueError: return False
    def Activated(self):
        try:
            (a,b),faces=selection()
            dialog=JointDialog(a,b,faces)
            from kpb_interlock_tasks import show
            show(dialog,lambda:create(a,b,*dialog.values(),faces),dialog.restore)
        except Exception as e:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Interlock",str(e))

class SplitCommand:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"split.svg"),"MenuText":"Split and interlock","ToolTip":"Create two linked printable bodies from one solid"}
    def IsActive(self):
        try: selected_bodies(1); return True
        except ValueError: return False
    def Activated(self):
        try:
            a,=selected_bodies(1)
            dialog=JointDialog(a)
            from kpb_interlock_tasks import show
            show(dialog,lambda:create_split(a,dialog.axis.currentIndex(),dialog.position.value(),*dialog.values(),dialog.angle.value()),dialog.restore)
        except Exception as e:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Interlock",str(e))

class Manipulator:
    def modifyToolBars(self):
        active=Gui.activeWorkbench()
        if Gui.listWorkbenches().get("PartDesignWorkbench") is not active: return []
        actions=[{"append":TOOLBAR,"toolBar":""},{"append":COMMAND,"toolBar":TOOLBAR},{"append":SPLIT,"toolBar":TOOLBAR},{"append":"KPB_SpatialInterlock","toolBar":TOOLBAR},{"append":"KPB_UniversalEnclosure","toolBar":TOOLBAR},{"append":"KPB_InspectEnclosure","toolBar":TOOLBAR},{"append":"KPB_SurfaceInterlock","toolBar":TOOLBAR}]
        try:
            import kpb_mesh_gui
            kpb_mesh_gui.register()
            actions.append({"append":"KPB_AdaptiveMesh","toolBar":TOOLBAR})
        except Exception as exc:
            App.Console.PrintWarning("KPB Adaptive Mesh unavailable: %s\n" % exc)
        try:
            import kpb_placement_gui
            kpb_placement_gui.register()
            actions.append({"append":"KPB_AdaptivePlacement","toolBar":TOOLBAR})
        except Exception as exc:
            App.Console.PrintWarning("KPB Adaptive Placement unavailable: %s\n" % exc)
        actions.append({"append":"KPB_CylindricalInterlock","toolBar":TOOLBAR})
        return actions
_manipulator=None
def register():
    global _manipulator
    if _manipulator is not None: return
    Gui.addCommand(COMMAND,JointCommand())
    Gui.addCommand(SPLIT,SplitCommand())
    from kpb_interlock_spatial import SpatialCommand
    Gui.addCommand("KPB_SpatialInterlock",SpatialCommand())
    from kpb_interlock_universal import EnclosureCommand
    Gui.addCommand("KPB_UniversalEnclosure",EnclosureCommand())
    from kpb_interlock_inspect import InspectCommand
    Gui.addCommand("KPB_InspectEnclosure",InspectCommand())
    from kpb_interlock_surface_gui import SurfaceCommand
    Gui.addCommand("KPB_SurfaceInterlock",SurfaceCommand())
    try:
        import kpb_placement_gui
        kpb_placement_gui.register()
    except Exception as exc:
        App.Console.PrintWarning("KPB Adaptive Placement registration failed: %s\n" % exc)
    from kpb_cylindrical_gui import Command as CylindricalCommand
    Gui.addCommand("KPB_CylindricalInterlock",CylindricalCommand())
    _manipulator=Manipulator()
    Gui.addWorkbenchManipulator(_manipulator)
