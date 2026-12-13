"""Parametric spatial joints and FreeCAD command. Existing V0.6 documents unchanged."""
import os, math
import FreeCAD as App
from kpb_interlock_v07 import frame,plane_points,plane_joint,three_joint,solid,travel,transformed

def make_frame(mode,origin,normal,tangent,p2,p3):
    return plane_points(origin,p2,p3) if mode=="Three points" else frame(origin,normal,tangent)

def get_frame(c,k):
    return make_frame(str(getattr(c,"Definition"+k)),getattr(c,"Origin"+k),
        getattr(c,"Normal"+k),getattr(c,"Tangent"+k),getattr(c,"Point2"+k),getattr(c,"Point3"+k))

def shapes(c):
    source=c.Source.Shape
    p=get_frame(c,"1")
    args=(c.Count,c.Depth.Value,c.Clearance.Value)
    if c.Mode=="Three components":
        parts,order=three_joint(source,p,get_frame(c,"2"),*args,c.MinFeature.Value)
        return parts,order
    return plane_joint(source,p,*args,str(c.Style),c.MinFeature.Value),"Two components"

class SpatialFeature:
    def __init__(self,obj,c,index):
        obj.addProperty("App::PropertyLinkGlobal","Parameters","Spatial interlock"); obj.Parameters=c
        obj.addProperty("App::PropertyInteger","PartIndex","Spatial interlock"); obj.PartIndex=index
        obj.setEditorMode("Parameters",1); obj.setEditorMode("PartIndex",1); obj.Proxy=self
    def execute(self,obj):
        parts,order=shapes(obj.Parameters)
        q=parts[obj.PartIndex].Solids[0].copy()
        loc=q.Placement; q.Placement=App.Placement()
        q.transformShape(loc.toMatrix(),True,True)
        if not q.Placement.isIdentity(): raise ValueError("Failed to bake spatial shape placement.")
        obj.Shape=solid(q)
    def dumps(self): return None
    def loads(self,state): pass

def create_spatial(body,mode,defs,count=3,depth=3.,clearance=.2,style="Finger",minwall=.8):
    if not body.isDerivedFrom("PartDesign::Body") or body.Tip is None or not body.getGlobalPlacement().isIdentity() or body.getParentGeoFeatureGroup() is not None:
        raise ValueError("Select a top-level Part Design body with identity placement.")
    source=body.Tip; p=make_frame(*defs[0])
    if mode=="Three components":
        parts,order=three_joint(source.Shape,p,make_frame(*defs[1]),count,depth,clearance,minwall)
    else: parts=plane_joint(source.Shape,p,count,depth,clearance,style,minwall); order="Two components"
    d=body.Document; d.openTransaction("KPB spatial interlock")
    old_visibility=body.Visibility if App.GuiUp else None
    try:
        c=d.addObject("App::FeaturePython","SpatialParameters"); c.Label="Spatial interlock parameters"
        c.addProperty("App::PropertyLinkGlobal","Source","Source"); c.Source=source; c.setEditorMode("Source",1)
        c.addProperty("App::PropertyEnumeration","Mode","Joint"); c.Mode=["Two components","Three components"]; c.Mode=mode; c.setEditorMode("Mode",1)
        c.addProperty("App::PropertyEnumeration","Style","Joint"); c.Style=["Finger","Sliding dovetail","Tongue and groove","Snap hook (experimental)"]; c.Style=style if mode=="Two components" else "Finger"
        if mode=="Three components": c.setEditorMode("Style",1)
        for typ,key,val in (("App::PropertyInteger","Count",count),("App::PropertyLength","Depth",depth),("App::PropertyLength","Clearance",clearance),("App::PropertyLength","MinFeature",minwall)):
            c.addProperty(typ,key,"Joint"); setattr(c,key,val)
        for i,definition in enumerate(defs[:len(parts)-1],1):
            name=str(i); group="Plane "+name
            method,*points=definition
            key="Definition"+name; c.addProperty("App::PropertyEnumeration",key,group); setattr(c,key,["Origin and normal","Three points"]); setattr(c,key,method)
            for prefix,value in zip(("Origin","Normal","Tangent","Point2","Point3"),points):
                key=prefix+name; c.addProperty("App::PropertyVector",key,group); setattr(c,key,App.Vector(value))
        out=[]
        for i,part in enumerate(parts):
            b=d.addObject("PartDesign::Body","Spatial"+chr(65+i)); b.Label=body.Label+" - spatial "+chr(65+i)
            f=b.newObject("PartDesign::FeaturePython","SpatialInterlock"+chr(65+i))
            SpatialFeature(f,c,i)
            if App.GuiUp:
                from kpb_interlock_gui import JointView
                JointView(f.ViewObject)
            out.append(f)
        d.recompute()
        for f in out:
            solid(f.Shape)
            if "Invalid" in f.State or "Error" in f.State: raise ValueError("Spatial feature recompute failed.")
        if App.GuiUp: body.Visibility=False
        d.commitTransaction()
        return c,out,order
    except Exception:
        d.abortTransaction()
        if App.GuiUp: body.Visibility=old_visibility
        raise

