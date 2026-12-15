import os
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets, QtCore
from pivy import coin
from kpb_mesh_core import *
from kpb_mesh_tasks import PreviewCache
import kpb_mesh_tasks as tasks

class Preview:
    def __init__(self):
        self.graph=Gui.activeDocument().activeView().getSceneGraph()
        self.root=coin.SoSeparator();self.graph.addChild(self.root);self.closed=False
    def clear(self):
        if not self.closed:self.root.removeAllChildren()
    def close(self):
        if not self.closed:
            self.closed=True
            # Do not touch a scene graph after the view/document has closed.
            self.root.removeAllChildren()
            if self.graph.findChild(self.root)>=0:self.graph.removeChild(self.root)
    def draw(self,shape):
        self.clear()
        vertices,triangles=shape.tessellate(.30)
        pick=coin.SoPickStyle();pick.style=coin.SoPickStyle.UNPICKABLE
        mat=coin.SoMaterial();mat.diffuseColor.setValue(.25,.68,.83)
        coords=coin.SoCoordinate3();coords.point.setValues(0,len(vertices),[tuple(v) for v in vertices])
        mesh=coin.SoIndexedFaceSet()
        ids=[n for t in triangles for n in (*t,-1)];mesh.coordIndex.setValues(0,len(ids),ids)
        for node in (pick,mat,coords,mesh):self.root.addChild(node)

def capture():
    sel=Gui.Selection.getSelectionEx()
    if len(sel)!=1 or not sel[0].SubElementNames:
        raise ValueError("Ctrl/Cmd-select a planar face or closed loop edges, plus one thickness edge if needed, all on the same object.")
    s=sel[0];names=list(s.SubElementNames);source_shape(s.Object)
    return s.Object,names,reference_shapes(s.Object,names)

