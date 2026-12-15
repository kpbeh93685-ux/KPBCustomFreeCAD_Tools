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
            for item in instances:
                index,sh,selected=item[:3]
                color=item[3] if len(item)>3 else (.2,.75,.85)
                mesh(sh,(.88,.20,.85) if selected else color,.12 if selected else .38,index)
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
                    index=self.pick_index(view,pos)
                    self.press=(xy,index)
                    if index is not None:cb.setHandled()
                    return
                if event.getState()!=coin.SoButtonEvent.UP:return
                start=self.press;self.press=None
                if start is None:return
                previous,index=start
                if (xy[0]-previous[0])**2+(xy[1]-previous[1])**2>36:return
                if index is None:return
                if self.pick_index(view,pos)!=index:return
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
def confirm_switch(parent,dirty,destination):
    if not dirty:return True
    box=QtWidgets.QMessageBox(parent)
    box.setWindowTitle("Change Adaptive Transform mode?")
    box.setIcon(QtWidgets.QMessageBox.Warning)
    box.setText("Switch to "+destination+"?")
    box.setInformativeText("The current unfinished setup will be discarded. Keep editing to retain all selections, targets and adjustments.")
    keep=box.addButton("Keep editing",QtWidgets.QMessageBox.RejectRole)
    discard=box.addButton("Discard and switch",QtWidgets.QMessageBox.DestructiveRole)
    box.setDefaultButton(keep);box.setEscapeButton(keep)
    box.exec()
    return box.clickedButton()==discard