if App.GuiUp:
    import FreeCADGui as Gui
    from PySide import QtWidgets
    from kpb_interlock_gui import Preview,selected_bodies
    class PlaneFields(QtWidgets.QGroupBox):
        def __init__(self,title,origin,normal,tangent):
            super().__init__(title)
            form=QtWidgets.QFormLayout(self)
            self.method=QtWidgets.QComboBox(); self.method.addItems(["Origin and normal","Three points"]); form.addRow("Definition",self.method)
            self.fields=[]
            for name,v in zip(("Origin / P1 (mm)","Normal direction","Tangent direction","P2 (mm)","P3 (mm)"),(origin,normal,tangent,origin+tangent*10,origin+normal.cross(tangent)*10)):
                e=QtWidgets.QLineEdit(", ".join("%.6g"%x for x in v)); form.addRow(name,e); self.fields.append(e)
            self.method.currentTextChanged.connect(self.update_fields); self.update_fields()
        def update_fields(self,*args):
            three=self.method.currentText()=="Three points"
            for i,e in enumerate(self.fields): e.setEnabled(i==0 or ((i>=3)==three))
        def values(self):
            vs=[]
            for e in self.fields:
                nums=[float(t.strip()) for t in e.text().split(",")]
                if len(nums)!=3 or not all(math.isfinite(x) for x in nums): raise ValueError("Each vector requires three finite comma-separated values.")
                vs.append(App.Vector(*nums))
            return self.method.currentText(),*vs
    class SpatialDialog(QtWidgets.QDialog):
        def __init__(self,body):
            super().__init__(Gui.getMainWindow())
            self.body=body; self.preview=Preview(); self.original_visibility=body.Visibility; self.finished.connect(self.restore); self.finished.connect(self.preview.close)
            self.setWindowTitle("KPB Interlock 0.8.2 - Spatial split")
            layout=QtWidgets.QVBoxLayout(self); form=QtWidgets.QFormLayout(); layout.addLayout(form)
            form.addRow(QtWidgets.QLabel("Source: "+body.Label))
            self.mode=QtWidgets.QComboBox(); self.mode.addItems(["Two components","Three components"]); form.addRow("Mode",self.mode)
            self.style=QtWidgets.QComboBox(); self.style.addItems(["Finger","Sliding dovetail","Tongue and groove","Snap hook (experimental)"]); form.addRow("Style",self.style)
            b=body.Tip.Shape.BoundBox
            self.p1=PlaneFields("Plane 1",App.Vector(b.XMin+.3*b.XLength,b.YMin,b.ZMin),App.Vector(1,0,0),App.Vector(0,0,1)); layout.addWidget(self.p1)
            self.p2=PlaneFields("Plane 2: negative half of plane 1",App.Vector(b.XMin,b.YMin+.3*b.YLength,b.ZMin),App.Vector(0,1,0),App.Vector(0,0,1)); layout.addWidget(self.p2)
            from kpb_interlock_selection import ReferenceControls
            self.ref1=ReferenceControls(self,self.p1,"Plane 1 - geometry")
            self.ref2=ReferenceControls(self,self.p2,"Plane 2 - geometry")
            layout.insertWidget(1,self.ref1); layout.insertWidget(3,self.ref2)
            self.count=QtWidgets.QSpinBox(); self.count.setRange(1,50); self.count.setValue(3); form.addRow("Fingers",self.count)
            def mm(lo,hi,v):
                x=QtWidgets.QDoubleSpinBox(); x.setRange(lo,hi); x.setValue(v); x.setSuffix(" mm"); return x
            self.depth=mm(.1,1000,3); self.clear=mm(0,5,.2); self.wall=mm(.1,10,.8)
            form.addRow("Depth",self.depth); form.addRow("Clearance / side",self.clear); form.addRow("Min. feature",self.wall)
            self.viewmode=QtWidgets.QComboBox(); self.viewmode.addItems(["Exploded","Assembled","Original / cutting planes"]); form.addRow("Preview mode",self.viewmode)
            self.spread=mm(0,500,6); form.addRow("Exploded offset",self.spread)
            self.status=QtWidgets.QLabel(""); self.status.setWordWrap(True); layout.addWidget(self.status)
            self.preview_button=QtWidgets.QPushButton("Preview spatial joint"); self.preview_button.setAutoDefault(False); self.preview_button.clicked.connect(self.show_preview); layout.addWidget(self.preview_button)
            buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel); buttons.accepted.connect(self.accept_checked); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
            self.mode.currentTextChanged.connect(self.mode_changed); self.mode_changed()
            self.ref1.advanced.toggled.connect(self.show_planes); self.ref2.advanced.toggled.connect(self.show_planes)
            self.show_planes()
        def mode_changed(self,*args):
            three=self.mode.currentText()=="Three components"
            self.ref2.setVisible(three); self.p2.setVisible(three and self.ref2.advanced.isChecked()); self.style.setEnabled(not three)
            if three:self.style.setCurrentText("Finger")
            self.show_planes()
        def values(self):
            mode=self.mode.currentText(); defs=[self.p1.values()]
            if mode=="Three components": defs.append(self.p2.values())
            return mode,defs,self.count.value(),self.depth.value(),self.clear.value(),self.style.currentText(),self.wall.value()
        def calc(self):
            mode,defs,count,depth,c,style,m=self.values(); p=make_frame(*defs[0])
            if mode=="Three components": return three_joint(self.body.Tip.Shape,p,make_frame(*defs[1]),count,depth,c,m)
            return plane_joint(self.body.Tip.Shape,p,count,depth,c,style,m),"Two components"
        def restore(self,*args):
            self.preview.clear();self.body.Visibility=self.original_visibility
        def show_planes(self,*args):
            try:
                self.restore()
                mode,defs,*_=self.values()
                for definition in defs:
                    p=make_frame(*definition)
                    local=transformed(self.body.Tip.Shape,p.inverse())
                    bb=local.BoundBox
                    pad=max(1.,.04*max(bb.XLength,bb.YLength,bb.ZLength))
                    points=[p.multVec(App.Vector(0,y,z)) for y,z in ((bb.YMin-pad,bb.ZMin-pad),(bb.YMax+pad,bb.ZMin-pad),(bb.YMax+pad,bb.ZMax+pad),(bb.YMin-pad,bb.ZMax+pad),(bb.YMin-pad,bb.ZMin-pad))]
                    self.preview.line(points)
            except Exception as e:
                if hasattr(self,"status"):self.status.setText(str(e))
        def show_preview(self,*args):
            try:
                self.restore()
                if self.viewmode.currentText()=="Original / cutting planes":self.show_planes();return
                parts,order=self.calc(); self.preview.clear();self.body.Visibility=False
                mode,defs,*_=self.values(); p=make_frame(*defs[0]); n=p.Rotation.multVec(App.Vector(1,0,0)); spread=self.spread.value() if self.viewmode.currentText()=="Exploded" else 0.
                offsets=[-n*spread,n*spread] if len(parts)==2 else [App.Vector(),n*spread,make_frame(*defs[1]).Rotation.multVec(App.Vector(1,0,0))*spread]
                for s,color,offset in zip(parts,[(.25,.65,.9),(.95,.65,.22),(.3,.8,.45)],offsets): self.preview.mesh(s,color,offset)
                self.status.setText("Valid solids; no final overlap. Sampled assembly: "+order)
            except Exception as e: self.show_planes(); self.status.setText("Preview failed: "+str(e))
        def accept_checked(self):
            try: self.calc(); self.accept()
            except Exception as e:self.status.setText(str(e))
    class SpatialCommand:
        def GetResources(self):
            return {"Pixmap":os.path.join(os.path.dirname(__file__),"spatial.svg"),"MenuText":"Spatial interlock","ToolTip":"Split with arbitrary planar orientation or create three coordinated components"}
        def IsActive(self):
            try: selected_bodies(1); return True
            except ValueError:return False
        def Activated(self):
            try:
                body,=selected_bodies(1); dialog=SpatialDialog(body)
                from kpb_interlock_tasks import show
                show(dialog,lambda:create_spatial(body,*dialog.values()),dialog.restore)
            except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Spatial interlock",str(e))
