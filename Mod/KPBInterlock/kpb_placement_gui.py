"""Selection-driven docked placement array editor."""
import os
import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore,QtWidgets
from pivy import coin
import kpb_placement_core as core
DIALOG=None
def selections():
    out=[]
    for sel in Gui.Selection.getSelectionEx():
        for name in (sel.SubElementNames or [""]):
            out.append((sel.Object,name))
    return out
def one():
    sel=selections()
    if len(sel)!=1: raise ValueError("Select exactly one object or one subelement in the model.")
    return sel[0]
def describe(pair):
    o,n=pair
    return o.Label+(" / "+n if n else "")
class Preview:
    def __init__(self):
        self.graph=None;self.root=None
        self.pick_root=None;self.pick_nodes=[];self.pick_view=None;self.pick_handle=None
        self.press=None;self.generation=0
    def detach_picker(self):
        view,handle=self.pick_view,self.pick_handle
        self.pick_view=None;self.pick_handle=None;self.press=None
        if view is not None and handle is not None:
            try:view.removeEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(),handle)
            except Exception:pass
    def clear(self):
        self.generation+=1
        self.detach_picker()
        self.pick_root=None;self.pick_nodes=[]
        if self.root is not None:
            try:
                if self.graph.findChild(self.root)>=0:self.graph.removeChild(self.root)
            except Exception:pass
        self.root=None;self.graph=None
    def draw(self,shape=None,anchor=None,targets=(),placed=(),outlines=(),selected_shape=None,labels=(),instances=()):
        self.clear()
        self.graph=Gui.activeDocument().activeView().getSceneGraph()
        self.root=coin.SoSeparator()
        pick=coin.SoPickStyle();pick.style=coin.SoPickStyle.UNPICKABLE;self.root.addChild(pick)
        self.pick_root=coin.SoSeparator()
        pickstyle=coin.SoPickStyle();pickstyle.style=coin.SoPickStyle.SHAPE;self.pick_root.addChild(pickstyle)
        triangle_count=0
        def mesh(sh,color,alpha,index=None):
            nonlocal triangle_count
            if sh is None:return
            vertices,triangles=sh.tessellate(.3)
            triangle_count+=len(triangles)
            if triangle_count>1500000:raise ValueError("Preview too complex; reduce instance count.")
            if not vertices:return
            group=coin.SoSeparator()
            mat=coin.SoMaterial();mat.diffuseColor.setValue(*color);mat.transparency.setValue(alpha)
            coords=coin.SoCoordinate3();coords.point.setValues(0,len(vertices),[tuple(v) for v in vertices])
            faces=coin.SoIndexedFaceSet();ids=[j for t in triangles for j in (*t,-1)];faces.coordIndex.setValues(0,len(ids),ids)
            for node in (mat,coords,faces):group.addChild(node)
            self.root.addChild(group)
            if index is not None:
                # Share the tessellation in a separate pick-only scene graph.
                # The rendered preview stays UNPICKABLE to FreeCAD selection.
                pickgroup=coin.SoSeparator()
                pickgroup.addChild(coords);pickgroup.addChild(faces)
                self.pick_root.addChild(pickgroup);self.pick_nodes.append((index,pickgroup))
        if instances:
            for index,sh,selected in instances:
                mesh(sh,(.88,.20,.85) if selected else (.2,.75,.85),.12 if selected else .48,index)
        else:
            mesh(shape,(.2,.75,.85),.48)
            mesh(selected_shape,(.88,.20,.85),.12)
        def overlay(color):
            g=coin.SoSeparator()
            if hasattr(coin,"SoDepthBuffer"):
                depth=coin.SoDepthBuffer();depth.test=False;depth.write=False;g.addChild(depth)
            light=coin.SoLightModel();light.model=coin.SoLightModel.BASE_COLOR;g.addChild(light)
            mat=coin.SoMaterial();mat.diffuseColor.setValue(*color);g.addChild(mat)
            return g
        def markers(points,color,size):
            if not points:return
            group=overlay(color)
            style=coin.SoDrawStyle();style.pointSize=size;group.addChild(style)
            coords=coin.SoCoordinate3();coords.point.setValues(0,len(points),[tuple(v) for v in points]);group.addChild(coords)
            pts=coin.SoPointSet();pts.numPoints=len(points);group.addChild(pts)
            self.root.addChild(group)
        for sh,color,width in outlines:
            edges=sh.Edges
            if not edges:continue
            group=overlay(color);style=coin.SoDrawStyle();style.lineWidth=width;group.addChild(style)
            vertices=[];counts=[]
            for edge in edges:
                pts=edge.discretize(Number=2 if isinstance(edge.Curve,Part.Line) else 32)
                vertices.extend(tuple(v) for v in pts);counts.append(len(pts))
            if vertices:
                coords=coin.SoCoordinate3();coords.point.setValues(0,len(vertices),vertices);group.addChild(coords)
                line=coin.SoLineSet();line.numVertices.setValues(0,len(counts),counts);group.addChild(line)
                self.root.addChild(group)
        markers(list(targets),(.99,.55,.06),12)
        markers(list(placed),(.05,.85,.35),6)
        if anchor is not None:markers([anchor],(.05,.95,.3),15)
        for p,text,color in labels:
            group=overlay(color);tr=coin.SoTranslation();tr.translation.setValue(*tuple(p));group.addChild(tr)
            font=coin.SoFont();font.size=15;group.addChild(font)
            label=coin.SoText2();label.string=str(text);group.addChild(label);self.root.addChild(group)
        self.graph.addChild(self.root)
    def pick_index(self,view,position):
        if self.pick_root is None or not self.pick_nodes:return None
        # Use the viewer's actual Coin viewport (including Retina pixel scale).
        region=view.getViewer().getSoEventManager().getViewportRegion()
        width,height=region.getViewportSizePixels().getValue()
        ox,oy=region.getViewportOriginPixels().getValue()
        if width<=0 or height<=0:return None
        x,y=position.getValue()
        u,v=(x-ox)/width,(y-oy)/height
        if not (0<=u<=1 and 0<=v<=1):return None
        volume=view.getCameraNode().getViewVolume(float(width)/height)
        near,far=volume.projectPointToLine(coin.SbVec2f(u,v))
        direction=far-near
        action=coin.SoRayPickAction(region)
        action.setRay(near,direction);action.setPickAll(False)
        action.apply(self.pick_root)
        hit=action.getPickedPoint()
        if hit is None:return None
        path=hit.getPath()
        for index,node in self.pick_nodes:
            if path.containsNode(node):return index
        return None
    def attach_picker(self,view,allowed,toggle):
        if not self.pick_nodes:return
        self.detach_picker()
        self.pick_view=view
        def callback(cb):
            try:
                if not allowed():
                    self.press=None;return
                event=cb.getEvent()
                if event.getButton()!=coin.SoMouseButtonEvent.BUTTON1:return
                pos=event.getPosition()
                xy=tuple(pos.getValue())
                if event.getState()==coin.SoButtonEvent.DOWN:
                    self.press=xy;return
                if event.getState()!=coin.SoButtonEvent.UP:return
                start=self.press;self.press=None
                if start is None or (xy[0]-start[0])**2+(xy[1]-start[1])**2>36:return
                index=self.pick_index(view,pos)
                if index is None:return
                cb.setHandled()
                generation=self.generation
                # Never rebuild a scene graph during Coin's event traversal.
                QtCore.QTimer.singleShot(0,lambda:toggle(index,generation))
            except Exception as exc:
                App.Console.PrintWarning("KPB preview picking: %s\n"%exc)
        try:self.pick_handle=view.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(),callback)
        except Exception:
            self.pick_view=None;raise