class Dialog(QtWidgets.QDialog):
    def __init__(self,source,names,shapes):
        super().__init__(Gui.getMainWindow())
        self.source=source;self.names=names;self.shapes=shapes;self.cache=PreviewCache();self._task=None
        solid=source_shape(source)
        default_mode=2 if likely_frame(shapes,solid) else (0 if solid.Solids else 1)
        self.face,self.direction,depth,self.point=resolve_mode(shapes,solid,MODES[default_mode])
        self.doc_name=source.Document.Name
        self.detected_depth=depth
        self.setWindowModality(QtCore.Qt.NonModal)
        self.preview=Preview();self.saved=source.Visibility;self.hidden=False;self.cleaned=False;self.invalid_source=False;self.source_name=source.Name
        self.setWindowTitle("KPB Adaptive Mesh 0.3.0")
        outer=QtWidgets.QVBoxLayout(self)
        scroll=QtWidgets.QScrollArea();scroll.setWidgetResizable(True)
        content=QtWidgets.QWidget();form=QtWidgets.QFormLayout(content)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        scroll.setWidget(content);outer.addWidget(scroll,1)
        self.hints={}
        self.resize(540,740)
        self.setMinimumSize(380,420)
        def hint(key,text):
            w=QtWidgets.QLabel(text);w.setWordWrap(True)
            font=w.font();font.setPointSizeF(max(9.,font.pointSizeF()-1.))
            w.setFont(font);w.setIndent(8)
            form.addRow(w);self.hints[key]=w
        def heading(text):
            w=QtWidgets.QLabel(text);f=w.font();f.setBold(True);w.setFont(f)
            form.addRow(w)
        note=QtWidgets.QLabel("Source: "+source.Label+" | "+", ".join(names)+"\nPlanar area: %.2f mm² | %s"%(self.face.Area,("Detected depth %.2f mm"%depth) if depth else "Depth not detected; enter manually."))
        note.setWordWrap(True);form.addRow(note);self.note=note
        nav=QtWidgets.QLabel("You can orbit, pan and zoom the 3D view while this panel is open.");nav.setWordWrap(True);form.addRow(nav)
        self.inputs={}
        def combo(key,label,options,index=0):
            w=QtWidgets.QComboBox();w.addItems(options);w.setCurrentIndex(index);self.inputs[key]=w;form.addRow(label,w);w.currentIndexChanged.connect(self.invalidate)
        def num(key,label,val,low=.1,high=1000,unit=" mm"):
            w=QtWidgets.QDoubleSpinBox();w.setDecimals(3);w.setRange(low,high);w.setValue(val);w.setSuffix(unit);self.inputs[key]=w;form.addRow(label,w);w.valueChanged.connect(self.invalidate)
        heading("Geometry and operation")
        combo("OutputMode","Operation",MODES,default_mode)
        self.mode_note=QtWidgets.QLabel();self.mode_note.setWordWrap(True);form.addRow(self.mode_note)
        hint("Boundary","Select a planar frame face or a closed planar inner loop (straight or curved edges). Only the chosen opening is filled; all others are excluded.")
        self.opening_choices=QtWidgets.QComboBox()
        self.opening_choices.setToolTip("Choose which opening to mesh. All other holes stay empty.")
        self.opening_label=QtWidgets.QLabel("Target opening")
        form.addRow(self.opening_label,self.opening_choices)
        self.excluded_note=QtWidgets.QLabel();self.excluded_note.setWordWrap(True);form.addRow(self.excluded_note)
        self.opening_choices.currentIndexChanged.connect(self.opening_changed)
        self.openings=face_openings(shapes,solid)
        self.populate_openings()
        heading("Mesh dimensions")
        combo("Pattern","Pattern",PATTERNS)
        hint("Pattern","Honeycomb: hexagonal openings.")
        num("Opening","Opening size",8)
        hint("Opening","Clear distance between opposite flat sides of a hexagonal hole.")
        num("WallWidth","Web / wall width",1.2)
        hint("WallWidth","Nominal width of solid material between adjacent holes; not the extrusion depth.")
        num("Perimeter","Additional perimeter",0 if default_mode==2 else 2,0)
        hint("Perimeter","Solid rim inside the selected outline. Use 0 mm to mesh directly into an existing frame; an insert may benefit from its own rim.")
        num("Thickness","Extrusion thickness",depth if depth else 0,0)
        hint("Thickness","Mesh depth perpendicular to the selected plane; not the width of the webs.")
        follow=QtWidgets.QCheckBox("Follow selected / inferred thickness");follow.setChecked(depth>EPS);follow.setEnabled(depth>EPS)
        self.inputs["FollowSelectedThickness"]=follow;form.addRow(follow)
        hint("FollowSelectedThickness","Keep depth linked to the selected straight thickness edge or inferred opposite face. Uncheck to enter your own value.")
        self.inputs["Thickness"].setEnabled(not follow.isChecked())
        follow.toggled.connect(lambda on:self.inputs["Thickness"].setEnabled(not on))
        follow.toggled.connect(lambda on:self.inputs["Thickness"].setValue(self.detected_depth) if on else None)
        follow.toggled.connect(self.invalidate)
        heading("Alignment and edge treatment")
        num("Rotation","Pattern rotation",0,-180,180,"°")
        hint("Rotation","Rotate the pattern within the selected plane, without rotating the frame.")
        combo("Centre","Centre alignment",CENTRES,2 if self.point is not None else 0)
        hint("Centre","Area centroid: geometric centre of the selected region. Bounding box: midpoint of its overall extents. User-defined: a preselected vertex on the plane.")
        combo("Phase","Pattern phase",PHASES)
        hint("Phase","Cell centre: an opening centred at the origin. Offset: shift by half the horizontal pattern pitch, without moving the frame.")
        combo("BoundaryTreatment","Boundary treatment",TREATMENTS)
        hint("BoundaryTreatment","Trim cells: allow partial holes along straight or curved boundaries. Complete cells only: omit partial holes, leaving more material.")
        num("MinFragment","Min. fragment size (area filter)",1,0,20)
        hint("MinFragment","Suppress openings smaller than this value squared. For example, 1 mm means discard holes below 1 mm². This is not a minimum wall-width check.")
        w=QtWidgets.QCheckBox("Reverse extrusion direction");self.inputs["ReverseDirection"]=w;form.addRow(w);w.toggled.connect(self.invalidate)
        hint("ReverseDirection","Extrude towards the opposite side of the selected plane. Use if the preview extends away from the desired frame.")
        self.auto_update=QtWidgets.QCheckBox("Auto-update when source changes");self.auto_update.setChecked(False);form.addRow(self.auto_update)
        hint("AutoUpdate","Off: keep the saved mesh during editing. Use Rebuild selected mesh before export.")
        self.status=QtWidgets.QLabel("Click Preview to check the geometry before creating it.")
        self.status.setWordWrap(True);outer.addWidget(self.status)
        tips={"Opening":"Clear opening: hexagon across flats; square/triangle side; circle diameter; slot width.",
              "WallWidth":"Nominal material between adjacent openings.",
              "Perimeter":"Additional solid rim INSIDE selected outline. Set zero for an existing frame.",
              "Phase":"Cell centre: opening centred on origin. Offset: shift the pattern by half the horizontal pitch.",
              "MinFragment":"Suppress partial openings with area below this value squared.",
              "Centre":"Area centroid, local bounding box midpoint, or preselected vertex.",
              "BoundaryTreatment":"Clip openings to the boundary or omit incomplete openings.",
              "Thickness":"Depth normal to boundary plane.","Rotation":"Rotate pattern in the boundary plane."}
        for k,v in tips.items():self.inputs[k].setToolTip(v)
        self.inputs["OutputMode"].currentIndexChanged.connect(self.mode_changed)
        self.previous_mode=default_mode
        self.update_mode_note()
        self.update_opening_note()
        self.inputs["Pattern"].currentTextChanged.connect(self.update_pattern_hint)
        self.update_pattern_hint(self.inputs["Pattern"].currentText())
        clear=QtWidgets.QPushButton("Clear preview / show original");clear.clicked.connect(self.invalidate);outer.addWidget(clear)
        button=QtWidgets.QPushButton("Preview / validate geometry");button.clicked.connect(self.show_preview);button.setAutoDefault(False);outer.addWidget(button)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel);buttons.accepted.connect(self.create);buttons.rejected.connect(self.reject);outer.addWidget(buttons)
        self.finished.connect(self.cleanup)
        self.observer=DocumentObserver(self)
        App.addDocumentObserver(self.observer)
    def populate_openings(self):
        old=max(0,self.opening_choices.currentIndex())
        self.opening_choices.blockSignals(True);self.opening_choices.clear()
        for i,h in enumerate(self.openings):
            c=h.CenterOfMass
            self.opening_choices.addItem("Opening %d%s — %.2f mm²"%(i+1," (largest)" if i==0 else "",h.Area))
            self.opening_choices.setItemData(i,"Centre: (%.2f, %.2f, %.2f) mm"%(c.x,c.y,c.z),QtCore.Qt.ToolTipRole)
        if self.openings:self.opening_choices.setCurrentIndex(min(old,len(self.openings)-1))
        self.opening_choices.blockSignals(False)
    def target_index(self):
        return max(0,self.opening_choices.currentIndex())
    def update_opening_note(self):
        active=self.inputs["OutputMode"].currentText() in FRAME_MODES
        self.opening_choices.setVisible(active and bool(self.openings))
        self.opening_label.setVisible(active and bool(self.openings))
        self.excluded_note.setVisible(active)
        if not active:return
        if not self.openings:
            self.excluded_note.setText("Selected edge loop only; other frame openings remain untouched.");return
        excluded=[(i,h) for i,h in enumerate(self.openings) if i!=self.target_index()]
        self.excluded_note.setText("Excluded openings: "+(", ".join("%d (%.2f mm²)"%(i+1,h.Area) for i,h in excluded) if excluded else "none")+". Existing screw holes and their mounting material remain unchanged.")
    def opening_changed(self,*args):
        self.invalidate();self.update_opening_note()
        try:self.refresh_reference()
        except Exception as e:self.status.setText(str(e))
    def update_pattern_hint(self,pattern):
        descriptions={
            "Honeycomb":("Hexagonal openings in staggered columns.","Clear distance between opposite flat sides of the hexagonal hole."),
            "Square":("Square openings in aligned rows and columns.","Clear side length of each square."),
            "Diamond":("Square openings rotated by 45° before the extra pattern rotation.","Clear side length, not corner-to-corner diagonal."),
            "Circular":("Circular holes in staggered rows.","Clear diameter of each circular hole."),
            "Triangular":("Alternating triangular holes.","Clear side length of each triangle."),
            "Slotted":("Elongated rounded slots.","Clear width of each slot; total length is three times the width.")}
        a,b=descriptions[pattern]
        self.hints["Pattern"].setText(a);self.hints["Opening"].setText(b)
    def update_mode_note(self):
        index=self.inputs["OutputMode"].currentIndex()
        self.mode_note.setText(["Cut openings through existing material (original retained).",
                                "Make a new perforated panel from the selected outline.",
                                "Add mesh inside an existing opening and fuse it to the frame; no frame material removed.",
                                "Add a separate insert inside the opening; original frame stays visible. Exact nominal fit; no clearance allowance."][index])
    def mode_changed(self,*args):
        index=self.inputs["OutputMode"].currentIndex()
        if index>=2 and self.previous_mode<2:self.inputs["Perimeter"].setValue(0 if index==2 else 1.2)
        elif index<2 and self.previous_mode>=2:self.inputs["Perimeter"].setValue(2)
        self.previous_mode=index
        self.update_mode_note()
        self.update_opening_note()
        try:
            self.refresh_reference()
            f=self.inputs["FollowSelectedThickness"]
            f.setEnabled(self.detected_depth>EPS)
            if self.detected_depth<=EPS:f.setChecked(False)
            elif f.isChecked() or self.inputs["Thickness"].value()<=EPS:
                f.setChecked(True);self.inputs["Thickness"].setValue(self.detected_depth)
        except Exception as e:self.status.setText(str(e))
    def refresh_reference(self):
        if self.invalid_source or self.doc_name not in App.listDocuments():raise ValueError("Source document closed or source deleted.")
        if App.ActiveDocument is None or App.ActiveDocument.Name!=self.doc_name:
            raise ValueError("Return to the source document before previewing or creating the mesh.")
        if App.getDocument(self.doc_name).getObject(self.source_name) is None:raise ValueError("Source object deleted.")
        solid=source_shape(self.source)
        self.shapes=reference_shapes(self.source,self.names)
        self.openings=face_openings(self.shapes,solid)
        self.populate_openings();self.update_opening_note()
        self.face,self.direction,self.detected_depth,self.point=resolve_mode(self.shapes,solid,self.inputs["OutputMode"].currentText(),self.target_index())
        self.note.setText("Source: "+self.source.Label+" | "+", ".join(self.names)+"\nBoundary area: %.2f mm² | %s"%(self.face.Area,("Detected depth %.2f mm"%self.detected_depth) if self.detected_depth>EPS else "Enter depth manually."))
        return solid
    def settings(self):
        result={}
        for k,w in self.inputs.items():
            result[k]=w.currentText() if isinstance(w,QtWidgets.QComboBox) else w.isChecked() if isinstance(w,QtWidgets.QCheckBox) else w.value()
        result["TargetOpeningIndex"]=self.target_index()
        return result
    def invalidate(self,*args):
        if not self.invalid_source:self.preview.clear()
        if self.hidden and not self.invalid_source:
            try:self.source.Visibility=self.saved
            except Exception:pass
            self.hidden=False
    def calculate(self):
        return self.cache.calculate(self.source,self.names,self.settings,self.calculate_uncached)
    def calculate_uncached(self):
        solid=self.refresh_reference()
        s=self.settings()
        if s["FollowSelectedThickness"]:
            if self.detected_depth<=EPS:raise ValueError("Thickness unavailable; disable automatic thickness.")
            if abs(s["Thickness"]-self.detected_depth)>EPS:self.inputs["Thickness"].setValue(self.detected_depth)
            s["Thickness"]=self.detected_depth
        return geometry(self.face,self.direction,s["Thickness"],solid,s["Pattern"],s["Opening"],s["WallWidth"],s["Perimeter"],s["Rotation"],s["Centre"],s["Phase"],s["BoundaryTreatment"],s["MinFragment"],s["OutputMode"],self.point,s["ReverseDirection"])
    def show_preview(self):
        try:
            self.invalidate();shape,stats=self.calculate()
            mode=self.inputs["OutputMode"].currentText()
            self.preview.draw(shape)
            if mode!=FRAME_MODES[1]:
                self.saved=self.source.Visibility;self.source.Visibility=False;self.hidden=True
            self.status.setText("Valid geometry | "+report(stats,mode))
        except Exception as e:self.status.setText(str(e))
    def cleanup(self,*args):
        if self.cleaned:return
        self.cleaned=True;self.cache.clear()
        try:App.removeDocumentObserver(self.observer)
        except Exception:pass
        if not self.invalid_source:
            self.invalidate();self.preview.close()
        self.hidden=False
    def source_invalidated(self,document_closing=False):
        if self.cleaned or self.invalid_source:return
        # The observer may be called while FreeCAD is tearing down objects.
        # Defer closing the dialog rather than reentering document teardown.
        if not document_closing:
            try:self.preview.close()
            except Exception:pass
        self.invalid_source=True
        if self._task:self._task.source_invalidated()
        else:QtCore.QTimer.singleShot(0,self.reject)
    def create(self):
        doc=None
        started=False
        try:
            result=self.calculate();prepared=self.cache.prepared(self.source,self.names,result)
            self.invalidate()
            doc=App.getDocument(self.doc_name)
            s=self.settings();depth=s.pop("Thickness")
            doc.openTransaction("Create adaptive mesh");started=True
            obj=doc.addObject("Part::FeaturePython","AdaptiveMesh")
            proxy=MeshFeature(obj,self.source,self.names,depth,s);MeshView(obj.ViewObject)
            obj.AutoUpdate=self.auto_update.isChecked();proxy._prepared=prepared
            doc.recompute([obj])
            if obj.Shape.isNull() or not obj.Shape.isValid() or not obj.UpdateStatus.startswith("Current"):raise ValueError(obj.Report)
            doc.commitTransaction();started=False
            self.cleanup()
            if s["OutputMode"]!=FRAME_MODES[1]:self.source.Visibility=False
            else:self.source.Visibility=True
            obj.Visibility=True
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(obj)
            return True
        except Exception as e:
            try:
                if started:doc.abortTransaction()
            except Exception:pass
            self.status.setText(str(e))
            return False