class Dialog(QtWidgets.QDockWidget):
    finished=QtCore.Signal(int)
    def __init__(self,existing=None):
        super().__init__("KPB Adaptive Transform — Object Array",Gui.getMainWindow())
        self.setObjectName("KPBAdaptivePlacementDock")
        self.setAllowedAreas(QtCore.Qt.LeftDockWidgetArea|QtCore.Qt.RightDockWidgetArea)
        self.setFeatures(QtWidgets.QDockWidget.DockWidgetClosable|QtWidgets.QDockWidget.DockWidgetMovable)
        self.doc_name=App.ActiveDocument.Name
        self.src=None;self.anchor_name="";self.targets=[];self.centre=(None,"");self.boundary=(None,"");self.preview=Preview()
        self.adjustments=[];self.existing=None;self.saved_visibility=[];self._syncing=False
        self.range_before=None;self.receiver=None;self.matching=None;self.isolated_visibility=[];self._isolating=False
        self._closed=False
        self._paused=False
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose,True)
        panel=QtWidgets.QWidget();self.setWidget(panel)
        panel.setMinimumWidth(305)
        outer=QtWidgets.QVBoxLayout(panel);outer.setContentsMargins(6,6,6,6)
        modebar=QtWidgets.QHBoxLayout();outer.addLayout(modebar)
        modebar.addWidget(QtWidgets.QLabel("Object Array"))
        switch=QtWidgets.QPushButton("Switch to Feature Pattern…");switch.clicked.connect(lambda *a:self.switch_native());modebar.addWidget(switch)
        quick=QtWidgets.QHBoxLayout();outer.addLayout(quick)
        allrot=QtWidgets.QPushButton("Rotate all");allrot.setToolTip("Rotation of the entire array around its mounting point")
        allrot.clicked.connect(lambda *a:self.open_rotation(False));quick.addWidget(allrot)
        selrot=QtWidgets.QPushButton("Rotate selected");selrot.setToolTip("Rotate individual selected copies")
        selrot.clicked.connect(lambda *a:self.open_rotation(True));quick.addWidget(selrot)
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
        header("Rotation of all copies (degrees)")
        self.quick_rotation=[]
        row=QtWidgets.QWidget();lay=QtWidgets.QHBoxLayout(row);lay.setContentsMargins(0,0,0,0)
        for axis in ("X","Y","Z"):
            q=QtWidgets.QDoubleSpinBox();q.setRange(-360,360);q.setDecimals(3);q.setPrefix(axis+" ");q.setSuffix("°");lay.addWidget(q);self.quick_rotation.append(q)
        form.addRow(row)
        header("1. Object to duplicate")
        self.source_label=QtWidgets.QLabel("None");self.source_label.setWordWrap(True);form.addRow("Source",self.source_label)
        self.capture_mode=combo("Source type",["Copy object / Body","Copy entire shape","Copy added material","Copy removed material","Pick local feature"])
        self.quick_local=button("Pick local feature from selected face",self.quick_capture_local)
        self.local_direction=combo("What to copy",["Auto","Added","Removed"])
        self.local_direction.currentIndexChanged.connect(self.local_direction_changed)
        self.capture_mode.currentIndexChanged.connect(self.change_capture_mode)
        self.before_label=QtWidgets.QLabel("Not selected");self.before_label.setWordWrap(True);form.addRow("Starting feature",self.before_label)
        self.before_button=button("Capture starting feature",self.capture_before)
        self.source_button=button("Capture source / final feature",self.capture_source)
        self.capture_hint=hint("")
        self.source_stats=hint("Capture a source to see its size and volume.")
        self.step_stats=hint("")
        self.isolate=QtWidgets.QCheckBox("Inspect extracted shape alone")
        self.isolate.setToolTip("Temporarily hide model objects; show only the extracted shape. Turn off before selecting targets.")
        form.addRow(self.isolate);self.isolate.toggled.connect(self.toggle_isolation)
        self.isolate_hint=hint("Inspection only. Turn off to restore the model and select targets.")
        self.region=combo("Part to copy",["All regions"])
        self.region.currentIndexChanged.connect(self.change_region)
        self.region_hint=hint("If there are separate pieces, choose one by its size and centre. Preview to check your choice.")
        self.limit=QtWidgets.QCheckBox("Limit size of extracted piece")
        form.addRow(self.limit);self.limit.toggled.connect(self.change_limit)
        self.limit_dims=[]
        for axis in ("X","Y","Z"):
            q=QtWidgets.QDoubleSpinBox();q.setDecimals(3);q.setRange(.001,100000);q.setValue(1.);q.setSuffix(" mm")
            form.addRow("Maximum "+axis,q);q.valueChanged.connect(self.change_limit);self.limit_dims.append(q)
        self.limit_hint=hint("Optional: trim the captured material using a box centred on the selected piece. Dimensions follow source axes.")
        header("2. Position method")
        self.position=combo("Position",core.POSITIONS)
        self.position.setCurrentText("XY target / preserve Z")
        self.position_hint=hint("")
        self.match_label=QtWidgets.QLabel("Not selected");self.match_label.setWordWrap(True);form.addRow("Original matching feature",self.match_label)
        self.match_button=button("Capture original matching feature",self.capture_matching)
        self.match_hint=hint("Select the matching face at the original location, then add only the destination faces. No centre of the copied shape is needed.")
        self.freeze_matching=check("Keep reference faces fixed (for unstable binders)",False)
        self.freeze_hint=hint("Off: follow live reference faces. On: save their current geometry so a binder change cannot move or remove the references. Fixed faces will not follow later binder edits.")
        self.match_quick=button("Use matching feature instead of centre",self.enable_matching)
        self.elevation=num("Bottom Z",0,-100000,100000," mm")
        self.anchor_kind=combo("Reference point",["Selected geometry","Origin","Bounding-box centre","Bottom centre","Top centre"])
        self.anchor_kind.setCurrentText("Bounding-box centre")
        self.anchor_label=QtWidgets.QLabel("Not selected");self.anchor_label.setWordWrap(True);form.addRow("Reference",self.anchor_label)
        self.anchor_button=button("Capture reference point",self.capture_anchor)
        self.anchor_hint=hint("Green marker = the point on the source that will be moved to every target. A hole uses its centre; a face uses its centroid.")
        header("3. Target locations")
        self.target_kind=combo("Capture mode",["Selected geometry","Sketch / point object","Path edge samples"])
        self.path_count=QtWidgets.QSpinBox();self.path_count.setRange(1,300);self.path_count.setValue(8);form.addRow("Samples per edge",self.path_count)
        self.path_count.valueChanged.connect(self.invalidate)
        self.add_button=button("Add selected targets",self.add_targets)
        self.list=QtWidgets.QListWidget();self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);self.list.setMinimumHeight(88);form.addRow(self.list)
        self.remove_button=button("Remove selected targets",self.remove_targets)
        self.clear_button=button("Clear targets",self.clear_targets)
        hint("Select holes, vertices or faces with copy selection unticked. Tick copy selection to click coloured copies in any tab.")
        header("4. What to do with the copies")
        self.output=combo("Output",core.OUTPUT_MODES)
        self.output.currentIndexChanged.connect(self.update_output_controls)
        self.receiver_label=QtWidgets.QLabel("Not selected");self.receiver_label.setWordWrap(True);form.addRow("Object to join or cut",self.receiver_label)
        self.receiver_button=button("Capture receiving object",self.capture_receiver)
        self.output_hint=hint("")
        self.simple=check("Simple preview (less clutter)",True)
        self.contact=check("Check overlap in preview",True)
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
        self.upright=check("Keep vertical (automatic alignment only)",True)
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
        for quick,full in zip(self.quick_rotation,(self.rx,self.ry,self.angle)):
            quick.valueChanged.connect(full.setValue);full.valueChanged.connect(quick.setValue)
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
        self.hide=check("Hide source after creating copies",True)
        hint("Copy only creates linked copies. Join and Cut create a separate result and keep the original object. Edit the array group to adjust copies later.")
        self.click_pick=QtWidgets.QCheckBox("Select copies in 3D (untick to capture geometry)")
        self.click_pick.setChecked(False)
        self.click_pick.setToolTip("Tick to select coloured preview copies in any tab. Untick to select real CAD geometry for source and target capture.")
        outer.insertWidget(2,self.click_pick)
        self.pick_status=QtWidgets.QLabel("Geometry selection — select real model faces and edges.")
        self.pick_status.setWordWrap(True);outer.insertWidget(3,self.pick_status)
        self.auto=QtWidgets.QCheckBox("Automatic preview");self.auto.setChecked(True);outer.addWidget(self.auto)
        self.status=QtWidgets.QLabel("Select a source to begin.");self.status.setWordWrap(True);outer.addWidget(self.status)
        bar=QtWidgets.QHBoxLayout();outer.addLayout(bar)
        for label,fn in [("Preview",self.show_preview),("Cancel",self.reject),("Apply",self.apply)]:
            b=QtWidgets.QPushButton(label);b.clicked.connect(lambda checked=False,f=fn:self.safe(f));bar.addWidget(b)
        self.preview_timer=QtCore.QTimer(self);self.preview_timer.setSingleShot(True);self.preview_timer.setInterval(250);self.preview_timer.timeout.connect(self.auto_preview)
        self.auto.toggled.connect(self.invalidate)
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.click_pick.toggled.connect(self.update_pick_hint)
        self.timer=QtCore.QTimer(self);self.timer.timeout.connect(self.check_doc);self.timer.start(500)
        self.mode.currentIndexChanged.connect(self.update_controls)
        self.position.currentIndexChanged.connect(self.update_controls)
        self.instances.itemSelectionChanged.connect(lambda:self.sync_selection(self.instances,self.list))
        self.list.itemSelectionChanged.connect(lambda:self.sync_selection(self.list,self.instances))
        self.target_kind.currentIndexChanged.connect(self.update_controls)
        self.anchor_kind.currentIndexChanged.connect(self.update_controls)
        self.update_controls();self.update_pick_hint();self.update_capture_controls();self.update_output_controls()
        if existing is not None:
            try:self.load_existing(existing)
            except Exception:
                self.restore_existing();self.timer.stop();self.preview_timer.stop();self.deleteLater();raise
        else:
            try:
                picked=selections()
                if len(picked)==1:
                    o,n=picked[0]
                    if n:
                        resolved,element=core.feature_result(o,n)
                        if resolved.isDerivedFrom("PartDesign::Feature"):
                            self.capture_mode.setCurrentIndex(4)
                    self.capture_source()
            except Exception as e:self.status.setText("Select a source: "+str(e))
    def open_rotation(self,individual):
        self.tabs.setCurrentIndex(2 if individual else 3)
        field=self.irx if individual else self.rx
        # QScrollArea may remember a previous scroll position.
        page=self.tabs.currentWidget()
        page.ensureWidgetVisible(field)
        field.setFocus()
    def switch_native(self):
        if not confirm_switch(self,bool(self.src is not None or self.targets or self.range_before or self.existing),"Feature Pattern"):return
        self.close()
        import kpb_native_transform_gui
        kpb_native_transform_gui.show()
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
            core.POSITIONS[5]:"Follow target X and Y; place rotated object bottom at the specified world Z.",
            core.MATCH_POSITION:"Keep the original fit and offset. Move each copy by the difference between the matching features."
        }[self.position.currentText()])
        matching=self.position.currentText()==core.MATCH_POSITION
        self.placement_form.setRowVisible(self.elevation,self.position.currentText()==core.POSITIONS[5])
        for w in (self.match_label,self.match_button,self.match_hint,self.freeze_matching,self.freeze_hint):self.placement_form.setRowVisible(w,matching)
        self.placement_form.setRowVisible(self.match_quick,not matching)
        for w in (self.anchor_kind,self.anchor_label,self.anchor_hint):self.placement_form.setRowVisible(w,not matching)
        self.mode.setEnabled(not matching)
        if matching and self.mode.currentText()!="Original":self.mode.setCurrentText("Original")
        self.placement_form.setRowVisible(self.path_count,self.target_kind.currentText()=="Path edge samples")
        self.placement_form.setRowVisible(self.anchor_button,not matching and self.anchor_kind.currentText()=="Selected geometry")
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
            self._closed=True;self.preview_timer.stop();self.timer.stop();self.preview.clear();self.end_isolation();self.restore_existing()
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
                self._paused=True;self.preview_timer.stop();self.preview.clear();self.end_isolation()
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
            self.preview.clear();self.end_isolation();self.status.setText("Error: "+str(e))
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
    def update_capture_controls(self):
        is_range=self.capture_mode.currentIndex()>=2
        is_local=self.capture_mode.currentIndex()==4
        self.placement_form.setRowVisible(self.local_direction,is_local)
        self.placement_form.setRowVisible(self.quick_local,not is_local and self.existing is None)
        self.placement_form.setRowVisible(self.before_label,is_range)
        self.placement_form.setRowVisible(self.before_button,is_range and not is_local)
        self.placement_form.setRowVisible(self.region,is_range)
        self.placement_form.setRowVisible(self.region_hint,is_range)
        for w in (self.step_stats,self.isolate,self.isolate_hint,self.limit,self.limit_hint):
            self.placement_form.setRowVisible(w,is_range)
        for w in self.limit_dims:self.placement_form.setRowVisible(w,is_range and self.limit.isChecked())
        self.limit.setEnabled(isinstance(self.src,core.RangePreview) and self.existing is None)
        self.isolate.setEnabled(is_range and self.src is not None)
        self.source_button.setText("Capture selected local feature" if is_local else "Capture source / final feature")
        self.capture_hint.setText("Click an inner pocket wall, chamfer face or short feature edge. The tool finds the related steps and isolates the piece. Turn off inspection to select targets." if is_local else "Select the feature before your changes, then the final feature. Only the material added or removed between them is copied." if is_range else "Select a Body or modelling feature. Copy entire shape includes the base and all earlier operations.")
    def local_direction_changed(self,*args):
        if not hasattr(self,"preview_timer") or self.existing or self.capture_mode.currentIndex()!=4:return
        if self.src is not None:
            self.end_isolation();self.src=None;self.range_before=None;self.anchor_name=""
            self.matching=None;self.match_label.setText("Not selected")
            self.reset_regions();self.reset_limit();self.update_source_stats()
            self.source_label.setText("None");self.before_label.setText("Not selected");self.anchor_label.setText("Not selected")
            self.invalidate();self.status.setText("Select the local face again and capture.")
    def quick_capture_local(self):
        self.capture_mode.setCurrentIndex(4)
        self.capture_source()
    def reset_limit(self):
        self.limit.blockSignals(True);self.limit.setChecked(False);self.limit.blockSignals(False)
        if isinstance(self.src,core.RangePreview):
            self.src.LimitEnabled=False
            b=core.local_shape(self.src).BoundBox
            self.src.LimitCentre=b.Center
            for w,val in zip(self.limit_dims,(b.XLength,b.YLength,b.ZLength)):
                w.blockSignals(True);w.setValue(max(.001,val+.002));w.blockSignals(False)
            self.src.LimitSize=App.Vector(*(w.value() for w in self.limit_dims))
        self.update_capture_controls()
    def change_limit(self,*args):
        if not hasattr(self,"preview_timer"):return
        if not isinstance(self.src,core.RangePreview):return
        self.src.LimitEnabled=self.limit.isChecked()
        self.src.LimitSize=App.Vector(*(w.value() for w in self.limit_dims))
        self.update_capture_controls()
        try:self.update_source_stats()
        except Exception as e:
            self.preview.clear();self.status.setText("Error: "+str(e));return
        self.invalidate()
        if self.isolate.isChecked():self.safe(self.show_preview)
    def update_source_stats(self):
        if self.src is None:
            self.source_stats.setText("Capture a source to see its size and volume.")
            self.step_stats.setText("")
            self.isolate.setEnabled(False)
            return
        x,y,z,v,n=core.capture_summary(self.src)
        self.source_stats.setText("Captured: %.2f × %.2f × %.2f mm | %.3f mm³ | %d solid piece(s)"%(x,y,z,v,n))
        self.source_stats.setToolTip("Dimensions along the source axes; volume of the material actually copied.")
        if hasattr(self.src,"Before") and hasattr(self.src,"After"):
            steps=core.range_steps(self.src.Before,self.src.After)
            if steps is None:
                self.step_stats.setText("Comparing the two selected shapes. The feature history could not be traced.")
            else:
                self.step_stats.setText("Includes changes from: "+" → ".join(steps)+". Starting feature itself is not copied.")
            self.isolate.setEnabled(True)
        else:self.step_stats.setText("");self.isolate.setEnabled(False)
    def toggle_isolation(self,enabled):
        if self._isolating:return
        if not enabled:
            self.end_isolation()
            self.invalidate()
            return
        try:
            if self.src is None or not hasattr(self.src,"After"):raise ValueError("Capture added or removed material first.")
            d=self.doc();self.preview_timer.stop()
            # Snapshot every object's visibility before hiding anything.
            self.isolated_visibility=[(o,bool(o.ViewObject.Visibility)) for o in d.Objects if o.ViewObject is not None]
            for o,visible in self.isolated_visibility:
                if o.ViewObject.Visibility:o.ViewObject.Visibility=False
            Gui.Selection.clearSelection()
            self.show_preview()
        except Exception as e:
            self.end_isolation();self.preview.clear();self.status.setText("Error: "+str(e))
    def end_isolation(self):
        if not hasattr(self,"isolate"):return
        self._isolating=True
        try:
            saved=self.isolated_visibility;self.isolated_visibility=[]
            # Restore parents first, then descendants (Body toggles can affect tips).
            # Closing the document may invalidate stored object handles.
            def depth(item):
                try:return len(core.parents(item[0]))
                except Exception:return 0
            for o,visible in sorted(saved,key=depth):
                try:
                    if bool(o.ViewObject.Visibility)!=visible:o.ViewObject.Visibility=visible
                except Exception:pass
            self.isolate.blockSignals(True);self.isolate.setChecked(False);self.isolate.blockSignals(False)
        finally:self._isolating=False
    def update_output_controls(self,*args):
        if not hasattr(self,"placement_form"):return
        active=self.output.currentIndex()!=0
        for w in (self.receiver_label,self.receiver_button,self.contact):
            self.placement_form.setRowVisible(w,active)
        self.output_hint.setText(["Make separate linked copies.","Join the copies to a selected solid. Face contact is allowed; the result must be one solid.","Use the copies to cut holes or slots in a selected solid. Each active copy must overlap it."][self.output.currentIndex()])
    def capture_receiver(self):
        if self.isolate.isChecked():raise ValueError("Turn off isolated inspection before selecting the receiving object.")
        o,n=one()
        # A selected face of a Body is only a selection aid; use its final solid.
        o,n=core.feature_reference(o,n)
        o=core.body_of(o) or o
        self.validate_obj(o);core.receiver_shape(o)
        self.receiver=o;self.receiver_label.setText(o.Label)
        Gui.Selection.clearSelection();self.invalidate()
    def reset_regions(self):
        self.region.blockSignals(True);self.region.clear();self.region.addItem("All regions");self.region.blockSignals(False)
    def change_region(self,*args):
        if not isinstance(self.src,core.RangePreview):return
        self.src.Region=self.region.currentIndex()
        self.src.RegionCount=self.region.count()-1
        self.reset_limit();self.update_source_stats();self.invalidate()
        if self.isolate.isChecked():self.safe(self.show_preview)
    def change_capture_mode(self,*args):
        if not hasattr(self,"preview_timer") or self.existing:return
        self.end_isolation();self.src=None;self.range_before=None;self.anchor_name=""
        self.matching=None;self.match_label.setText("Not selected")
        self.reset_regions();self.reset_limit()
        self.source_label.setText("None");self.before_label.setText("Not selected");self.anchor_label.setText("Not selected")
        self.update_capture_controls();self.update_source_stats();self.invalidate()
    def capture_before(self):
        self.matching=None;self.match_label.setText("Not selected")
        self.end_isolation();o,n=one();o,n=core.feature_result(o,n)
        self.validate_obj(o)
        self.range_before=o;self.before_label.setText(o.Label);self.reset_regions()
        self.src=None;self.anchor_name="";self.source_label.setText("None");self.anchor_label.setText("Not selected")
        self.reset_limit();self.update_source_stats();self.invalidate();Gui.Selection.clearSelection()
    def capture_source(self):
        self.end_isolation();o,n=one()
        self.matching=None;self.match_label.setText("Not selected")
        is_local=self.capture_mode.currentIndex()==4
        if is_local:
            # Resolve the picked point when FreeCAD supplies it; do not require
            # one for a face/edge that clearly belongs to the extracted piece.
            picked=None
            sels=Gui.Selection.getSelectionEx()
            if len(sels)==1 and len(sels[0].PickedPoints)==1:picked=sels[0].PickedPoints[0]
            self.src=None;self.range_before=None;self.anchor_name=""
            self.reset_regions();self.reset_limit();self.update_source_stats()
            self.source_label.setText("None");self.before_label.setText("Not selected");self.anchor_label.setText("Not selected")
            preview=core.local_feature(o,n,self.local_direction.currentText(),picked)
            self.range_before=preview.Before;self.before_label.setText(preview.Before.Label)
            n=""
            self.anchor_kind.setCurrentText("Bounding-box centre")
        else:
            mode=core.CAPTURE_MODES[self.capture_mode.currentIndex()]
            if mode==core.CAPTURE_MODES[0]:o,n=core.feature_reference(o,n)
            else:o,n=core.feature_result(o,n)
            self.validate_obj(o)
            if o.TypeId=="App::Link":raise ValueError("Select the linked source Body or Part feature rather than another Link.")
            if mode in core.CAPTURE_MODES[2:]:
                preview=core.RangePreview(self.range_before,o,mode)
                core.local_shape(preview)
                n="After:"+n if n else ""
            else:preview=None
        if preview is not None:
            self.src=preview
            self.reset_regions()
            self.region.blockSignals(True)
            for i,solid in enumerate(preview.regions(),1):
                c=preview.Placement.inverse().multVec(solid.CenterOfMass)
                self.region.addItem("Part %d — %.1f mm³, centre (%.1f, %.1f, %.1f)"%(i,solid.Volume,c.x,c.y,c.z))
            self.region.setCurrentIndex(preview.Region)
            self.region.blockSignals(False)
        else:
            if any(t[0]==o for t in self.targets):raise ValueError("Source cannot also be a target.")
            self.src=o
        self.source_label.setText(self.src.Label);self.anchor_name=n;self.anchor_label.setText(n or "Not selected")
        if n:self.anchor_kind.setCurrentText("Selected geometry")
        elif self.anchor_kind.currentText()=="Selected geometry":self.anchor_kind.setCurrentText("Bounding-box centre")
        self.reset_limit();self.update_source_stats();self.invalidate()
        Gui.Selection.clearSelection()
        if is_local:self.isolate.setChecked(True)
    def capture_anchor(self):
        if self.isolate.isChecked():raise ValueError("Turn off isolated inspection before selecting a reference.")
        o,n=one()
        if self.src is None:raise ValueError("Capture the source first.")
        n=core.reference_for_source(self.src,o,n)
        core.anchor(self.src,n,"Selected geometry")
        self.anchor_name=n;self.anchor_kind.setCurrentText("Selected geometry");self.anchor_label.setText(n);self.invalidate();Gui.Selection.clearSelection()
    def add_targets(self):
        if self.isolate.isChecked():raise ValueError("Turn off isolated inspection before selecting targets.")
        chosen=selections()
        if not chosen:raise ValueError("Select one or more target references first.")
        new=[]
        for o,n in chosen:
            o,n=core.feature_reference(o,n)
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
        if self.position.currentText()==core.MATCH_POSITION:
            for t in new:core.validate_matching(self.matching,t)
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
    def on_tab_changed(self,index):
        self.click_pick.setChecked(index in (1,2))
        self.update_pick_hint()
    def update_pick_hint(self,*args):
        active=self.click_pick.isChecked()
        self.pick_status.setText("Copy selection — %d selected. Click a coloured copy. Untick to navigate and capture geometry."%len(self.selected_indices()) if active else "Geometry selection — select real model faces and edges.")
        if not active:self.preview.press=None
        elif self.src is not None and self.targets and not self._paused and not self._closed:
            # Explicitly entering copy selection must work even with auto-preview off.
            self.preview_timer.stop();self.safe(self.show_preview)
    def picking_allowed(self):
        active=App.ActiveDocument
        return (not self._closed and not self._paused and self.isVisible()
                and active is not None and active.Name==self.doc_name
                and self.click_pick.isChecked())
    def toggle_preview(self,index,generation):
        if not self.picking_allowed() or generation!=self.preview.generation:return
        if not 0<=index<len(self.targets):return
        item=self.instances.item(index)
        if item is None:return
        item.setSelected(not item.isSelected())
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
        if self.src is not None and self.targets and not self._paused and not self._closed:
            self.preview_timer.stop();self.safe(self.show_preview)
        self.pick_status.setText("Copy selection — %d selected. Click a coloured copy. Untick to navigate and capture geometry."%len(rows) if self.click_pick.isChecked() else "Geometry selection — select real model faces and edges.")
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
        self.refresh_list();self.redraw_selected()
    def rotate_selected(self,axis,angle):
        for i in self.selected_or_error():
            a=self.adjustments[i];current=a.get("rotation",App.Vector())
            a["rotation"]=current+axis*angle
        self.refresh_list();self.redraw_selected()
    def reset_selected(self):
        for i in self.selected_or_error():
            a=self.adjustments[i]
            a.update(offset=App.Vector(),rotation=App.Vector(),override=None,manual=App.Placement())
        self.refresh_list();self.redraw_selected()
    def redraw_selected(self):
        if self.src is not None and self.targets and not self._closed and not self._paused:
            self.preview_timer.stop();self.safe(self.show_preview)
    def poses(self):
        src,an,ak,targets,mode,axis,up,angle,off,centre,boundary=self.params()
        return [core.calculate(src,an,ak,*t,mode,axis,up,angle,off,*centre,*boundary,manual=a.get("manual"),tilt=self.tilt(),position=self.position.currentText(),first=self.placement_first(),elevation=self.elevation.value(),adjust=a) for t,a in zip(targets,self.adjustments)]
    def match_selected(self,kind):
        rows=self.selected_or_error()
        if len(rows)<2:raise ValueError("Select at least two instances; the lowest numbered is the reference.")
        poses=self.poses()
        ref=poses[rows[0]]
        anchor=self.effective_anchor()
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
        fields=("Source","AnchorElement","AnchorKind","Orientation","FacingAxis","KeepUpright","ExtraRotation","WorldOffset","ReferenceCentre","CentreElement","Boundary","BoundaryElement","ExtraTilt","PositionMode","BottomElevation","FirstTarget","FirstElement","FirstIndex","FirstCount")
        for other in drivers[1:]:
            if any(str(getattr(d,f,None))!=str(getattr(other,f,None)) for f in fields):
                raise ValueError("This array has different manually edited global settings. Use individual driver properties instead.")
        self.existing=group;self.src=d.Source;self.anchor_name=d.AnchorElement
        if isinstance(getattr(self.src,"Proxy",None),core.RangeSource):
            self.capture_mode.setCurrentIndex(core.CAPTURE_MODES.index(str(self.src.RangeMode)))
            self.reset_regions()
            if getattr(self.src,"Region",0):
                self.region.addItem("Saved part %d"%self.src.Region);self.region.setCurrentIndex(1)
            self.range_before=self.src.Before;self.before_label.setText(self.range_before.Label)
        self.update_capture_controls()
        self.capture_mode.setEnabled(False);self.before_button.setEnabled(False);self.region.setEnabled(False);self.limit.setEnabled(False)
        if getattr(self.src,"LimitEnabled",False):
            self.limit.blockSignals(True);self.limit.setChecked(True);self.limit.blockSignals(False)
            for w,v in zip(self.limit_dims,tuple(self.src.LimitSize)):
                w.blockSignals(True);w.setValue(v);w.blockSignals(False);w.setEnabled(False)
        self.update_capture_controls()
        self.source_label.setText(self.src.Label);self.anchor_label.setText(self.anchor_name or "Not selected")
        self.anchor_kind.setCurrentText(d.AnchorKind);self.position.setCurrentText(getattr(d,"PositionMode",core.POSITIONS[0]))
        if self.position.currentText()==core.MATCH_POSITION:
            self.matching=core.first_target(d)
            if self.matching:
                self.match_label.setText(describe(self.matching[:2]))
                self.freeze_matching.setChecked(self.matching[0].Name.startswith("KPBMatchingReferences"))
            self.freeze_matching.setEnabled(False)
            self.match_button.setEnabled(not self.freeze_matching.isChecked())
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
        result=core.array_output(group)
        if result:
            self.receiver=result.Receiver;self.receiver_label.setText(self.receiver.Label)
            self.output.setCurrentIndex(core.OUTPUT_MODES.index(str(result.Operation)))
            self.saved_visibility.extend([(result,result.Visibility),(self.receiver,self.receiver.Visibility)])
            result.Visibility=False;self.receiver.Visibility=True
        self.output.setEnabled(False);self.receiver_button.setEnabled(False)
        self.src.Visibility=True
        for w in (self.source_button,self.add_button,self.remove_button,self.clear_button):w.setEnabled(False)
        self.setWindowTitle("KPB Adaptive Transform — Object Array - Edit")
        self.update_source_stats();self.refresh_list()
        Gui.Selection.clearSelection()
    def enable_matching(self):
        self.position.setCurrentText(core.MATCH_POSITION)
        self.status.setText("Select the original matching face, then click Capture original matching feature.")
    def capture_matching(self):
        if self.isolate.isChecked():raise ValueError("Turn off isolated inspection before selecting the original matching feature.")
        if self.src is None:raise ValueError("Capture the shape to copy first.")
        o,n=one();o,n=core.feature_reference(o,n);self.validate_obj(o)
        ref=(o,n,0,0);core.matching_reference(ref)
        for t in self.targets:core.validate_matching(ref,t)
        self.matching=ref;self.match_label.setText(describe((o,n)))
        Gui.Selection.clearSelection();self.invalidate()
    def placement_first(self):
        if self.position.currentText()==core.MATCH_POSITION:return self.matching
        return self.targets[0] if self.targets else None
    def effective_anchor(self):
        return core.placement_anchor(self.src,self.anchor_name,self.anchor_kind.currentText(),self.position.currentText(),self.placement_first())
    def capture_centre(self):
        o,n=one();o,n=core.feature_reference(o,n);self.validate_obj(o);self.centre=(o,n);self.centre_label.setText(describe(self.centre));self.invalidate()
    def capture_boundary(self):
        o,n=one();o,n=core.feature_reference(o,n);self.validate_obj(o)
        if n and core.local_shape(o,n).ShapeType!="Edge":raise ValueError("Select an edge or whole boundary object.")
        self.boundary=(o,n);self.boundary_label.setText(describe(self.boundary));self.invalidate()
    def params(self):
        if self.src is None:raise ValueError("Capture a source first.")
        if not self.targets:raise ValueError("Capture at least one target.")
        if self.src in [x[0] for x in self.targets]:raise ValueError("Source cannot be a target.")
        if self.position.currentText()==core.MATCH_POSITION:core.matching_reference(self.matching)
        return (self.src,self.anchor_name,self.anchor_kind.currentText(),self.targets,self.mode.currentText(),self.axis.currentText(),self.upright.isChecked(),self.angle.value(),App.Vector(self.dx.value(),self.dy.value(),self.dz.value()),self.centre,self.boundary)
    def show_preview(self):
        if self.src is None:raise ValueError("Capture a source first.")
        green=(.05,.95,.3);orange=(.99,.55,.06);magenta=(.95,.18,.88)
        matching=self.position.currentText()==core.MATCH_POSITION
        if matching and self.matching is None:
            self.preview.draw(shape=core.world_shape(self.src))
            self.status.setText("Captured shape. Turn off isolated inspection if active, then capture the original matching feature.")
            return
        a=self.effective_anchor()
        sourcepoint=core.world(self.src).multVec(a)
        outlines=[]
        # Highlight only the captured anchor geometry and actual target edges/faces.
        if matching:
            outlines.append((core.matching_reference(self.matching)[1],green,4.))
        elif self.anchor_kind.currentText()=="Selected geometry" and self.anchor_name:
            outlines.append((core.world_shape(self.src,self.anchor_name),green,4.))
        elif not self.simple.isChecked():
            outlines.append((core.world_shape(self.src),green,2.))
        if self.isolate.isChecked():
            self.update_source_stats()
            self.preview.draw(shape=core.world_shape(self.src),anchor=sourcepoint)
            self.status.setText("Isolated inspection: cyan = captured material. Turn off to restore the model.")
            return
        if not self.targets:
            # Show the actual extracted piece even in simple preview, so a
            # region can be identified before selecting target locations.
            source_shape=core.world_shape(self.src) if hasattr(self.src,"After") else None
            self.preview.draw(shape=source_shape,anchor=sourcepoint,outlines=outlines)
            self.status.setText("Green dot = reference point. Cyan = extracted material. Add target locations." if source_shape is not None else "Green dot = reference point. Add target locations.");return
        selected=set(self.selected_indices())
        poses=self.poses();base=core.local_shape(self.src)
        shapes=[];special=[];points=[];placed=[];labels=[];seen=set();instances=[]
        check_base=core.receiver_shape(self.receiver) if self.output.currentIndex() and self.receiver is not None and self.contact.isChecked() else None
        counts={"full":0,"partial":0,"none":0}
        colors={"full":(.20,.80,.42),"partial":(.98,.72,.13),"none":(.93,.24,.22)}
        for i,((t,n,index,count),pose,adj) in enumerate(zip(self.targets,poses,self.adjustments)):
            p,refshape=core.target(t,n,index,count)
            color=magenta if i in selected else orange
            key=(t.Name,n,color)
            if key not in seen and not self.simple.isChecked():
                outlines.append((refshape,color,4. if i in selected else 3.));seen.add(key)
            if adj.get("excluded"):
                if i in selected:labels.append((p,str(i+1)+" off",magenta))
                continue
            points.append(p)
            sh=base.copy();sh.Placement=pose.multiply(sh.Placement)
            (special if i in selected else shapes).append(sh)
            if check_base is not None:
                state=core.overlap(check_base,sh);counts[state]+=1
                instances.append((i,sh,i in selected,colors[state]))
            else:instances.append((i,sh,i in selected))
            q=pose.multVec(a);placed.append(q)
            # Numbering is at the actual placed reference, even in planar mode.
            if len(self.targets)<=60 or i in selected:labels.append((q,str(i+1),magenta if i in selected else (0.,.7,.95)))
        self.preview.draw(anchor=sourcepoint,targets=points,placed=placed,outlines=outlines,labels=labels,instances=instances)
        self.preview.attach_picker(Gui.activeDocument().activeView(),self.picking_allowed,self.toggle_preview)
        duplicates=sum(1 for j,p in enumerate(points) if any((p-q).Length<1e-5 for q in points[:j]))
        msg="%d active copies; %d selected. Green dot = source; orange dots = targets; magenta = selected."%(len(shapes)+len(special),len(selected))
        if check_base is not None:
            msg+=" Overlap: %d full (green), %d partial (yellow), %d none (red)."%(counts["full"],counts["partial"],counts["none"])
            if self.output.currentIndex()==1:msg+=" Face-touching joins can be red but still work."
        elif self.output.currentIndex() and self.receiver is None:msg+=" Capture the object to join or cut."
        if duplicates:msg+=" %d coincident targets."%duplicates
        self.status.setText(msg)
    def tilt(self):return App.Vector(self.rx.value(),self.ry.value(),0)
    def apply(self):
        self.end_isolation();self.preview.clear()
        self.restore_existing()
        group,links=core.create(self.doc(),*self.params(),hide=self.hide.isChecked(),tilt=self.tilt(),position=self.position.currentText(),elevation=self.elevation.value(),adjustments=self.adjustments,existing=self.existing,output=self.output.currentText(),receiver=self.receiver,matching=self.matching,freeze_matching=self.freeze_matching.isChecked())
        App.Console.PrintMessage("Adaptive Placement Array: %s, %d linked copies.\n"%(self.output.currentText(),len(links)))
        Gui.Selection.clearSelection()
        self.accept()