class Dialog(QtWidgets.QDockWidget):
    finished=QtCore.Signal(int)
    def __init__(self,existing=None):
        super().__init__("KPB Adaptive Placement Array 0.3.1",Gui.getMainWindow())
        self.setObjectName("KPBAdaptivePlacementDock")
        self.setAllowedAreas(QtCore.Qt.LeftDockWidgetArea|QtCore.Qt.RightDockWidgetArea)
        self.setFeatures(QtWidgets.QDockWidget.DockWidgetClosable|QtWidgets.QDockWidget.DockWidgetMovable)
        self.doc_name=App.ActiveDocument.Name
        self.src=None;self.anchor_name="";self.targets=[];self.centre=(None,"");self.boundary=(None,"");self.preview=Preview()
        self.adjustments=[];self.existing=None;self.saved_visibility=[];self._syncing=False
        self._closed=False
        self._paused=False
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose,True)
        panel=QtWidgets.QWidget();self.setWidget(panel)
        panel.setMinimumWidth(305)
        outer=QtWidgets.QVBoxLayout(panel);outer.setContentsMargins(6,6,6,6)
        self.tabs=QtWidgets.QTabWidget();outer.addWidget(self.tabs,1)
        def page(title):
            scroll=QtWidgets.QScrollArea();scroll.setWidgetResizable(True)
            scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
            content=QtWidgets.QWidget();scroll.setWidget(content)
            f=QtWidgets.QFormLayout(content);f.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
            f.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
            self.tabs.addTab(scroll,title);return f
        def hint(t):
            q=QtWidgets.QLabel(t);q.setWordWrap(True);form.addRow(q);return q
        def header(t):
            q=QtWidgets.QLabel(t);f=q.font();f.setBold(True);q.setFont(f);form.addRow(q)
        def button(t,fn):
            q=QtWidgets.QPushButton(t);q.clicked.connect(lambda *a:self.safe(fn));form.addRow(q);return q
        def combo(label,values):
            q=QtWidgets.QComboBox();q.addItems(values);form.addRow(label,q);q.currentIndexChanged.connect(self.invalidate);return q
        def num(label,val,low,high,suffix):
            q=QtWidgets.QDoubleSpinBox();q.setDecimals(3);q.setRange(low,high);q.setValue(val);q.setSuffix(suffix);form.addRow(label,q);q.valueChanged.connect(self.invalidate);return q
        def check(t,on):
            q=QtWidgets.QCheckBox(t);q.setChecked(on);form.addRow(q);q.toggled.connect(self.invalidate);return q
        form=page("Array")
        hint("Select geometry in the 3D view, then click the matching Capture button. This dock stays open while you work.")
        header("1. Object to duplicate")
        self.source_label=QtWidgets.QLabel("None");self.source_label.setWordWrap(True);form.addRow("Source",self.source_label)
        self.source_button=button("Capture source object",self.capture_source)
        header("2. Position method")
        self.position=combo("Position",core.POSITIONS)
        self.position.setCurrentText("XY target / preserve Z")
        self.position_hint=hint("")
        self.elevation=num("Bottom Z",0,-100000,100000," mm")
        self.anchor_kind=combo("Reference point",["Selected geometry","Origin","Bounding-box centre","Bottom centre","Top centre"])
        self.anchor_kind.setCurrentText("Bounding-box centre")
        self.anchor_label=QtWidgets.QLabel("Not selected");self.anchor_label.setWordWrap(True);form.addRow("Reference",self.anchor_label)
        self.anchor_button=button("Capture mounting anchor",self.capture_anchor)
        hint("Green marker = the point on the source that will be moved to every target. A hole uses its centre; a face uses its centroid.")
        header("3. Target locations")
        self.target_kind=combo("Capture mode",["Selected geometry","Sketch / point object","Path edge samples"])
        self.path_count=QtWidgets.QSpinBox();self.path_count.setRange(1,300);self.path_count.setValue(8);form.addRow("Samples per edge",self.path_count)
        self.path_count.valueChanged.connect(self.invalidate)
        self.add_button=button("Add selected targets",self.add_targets)
        self.list=QtWidgets.QListWidget();self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);self.list.setMinimumHeight(88);form.addRow(self.list)
        self.remove_button=button("Remove selected targets",self.remove_targets)
        self.clear_button=button("Clear targets",self.clear_targets)
        hint("Cmd-select multiple holes, vertices or faces. Orange outlines show captured targets. Use Instances or Transform to click preview copies.")
        self.placement_form=form
        form=page("Instances")
        hint("Click a cyan or magenta copy directly in the 3D view to toggle selection, or use the numbered list. Selected copies are magenta. Groups are saved with the array.")
        self.instances=QtWidgets.QListWidget();self.instances.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);self.instances.setMinimumHeight(150);form.addRow(self.instances)
        self.selected_count=hint("0 of 0 instances selected")
        button("Select all",lambda:self.select_rows(range(len(self.targets))))
        button("Clear selection",lambda:self.select_rows([]))
        self.group_name=QtWidgets.QLineEdit();self.group_name.setPlaceholderText("e.g. Front row");form.addRow("Group name",self.group_name)
        button("Assign selected to group",self.assign_group)
        self.group_picker=QtWidgets.QComboBox();form.addRow("Saved groups",self.group_picker)
        button("Select group",self.select_group)
        button("Remove selected from group",self.ungroup)
        button("Exclude selected copies",lambda:self.exclude(True))
        button("Restore selected copies",lambda:self.exclude(False))
        header("Match selected copies")
        hint("Lowest numbered selected copy is the reference. Other selected copies match its direction, height or chosen anchor coordinate.")
        button("Match orientation",lambda:self.match_selected("orientation"))
        button("Match bottom Z",lambda:self.match_selected("bottom"))
        for coord in ("X","Y","Z"):button("Match anchor "+coord,lambda c=coord:self.match_selected(c))
        form=page("Transform")
        header("Selected copies only")
        hint("Click preview copies in the 3D view or select a group in Instances. Corrections affect only selected copies.")
        self.irx=num("X rotation",0,-360,360,"°");self.iry=num("Y rotation",0,-360,360,"°");self.irz=num("Z rotation",0,-360,360,"°")
        button("Add rotation to selected",lambda:self.correct_selected("rotation"))
        button("Set selected rotation correction",lambda:self.correct_selected("rotation",True))
        for a,v in [("X",App.Vector(1,0,0)),("Y",App.Vector(0,1,0)),("Z",App.Vector(0,0,1))]:
            row=QtWidgets.QWidget();lay=QtWidgets.QHBoxLayout(row);lay.setContentsMargins(0,0,0,0)
            for deg in (-90,90,180):
                b=QtWidgets.QPushButton("%+d°"%deg);b.clicked.connect(lambda checked=False,axis=v,ang=deg:self.safe(lambda:self.rotate_selected(axis,ang)));lay.addWidget(b)
            form.addRow(a+" rotation",row)
        self.itx=num("X translation",0,-100000,100000," mm");self.ity=num("Y translation",0,-100000,100000," mm");self.itz=num("Z translation",0,-100000,100000," mm")
        button("Add translation to selected",lambda:self.correct_selected("offset"))
        button("Set selected translation correction",lambda:self.correct_selected("offset",True))
        button("Reset selected corrections",self.reset_selected)
        form=page("Advanced")
        header("Entire array: orientation")
        self.mode=combo("Alignment",core.MODES)
        self.mode_hint=hint("")
        self.axis=combo("Source facing axis",list(core.AXES))
        self.upright=check("Keep upright (automatic alignment only)",True)
        self.centre_label=QtWidgets.QLabel("None");self.centre_label.setWordWrap(True);form.addRow("Reference centre",self.centre_label)
        self.centre_button=button("Capture reference centre",self.capture_centre)
        self.boundary_label=QtWidgets.QLabel("None");self.boundary_label.setWordWrap(True);form.addRow("Reference boundary",self.boundary_label)
        self.boundary_button=button("Capture orientation boundary",self.capture_boundary)
        self.orientation_form=form
        header("Manual rotation around mounting anchor")
        hint("World axes: X then Y then Z. The mounting point stays fixed. +90° rotates by a quarter turn.")
        self.rx=num("Rotate X",0,-360,360,"°")
        self.ry=num("Rotate Y",0,-360,360,"°")
        self.angle=num("Rotate Z",0,-360,360,"°")
        for axis,w in [("X",self.rx),("Y",self.ry),("Z",self.angle)]:
            row=QtWidgets.QWidget();lay=QtWidgets.QHBoxLayout(row);lay.setContentsMargins(0,0,0,0)
            for step in (-90,90):
                b=QtWidgets.QPushButton("%+d°"%step);b.clicked.connect(lambda checked=False,s=step,v=w:v.setValue(((v.value()+s+180)%360)-180));lay.addWidget(b)
            form.addRow(axis+" shortcut",row)
        button("Reset all rotation",lambda:[w.setValue(0) for w in (self.rx,self.ry,self.angle)])
        header("Entire array: position adjustment")
        hint("Offsets move all instances along the global axes. Zero is exact anchor-to-target alignment.")
        self.dx=num("World X offset",0,-100000,100000," mm")
        self.dy=num("World Y offset",0,-100000,100000," mm")
        self.dz=num("World Z offset",0,-100000,100000," mm")
        button("Reset offsets",lambda:[w.setValue(0) for w in (self.dx,self.dy,self.dz)])
        header("Output")
        self.hide=check("Hide source after creating links",True)
        hint("Copies are native FreeCAD links, not fused solids. Edit a Placement driver's ManualCorrection to adjust an individual copy after creation.")
        self.click_pick=QtWidgets.QCheckBox("Click preview copies to select")
        self.click_pick.setChecked(True)
        self.click_pick.setToolTip("Active in Instances and Transform only. Click toggles one copy; drag to navigate. Array and Advanced retain normal geometry selection.")
        outer.addWidget(self.click_pick)
        self.auto=QtWidgets.QCheckBox("Automatic preview");self.auto.setChecked(True);outer.addWidget(self.auto)
        self.status=QtWidgets.QLabel("Select a source to begin.");self.status.setWordWrap(True);outer.addWidget(self.status)
        bar=QtWidgets.QHBoxLayout();outer.addLayout(bar)
        for label,fn in [("Preview",self.show_preview),("Cancel",self.reject),("Apply",self.apply)]:
            b=QtWidgets.QPushButton(label);b.clicked.connect(lambda checked=False,f=fn:self.safe(f));bar.addWidget(b)
        self.preview_timer=QtCore.QTimer(self);self.preview_timer.setSingleShot(True);self.preview_timer.setInterval(250);self.preview_timer.timeout.connect(self.auto_preview)
        self.auto.toggled.connect(self.invalidate)
        self.tabs.currentChanged.connect(self.update_pick_hint)
        self.click_pick.toggled.connect(self.update_pick_hint)
        self.timer=QtCore.QTimer(self);self.timer.timeout.connect(self.check_doc);self.timer.start(500)
        self.mode.currentIndexChanged.connect(self.update_controls)
        self.position.currentIndexChanged.connect(self.update_controls)
        self.instances.itemSelectionChanged.connect(lambda:self.sync_selection(self.instances,self.list))
        self.list.itemSelectionChanged.connect(lambda:self.sync_selection(self.list,self.instances))
        self.target_kind.currentIndexChanged.connect(self.update_controls)
        self.anchor_kind.currentIndexChanged.connect(self.update_controls)
        self.update_controls();self.update_pick_hint()
        if existing is not None:
            try:self.load_existing(existing)
            except Exception:
                self.restore_existing();self.timer.stop();self.preview_timer.stop();self.deleteLater();raise
        else:
            try:
                if selections():self.capture_source()
            except Exception:pass
    def update_controls(self,*args):
        mode=self.mode.currentText()
        f=self.orientation_form
        automatic=mode not in ("Original","Mate mounting faces")
        for w,show in [(self.axis,automatic),(self.upright,automatic),
                       (self.centre_label,mode in ("Inward","Outward")),(self.centre_button,mode in ("Inward","Outward")),
                       (self.boundary_label,mode in ("Inward","Outward","Tangent")),(self.boundary_button,mode in ("Inward","Outward","Tangent"))]:
            f.setRowVisible(w,show)
        self.position_hint.setText({
            core.POSITIONS[0]:"Match all three target coordinates.",
            core.POSITIONS[1]:"Follow target X and Y; keep the reference point at the source Z height.",
            core.POSITIONS[2]:"Follow target X and Z; keep source Y.",
            core.POSITIONS[3]:"Follow target Y and Z; keep source X.",
            core.POSITIONS[4]:"First target keeps the original source reference position; other copies follow relative point displacements.",
            core.POSITIONS[5]:"Follow target X and Y; place rotated object bottom at the specified world Z."
        }[self.position.currentText()])
        self.placement_form.setRowVisible(self.elevation,self.position.currentText()==core.POSITIONS[-1])
        self.placement_form.setRowVisible(self.path_count,self.target_kind.currentText()=="Path edge samples")
        self.placement_form.setRowVisible(self.anchor_button,self.anchor_kind.currentText()=="Selected geometry")
        self.mode_hint.setText({
            "Original":"Keep the source orientation. Use the rotation controls below if needed.",
            "Inward":"Face towards a captured centre. Optional boundary gives a perpendicular direction.",
            "Outward":"Face away from a captured centre. Optional boundary gives a perpendicular direction.",
            "Tangent":"Align the source facing axis along the nearest boundary edge or sampled path.",
            "Face / hole normal":"Align the selected local source axis with each target face normal or hole axis.",
            "Mate mounting faces":"Select a planar source face and planar target faces. Opposing face normals are aligned automatically."
        }[mode])
    def closeEvent(self,event):
        if not self._closed:
            self._closed=True;self.preview_timer.stop();self.timer.stop();self.preview.clear();self.restore_existing()
            self.finished.emit(0)
        super().closeEvent(event)
    def reject(self):self.close()
    def accept(self):self.close()
    def check_doc(self):
        active=App.ActiveDocument
        if self.doc_name not in App.listDocuments():
            self.reject();return
        if active is None or active.Name!=self.doc_name:
            if not self._paused:
                self._paused=True;self.preview_timer.stop();self.preview.clear()
                self.status.setText("Return to the original document to continue. Captured selections are retained.")
        elif self._paused:
            self._paused=False;self.invalidate()
    def auto_preview(self):
        if self._closed or self._paused or not self.auto.isChecked():return
        if len(self.targets)>60:
            self.status.setText("Large array: click Preview manually to avoid repeated heavy computation.");return
        if self.src is not None:
            self.safe(self.show_preview)
    def doc(self):
        d=App.ActiveDocument
        if d is None or d.Name!=self.doc_name:raise ValueError("The source document is no longer active.")
        return d
    def safe(self,fn):
        try:self.doc();fn()
        except Exception as e:
            self.preview.clear();self.status.setText("Error: "+str(e))
    def invalidate(self,*args):
        if not hasattr(self,"preview_timer"):return
        self.preview.clear()
        self.status.setText("Parameters changed.")
        if self.auto.isChecked() and not self._paused:self.preview_timer.start()
        else:self.status.setText("Parameters changed. Click Preview.")
    def validate_obj(self,o):
        if o.Document!=self.doc():raise ValueError("All references must belong to this document.")
        core.local_shape(o)
        if not hasattr(o,"Placement"):raise ValueError("Object does not expose a placement.")
    def capture_source(self):
        o,n=one();self.validate_obj(o)
        if o.TypeId=="App::Link":raise ValueError("Select the linked source Body or Part feature rather than another Link.")
        if any(t[0]==o for t in self.targets):raise ValueError("Source cannot also be a target.")
        self.src=o;self.source_label.setText(o.Label);self.anchor_name=n;self.anchor_label.setText(n or "Not selected")
        if n:self.anchor_kind.setCurrentText("Selected geometry")
        self.invalidate()
        Gui.Selection.clearSelection()
    def capture_anchor(self):
        o,n=one()
        if self.src is None or o!=self.src or not n:raise ValueError("Select a subelement on the captured source object.")
        core.anchor(o,n,"Selected geometry")
        self.anchor_name=n;self.anchor_kind.setCurrentIndex(0);self.anchor_label.setText(n);self.invalidate();Gui.Selection.clearSelection()
    def add_targets(self):
        chosen=selections()
        if not chosen:raise ValueError("Select one or more target references first.")
        new=[]
        for o,n in chosen:
            self.validate_obj(o)
            if o==self.src:raise ValueError("Source cannot also be a target.")
            kind=self.target_kind.currentText()
            if kind=="Sketch / point object":
                sh=core.local_shape(o)
                if sh.Edges or sh.Faces:raise ValueError("Point-object mode requires only point geometry; select individual vertices instead.")
                for i in range(len(sh.Vertexes)):new.append((o,"Vertex%d"%(i+1),0,0))
            elif kind=="Path edge samples":
                if not n or core.local_shape(o,n).ShapeType!="Edge":raise ValueError("Select an edge in path mode.")
                c=self.path_count.value()
                for i in range(c):new.append((o,n,i,c))
            else:
                if not n:raise ValueError("Select target subelements, or switch to Sketch / point object mode.")
                if core.local_shape(o,n).ShapeType not in ("Vertex","Edge","Face"):raise ValueError("Select vertices, edges or faces.")
                new.append((o,n,0,0))
        all_targets=list(self.targets)
        for t in new:
            if t not in all_targets:all_targets.append(t)
        if not all_targets or len(all_targets)>300:raise ValueError("Maximum 300 instances per array.")
        self.adjustments.extend({} for _ in range(len(all_targets)-len(self.targets)))
        self.targets=all_targets;self.refresh_list();Gui.Selection.clearSelection()
    def refresh_list(self):
        rows=set(self.selected_indices())
        self._syncing=True
        try:
            self.list.clear();self.instances.clear()
            for i,(o,n,index,count) in enumerate(self.targets):
                adj=self.adjustments[i];p=core.target(o,n,index,count)[0]
                title="%02d | %s"%(i+1,describe((o,n)))+(" [%d/%d]"%(index+1,count) if count else "")
                status=(" [Excluded]" if adj.get("excluded") else "")+(" ["+adj["group"]+"]" if adj.get("group") else "")
                for widget in (self.list,self.instances):
                    item=QtWidgets.QListWidgetItem(title+status)
                    item.setToolTip("World target X %.3f, Y %.3f, Z %.3f mm"%(p.x,p.y,p.z))
                    widget.addItem(item);item.setSelected(i in rows)
            previous=self.group_picker.currentText()
            self.group_picker.clear();self.group_picker.addItems(sorted({a["group"] for a in self.adjustments if a.get("group")}))
            self.group_picker.setCurrentText(previous)
        finally:self._syncing=False
        self.selected_count.setText("%d of %d instances selected"%(len(self.selected_indices()),len(self.targets)))
        self.invalidate()
    def remove_targets(self):
        if self.existing:raise ValueError("Exclude copies instead when editing.")
        for i in sorted([self.list.row(x) for x in self.list.selectedItems()],reverse=True):
            self.targets.pop(i);self.adjustments.pop(i)
        self.refresh_list()
    def clear_targets(self):
        if self.existing:raise ValueError("Exclude copies instead when editing.")
        self.targets=[];self.adjustments=[];self.refresh_list()
    def update_pick_hint(self,*args):
        active=self.tabs.currentIndex() in (1,2)
        self.click_pick.setEnabled(active)
        if not active:self.preview.press=None
    def picking_allowed(self):
        active=App.ActiveDocument
        return (not self._closed and not self._paused and self.isVisible()
                and active is not None and active.Name==self.doc_name
                and self.tabs.currentIndex() in (1,2) and self.click_pick.isChecked())
    def toggle_preview(self,index,generation):
        if not self.picking_allowed() or generation!=self.preview.generation:return
        if not 0<=index<len(self.targets):return
        item=self.instances.item(index)
        if item is None:return
        item.setSelected(not item.isSelected())
        self.preview_timer.stop()
        self.safe(self.show_preview)
    def selected_indices(self):
        return sorted(self.instances.row(item) for item in self.instances.selectedItems())
    def sync_selection(self,source,dest):
        if self._syncing:return
        self._syncing=True
        try:
            rows={source.row(item) for item in source.selectedItems()}
            for i in range(dest.count()):dest.item(i).setSelected(i in rows)
            self.selected_count.setText("%d of %d instances selected"%(len(rows),len(self.targets)))
        finally:self._syncing=False
        self.invalidate()
    def select_rows(self,rows):
        self.instances.clearSelection()
        for i in rows:
            if 0<=i<self.instances.count():self.instances.item(i).setSelected(True)
    def selected_or_error(self):
        rows=self.selected_indices()
        if not rows:raise ValueError("Select one or more numbered instances in the Instances tab.")
        return rows
    def assign_group(self):
        name=self.group_name.text().strip()
        if not name:raise ValueError("Enter a group name first.")
        for i in self.selected_or_error():self.adjustments[i]["group"]=name
        self.refresh_list()
    def ungroup(self):
        for i in self.selected_or_error():self.adjustments[i]["group"]=""
        self.refresh_list()
    def select_group(self):
        name=self.group_picker.currentText()
        self.select_rows([i for i,a in enumerate(self.adjustments) if a.get("group","")==name])
    def exclude(self,excluded):
        for i in self.selected_or_error():self.adjustments[i]["excluded"]=excluded
        self.refresh_list()
    def correct_selected(self,kind,absolute=False):
        vector=App.Vector(self.irx.value(),self.iry.value(),self.irz.value()) if kind=="rotation" else App.Vector(self.itx.value(),self.ity.value(),self.itz.value())
        for i in self.selected_or_error():
            a=self.adjustments[i]
            a[kind]=vector if absolute else a.get(kind,App.Vector())+vector
        self.refresh_list()
    def rotate_selected(self,axis,angle):
        for i in self.selected_or_error():
            a=self.adjustments[i];current=a.get("rotation",App.Vector())
            a["rotation"]=current+axis*angle
        self.refresh_list()
    def reset_selected(self):
        for i in self.selected_or_error():
            a=self.adjustments[i]
            a.update(offset=App.Vector(),rotation=App.Vector(),override=None,manual=App.Placement())
        self.refresh_list()
    def poses(self):
        src,an,ak,targets,mode,axis,up,angle,off,centre,boundary=self.params()
        return [core.calculate(src,an,ak,*t,mode,axis,up,angle,off,*centre,*boundary,manual=a.get("manual"),tilt=self.tilt(),position=self.position.currentText(),first=targets[0],elevation=self.elevation.value(),adjust=a) for t,a in zip(targets,self.adjustments)]
    def match_selected(self,kind):
        rows=self.selected_or_error()
        if len(rows)<2:raise ValueError("Select at least two instances; the lowest numbered is the reference.")
        poses=self.poses()
        ref=poses[rows[0]]
        anchor=core.anchor(self.src,self.anchor_name,self.anchor_kind.currentText())
        p=ref.multVec(anchor)
        for i in rows[1:]:
            a=self.adjustments[i]
            if kind=="orientation":
                manual=a.get("manual",App.Placement())
                a["override"]=ref.Rotation.multiply(manual.inverse().Rotation)
                a["rotation"]=App.Vector()
            elif kind=="bottom":
                base=core.local_shape(self.src);base.Placement=ref.multiply(base.Placement);z=base.BoundBox.ZMin
                base=core.local_shape(self.src);base.Placement=poses[i].multiply(base.Placement)
                a["offset"]=a.get("offset",App.Vector())+App.Vector(0,0,z-base.BoundBox.ZMin)
            else:
                q=poses[i].multVec(anchor)
                delta=App.Vector(p.x-q.x if kind=="X" else 0,p.y-q.y if kind=="Y" else 0,p.z-q.z if kind=="Z" else 0)
                a["offset"]=a.get("offset",App.Vector())+delta
        self.refresh_list()
    def restore_existing(self):
        for obj,visible in self.saved_visibility:
            try:obj.Visibility=visible
            except Exception:pass
        self.saved_visibility=[]
    def load_existing(self,group):
        pairs=core.array_pairs(group)
        if not pairs:raise ValueError("Select a valid Adaptive Placement Array group.")
        drivers=[p[0] for p in pairs];d=drivers[0]
        # A panel edits shared settings; refuse ambiguous manually diverged drivers.
        fields=("Source","AnchorElement","AnchorKind","Orientation","FacingAxis","KeepUpright","ExtraRotation","WorldOffset","ReferenceCentre","CentreElement","Boundary","BoundaryElement","ExtraTilt","PositionMode","BottomElevation")
        for other in drivers[1:]:
            if any(str(getattr(d,f,None))!=str(getattr(other,f,None)) for f in fields):
                raise ValueError("This array has different manually edited global settings. Use individual driver properties instead.")
        self.existing=group;self.src=d.Source;self.anchor_name=d.AnchorElement
        self.source_label.setText(self.src.Label);self.anchor_label.setText(self.anchor_name or "Not selected")
        self.anchor_kind.setCurrentText(d.AnchorKind);self.position.setCurrentText(getattr(d,"PositionMode",core.POSITIONS[0]))
        self.elevation.setValue(d.BottomElevation.Value if hasattr(d,"BottomElevation") else 0.)
        self.mode.setCurrentText(str(d.Orientation));self.axis.setCurrentText(str(d.FacingAxis));self.upright.setChecked(d.KeepUpright)
        self.angle.setValue(d.ExtraRotation.Value);tilt=getattr(d,"ExtraTilt",App.Vector())
        self.rx.setValue(tilt.x);self.ry.setValue(tilt.y)
        self.dx.setValue(d.WorldOffset.x);self.dy.setValue(d.WorldOffset.y);self.dz.setValue(d.WorldOffset.z)
        self.centre=(d.ReferenceCentre,d.CentreElement);self.boundary=(d.Boundary,d.BoundaryElement)
        self.centre_label.setText(describe(self.centre) if self.centre[0] else "None")
        self.boundary_label.setText(describe(self.boundary) if self.boundary[0] else "None")
        self.hide.setChecked(not self.src.Visibility)
        self.targets=[(x.Target,x.TargetElement,x.PathIndex,x.PathCount) for x in drivers]
        self.adjustments=[core.get_adjust(x) for x in drivers]
        self.saved_visibility=[(link,link.Visibility) for _,link in pairs]+[(self.src,self.src.Visibility)]
        for _,link in pairs:link.Visibility=False
        self.src.Visibility=True
        for w in (self.source_button,self.add_button,self.remove_button,self.clear_button):w.setEnabled(False)
        self.setWindowTitle("KPB Adaptive Placement Array 0.3.1 - Edit")
        self.refresh_list()
        Gui.Selection.clearSelection()
    def capture_centre(self):
        o,n=one();self.validate_obj(o);self.centre=(o,n);self.centre_label.setText(describe(self.centre));self.invalidate()
    def capture_boundary(self):
        o,n=one();self.validate_obj(o)
        if n and core.local_shape(o,n).ShapeType!="Edge":raise ValueError("Select an edge or whole boundary object.")
        self.boundary=(o,n);self.boundary_label.setText(describe(self.boundary));self.invalidate()
    def params(self):
        if self.src is None:raise ValueError("Capture a source first.")
        if not self.targets:raise ValueError("Capture at least one target.")
        if self.src in [x[0] for x in self.targets]:raise ValueError("Source cannot be a target.")
        return (self.src,self.anchor_name,self.anchor_kind.currentText(),self.targets,self.mode.currentText(),self.axis.currentText(),self.upright.isChecked(),self.angle.value(),App.Vector(self.dx.value(),self.dy.value(),self.dz.value()),self.centre,self.boundary)
    def show_preview(self):
        if self.src is None:raise ValueError("Capture a source first.")
        green=(.05,.95,.3);orange=(.99,.55,.06);magenta=(.95,.18,.88)
        a=core.anchor(self.src,self.anchor_name,self.anchor_kind.currentText())
        sourcepoint=core.world(self.src).multVec(a)
        outlines=[]
        # Highlight only the captured anchor geometry and actual target edges/faces.
        if self.anchor_kind.currentText()=="Selected geometry" and self.anchor_name:
            outlines.append((core.world_shape(self.src,self.anchor_name),green,4.))
        else:
            outlines.append((core.world_shape(self.src),green,2.))
        if not self.targets:
            self.preview.draw(anchor=sourcepoint,outlines=outlines)
            self.status.setText("Green = source reference. Now add targets.");return
        selected=set(self.selected_indices())
        poses=self.poses();base=core.local_shape(self.src)
        shapes=[];special=[];points=[];placed=[];labels=[];seen=set();instances=[]
        for i,((t,n,index,count),pose,adj) in enumerate(zip(self.targets,poses,self.adjustments)):
            p,refshape=core.target(t,n,index,count)
            color=magenta if i in selected else orange
            key=(t.Name,n,color)
            if key not in seen:
                outlines.append((refshape,color,4. if i in selected else 3.));seen.add(key)
            if adj.get("excluded"):
                if i in selected:labels.append((p,str(i+1)+" off",magenta))
                continue
            points.append(p)
            sh=base.copy();sh.Placement=pose.multiply(sh.Placement)
            (special if i in selected else shapes).append(sh)
            instances.append((i,sh,i in selected))
            q=pose.multVec(a);placed.append(q)
            # Numbering is at the actual placed reference, even in planar mode.
            if len(self.targets)<=60 or i in selected:labels.append((q,str(i+1),magenta if i in selected else (0.,.7,.95)))
        self.preview.draw(anchor=sourcepoint,targets=points,placed=placed,outlines=outlines,labels=labels,instances=instances)
        self.preview.attach_picker(Gui.activeDocument().activeView(),self.picking_allowed,self.toggle_preview)
        duplicates=sum(1 for j,p in enumerate(points) if any((p-q).Length<1e-5 for q in points[:j]))
        msg="%d active copies; %d selected. Green source; orange targets; magenta selected."%(len(shapes)+len(special),len(selected))
        if duplicates:msg+=" %d coincident targets."%duplicates
        self.status.setText(msg)
    def tilt(self):return App.Vector(self.rx.value(),self.ry.value(),0)
    def apply(self):
        self.preview.clear()
        self.restore_existing()
        group,links=core.create(self.doc(),*self.params(),hide=self.hide.isChecked(),tilt=self.tilt(),position=self.position.currentText(),elevation=self.elevation.value(),adjustments=self.adjustments,existing=self.existing)
        App.Console.PrintMessage("Adaptive Placement Array: created %d linked instances.\n"%len(links))
        Gui.Selection.clearSelection()
        self.accept()