class DocumentObserver:
    def __init__(self,dialog):self.dialog=dialog
    def slotDeletedDocument(self,doc):
        if doc.Name==self.dialog.doc_name:self.dialog.source_invalidated(True)
    def slotDeletedObject(self,obj):
        try:
            if obj==self.dialog.source:self.dialog.source_invalidated()
        except Exception:pass


class Command:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"mesh.svg"),"MenuText":"Generate adaptive mesh","ToolTip":"Select one planar or cylindrical face, a closed planar edge loop, or adjacent rectangular wall faces for a continuous mesh."}
    def IsActive(self):return App.ActiveDocument is not None and tasks.idle()
    def Activated(self):
        try:
            if not tasks.idle():raise ValueError("Finish the active FreeCAD task first.")
            source,names,shapes=capture()
            if len(shapes)>1 and all(isinstance(q,Part.Face) for q in shapes):
                from kpb_multisurface_gui import show
                show(source,names,shapes);return
            if len(shapes)==1 and isinstance(shapes[0],Part.Face) and isinstance(shapes[0].Surface,Part.Cylinder):
                from kpb_cylindrical_gui import show
                show(source,names[0],"Mesh");return
            dlg=Dialog(source,names,shapes)
            tasks.show(dlg)
        except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Adaptive Mesh",str(e))

