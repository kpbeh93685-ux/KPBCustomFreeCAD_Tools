import os
import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtWidgets,QtCore
from kpb_wrapped_patterns import PATTERNS,HINTS
from kpb_cylindrical_core import tube,mesh,interlock,CylFeature
from kpb_mesh_core import source_shape,reference_shapes,MeshView
from kpb_mesh_tasks import PreviewCache
import kpb_mesh_tasks as tasks


def selected():
    records=Gui.Selection.getSelectionEx()
    if len(records)!=1 or len(records[0].SubElementNames)!=1:
        raise ValueError("Select exactly one outer cylindrical side face.")
    o=records[0].Object;n=records[0].SubElementNames[0]
    f=reference_shapes(o,[n])[0]
    if not isinstance(f,Part.Face) or not isinstance(f.Surface,Part.Cylinder):
        raise ValueError("Select an outer cylindrical side face.")
    return o,n,f

class Dialog(QtWidgets.QDialog):
    def __init__(self,source,name,kind):
        super().__init__(Gui.getMainWindow())
        self.source=source;self.name=name;self.kind=kind;self.doc=source.Document;self.cache=PreviewCache();self._task=None;self.cleaned=False
        self.setWindowTitle("KPB Cylindrical "+("Mesh" if kind=="Mesh" else "Interlock")+" 0.2 — experimental")
        self.setWindowModality(QtCore.Qt.NonModal)
        self.resize(485,430)
        self.saved=source.Visibility;self.preview_objects=[];self.invalid=False
        layout=QtWidgets.QVBoxLayout(self);form=QtWidgets.QFormLayout();layout.addLayout(form)
        c,r,R,u0,u1,z0,z1,shell=self.resolve()[2]
        note=QtWidgets.QLabel("Outer radius %.3f mm | wall %.3f mm | height %.3f mm | span %.1f°"%(R,R-r,z1-z0,(u1-u0)*180/3.141592653589793))
        note.setWordWrap(True);layout.addWidget(note)
        self.fields={}
        def hint(text):
            w=QtWidgets.QLabel(text);w.setWordWrap(True);form.addRow(w)
        def number(key,label,value,lo,hi,suffix=" mm",integer=False):
            w=QtWidgets.QSpinBox() if integer else QtWidgets.QDoubleSpinBox()
            if not integer:w.setDecimals(3)
            w.setRange(lo,hi);w.setValue(value);w.setSuffix(suffix)
            w.valueChanged.connect(self.clear_preview);form.addRow(label,w);self.fields[key]=w
        def combo(key,label,options):
            w=QtWidgets.QComboBox();w.addItems(options);w.currentIndexChanged.connect(self.clear_preview)
            form.addRow(label,w);self.fields[key]=w
        if kind=="Mesh":
            combo("Operation","Operation",["Perforate source","Separate shell"])
            hint("Perforate copies and cuts the selected tube; Separate shell generates just the selected cylindrical wall. Only untrimmed hollow cylindrical faces are supported.")
            combo("Pattern","Pattern",PATTERNS)
            number("Opening","Opening size",8.,.1,100.)
            opening_hint=QtWidgets.QLabel();opening_hint.setWordWrap(True);form.addRow(opening_hint)
            def update_hint(pattern):opening_hint.setText(HINTS[pattern]+" Dimensions at mid-wall radius.")
            self.fields["Pattern"].currentTextChanged.connect(update_hint);update_hint(self.fields["Pattern"].currentText())
            number("WallWidth","Web width",1.2,.1,20.)
            hint("Nominal material between openings. Full cylinders adjust circumferential spacing slightly to close the seam.")
            number("Rim","Solid rim",2.,0.,100.)
            hint("Keep complete openings inside the rim; axial ends stay solid. Partial cylinders also keep side rims.")
            number("SeamAngle","Seam angle",0.,-360.,360.,"°")
            hint("Pattern phase around a full cylinder. Leave zero for a partial cylinder.")
        else:
            hint("Split a uniform 360° hollow tube into two axial sections, with matching circumferentially distributed fingers. Edit the lower section to update both parts. Existing planar joints are unchanged.")
            number("SplitPercent","Split position",50.,1.,99.," %")
            hint("Distance along the cylinder axis, as a percentage of its height.")
            number("FingerCount","Finger count",8,1,48,"",True)
            number("Depth","Axial finger depth",3.,.1,100.)
            number("Clearance","Clearance per flank",.1,0.,5.)
            hint("Nominal tangential clearance at mid-wall; axial tip clearance uses the same value.")
            number("MinimumWall","Minimum material",.8,.1,20.)
            hint("Reject joints that leave insufficient material. Geometry checks do not certify strength or printing tolerance.")
        self.auto_update=QtWidgets.QCheckBox("Auto-update when source changes");self.auto_update.setChecked(kind!="Mesh");layout.addWidget(self.auto_update)
        self.auto_update.setToolTip("Off: keep saved geometry during source edits.")
        self.auto_update.setVisible(kind=="Mesh")
        self.status=QtWidgets.QLabel("Preview before creating. Original source is retained.");self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for label,slot in (("Preview / validate",self.preview),("Clear preview",self.clear_preview)):
            w=QtWidgets.QPushButton(label);w.clicked.connect(slot);layout.addWidget(w)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.create);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
        self.finished.connect(self.clear_preview)
        self.observer=Observer(self);App.addDocumentObserver(self.observer)
        self.finished.connect(self.remove_observer)
    def cleanup(self,*args):
        if self.cleaned:return
        self.cleaned=True;self.cache.clear();self.clear_preview();self.remove_observer()
    def invalidate_source(self,document_closed):
        if self.cleaned or self.invalid:return
        if not document_closed:self.clear_preview()
        self.invalid=True
        if self._task:self._task.source_invalidated()
        else:QtCore.QTimer.singleShot(0,self.reject)
    def remove_observer(self,*args):
        try:App.removeDocumentObserver(self.observer)
        except Exception:pass
    def resolve(self):
        if self.invalid:raise ValueError("Source is no longer available.")
        if App.ActiveDocument!=self.doc:raise ValueError("Return to the source document.")
        s=source_shape(self.source);f=reference_shapes(self.source,[self.name])[0]
        return f,s,tube(f,s)
    def settings(self):
        return {k:(w.currentText() if isinstance(w,QtWidgets.QComboBox) else w.value()) for k,w in self.fields.items()}
    def calculate(self):
        return self.cache.calculate(self.source,[self.name],self.settings,self.calculate_uncached)
    def calculate_uncached(self):
        f,s,_=self.resolve();v=self.settings()
        if self.kind=="Mesh":
            a,report=mesh(f,s,v["Pattern"],v["Opening"],v["WallWidth"],v["Rim"],v["SeamAngle"],v["Operation"])
            return [a],report
        a,b,report=interlock(f,s,v["SplitPercent"],v["FingerCount"],v["Depth"],v["Clearance"],v["MinimumWall"])
        return [a,b],report
    def clear_preview(self,*args):
        # Temporary scene graph geometry only; no document objects created.
        for root in self.preview_objects:
            try:
                if not self.invalid:root.close()
            except Exception:pass
        self.preview_objects=[]
        if not self.invalid:
            try:self.source.Visibility=self.saved
            except Exception:pass
    def preview(self,*args):
        from kpb_interlock_gui import Preview
        try:
            self.clear_preview();parts,report=self.calculate()
            p=Preview();self.preview_objects.append(p)
            for i,s in enumerate(parts):p.mesh(s,[(.25,.65,.9),(.95,.65,.22)][i],App.Vector())
            self.saved=self.source.Visibility;self.source.Visibility=False
            self.status.setText("Valid geometry — "+report)
        except Exception as e:
            self.clear_preview();self.status.setText(str(e))
    def create(self):
        started=False
        try:
            self.clear_preview();parts,report=self.calculate();settings=self.settings()
            self.doc.openTransaction("Create cylindrical "+self.kind.lower());started=True
            kinds=["Mesh"] if self.kind=="Mesh" else ["Lower","Upper"]
            result=[]
            for kind in kinds:
                obj=self.doc.addObject("Part::FeaturePython","Cylindrical"+kind)
                proxy=CylFeature(obj,self.source,self.name,kind,settings,result[0] if kind=="Upper" else None);MeshView(obj.ViewObject)
                if kind!="Upper":obj.AutoUpdate=self.auto_update.isChecked()
                if kind=="Mesh":proxy._prepared=self.cache.prepared(self.source,[self.name],(parts[0],report))
                result.append(obj)
            self.doc.recompute(result)
            if any(o.Shape.isNull() or not o.Shape.isValid() or not o.Status.startswith("Current") for o in result):
                raise ValueError("Feature recompute failed.")
            self.doc.commitTransaction();started=False
            self.cleanup();self.source.Visibility=False
            for i,o in enumerate(result):
                o.Visibility=True;o.ViewObject.ShapeColor=[(.25,.65,.9),(.95,.65,.22)][i]
            return True
        except Exception as e:
            if started:self.doc.abortTransaction()
            self.status.setText(str(e))
            return False

class Observer:
    def __init__(self,dialog):self.dialog=dialog
    def slotDeletedDocument(self,doc):
        try:
            if doc==self.dialog.doc:
                self.dialog.invalidate_source(True)
        except Exception:pass
    def slotDeletedObject(self,obj):
        try:
            if obj==self.dialog.source:
                self.dialog.invalidate_source(False)
        except Exception:pass

def show(source,name,kind):
    if not tasks.idle():raise ValueError("Finish the active FreeCAD task first.")
    tasks.show(Dialog(source,name,kind))

class Command:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"cylinterlock.svg"),"MenuText":"Cylindrical interlock (experimental)","ToolTip":"Select an outer cylindrical face of a uniform hollow tube; split into two axial finger-jointed sections."}
    def IsActive(self):return App.ActiveDocument is not None and tasks.idle()
    def Activated(self):
        try:
            source,name,_=selected();show(source,name,"Interlock")
        except Exception as exc:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Cylindrical interlock",str(exc))
