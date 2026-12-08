"""Render the UI off-screen against the live core and save one PNG per tab (layout check without the screens).
   QT_QPA_PLATFORM=offscreen python3 shots.py OUTDIR"""
import sys, time
from PyQt6 import QtCore, QtWidgets
from rpidj_ui.app import Core, TouchWindow, HdmiBrowser

out = sys.argv[1]
app = QtWidgets.QApplication(sys.argv)
core = Core()
tw = TouchWindow(core); tw.show()
hb = HdmiBrowser(core); hb.resize(1920, 1080); hb.show()

def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents(); time.sleep(0.02)

pump(3.0)
for tab in ("decks", "browse", "kb", "cue", "mixer", "system"):
    tw.show_tab(tab); pump(1.2)
    tw.grab().save(f"{out}/touch_{tab}.png")
tw.four = True; tw.show_tab("decks"); pump(1.0); tw.grab().save(f"{out}/touch_four.png")
hb.grab().save(f"{out}/hdmi.png")
hb.resize(1080, 1920); pump(1.5); hb.grab().save(f"{out}/hdmi_portrait.png")
print("ok", core.ok(), bool(core.last))