class LegacyCommand:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"placement.svg"),"MenuText":"Adaptive Transform — Object Array","ToolTip":"Place linked objects by a selected mounting anchor; align to points, holes, faces or paths."}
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
class Command:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"placement.svg"),"MenuText":"Adaptive Transform","ToolTip":"Object Array or native Part Design Feature Pattern."}
    def IsActive(self):return App.ActiveDocument is not None
    def Activated(self):
        for obj,n in selections():
            if core.array_pairs(obj) or any(core.array_pairs(parent) for parent in obj.InList):
                LegacyCommand().Activated();return
        import kpb_native_transform_gui as ng
        if DIALOG is not None:
            try:DIALOG.show();DIALOG.raise_();return
            except RuntimeError:pass
        if ng.DIALOG is not None:
            try:ng.DIALOG.show();ng.DIALOG.raise_();return
            except RuntimeError:pass
        for obj,n in selections():
            if obj.TypeId=="PartDesign::PolarPattern" and obj.Name.startswith("KPBAdaptiveRotatedPattern"):
                QtWidgets.QMessageBox.information(Gui.getMainWindow(),"Adaptive Transform","This is a native rotated feature. Edit its PolarPattern properties and rotation axis in the model tree. Combined rotation-chain editing is not yet supported.")
                return
            if obj.TypeId=="PartDesign::PointPattern" and obj.Name.startswith("KPBAdaptiveTransform"):
                try:ng.show(obj)
                except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Adaptive Transform",str(e))
                return
        # Restore the full original editor as the default for ordinary
        # objects; tree-selected Part Design features enter native mode.
        selected=selections()
        if selected:
            try:
                import kpb_native_transform as native
                if all(not n for o,n in selected):
                    native.source_features(selected)
                    import kpb_native_transform_gui
                    kpb_native_transform_gui.show();return
            except Exception:pass
        LegacyCommand().Activated()
_registered=False
def register():
    global _registered
    if not _registered:
        Gui.addCommand("KPB_AdaptivePlacement",Command())
        Gui.addCommand("KPB_LinkedObjectArray",LegacyCommand())
        _registered=True