def selected_mesh():
    def is_mesh(o):
        q=getattr(o,"Proxy",None)
        return isinstance(q,MeshFeature) or type(q).__name__=="StripFeature" and type(q).__module__=="kpb_multisurface_core" or type(q).__name__=="CylFeature" and type(q).__module__=="kpb_cylindrical_core" and getattr(o,"Kind","")=="Mesh"
    matches=[o for o in Gui.Selection.getSelection() if is_mesh(o)]
    if len(matches)!=1:raise ValueError("Select exactly one AdaptiveMesh object.")
    return matches[0]

class MaintenanceCommand:
    def __init__(self,action):self.action=action
    def GetResources(self):
        labels={"rebuild":"Rebuild selected mesh","reassign":"Reassign mesh references","freeze":"Create independent mesh copy"}
        tips={"rebuild":"Recompute once, even with AutoUpdate disabled.","reassign":"Select the mesh plus a new source face/edge loop (Cmd/Ctrl-click). Select the intended opening rank in the mesh properties before rebuilding.","freeze":"Make a standalone nonparametric copy of a current mesh."}
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"mesh.svg"),"MenuText":labels[self.action],"ToolTip":tips[self.action]}
    def IsActive(self):return App.ActiveDocument is not None and tasks.idle()
    def Activated(self):
        doc=None;started=False
        try:
            if not tasks.idle():raise ValueError("Finish the active FreeCAD task first.")
            obj=selected_mesh();doc=obj.Document;proxy=obj.Proxy
            if isinstance(proxy,MeshFeature):proxy.add_controls(obj)
            def status():return str(obj.UpdateStatus if "UpdateStatus" in obj.PropertiesList else obj.Status)
            if self.action=="freeze":
                if not status().startswith("Current") or obj.Shape.isNull():
                    raise ValueError("Rebuild the mesh successfully before making an independent copy.")
                doc.openTransaction("Freeze adaptive mesh");started=True
                copy=doc.addObject("Part::Feature","FrozenAdaptiveMesh")
                copy.Label=obj.Label+" (independent)"
                copy.Shape=world_shape(obj,obj.Shape)
                doc.commitTransaction();started=False
                obj.Visibility=False;copy.Visibility=True
                Gui.Selection.clearSelection();Gui.Selection.addSelection(copy)
                return
            if self.action=="reassign":
                if not isinstance(proxy,MeshFeature):raise ValueError("Reference reassignment supports planar meshes only.")
                selected=[s for s in Gui.Selection.getSelectionEx() if s.Object!=obj and s.SubElementNames]
                if len(selected)!=1:raise ValueError("Cmd/Ctrl-select one mesh and the new source face or loop.")
                source=selected[0].Object;names=list(selected[0].SubElementNames)
                if source.Document!=doc or source==obj or obj in source.OutListRecursive:
                    raise ValueError("Reference must be in the same document and must not create a dependency cycle.")
                solid=source_shape(source);shapes=reference_shapes(source,names)
                holes=face_openings(shapes,solid)
                index=obj.TargetOpeningIndex
                if str(obj.OutputMode) in FRAME_MODES and holes:
                    labels=["Opening %d — %.2f mm²"%(i+1,h.Area) for i,h in enumerate(holes)]
                    answer,ok=QtWidgets.QInputDialog.getItem(Gui.getMainWindow(),"Target opening","Select the intended opening; all others remain empty.",labels,min(max(0,index),len(labels)-1),False)
                    if not ok:return
                    index=labels.index(answer)
                resolve_mode(shapes,solid,str(obj.OutputMode),index)
                doc.openTransaction("Reassign adaptive mesh");started=True
                obj.References=(source,names);obj.TargetOpeningIndex=index;obj.ReferenceSignature=""
            else:
                doc.openTransaction("Rebuild adaptive mesh");started=True
            proxy._force_update=True;obj.touch();doc.recompute([obj])
            if not status().startswith("Current"):
                message=status()
                if self.action=="reassign":
                    doc.abortTransaction();started=False
                else:
                    doc.commitTransaction();started=False
                raise ValueError(message)
            doc.commitTransaction();started=False
        except Exception as e:
            if started:
                try:doc.abortTransaction()
                except Exception:pass
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Adaptive Mesh",str(e))

_registered=False
def register():
    global _registered
    if not _registered:
        Gui.addCommand("KPB_AdaptiveMesh",Command())
        for action in ("rebuild","reassign","freeze"):
            Gui.addCommand("KPB_AdaptiveMesh_"+action,MaintenanceCommand(action))
        _registered=True
