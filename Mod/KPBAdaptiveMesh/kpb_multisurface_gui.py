"""Modeless dialog for continuous planar wall strips."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets,QtCore
from kpb_wrapped_patterns import PATTERNS,HINTS
from kpb_multisurface_core import strip,generate,StripFeature,classify_selection
from kpb_mesh_core import source_shape,reference_shapes,MeshView
from kpb_mesh_gui import Preview
from kpb_mesh_tasks import PreviewCache
import kpb_mesh_tasks as tasks


class Observer:
    def __init__(self,dialog):self.dialog=dialog
    def slotDeletedDocument(self,doc):
        if doc.Name==self.dialog.doc_name:self.dialog.invalidate_source(True)
    def slotDeletedObject(self,obj):
        try:
            if obj==self.dialog.source:self.dialog.invalidate_source(False)
        except Exception:pass

class Dialog(QtWidgets.QDialog):
    def __init__(self,source,names,faces):
        super().__init__(Gui.getMainWindow())
        self.source=source;self.names=names;self.doc_name=source.Document.Name;self.cache=PreviewCache();self._task=None
        self.invalid=False;self.cleaned=False;self.hidden=False
        self.saved=source.Visibility
        indices,top,bottom,data,ambiguous=classify_selection(faces,source_shape(source))
        rows,axis,width,height,closed,depth=data
        self.names=[names[i] for i in indices]
        self.selected_caps=(top,bottom)
        self.detected=depth
        self.preview=Preview()
        self.setWindowTitle("KPB Adaptive Mesh — Multi-surface 0.4.1")
        self.setWindowModality(QtCore.Qt.NonModal);self.resize(510,620)
        outer=QtWidgets.QVBoxLayout(self)
        scroll=QtWidgets.QScrollArea();scroll.setWidgetResizable(True)
        widget=QtWidgets.QWidget();form=QtWidgets.QFormLayout(widget);scroll.setWidget(widget);outer.addWidget(scroll,1)
        self.inputs={}
        self.summary=QtWidgets.QLabel("%d adjacent walls | %.2f × %.2f mm unfolded | %s | %s"%(len(rows),width,height,"closed loop" if closed else "open strip",("detected thickness %.2f mm"%depth) if depth else "enter wall thickness"))
        self.summary.setWordWrap(True);form.addRow(self.summary)
        if top or bottom:
            label=QtWidgets.QLabel("Selection classified: %d side faces + %s. End options preselected."%(len(indices),"both ends" if top and bottom else "upper end" if top else "lower end"))
            label.setWordWrap(True);form.addRow(label)
        if ambiguous:
            label=QtWidgets.QLabel("Multiple possible axes: chose the longest valid axis, preferring global Z on a tie. For another orientation, select side walls only and use the end options.")
            label.setWordWrap(True);form.addRow(label)
        def hint(text):
            w=QtWidgets.QLabel(text);w.setWordWrap(True)
            f=w.font();f.setPointSizeF(max(9.,f.pointSizeF()-1));w.setFont(f);w.setIndent(8);form.addRow(w)
        def num(key,label,val,lo,hi,suffix=" mm"):
            w=QtWidgets.QDoubleSpinBox();w.setDecimals(3);w.setRange(lo,hi);w.setValue(val);w.setSuffix(suffix)
            self.inputs[key]=w;form.addRow(label,w);w.valueChanged.connect(self.clear_preview)
        hint("One pattern is unfolded over the selected walls, then cut through their actual thickness with matching mitered or radial edges. No need to select faces in order. Source solid is retained.")
        w=QtWidgets.QComboBox();w.addItems(PATTERNS);self.inputs["Pattern"]=w;form.addRow("Pattern",w);w.currentIndexChanged.connect(self.clear_preview)
        num("Opening","Opening size",8,.1,100)
        opening_hint=QtWidgets.QLabel();opening_hint.setWordWrap(True);form.addRow(opening_hint)
        def update_hint(pattern):opening_hint.setText(HINTS[pattern]+" Dimensions at OUTER surface; closed loops compensate horizontal pitch.")
        self.inputs["Pattern"].currentTextChanged.connect(update_hint);update_hint(self.inputs["Pattern"].currentText())
        num("WallWidth","Web / wall width",1.2,.1,20)
        hint("Nominal ligament width at the outer surface. Inner corner geometry can be narrower; no minimum strength is certified.")
        num("Rim","End / perimeter rim",2,0,100)
        hint("Solid material at axial ends, and at the first/last wall of an open strip. A closed loop has no artificial side seam.")
        num("CornerRib","Corner reinforcement",0,0,30)
        hint("0 mm permits openings across folds. Positive values reserve a solid strip along each shared corner (total width across the two faces).")
        num("Thickness","Wall thickness",depth if depth else 3,.1,100)
        follow=QtWidgets.QCheckBox("Follow inferred wall thickness");follow.setChecked(depth>0);follow.setEnabled(depth>0)
        self.inputs["FollowThickness"]=follow;form.addRow(follow);self.inputs["Thickness"].setEnabled(not follow.isChecked())
        follow.toggled.connect(lambda on:self.inputs["Thickness"].setEnabled(not on));follow.toggled.connect(self.clear_preview)
        hint("Uncheck to specify depth manually if the thickness cannot be inferred. Consistent nominal planar wall thickness is required; rounded corners can vary locally.")
        num("PhasePercent","Pattern phase",0,0,100," %")
        hint("Shift the entire continuous pattern by a fraction of one horizontal cell pitch.")
        num("MinFragment","Minimum fragment",.5,0,10)
        hint("Discard tiny clipped openings by area (value squared). Corner-crossing fragments of retained cells stay connected.")
        heading=QtWidgets.QLabel("Optional end caps");font=heading.font();font.setBold(True);heading.setFont(font);form.addRow(heading)
        for key,label in (("IncludeTop","Include upper end / top"),("IncludeBottom","Include lower end / bottom")):
            w=QtWidgets.QCheckBox(label);w.setEnabled(closed);w.setChecked(top if key=="IncludeTop" else bottom);self.inputs[key]=w;form.addRow(w);w.toggled.connect(self.clear_preview)
        hint("Select the complete side-wall loop, optionally with the exterior end faces. Selected ends are enabled automatically. Ends are located along the detected axis (not necessarily global Z). A solid end is perforated; an open end receives a fused mesh insert. End patterns are individually centred, not phase-matched across all edges.")
        num("CapRim","End-cap rim",2,.1,100)
        hint("Additional solid rim within the inner end region. Side-wall rim automatically grows as needed to preserve the connection.")
        num("CapThickness","Open-end mesh depth",0,0,100)
        hint("0 mm follows the side-wall thickness; positive values set the depth of new inserts only. Existing solid ends use their detected thickness.")
        num("CapRotation","End pattern rotation",0,-180,180,"°")
        hint("Rotate both end patterns within their own planes.")
        hint("Supported: adjacent planar walls, chamfers and convex cylindrical fillets of matching height. Select the transition faces too. Rounded corners need matching inner arcs and consistent nominal planar wall thickness. Inner and outer radii may differ or be equal; local corner thickness can vary. Existing holes are not supported in this mode.")
        self.auto_update=QtWidgets.QCheckBox("Auto-update when source changes");self.auto_update.setChecked(False);form.addRow(self.auto_update)
        hint("Off: keep the saved mesh while editing. Use Rebuild selected mesh before export.")
        self.status=QtWidgets.QLabel("Orbit, pan and zoom normally. Click Preview before creating.");self.status.setWordWrap(True);outer.addWidget(self.status)
        for name,slot in (("Preview / validate",self.show_preview),("Clear preview / show original",self.clear_preview)):
            w=QtWidgets.QPushButton(name);w.clicked.connect(slot);outer.addWidget(w)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.create);buttons.rejected.connect(self.reject);outer.addWidget(buttons)
        self.finished.connect(self.cleanup)
        self.observer=Observer(self);App.addDocumentObserver(self.observer)
    def settings(self):
        return {k:(w.currentText() if isinstance(w,QtWidgets.QComboBox) else w.isChecked() if isinstance(w,QtWidgets.QCheckBox) else w.value()) for k,w in self.inputs.items()}
    def resolve(self):
        if self.invalid or App.ActiveDocument is None or App.ActiveDocument.Name!=self.doc_name:raise ValueError("Return to the source document.")
        return reference_shapes(self.source,self.names),source_shape(self.source)
    def calculate(self):
        return self.cache.calculate(self.source,self.names,self.settings,self.calculate_uncached)
    def calculate_uncached(self):
        f,s=self.resolve();v=self.settings()
        return generate(f,s,v["Opening"],v["WallWidth"],v["Rim"],v["Thickness"],v["CornerRib"],v["Pattern"],v["PhasePercent"],v["MinFragment"],v["FollowThickness"],v["IncludeTop"],v["IncludeBottom"],v["CapRim"],v["CapThickness"],v["CapRotation"])
    def clear_preview(self,*args):
        if not self.invalid:self.preview.clear()
        if self.hidden and not self.invalid:
            try:self.source.Visibility=self.saved
            except Exception:pass
        self.hidden=False
    def show_preview(self,*args):
        try:
            self.clear_preview();shape,report=self.calculate()
            self.preview.draw(shape);self.saved=self.source.Visibility;self.source.Visibility=False;self.hidden=True
            self.status.setText("Valid — "+report)
        except Exception as e:
            self.clear_preview();self.status.setText(str(e))
    def invalidate_source(self,document_closed):
        if not document_closed:self.clear_preview()
        self.invalid=True
        if self._task:self._task.source_invalidated()
        else:QtCore.QTimer.singleShot(0,self.reject)
    def cleanup(self,*args):
        if self.cleaned:return
        self.cleaned=True;self.cache.clear()
        if not self.invalid:self.clear_preview();self.preview.close()
        try:App.removeDocumentObserver(self.observer)
        except Exception:pass
    def create(self):
        doc=None;started=False
        try:
            self.clear_preview();result=self.calculate();prepared=self.cache.prepared(self.source,self.names,result)
            doc=self.source.Document;doc.openTransaction("Create continuous wall mesh");started=True
            obj=doc.addObject("Part::FeaturePython","MultiSurfaceMesh")
            proxy=StripFeature(obj,self.source,self.names,self.settings());MeshView(obj.ViewObject)
            obj.AutoUpdate=self.auto_update.isChecked();proxy._prepared=prepared
            doc.recompute([obj])
            if obj.Shape.isNull() or not obj.Shape.isValid() or not obj.Status.startswith("Current"):raise ValueError(obj.Status)
            doc.commitTransaction();started=False
            self.cleanup();self.source.Visibility=False;obj.Visibility=True
            Gui.Selection.clearSelection();Gui.Selection.addSelection(obj)
            return True
        except Exception as e:
            if started:doc.abortTransaction()
            self.status.setText(str(e))
            return False

def show(source,names,faces):
    if not tasks.idle():raise ValueError("Finish the active FreeCAD task first.")
    tasks.show(Dialog(source,names,faces))
