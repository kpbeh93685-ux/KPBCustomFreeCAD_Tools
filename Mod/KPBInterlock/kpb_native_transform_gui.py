"""Location and instance editor for native Part Design Point Pattern."""
import os
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore,QtWidgets
import kpb_native_transform as native
DIALOG=None

def selections():
    return [(s.Object,n) for s in Gui.Selection.getSelectionEx() for n in (s.SubElementNames or [""])]

class Dialog(QtWidgets.QDockWidget):
    def __init__(self,existing=None):
        super().__init__("KPB Adaptive Transform — native features",Gui.getMainWindow())
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.document=App.ActiveDocument;self.body=None;self.features=[];self.origin=None;self.origin_shape=None;self.offsets=[];self.settings=[];self.pattern=None;self.pending=False;self.marker=None;self.existing=existing;self.preview_enabled=False;self.visual_cache=None;self.visual_key=None
        w=QtWidgets.QWidget();self.setWidget(w);f=QtWidgets.QVBoxLayout(w)
        modes=QtWidgets.QHBoxLayout();f.addLayout(modes)
        modes.addWidget(QtWidgets.QLabel("Feature Pattern"))
        self.switch_button=QtWidgets.QPushButton("Switch to Object Array…");self.switch_button.clicked.connect(lambda *a:self.safe(self.switch_object));modes.addWidget(self.switch_button)
        self.controls=QtWidgets.QWidget();f.addWidget(self.controls);g=QtWidgets.QVBoxLayout(self.controls);g.setContentsMargins(0,0,0,0)
        self.tabs=QtWidgets.QTabWidget();g.addWidget(self.tabs)
        def page(title):
            sc=QtWidgets.QScrollArea();sc.setWidgetResizable(True);w=QtWidgets.QWidget();sc.setWidget(w)
            layout=QtWidgets.QVBoxLayout(w);self.tabs.addTab(sc,title);return layout
        def button(layout,label,fn):
            b=QtWidgets.QPushButton(label);b.clicked.connect(lambda *args:self.safe(fn));layout.addWidget(b);return b
        def label(layout,text):
            l=QtWidgets.QLabel(text);l.setWordWrap(True);layout.addWidget(l);return l
        def vector(layout,prefix):
            form=QtWidgets.QFormLayout();layout.addLayout(form);out=[]
            for ax in ("X","Y","Z"):
                q=QtWidgets.QDoubleSpinBox();q.setRange(-100000,100000);q.setDecimals(3);q.setSuffix(" mm")
                form.addRow(prefix+" "+ax,q);out.append(q)
            return out
        main=page("Pattern")
        label(main,"1. Features")
        self.feature_label=label(main,"None selected")
        self.feature_button=button(main,"Capture selected features",self.capture_features)
        self.support=QtWidgets.QCheckBox("Include support feature (Chamfer / Fillet)");self.support.setChecked(True);main.addWidget(self.support)
        label(main,"2. Locations")
        self.origin_label=label(main,"Original location: not selected")
        button(main,"Capture original location",self.capture_origin)
        self.target_kind=QtWidgets.QComboBox();self.target_kind.addItems(["Selected geometry","Sketch / point object","Path edge samples"]);main.addWidget(self.target_kind)
        self.path_count=QtWidgets.QSpinBox();self.path_count.setRange(1,300);self.path_count.setValue(8);self.path_count.setPrefix("Samples: ");main.addWidget(self.path_count)
        self.path_count.setVisible(False);self.target_kind.currentIndexChanged.connect(lambda i:self.path_count.setVisible(i==2))
        button(main,"Add selected destinations",self.add_targets)
        button(main,"Find matching locations in selected objects",self.find_matching)
        label(main,"For many identical supports: capture one flat reference face, select the whole binder, then find matches. Review the locations before Apply.")
        self.xyz=vector(main,"Offset");button(main,"Add XYZ offset",self.add_offset)
        label(main,"Offsets are measured from the original location. No source centre is needed.")
        main.addStretch()
        inst=page("Instances")
        self.list=QtWidgets.QListWidget();self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection);self.list.setMinimumHeight(120);inst.addWidget(self.list)
        self.selection_summary=label(inst,"No copies selected")
        self.focus_only=QtWidgets.QCheckBox("Show selected copies only");inst.addWidget(self.focus_only)
        self.focus_only.toggled.connect(self.draw_markers)
        label(inst,"Click a coloured copy in the 3D view to select it. Cyan = active, magenta = selected, grey = excluded.")
        button(inst,"Select all",self.list.selectAll)
        button(inst,"Clear selection",self.list.clearSelection)
        button(inst,"Remove selected locations",self.remove)
        button(inst,"Exclude selected",lambda:self.exclude(True))
        button(inst,"Restore selected",lambda:self.exclude(False))
        self.group_name=QtWidgets.QLineEdit();self.group_name.setPlaceholderText("Group name");inst.addWidget(self.group_name)
        button(inst,"Assign selected to group",self.assign_group)
        self.group_picker=QtWidgets.QComboBox();inst.addWidget(self.group_picker)
        button(inst,"Select group",self.select_group)
        self.rotation=QtWidgets.QDoubleSpinBox();self.rotation.setRange(-360,360);self.rotation.setDecimals(2);self.rotation.setSuffix("°");inst.addWidget(self.rotation)
        button(inst,"Set selected Z rotation",lambda:self.rotate_selected(self.rotation.value(),True))
        shortcuts=QtWidgets.QHBoxLayout();inst.addLayout(shortcuts)
        for degrees in (-90,90,180):
            button(shortcuts,"%+d°"%degrees,lambda a=degrees:self.rotate_selected(a,False))
        label(inst,"Rotate about the captured original location, around the Body Z axis.")
        self.correction=vector(inst,"Move selected")
        button(inst,"Add translation to selected",lambda:self.correct(False))
        button(inst,"Set selected correction",lambda:self.correct(True))
        button(inst,"Reset selected corrections",self.reset_corrections)
        adv=page("Advanced")
        self.axes=QtWidgets.QComboBox();self.axes.addItems(["XYZ","XY / preserve Z","XZ / preserve Y","YZ / preserve X"]);adv.addWidget(self.axes)
        label(adv,"Preserve an axis to keep the original feature height or depth.")
        self.global_offset=vector(adv,"All copies")
        label(adv,"Feature Pattern supports translation and rotation about Body Z at the original height. Object Array supports arbitrary 3D rotation.")
        self.markers=QtWidgets.QCheckBox("Show location markers");self.markers.setChecked(True);adv.addWidget(self.markers)
        adv.addStretch()
        self.list.itemSelectionChanged.connect(self.draw_markers)
        self.tabs.currentChanged.connect(self.draw_markers)
        self.support.toggled.connect(self.draw_markers)
        self.axes.currentIndexChanged.connect(self.refresh)
        self.markers.toggled.connect(self.draw_markers)
        for q in self.global_offset:q.valueChanged.connect(self.refresh)
        self.status=QtWidgets.QLabel("");self.status.setWordWrap(True);f.addWidget(self.status)
        row=QtWidgets.QHBoxLayout();f.addLayout(row)
        self.preview_button=button(row,"Preview",self.preview)
        self.apply_button=button(row,"Apply",self.apply)
        self.cancel_button=button(row,"Cancel",self.cancel)
        self.timer=QtCore.QTimer(self);self.timer.timeout.connect(self.check_document);self.timer.start(500)
        if existing is not None:
            self.body,self.points,self.offsets,self.settings,self.origin=native.load_locations(existing)
            self.features=list(existing.Originals)
            self.feature_label.setText(", ".join(o.Label for o in self.features))
            self.feature_button.setEnabled(False);self.support.setEnabled(False)
            self.origin_label.setText("Saved original location" if self.origin is not None else "Original location: not selected")
            self.refresh()
            Gui.Selection.clearSelection()
        elif selections():self.safe(self.capture_features)
    def safe(self,fn):
        try:fn()
        except Exception as e:self.status.setText(str(e))
    def check_document(self):
        if App.ActiveDocument!=self.document:self.close()
    def capture_features(self):
        self.body,self.features=native.source_features(selections())
        if self.body.Document!=self.document:raise ValueError("Select features in this document.")
        self.visual_cache=None;self.visual_key=None;self.preview_enabled=False
        self.feature_label.setText(", ".join(o.Label for o in self.features));self.origin=None;self.origin_shape=None;self.origin_label.setText("Original location: not selected");self.offsets=[];self.settings=[];self.refresh();Gui.Selection.clearSelection()
    def capture_origin(self):
        if not self.features:raise ValueError("Capture the features first.")
        s=selections()
        if len(s)!=1:raise ValueError("Select one reference at the original location.")
        p=native.reference_point(*s[0])
        o,name=native.refs.feature_reference(*s[0])
        self.origin_shape=native.refs.world_shape(o,name).copy()
        self.origin=p;self.origin_label.setText("Original: "+s[0][0].Label+" / "+s[0][1])
        if self.existing is None:self.offsets=[];self.settings=[]
        self.refresh();Gui.Selection.clearSelection()
    def add_targets(self):
        if self.origin is None:raise ValueError("Capture the original location first, or use XYZ offsets.")
        sel=selections()
        if not sel:raise ValueError("Select destination geometry.")
        points=[]
        for o,n in sel:
            o,n=native.refs.feature_reference(o,n)
            if o.Document!=self.document:raise ValueError("Select references in this document.")
            mode=self.target_kind.currentIndex()
            if mode==0:points.append(native.reference_point(o,n))
            elif mode==1:
                sh=native.refs.world_shape(o)
                if sh.Edges or sh.Faces:raise ValueError("Select a point-only sketch or object.")
                points.extend(v.Point for v in sh.Vertexes)
            else:
                if not n or native.refs.world_shape(o,n).ShapeType!="Edge":raise ValueError("Select a path edge.")
                count=self.path_count.value()
                points.extend(native.refs.target(o,n,i,count)[0] for i in range(count))
        self.append_offsets([p-self.origin for p in points]);Gui.Selection.clearSelection()
    def find_matching(self):
        if self.origin_shape is None:raise ValueError("Capture the original flat face first.")
        sel=selections()
        if not sel:raise ValueError("Select the binder or target objects in the tree.")
        objects=[]
        for o,name in sel:
            if name:raise ValueError("Select whole objects in the tree, not individual faces.")
            if o.Document!=self.document:raise ValueError("Select objects in this document.")
            objects.append(o)
        offsets=native.matching_faces(self.origin_shape,objects)
        self.append_offsets(offsets)
        self.status.setText("%d matching locations found. Check the markers and exclude unwanted locations in Instances."%len(offsets))
        Gui.Selection.clearSelection()
    def append_offsets(self,values):
        new=native.unique_offsets(self.offsets+values)
        for v in new[len(self.offsets):]:self.settings.append({"correction":App.Vector(),"excluded":False,"group":"","angle":0.})
        self.offsets=new;self.refresh()
    def add_offset(self):
        self.append_offsets([App.Vector(*(q.value() for q in self.xyz))])
    def rows(self):
        return sorted({self.list.row(x) for x in self.list.selectedItems()})
    def require_rows(self):
        rows=self.rows()
        if not rows:raise ValueError("Select one or more locations in Instances.")
        return rows
    def remove(self):
        for i in reversed(self.rows()):self.offsets.pop(i);self.settings.pop(i)
        self.refresh()
    def exclude(self,value):
        for i in self.require_rows():self.settings[i]["excluded"]=value
        self.refresh()
    def assign_group(self):
        name=self.group_name.text().strip()
        if not name:raise ValueError("Enter a group name.")
        for i in self.require_rows():self.settings[i]["group"]=name
        self.refresh()
    def select_group(self):
        name=self.group_picker.currentText()
        for i,s in enumerate(self.settings):self.list.item(i).setSelected(bool(name) and s["group"]==name)
    def correct(self,absolute):
        v=App.Vector(*(q.value() for q in self.correction))
        for i in self.require_rows():
            self.settings[i]["correction"]=v if absolute else self.settings[i]["correction"]+v
        self.refresh()
    def rotate_selected(self,angle,absolute):
        if self.origin is None:raise ValueError("Capture original location before rotating.")
        if self.existing is not None:raise ValueError("Rotation is available when creating a new feature pattern.")
        for i in self.require_rows():
            s=self.settings[i];s["angle"]=native.normalized_angle(angle if absolute else s.get("angle",0.)+angle)
        self.refresh()
    def reset_corrections(self):
        for i in self.require_rows():
            self.settings[i]["correction"]=App.Vector();self.settings[i]["angle"]=0.
        self.refresh()
    def effective(self,i):
        v=App.Vector(self.offsets[i]);mode=self.axes.currentIndex()
        if mode==1:v.z=0
        elif mode==2:v.y=0
        elif mode==3:v.x=0
        return v+self.settings[i]["correction"]+App.Vector(*(q.value() for q in self.global_offset))
    def active_offsets(self):
        vs=[self.effective(i) for i,s in enumerate(self.settings) if not s["excluded"]]
        result=native.unique_offsets(vs)
        if len(result)!=len(vs):raise ValueError("Two active locations coincide, or one coincides with the original. Exclude or adjust them.")
        for i,s in enumerate(self.settings):
            if not s["excluded"] and abs(s.get("angle",0.))>1e-5:
                native.rotated_pattern_axis(self.body,self.origin,self.effective(i),s["angle"])
        return result
    def refresh(self,*args):
        rows=self.rows();self.list.blockSignals(True);self.list.clear()
        for i,s in enumerate(self.settings):
            v=self.effective(i)
            item=QtWidgets.QListWidgetItem("Copy %02d — %s%s"%(i+1,"Excluded" if s["excluded"] else "Active"," ["+s["group"]+"]" if s["group"] else ""))
            angle=s.get("angle",0.)
            if abs(angle)>1e-5:item.setText(item.text()+" · %g°"%angle)
            item.setToolTip("X %.3f, Y %.3f, Z %.3f mm; Body Z rotation %g°"%(v.x,v.y,v.z,angle))
            self.list.addItem(item)
            self.list.item(i).setSelected(i in rows)
        self.list.blockSignals(False)
        prev=self.group_picker.currentText();self.group_picker.clear();self.group_picker.addItems(sorted({s["group"] for s in self.settings if s["group"]}));self.group_picker.setCurrentText(prev)
        self.status.setText("%d active / %d additional locations"%(sum(not s["excluded"] for s in self.settings),len(self.offsets)))
        self.draw_markers()
    def visual_shape(self):
        key=(self.support.isChecked(),tuple((o.Name,str(native.refs.world(o))) for o in self.features))
        if self.visual_cache is None or self.visual_key!=key:
            self.visual_cache=native.visual_feature_shapes(self.features,self.support.isChecked())
            self.visual_key=key
        return self.visual_cache
    def pick_copy(self,index,generation):
        if self.marker is None or generation!=self.marker.generation or self.tabs.currentIndex()!=1:return
        if 0<=index<self.list.count():
            item=self.list.item(index);item.setSelected(not item.isSelected())
    def draw_markers(self,*args):
        if not hasattr(self,"selection_summary"):return
        selected=set(self.rows())
        active=sum(not s["excluded"] for s in self.settings)
        self.selection_summary.setText("%d selected · %d active · %d excluded"%(len(selected),active,len(self.settings)-active))
        if self.marker:self.marker.clear()
        if self.pending or not self.markers.isChecked() or not self.features or not self.settings or App.ActiveDocument!=self.document:return
        from kpb_placement_gui import Preview
        if self.marker is None:self.marker=Preview()
        labels=[];points=[];outlines=[];instances=[]
        show_shapes=self.preview_enabled or self.tabs.currentIndex()==1
        base=None
        if show_shapes or self.origin is None:
            try:base=self.visual_shape()
            except Exception as e:
                self.status.setText("Feature outlines unavailable: "+str(e))
        anchor=self.origin if self.origin is not None else (base.BoundBox.Center if base is not None else None)
        if anchor is None:return
        for i,s in enumerate(self.settings):
            if self.focus_only.isChecked() and selected and i not in selected:continue
            v=self.effective(i);p=anchor+v
            color=(.95,.18,.88) if i in selected else (.55,.55,.55) if s["excluded"] else (.05,.8,.95)
            # Draw the outline on top of surrounding assembly geometry, and
            # use the same actual tool volume for viewport picking.
            if base is not None and show_shapes:
                sh=base.copy()
                angle=s.get("angle",0.)
                if abs(angle)>1e-5 and self.origin is not None:
                    axis=native.refs.world(self.body).Rotation.multVec(App.Vector(0,0,1))
                    sh.rotate(self.origin,axis,angle)
                sh.translate(v)
                outlines.append((sh,color,5. if i in selected else 2.))
                if not s["excluded"] or i in selected:instances.append((i,sh,i in selected,color))
            elif self.origin_shape is not None:
                sh=self.origin_shape.copy()
                angle=s.get("angle",0.)
                if abs(angle)>1e-5 and self.origin is not None:
                    sh.rotate(self.origin,native.refs.world(self.body).Rotation.multVec(App.Vector(0,0,1)),angle)
                sh.translate(v);outlines.append((sh,color,5. if i in selected else 2.))
            points.append(p);labels.append((p,str(i+1)+(" off" if s["excluded"] else ""),color))
        if base is not None and show_shapes:outlines.append((base,(.05,.95,.3),3.))
        self.marker.draw(anchor=anchor,targets=points,outlines=outlines,labels=labels,instances=instances)
        if self.tabs.currentIndex()==1 and instances:
            self.marker.attach_picker(Gui.activeDocument().activeView(),lambda:self.tabs.currentIndex()==1,self.pick_copy)
        Gui.activeDocument().activeView().redraw()
    def switch_object(self):
        from kpb_placement_gui import confirm_switch
        if not confirm_switch(self,bool(self.features or self.offsets or self.existing),"Object Array"):return
        if self.pending:self.rollback()
        self.close()
        from kpb_placement_gui import LegacyCommand
        LegacyCommand().Activated()
    def preview(self):
        if not self.body or not self.features:raise ValueError("Select features first.")
        self.active_offsets()
        if App.ActiveDocument!=self.document:raise ValueError("Return to the original document.")
        self.visual_cache=None
        self.preview_enabled=True
        self.tabs.setCurrentIndex(1)
        self.draw_markers()
        self.status.setText("Preview only — %d active copies. Click a copy to select it. No feature has been created."%len(self.active_offsets()))
    def rollback(self):
        if self.pending:
            self.document.abortTransaction();self.pending=False;self.pattern=None
    def apply(self):
        if not self.body or not self.features:raise ValueError("Select features first.")
        offsets=self.active_offsets()
        if App.ActiveDocument!=self.document:raise ValueError("Return to the original document.")
        if not self.document.UndoMode:raise ValueError("Enable Undo in FreeCAD before applying.")
        if self.marker:self.marker.clear()
        self.document.openTransaction("Adaptive native feature pattern");self.pending=True
        try:
            angles=[s.get("angle",0.) for s in self.settings if not s["excluded"]]
            rotated=any(abs(a)>1e-5 for a in angles)
            if self.existing is not None and rotated:raise ValueError("Saved translation-only patterns cannot be converted to rotated patterns in place. Create a new Feature Pattern.")
            if self.existing is not None:self.pattern,self.points=native.edit_pattern(self.existing,offsets)
            elif rotated:self.pattern,self.points=native.build_rotated(self.body,self.features,offsets,angles,self.origin,self.support.isChecked())
            else:self.pattern,self.points=native.build(self.body,self.features,offsets,self.support.isChecked())
            native.save_locations(self.pattern,self.body,[self.effective(i) for i in range(len(self.offsets))],self.settings,self.origin)
            if any(abs(s.get("angle",0.))>1e-5 for s in self.settings) or hasattr(self.pattern,"KPBRotations"):
                if not hasattr(self.pattern,"KPBRotations"):self.pattern.addProperty("App::PropertyFloatList","KPBRotations","Adaptive locations")
                self.pattern.KPBRotations=[s.get("angle",0.) for s in self.settings]
                self.pattern.setEditorMode("KPBRotations",1)
            self.document.commitTransaction();self.pending=False
        except Exception:
            self.rollback();self.draw_markers();raise
        Gui.Selection.clearSelection();self.close()
    def cancel(self):self.close()
    def closeEvent(self,event):
        global DIALOG
        try:self.rollback()
        finally:
            if self.marker:self.marker.clear()
            self.timer.stop()
            if DIALOG is self:DIALOG=None
            super().closeEvent(event)

def show(existing=None):
    global DIALOG
    if DIALOG is not None:
        try:DIALOG.show();DIALOG.raise_();return
        except RuntimeError:DIALOG=None
    DIALOG=Dialog(existing)
    main=Gui.getMainWindow();main.addDockWidget(QtCore.Qt.RightDockWidgetArea,DIALOG);main.resizeDocks([DIALOG],[320],QtCore.Qt.Horizontal);DIALOG.show()
def clear(*args):
    global DIALOG
    DIALOG=None
