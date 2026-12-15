"""Simple surface-driven workflow; no plane origins or normals required."""
import os
import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtWidgets
from kpb_interlock_gui import Preview,selected_bodies
from kpb_interlock_selection import references
from kpb_interlock_surface import infer_wall,partition,cached_surface_joint,create_surface,band,interior,infer_walls,finished_partition,nominal_shell,transition_walls,wall_core,group_layout,same_group,group_names
from kpb_interlock_enclosure import KEYS,NAMES,norm
from kpb_interlock_profiles import STYLES,contacts,edge_id
from kpb_interlock_tasks import show,idle

COLORS=[(.25,.65,.9),(.95,.65,.22),(.3,.8,.45),(.72,.48,.8),(.8,.7,.3),(.4,.75,.75)]
class SurfaceDialog(QtWidgets.QDialog):
    def __init__(self,body):
        super().__init__(Gui.getMainWindow());self.body=body;self.preview=Preview();self.original_visibility=body.Visibility
        self.setWindowTitle("Automatic Interlock 0.8.8.8 - corner compensation")
        self.rows={};self.groups={};self.cache=None;self.edge_overrides={};self.current_edge=None
        lay=QtWidgets.QVBoxLayout(self)
        for txt in ("1. Select inner wall faces or a fillet/chamfer joining two inner walls.","2. Click Add selected wall faces. Repeat or multi-select.","3. Preview panels, then OK to create the interlocking bodies."):
            lbl=QtWidgets.QLabel(txt);lbl.setWordWrap(True);lay.addWidget(lbl)
        self.add_button=QtWidgets.QPushButton("Add selected wall faces");lay.addWidget(self.add_button)
        self.table=QtWidgets.QTableWidget(0,3);self.table.setHorizontalHeaderLabels(["Panel","Thickness (mm)","Body group"])
        self.table.horizontalHeader().setStretchLastSection(True);self.table.setMinimumHeight(130);lay.addWidget(self.table)
        help_groups=QtWidgets.QLabel("Same group = one continuous body. Different groups = interlocking seams only between them.");help_groups.setWordWrap(True);lay.addWidget(help_groups)
        self.detach_button=QtWidgets.QPushButton("Only highlighted panel removable");lay.addWidget(self.detach_button);self.detach_button.clicked.connect(self.detach_wall)
        self.separate_button=QtWidgets.QPushButton("Separate all panels");lay.addWidget(self.separate_button);self.separate_button.clicked.connect(self.separate_all)
        self.remove_button=QtWidgets.QPushButton("Remove highlighted wall");lay.addWidget(self.remove_button)
        self.clear_button=QtWidgets.QPushButton("Reset all wall selections");lay.addWidget(self.clear_button)
        self.advanced=QtWidgets.QGroupBox("Joint settings (optional)");self.advanced.setCheckable(True);self.advanced.setChecked(False)
        form=QtWidgets.QFormLayout(self.advanced)
        def mm(lo,hi,v):
            x=QtWidgets.QDoubleSpinBox();x.setRange(lo,hi);x.setDecimals(2);x.setValue(v);x.setSuffix(" mm");return x
        self.pitch=mm(1,1000,15);self.clear=mm(0,5,.2);self.minwall=mm(.1,20,.8);self.corner=mm(0,100,0)
        for name,w in (("Connector spacing",self.pitch),("Clearance",self.clear),("Minimum feature",self.minwall),("Corner setback",self.corner)):form.addRow(name,w)
        lay.addWidget(self.advanced)
        self.advanced.toggled.connect(lambda checked:[w.setVisible(checked) for w in self.advanced.findChildren(QtWidgets.QWidget) if w.parentWidget()==self.advanced])
        self.advanced.toggled.emit(False)
        from kpb_interlock_mitre import MODES as SEAMS
        self.seam_geometry=QtWidgets.QComboBox();self.seam_geometry.addItems(SEAMS)
        lay.addWidget(QtWidgets.QLabel("Vertical corner seam geometry"));lay.addWidget(self.seam_geometry)
        self.seam_geometry.currentTextChanged.connect(self.invalidate)
        self.bottom_seam=QtWidgets.QComboBox();self.bottom_seam.addItems(SEAMS)
        lay.addWidget(QtWidgets.QLabel("Bottom edge seam geometry"));lay.addWidget(self.bottom_seam)
        self.top_seam=QtWidgets.QComboBox();self.top_seam.addItems(SEAMS)
        lay.addWidget(QtWidgets.QLabel("Top edge seam geometry"));lay.addWidget(self.top_seam)
        self.bottom_seam.currentTextChanged.connect(self.invalidate);self.top_seam.currentTextChanged.connect(self.invalidate)
        self.global_style=QtWidgets.QComboBox();self.global_style.addItems(STYLES[:-1])
        lay.addWidget(QtWidgets.QLabel("Default joint profile"));lay.addWidget(self.global_style)
        self.hole_mode=QtWidgets.QComboBox();self.hole_mode.addItems(["Preserve finished geometry","Preserve axial bores (legacy)","Avoid openings (adaptive)","Strict / no adaptation"]);lay.addWidget(QtWidgets.QLabel("Hole handling"));lay.addWidget(self.hole_mode);self.hole_mode.currentIndexChanged.connect(self.invalidate)
        note=QtWidgets.QLabel("Preserve finished geometry: retain existing holes, fillets, chamfers and pockets. Local material-path screening is conservative; strength is not certified.");note.setWordWrap(True);lay.addWidget(note)
        self.relief=QtWidgets.QCheckBox("Dogbone corner relief (Finger sockets)");lay.addWidget(self.relief)
        self.relief_radius=mm(.1,5,.4);self.relief_radius.setEnabled(False)
        lay.addWidget(QtWidgets.QLabel("Dogbone radius"));lay.addWidget(self.relief_radius)
        self.relief.toggled.connect(self.relief_radius.setEnabled);self.relief.toggled.connect(self.invalidate);self.relief_radius.valueChanged.connect(self.invalidate)
        self.convex_treatment=QtWidgets.QComboBox();self.convex_treatment.addItems(["None","Fillet","Chamfer"])
        lay.addWidget(QtWidgets.QLabel("Convex mating-corner compensation"));lay.addWidget(self.convex_treatment)
        self.convex_radius=mm(.05,2,.25);self.convex_radius.setEnabled(False)
        lay.addWidget(QtWidgets.QLabel("Fillet radius / chamfer size"));lay.addWidget(self.convex_radius)
        self.convex_treatment.currentIndexChanged.connect(lambda n:self.convex_radius.setEnabled(n!=0))
        self.convex_treatment.currentIndexChanged.connect(self.invalidate);self.convex_radius.valueChanged.connect(self.invalidate)
        self.edge_group=QtWidgets.QGroupBox("Individual mating edges");el=QtWidgets.QVBoxLayout(self.edge_group)
        self.edge_detect=QtWidgets.QPushButton("Detect / refresh mating edges");el.addWidget(self.edge_detect)
        self.edge_list=QtWidgets.QComboBox();el.addWidget(self.edge_list)
        self.edge_pick=QtWidgets.QPushButton("Use selected corner edge / transition");el.addWidget(self.edge_pick)
        self.edge_highlight=QtWidgets.QPushButton("Highlight chosen seam");el.addWidget(self.edge_highlight)
        self.edge_form=QtWidgets.QWidget();ef=QtWidgets.QFormLayout(self.edge_form)
        self.edge_seam=QtWidgets.QComboBox();self.edge_seam.addItems(["Use default"]+SEAMS);ef.addRow("Seam geometry",self.edge_seam)
        self.edge_style=QtWidgets.QComboBox();self.edge_style.addItems(["Use default"]+STYLES);ef.addRow("Profile",self.edge_style)
        self.edge_count=QtWidgets.QSpinBox();self.edge_count.setRange(0,50);self.edge_count.setSpecialValueText("Automatic");ef.addRow("Count",self.edge_count)
        self.edge_pitch=mm(0,1000,0);self.edge_pitch.setSpecialValueText("Global");ef.addRow("Spacing",self.edge_pitch)
        self.edge_depth=mm(0,1000,0);self.edge_depth.setSpecialValueText("Automatic");ef.addRow("Depth",self.edge_depth)
        self.edge_clear=mm(-.01,5,-.01);self.edge_clear.setSpecialValueText("Global");ef.addRow("Clearance",self.edge_clear)
        self.pattern=QtWidgets.QLineEdit();self.pattern.setPlaceholderText("e.g. Finger, Puzzle piece")
        ef.addRow("Repeating pattern",self.pattern)
        help=QtWidgets.QLabel("Optional: comma-separated profile names, in order along the edge. Leave empty for one profile. No joint skips a position.");help.setWordWrap(True);ef.addRow(help)
        self.edge_apply=QtWidgets.QPushButton("Apply edge settings");ef.addRow(self.edge_apply)
        self.edge_reset=QtWidgets.QPushButton("Reset this edge");ef.addRow(self.edge_reset)
        el.addWidget(self.edge_form);self.edge_form.hide();lay.addWidget(self.edge_group)
        self.edge_detect.clicked.connect(self.detect_edges)
        self.edge_pick.clicked.connect(self.pick_edge)
        self.edge_highlight.clicked.connect(self.highlight_edge)
        self.edge_list.currentTextChanged.connect(self.load_edge)
        self.edge_apply.clicked.connect(self.apply_edge)
        self.edge_reset.clicked.connect(self.reset_edge)
        self.global_style.currentTextChanged.connect(self.invalidate)
        self.viewmode=QtWidgets.QComboBox();self.viewmode.addItems(["Original / select faces","Colour-coded panel boundaries","Assembled interlocks","Exploded interlocks"]);lay.addWidget(self.viewmode)
        self.spread=mm(0,500,10);lay.addWidget(QtWidgets.QLabel("Exploded separation"));lay.addWidget(self.spread)
        self.preview_button=QtWidgets.QPushButton("Preview panels");lay.addWidget(self.preview_button)
        self.status=QtWidgets.QLabel("No walls selected.");self.status.setWordWrap(True);lay.addWidget(self.status)
        self.add_button.clicked.connect(self.capture);self.remove_button.clicked.connect(self.remove);self.clear_button.clicked.connect(self.reset)
        self.preview_button.clicked.connect(self.show_preview)
        self.viewmode.currentTextChanged.connect(self.view_changed)
        for w in (self.pitch,self.clear,self.minwall,self.corner):w.valueChanged.connect(self.invalidate)
        self.spread.valueChanged.connect(self.redraw)
    def restore(self,*args):
        self.preview.clear();self.body.Visibility=self.original_visibility
    def invalidate(self,*args):
        self.cache=None;self.restore()
    def base_values(self):
        return {k:w.value() for k,w in self.rows.items()},self.pitch.value(),self.clear.value(),self.minwall.value(),self.corner.value()
    def values(self):
        return (*self.base_values(),{"default":self.global_style.currentText(),"seam_geometry":self.seam_geometry.currentText(),"bottom_seam":self.bottom_seam.currentText(),"top_seam":self.top_seam.currentText(),"edges":dict(self.edge_overrides),"adaptive":self.hole_mode.currentIndex()==2,"preserve_bores":self.hole_mode.currentIndex()==1,"preserve_finished":self.hole_mode.currentIndex()==0,"local_wall_envelope":self.hole_mode.currentIndex()==0,"adapt_finished_depth":self.hole_mode.currentIndex()==0,"relief_radius":self.relief_radius.value() if self.relief.isChecked() else 0.,"convex_treatment":self.convex_treatment.currentText(),"convex_radius":self.convex_radius.value(),"groups":{NAMES[KEYS.index(k)]:w.currentText() for k,w in self.groups.items()}})
    def partition_for_ui(self,source,ts):
        if self.hole_mode.currentIndex()==0:return finished_partition(source,ts,self.clear.value(),self.values()[-1],self.minwall.value(),self.pitch.value(),self.corner.value())
        return partition(source,ts)
    def detect_edges(self,*args):
        try:
            ts,*_=self.base_values();r,keys,raw=self.partition_for_ui(self.body.Tip.Shape,ts)
            if self.hole_mode.currentIndex()==0:r,keys,raw=partition(nominal_shell(wall_core(self.body.Tip.Shape),ts),ts)
            ids=[edge_id(a,b) for a,b in contacts(raw,keys) if not same_group(a,b,self.values()[-1])]
            self.edge_overrides={k:v for k,v in self.edge_overrides.items() if k in ids}
            self.edge_list.blockSignals(True);self.edge_list.clear();self.edge_list.addItems(ids);self.edge_list.blockSignals(False)
            self.edge_form.setVisible(bool(ids));self.load_edge(self.edge_list.currentText())
            self.status.setText("%d mating edges detected. Choose an edge and apply its profile."%len(ids))
        except Exception as e:self.status.setText(str(e))
    def seam_lines(self):
        ts,*_=self.base_values();r,keys,raw=self.partition_for_ui(self.body.Tip.Shape,ts)
        if self.hole_mode.currentIndex()==0:r,keys,raw=partition(nominal_shell(wall_core(self.body.Tip.Shape),ts),ts)
        result={}
        for a,b in contacts(raw,keys):
            if same_group(a,b,self.values()[-1]):continue
            i,j=a[0],b[0];k=3-i-j
            start,end=interior(r,k,ts)
            xyz=[0.]*3;xyz[i]=band(r,a,ts[a])[1 if a[1]<0 else 0];xyz[j]=band(r,b,ts[b])[1 if b[1]<0 else 0]
            xyz[k]=start;p1=App.Vector(*xyz);xyz[k]=end;p2=App.Vector(*xyz)
            result[edge_id(a,b)]=(p1,p2)
        return result
    def pick_edge(self,*args):
        try:
            rec=references()
            if len(rec)==1 and rec[0][0] in (self.body,self.body.Tip) and isinstance(rec[0][2],Part.Face):
                ks=sorted(transition_walls(self.body.Tip.Shape,rec[0][2],self.hole_mode.currentIndex()==0),key=KEYS.index);eid=edge_id(*ks)
                self.detect_edges();self.edge_list.setCurrentText(eid)
                if self.edge_list.currentText()!=eid:raise ValueError("Add both adjoining walls first.")
                self.highlight_edge();return
            if len(rec)!=1 or rec[0][0] not in (self.body,self.body.Tip) or not isinstance(rec[0][2],Part.Edge):
                raise ValueError("Select one straight INNER corner edge on the source.")
            e=rec[0][2]
            if len(e.Vertexes)!=2 or not isinstance(e.Curve,(Part.Line,Part.LineSegment)):raise ValueError("Select a straight corner edge.")
            a,b=[v.Point for v in e.Vertexes];direction=b-a
            hits=[]
            for eid,(p,q) in self.seam_lines().items():
                u=q-p
                if direction.cross(u).Length>1e-6*direction.Length*u.Length:continue
                if (a-p).cross(u).Length/u.Length>1e-5:continue
                hits.append(eid)
            if len(hits)!=1:raise ValueError("Edge does not uniquely identify an inner seam; choose from the list.")
            self.detect_edges();self.edge_list.setCurrentText(hits[0]);self.highlight_edge()
        except Exception as e:self.status.setText(str(e))
    def highlight_edge(self,*args):
        try:
            line=self.seam_lines()[self.current_edge]
            self.viewmode.setCurrentIndex(0);self.restore();self.preview.line(line)
            self.status.setText(self.current_edge+": orange inner seam. Apply profile settings, then Preview.")
        except Exception as e:self.status.setText(str(e))
    def load_edge(self,eid):
        self.current_edge=eid
        spec=self.edge_overrides.get(eid,{})
        self.edge_seam.setCurrentText(spec.get("seam_geometry","Use default"))
        self.edge_count.setValue(spec.get("count",0));self.edge_style.setCurrentText(spec.get("style","Use default"));self.edge_pitch.setValue(spec.get("pitch",0))
        self.edge_depth.setValue(spec.get("depth",0));self.edge_clear.setValue(spec.get("clearance",-.01))
        self.pattern.setText(", ".join(spec.get("pattern",[])))
    def apply_edge(self,*args):
        eid=self.current_edge
        if not eid:return
        spec={};style=self.edge_style.currentText()
        if self.edge_seam.currentText()!="Use default":spec["seam_geometry"]=self.edge_seam.currentText()
        if style!="Use default":spec["style"]=style
        if self.edge_count.value()>0:spec["count"]=self.edge_count.value()
        if self.edge_pitch.value()>0:spec["pitch"]=self.edge_pitch.value()
        if self.edge_depth.value()>0:spec["depth"]=self.edge_depth.value()
        if self.edge_clear.value()>=0:spec["clearance"]=self.edge_clear.value()
        pattern=[x.strip() for x in self.pattern.text().split(",") if x.strip()]
        if any(x not in STYLES for x in pattern):
            self.status.setText("Unknown pattern profile. Use: "+", ".join(STYLES));return
        if pattern:spec["pattern"]=pattern
        if spec:self.edge_overrides[eid]=spec
        else:self.edge_overrides.pop(eid,None)
        self.invalidate();self.status.setText(eid+": settings applied. Preview to validate.")
    def reset_edge(self,*args):
        self.edge_overrides.pop(self.current_edge,None);self.load_edge(self.current_edge);self.invalidate()

    def add_wall(self,k,t):
        if k in self.rows:return
        row=self.table.rowCount();self.table.insertRow(row)
        item=QtWidgets.QTableWidgetItem(NAMES[KEYS.index(k)]);item.setFlags(item.flags() & ~item.flags().ItemIsEditable);self.table.setItem(row,0,item)
        w=QtWidgets.QDoubleSpinBox();w.setRange(.1,10000);w.setDecimals(3);w.setValue(t);self.table.setCellWidget(row,1,w);self.rows[k]=w
        w.valueChanged.connect(self.invalidate)
        g=QtWidgets.QComboBox();g.addItems(list("ABCDEF"));g.setCurrentIndex(KEYS.index(k));self.table.setCellWidget(row,2,g);self.groups[k]=g
        g.currentIndexChanged.connect(self.group_changed)
    def group_changed(self,*args):
        self.invalidate();self.detect_edges()
    def detach_wall(self,*args):
        row=self.table.currentRow()
        if row<0:
            self.status.setText("Highlight the row of the panel to make removable.");return
        w=self.table.cellWidget(row,1)
        selected=next(k for k,v in self.rows.items() if v==w)
        for k,g in self.groups.items():
            g.blockSignals(True);g.setCurrentText("B" if k==selected else "A");g.blockSignals(False)
        self.group_changed()
    def separate_all(self,*args):
        for k,g in self.groups.items():
            g.blockSignals(True);g.setCurrentIndex(KEYS.index(k));g.blockSignals(False)
        self.group_changed()
    def capture(self,*args):
        try:
            self.restore()
            rec=references()
            if not rec:raise ValueError("Select one or more wall faces in the 3D viewport.")
            inferred=[]
            for obj,name,face in rec:
                if obj not in (self.body,self.body.Tip):raise ValueError("Select faces on the original source Body.")
                inferred.extend(infer_walls(self.body.Tip.Shape,face,self.hole_mode.currentIndex()==0).items())
            for k,t in inferred:self.add_wall(k,t)
            self.invalidate();Gui.Selection.clearSelection()
            self.status.setText("%d walls selected. Check inferred thickness, then preview."%len(self.rows))
            try:
                self.partition_for_ui(self.body.Tip.Shape,self.base_values()[0]);self.detect_edges()
            except ValueError:pass
        except Exception as e:self.status.setText(str(e))
    def remove(self,*args):
        row=self.table.currentRow()
        if row<0:return
        w=self.table.cellWidget(row,1);k=next(k for k,v in self.rows.items() if v==w);del self.rows[k];del self.groups[k];self.table.removeRow(row);self.invalidate();self.detect_edges()
    def reset(self,*args):
        self.rows.clear();self.groups.clear();self.edge_overrides.clear();self.edge_list.clear();self.edge_form.hide();self.table.setRowCount(0);self.invalidate();self.status.setText("No walls selected.")
    def view_changed(self,*args):
        if self.viewmode.currentIndex()==0:self.restore()
        elif self.cache:self.redraw()
    def redraw(self,*args):
        if not self.cache:return
        mode=self.viewmode.currentIndex()
        if mode==0:self.restore();return
        raw,parts,info=self.cache
        self.restore();self.body.Visibility=False
        shapes=raw if mode==1 else parts
        for n,(k,q) in enumerate(zip(info["keys"],shapes)):
            direction=App.Vector(*info["preview_vectors"][n]) if "preview_vectors" in info else norm(k)
            self.preview.mesh(q,COLORS[KEYS.index(k)],direction*(self.spread.value() if mode==3 else 0.))
    def show_preview(self,*args):
        try:
            ts,p,c,m,corner,settings=self.values();r,keys,raw=self.partition_for_ui(self.body.Tip.Shape,ts)
            # Boundary-only view works even if joint settings fail.
            if self.viewmode.currentIndex()==1:
                self.restore();self.body.Visibility=False
                for k in keys:self.preview.mesh(raw[k],COLORS[KEYS.index(k)],App.Vector())
                self.status.setText("%d connected body groups cover the original geometry. Select an interlock preview mode to check joints."%len(keys));return
            parts,info=cached_surface_joint(self.body.Tip.Shape,ts,p,c,m,corner,settings)
            self.cache=([raw[k] for k in keys],parts,info)
            if self.viewmode.currentIndex()==0:self.viewmode.setCurrentIndex(3)
            self.redraw()
            self.status.setText("%d bodies, %d jointed edges, %d connectors. Sampled assembly: %s. Extraction directions: %s. Skipped candidates: %d"%(len(keys),len(info["edges"]),sum(x[2] for x in info["edges"])," -> ".join(info["order"]),", ".join(a+": "+b for a,b in zip(info["order"],info["directions"])),info["skipped"]))
            if info.get("mitres"):
                v=info.get("mitre_vertices",{})
                self.status.setText(self.status.text()+"\n45 degree seams: %d; coordinated vertices: %d; mixed butt transitions: %d."%(len(info["mitres"]),v.get("coordinated",0),v.get("mixed_legacy",0)))
            if info["adjustments"]:
                self.status.setText(self.status.text()+"\nAdaptive changes: "+"; ".join(eid+": "+", ".join("#%d depth %.2f mm, shift %+.2f mm"%(a["position"],a["depth"],a["shift"]) for a in rows) for eid,rows in info["adjustments"].items()))
            if info["perforations"]:
                self.status.setText(self.status.text()+"\nPerforated fingers: "+"; ".join(eid+": "+str(len(rows))+" full-depth fingers; minimum ligament %.2f mm"%min(b["ligament"] for a in rows for b in a["bores"]) for eid,rows in info["perforations"].items()))
            if info["feature_clipping"]:
                self.status.setText(self.status.text()+"\nPreserved features on "+str(sum(len(v) for v in info["feature_clipping"].values()))+" connectors. Local material-path screen passed; strength not certified.")
            if info["reinforcement"].get("source_mm3",0)>0:
                self.status.setText(self.status.text()+"\nInternal features: %.2f mm3; corner clearance removed %.2f mm3."%(info["reinforcement"]["source_mm3"],info["reinforcement"]["clearance_mm3"]))
            if info["reinforcement"].get("protected_bores"):
                self.status.setText(self.status.text()+"\nInterlocking screw axes (both panels): "+str(len(info["reinforcement"]["protected_bores"])))
            if info["reinforcement"].get("retained_by_panel"):
                self.status.setText(self.status.text()+"\nInternal features retained: "+", ".join("%s %.2f mm3"%(k,v) for k,v in info["reinforcement"]["retained_by_panel"].items()))
            if info.get("external_features"):
                self.status.setText(self.status.text()+"\nAttached external features retained: "+", ".join("%s %.2f mm3"%(k,v) for k,v in info["external_features"].items()))
            if info.get("convex_compensation"):self.status.setText(self.status.text()+"\nConvex "+self.convex_treatment.currentText().lower()+": %.2f mm; %d connectors."%(self.convex_radius.value(),sum(len(v) for v in info["convex_compensation"].values())))
            if info.get("dogbones"):self.status.setText(self.status.text()+"\nDogbone relief: %d socket corners at radius %.2f mm."%(sum(2*len(v) for v in info["dogbones"].values()),self.relief_radius.value()))
            if info["omitted"]:self.status.setText(self.status.text()+"\nOmitted positions: "+str(info["omitted"]))
        except Exception as e:
            self.restore();self.cache=None;self.status.setText("Preview: "+str(e))
            if getattr(e,"shape",None) is not None:
                self.body.Visibility=False
                self.preview.mesh(e.shape,(.95,.15,.12),App.Vector())
                self.status.setText(self.status.text()+"\nProblem feature isolated in red. Restore original view to return.")
class SurfaceCommand:
    def GetResources(self):
        return {"Pixmap":os.path.join(os.path.dirname(__file__),"surface.svg"),"MenuText":"Automatic Interlock - select walls","ToolTip":"Select large panel faces; automatically infer wall thickness and create interlocking panels"}
    def IsActive(self):
        try:selected_bodies(1);return idle()
        except Exception:return False
    def Activated(self):
        try:
            if not idle():return
            b,=selected_bodies(1);d=SurfaceDialog(b);show(d,lambda:create_surface(b,*d.values()),d.restore)
        except Exception as e:QtWidgets.QMessageBox.warning(Gui.getMainWindow(),"Automatic Interlock",str(e))
