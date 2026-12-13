import os
import FreeCADGui as Gui
import kpb_mesh_core

class KPBAdaptiveMeshWorkbench(Gui.Workbench):
    MenuText="KPB Adaptive Mesh"
    ToolTip="Centre-aligned printable perforations and lattice panels"
    Icon=os.path.join(os.path.dirname(kpb_mesh_core.__file__),"mesh.svg")
    def Initialize(self):
        import kpb_mesh_gui
        kpb_mesh_gui.register()
        try:
            import kpb_placement_gui
            kpb_placement_gui.register()
            self.appendToolbar("KPB Placement",["KPB_AdaptivePlacement"])
            self.appendMenu("Adaptive Placement",["KPB_AdaptivePlacement"])
        except Exception as exc:
            import FreeCAD as App
            App.Console.PrintWarning("KPB Placement unavailable: %s\n" % exc)
        self.appendToolbar("KPB Adaptive Mesh",["KPB_AdaptiveMesh","KPB_AdaptiveMesh_rebuild","KPB_AdaptiveMesh_reassign","KPB_AdaptiveMesh_freeze"])
        self.appendMenu("Adaptive Mesh",["KPB_AdaptiveMesh","KPB_AdaptiveMesh_rebuild","KPB_AdaptiveMesh_reassign","KPB_AdaptiveMesh_freeze"])
    def GetClassName(self):return "Gui::PythonWorkbench"

def register():
    import kpb_mesh_gui
    kpb_mesh_gui.register()
    Gui.addWorkbench(KPBAdaptiveMeshWorkbench())
