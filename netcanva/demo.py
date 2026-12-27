"""Builds the sample network used for the documentation screenshots."""
from PyQt6.QtCore import QTimer

from netcanvas.core.models import Shape
from netcanvas.ui.main_window import MainWindow


class Demo(MainWindow):
    def __init__(self):
        super().__init__(data_dir="/tmp/netcas-dnvaemo")
        self.load_template("Small office")
        self.document.add_shape(Shape("zone", "zone", [[-376, 92], [400, 342]], zone="LAN", text="office"))
        self.document.add_shape(Shape("note", "note", [[144, -216]], color="yellow",
                                      text="Server1 sits in VLAN 20"))
        self.document.stack.setClean()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.view.fit)


class SimulationDemo(Demo):
    def showEvent(self, event):
        super().showEvent(event)
        source = self.document.topology.find("PC1").id
        self.set_mode(1)
        self.simulate.action.setCurrentIndex(3)
        self.simulate.source.setCurrentText("PC1")
        self.simulate.target.setCurrentText("Server1")
        self.run_action("http", source, "Server1")

        def step():
            events = self.simulate.result.events
            tagged = [i for i, e in enumerate(events) if e.kind == "tx" and "HTTP" in e.layers]
            self.simulate.show_step(tagged[1])
            self.view.fit()

        QTimer.singleShot(150, step)
