"""Nonmodal native FreeCAD task panels; legacy dialog widgets reused as content."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets
from pivy import coin

active=None
class TaskPanel:
    def __init__(self,dialog,commit,doc,restore=None):
        self.dialog=dialog; self.commit=commit;self.doc=doc;self.restore=restore
        self.closed=False
        self.form=QtWidgets.QWidget()
        self.form.setWindowTitle(dialog.windowTitle().replace("0.8.1","0.8.2"))
        layout=dialog.layout()
        self.form.setLayout(layout)
        for b in self.form.findChildren(QtWidgets.QDialogButtonBox):b.hide()
        if hasattr(dialog,"close_button"):dialog.close_button.hide()
        self.error=QtWidgets.QLabel("");self.error.setWordWrap(True)
        if isinstance(layout,QtWidgets.QFormLayout):layout.addRow(self.error)
        else:layout.addWidget(self.error)
        self.form.destroyed.connect(self.widget_destroyed)
    def getStandardButtons(self):
        if self.commit is None:return 0x00200000
        return 0x00400400
    def isAllowedAlterView(self):return True
    def isAllowedAlterSelection(self):return True
    def isAllowedAlterDocument(self):return False
    def cleanup(self):
        global active
        if self.closed:return
        self.closed=True
        try:
            if self.restore:self.restore()
        finally:
            try:self.dialog.preview.close()
            except Exception:pass
            if active is self:active=None
    def widget_destroyed(self,*args):
        # Native task manager can destroy a form when document/workbench closes.
        try:self.cleanup()
        except Exception:pass
    def accept(self):
        if self.closed:return True
        try:
            if App.ActiveDocument!=self.doc:raise ValueError("Return to the source document before committing.")
            if self.restore:self.restore()
            if self.commit:self.commit()
            self.restore=None
            self.cleanup()
            Gui.Selection.clearSelection()
            return True
        except Exception as e:
            self.error.setText(str(e));return False
    def reject(self):
        self.cleanup();return True
    def clicked(self,button):
        if getattr(button,"value",button)==0x00200000:
            self.reject();Gui.Control.closeDialog()

def show(dialog,commit=None,restore=None):
    global active
    if Gui.Control.activeDialog():
        dialog.preview.close()
        raise ValueError("Finish the active FreeCAD task first.")
    panel=TaskPanel(dialog,commit,App.ActiveDocument,restore)
    try:
        active=panel;Gui.Control.showDialog(panel)
    except Exception:
        panel.cleanup();raise
    return panel

def idle():
    return not Gui.Control.activeDialog()