class Command:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"placement.svg"),"MenuText":"Adaptive Placement Array","ToolTip":"Place linked objects by a selected mounting anchor; align to points, holes, faces or paths."}
    def IsActive(self):return App.ActiveDocument is not None
    def Activated(self):
        global DIALOG
        if DIALOG is not None:
            try:DIALOG.show();DIALOG.raise_();return
            except RuntimeError:DIALOG=None
        existing=None
        try:
            for obj,n in selections():
                if core.array_pairs(obj):existing=obj;break
                for parent in obj.InList:
                    if core.array_pairs(parent):existing=parent;break
                if existing:break
            DIALOG=Dialog(existing)
        except Exception as exc:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"KPB Adaptive Placement",str(exc));return
        DIALOG.finished.connect(clear_dialog)
        main=Gui.getMainWindow()
        main.addDockWidget(QtCore.Qt.RightDockWidgetArea,DIALOG)
        DIALOG.setFloating(False)
        main.resizeDocks([DIALOG],[375],QtCore.Qt.Horizontal)
        DIALOG.show();DIALOG.raise_()
def clear_dialog(*args):
    global DIALOG
    DIALOG=None
_registered=False
def register():
    global _registered
    if not _registered:Gui.addCommand("KPB_AdaptivePlacement",Command());_registered=True
