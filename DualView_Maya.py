"""Drop this file on Maya 2026. Keep the rest of the package beside it."""

import builtins
import importlib.util
import math
import os
from pathlib import Path
import time
import uuid

from maya import cmds as c, OpenMayaUI as legacy, utils
from maya.api import OpenMaya as om, OpenMayaUI as ui
from PySide6 import QtCore as Qt, QtWidgets as W
from shiboken6 import wrapInstance, isValid

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "bin"


def bridge():
    spec = importlib.util.spec_from_file_location("dualview_bridge", ROOT / "bridge.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    return api


def viewport(panel):
    return ui.M3dView.getM3dViewFromModelPanel(panel)


def widget(panel):
    return wrapInstance(int(viewport(panel).widget()), W.QWidget)


def panels():
    visible = set(c.getPanel(visiblePanels=True) or [])
    result = []
    for p in c.getPanel(type="modelPanel") or []:
        if p in visible:
            w = widget(p)
            if w.isVisible() and min(w.width(), w.height()) > 100:
                result.append((w.mapToGlobal(Qt.QPoint()).x(), p))
    return [p for x, p in sorted(result)]


def plugin_projects():
    # Adapted from editors() in 5hyuns' MIT-licensed luv_menu.py.
    # Optional. Standalone use discovers running UE windows by PID.
    if not hasattr(c, "liveUnrealViewport"):
        return {}
    result = {}
    for entry in c.liveUnrealViewport(listEditors=True) or []:
        pid, project, _, maya_pid = entry.split("\t")
        result[int(pid)] = (project, int(maya_pid))
    return result


def fps():
    return om.MTime(1, om.MTime.kSeconds).asUnits(om.MTime.uiUnit())


def register(cfg):
    if not cfg["subjects"]:
        raise ValueError("Create profile.json with your joint paths first.")
    if not hasattr(c, "LiveLinkSubjectPaths"):
        raise ValueError("Load Unreal Live Link for Maya in Plug-in Manager first.")
    pairs = list(zip(c.LiveLinkSubjectPaths() or [], c.LiveLinkSubjectNames() or []))
    missing = []
    for row in cfg["subjects"]:
        path, name = row["root"], row["subject"]
        if (path, name) in pairs:
            continue
        if any(path == p or name == n for p, n in pairs):
            raise ValueError("Check duplicate Live Link subject: " + name)
        if not path.startswith("|") or (c.ls(path, long=True, type="joint") or []) != [path]:
            raise ValueError("Expected full joint DAG path: " + path)
        if path.split("|")[-1] != name:
            raise ValueError("For custom names register manually in Maya Live Link: " + name)
        missing.append(path)
    old = om.MGlobal.getActiveSelectionList()
    try:
        for path in missing:
            om.MGlobal.setActiveSelectionList(om.MSelectionList().add(path))
            c.LiveLinkAddSelection()
        c.LiveLinkSendSubjectList()
    finally:
        om.MGlobal.setActiveSelectionList(old)


class Preview:
    def __init__(self, api, target, left, right, overlay):
        self.api, self.left, self.right = api, left, right
        self.find = api.module("slate_crop").viewports
        self.host = self.background = self.monitor = None
        self.before = {}
        self.size = self.crop = self.work = self.bounds = None
        self.ready = False
        self.started = time.monotonic()
        self.target = target
        if overlay:
            if c.modelEditor(left, q=True, rendererOverrideName=True):
                raise ValueError("Select Viewport 2.0 on the left first.")
            binary = BIN / "dualViewGpuView.mll"
            if not c.pluginInfo(binary.stem, q=True, loaded=True):
                c.loadPlugin(binary.as_posix(), quiet=True)
            if Path(c.pluginInfo(binary.stem, q=True, path=True)).resolve() != binary:
                raise ValueError("Another copy of the overlay is loaded. Restart Maya.")
        try:
            self.monitor = api.wire.Capture(*target)
            if overlay:
                self.background = api.wire.Capture(*target)
        except Exception:
            self.close()
            raise

    def draw(self, count, slot, allow_overlay):
        mon = self.monitor
        for cap in (mon, self.background):
            if cap and cap.proc.poll() is not None:
                raise ValueError(
                    "Capture stopped. Check UE, Windows Graphics Capture and 4096 x 2304 limit."
                )
        if not self.crop:
            frame = mon.read()
            if time.monotonic() - self.started > 6:
                raise ValueError("No usable image. Show UE toolbars or turn off UE preview.")
            if frame is None or frame == "minimized":
                return
            w, h, data = frame
            self.size = (w, h)
            try:
                self.crop, self.work = self.find(self.api.wire, w, h, data, slot, count)
            except ValueError:
                return
            parent = widget(self.right)
            host = self.host = W.QWidget(parent)
            host.setAttribute(Qt.Qt.WA_DontCreateNativeAncestors)
            host.setAttribute(Qt.Qt.WA_NativeWindow)
            host.setStyleSheet("background:#101317")
            host.setGeometry(parent.rect())
            host.show()
            host.raise_()
            mon.present(int(host.winId()), self.crop, self.size)
            self.started = time.monotonic()
        if not isValid(self.host):
            raise ValueError("Maya panel changed. Reconnect.")
        self.host.setGeometry(self.host.parentWidget().rect())
        if mon.counters()[2] == 1:
            self.ready = True
        if not self.ready and time.monotonic() - self.started > 5:
            raise ValueError("No GPU preview. Restore UE and reconnect.")
        if self.background and self.work and allow_overlay:
            view = viewport(self.left)
            aspect = view.portWidth() / max(1, view.portHeight())
            rect = self.api.wire.gate(self.work, aspect)
            if rect != self.bounds:
                self.background.present(0, rect, self.size)
                c.dualViewGpuFeed(self.left, self.background.name, *rect)
                self.bounds = rect
                for flag, val in [
                    ("grid", False),
                    ("cmEnabled", False),
                    ("rendererOverrideName", "dualViewGpuOverride"),
                ]:
                    if flag not in self.before:
                        old = c.modelEditor(self.left, q=True, **{flag: True})
                        self.before[flag] = (old, val)
                        c.modelEditor(self.left, e=True, **{flag: val})
            view.scheduleRefresh()
        elif self.bounds:
            self.restore()

    def restore(self):
        for flag, (old, ours) in reversed(list(self.before.items())):
            try:
                if (
                    c.modelPanel(self.left, exists=True)
                    and c.modelEditor(self.left, q=True, **{flag: True}) == ours
                ):
                    c.modelEditor(self.left, e=True, **{flag: old})
            except RuntimeError as exc:
                c.warning(str(exc))
        self.before.clear()
        if self.bounds:
            self.bounds = None
            c.dualViewGpuFeed("close")

    def close(self):
        try:
            self.restore()
        finally:
            for cap in (self.monitor, self.background):
                if cap:
                    cap.close()
            if self.host and isValid(self.host):
                self.host.hide()
                self.host.deleteLater()


class DualView(W.QDialog):
    def __init__(self):
        super().__init__(wrapInstance(int(legacy.MQtUtil.mainWindow()), W.QWidget))
        self.setWindowTitle("UE 5.8.4 Live Link for Maya   /   dynah1925")
        self.api = bridge()
        self.bus = self.preview = None
        self.jobs = []
        self.time_callback = self.playback_error = None
        self.timer = Qt.QTimer(self)
        self.timer.setTimerType(Qt.Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        box = W.QVBoxLayout(self)
        box.setSpacing(9)
        box.setContentsMargins(16, 16, 16, 16)
        title = W.QLabel("DUAL VIEW    /    MAYA   +   UNREAL")
        title.setStyleSheet("font-weight:bold;color:#60dfc9;")
        box.addWidget(title)
        self.targets = W.QComboBox()
        self.targets.setMinimumWidth(315)
        self.targets.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        line = W.QHBoxLayout()
        box.addLayout(line)
        line.addWidget(self.targets)
        self.refresh = W.QPushButton("Refresh")
        self.refresh.clicked.connect(self.scan)
        line.addWidget(self.refresh)

        def check(label, default):
            control = W.QCheckBox(label)
            control.setChecked(default)
            box.addWidget(control)
            return control

        self.camera = check("Maya camera → UE work view", True)
        self.sequence = check("Follow Maya time in paused Sequencer", False)
        self.props = check("Preview prop transforms from profile.json", False)
        self.video = check("UE preview in right Maya panel", (BIN / "DualViewCapture.exe").is_file())
        self.overlay = check(
            "UE background behind left rig controls", (BIN / "dualViewGpuView.mll").is_file()
        )
        self.swap = check("Swap UE viewport order", False)
        self.reg = W.QPushButton("Register joint roots from profile.json")
        self.reg.clicked.connect(self.add_subjects)
        box.addWidget(self.reg)
        self.go = W.QPushButton("Connect")
        self.go.setStyleSheet("background:#15796c;color:white;padding:7px;font-weight:bold")
        self.go.clicked.connect(self.toggle)
        box.addWidget(self.go)
        self.info = W.QLabel("Run DualView_UE.py in the level first.")
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(60)
        self.info.setTextFormat(Qt.Qt.PlainText)
        box.addWidget(self.info)
        box.addWidget(W.QLabel("Original  5hyuns     /     Modified  dynah1925     •     MIT"))
        self.scan()
        self.resize(444, 410)

    def scan(self):
        self.targets.clear()
        names = plugin_projects()
        for title, hwnd, pid in self.api.wire.ue_windows():
            label = names.get(pid, ("", 0))[0] or title
            self.targets.addItem(f"{label}   [{pid}]", (hwnd, pid))
            self.targets.setItemData(self.targets.count() - 1, title, Qt.Qt.ToolTipRole)

    def add_subjects(self):
        try:
            register(self.api.profile())
            self.info.setText("Check subjects in Maya and UE Live Link.")
        except Exception as exc:
            self.info.setText(str(exc))

    def mode(self, active):
        for ctl in (
            self.targets,
            self.refresh,
            self.reg,
            self.video,
            self.overlay,
            self.camera,
            self.swap,
            self.props,
            self.sequence,
        ):
            ctl.setEnabled(not active)
        self.go.setText("Stop" if active else "Connect")

    def toggle(self):
        if self.bus:
            self.stop()
            return
        try:
            target = self.targets.currentData()
            if not target:
                raise ValueError("Open Unreal Editor and click Refresh.")
            self.target = tuple(target)
            self.cfg = self.api.profile()
            self.signature = self.api.signature(self.cfg)
            self.scene = c.file(q=True, sn=True)
            self.layout = panels()
            if not self.layout or (self.video.isChecked() and len(self.layout) != 2):
                raise ValueError("Use Two Panes Side by Side in Maya or turn off UE preview.")
            self.left = self.layout[0]
            if self.props.isChecked() and not self.cfg["props"]:
                raise ValueError("Add props to profile.json before enabling prop preview.")
            if self.video.isChecked() and not (BIN / "DualViewCapture.exe").exists():
                raise ValueError("Run Build_Windows.cmd first or turn off UE preview.")
            if c.currentUnit(q=True, linear=True) != "cm" and self.props.isChecked():
                raise ValueError("Use a centimeter scene for props.")
            pid = target[1]
            if plugin_projects().get(pid, ("", 0))[1] not in (0, os.getpid()):
                raise ValueError("Another Maya owns this editor.")
            self.session = uuid.uuid4().hex
            self.start_time = self.last = time.monotonic()
            self.pause_until = 0
            self.count = 0
            self.bus = self.api.wire.Channel(pid)
            self.mode(True)
            for event in ("NewSceneOpened", "SceneOpened", "quitApplication"):
                if event in c.scriptJob(listEvents=True):
                    self.jobs.append(c.scriptJob(event=[event, self.stop]))
            self.playback_error = None
            self.time_callback = om.MEventMessage.addEventCallback("timeChanged", self.time_changed)
            self.info.setText("Waiting for DualView_UE.py…")
            self.timer.start(20)
        except Exception as exc:
            self.stop(str(exc))

    def packet(self):
        z = om.MGlobal.isZAxisUp()
        pkt = dict(
            session=self.session,
            version=self.api.VERSION,
            profile=self.signature,
            sequence=self.sequence.isChecked(),
            frame=c.currentTime(q=True),
            fps=fps(),
        )
        if self.camera.isChecked() and self.count:
            view = viewport(self.left)
            cam = view.getCamera()
            if om.MFnCamera(cam).isOrtho():
                raise ValueError("Choose a perspective camera on the left.")
            aspect = view.portWidth() / max(1, view.portHeight())
            fov = math.degrees(2 * math.atan(1 / abs(view.projectionMatrix()[0])))
            work = self.preview.work if self.preview else None
            pkt.update(
                slot=int(self.swap.isChecked() and self.count == 2),
                camera=self.api.camera(
                    list(cam.inclusiveMatrix()), z, fov, aspect, work[2] / work[3] if work else aspect
                ),
            )
        if self.props.isChecked():
            pkt["props"] = [
                self.api.transform(c.xform(row["node"], q=True, ws=True, matrix=True), z)
                for row in self.cfg["props"]
            ]
        return pkt

    def time_changed(self, *_):
        # Maya playback can starve the Qt timer. Send the current pose on frame changes.
        if self.bus and self.count and not self.playback_error:
            try:
                if c.play(q=True, state=True):
                    self.bus.send(self.packet())
            except Exception as exc:
                self.playback_error = str(exc)

    def tick(self):
        try:
            if self.playback_error:
                raise RuntimeError(self.playback_error)
            if self.scene != c.file(q=True, sn=True) or not c.modelPanel(self.left, exists=True):
                self.stop("Scene or panel changed.")
                return
            now = time.monotonic()
            reply = self.bus.read(age=1.5)
            if reply:
                if reply.get("profile") != self.signature:
                    raise ValueError("Profile changed. Run DualView_UE.py again.")
                if reply.get("session") not in (None, self.session):
                    raise ValueError("Another Maya owns this UE session.")
                if reply.get("status", "").startswith("Error") or reply.get("status") == "Exit PIE":
                    raise ValueError(reply["status"])
                count = reply.get("panes")
                if count not in (1, 2):
                    raise ValueError("Show one or two UE perspective panes.")
                if self.count and self.count != count:
                    raise ValueError("UE layout changed. Reconnect.")
                self.count = count
                if reply.get("session") == self.session:
                    self.last = now
                    if self.video.isChecked():
                        if self.preview is None:
                            bg = self.overlay.isChecked() and self.camera.isChecked() and count == 2
                            self.preview = Preview(self.api, self.target, self.left, self.layout[1], bg)
                        self.preview.draw(
                            count,
                            0 if self.swap.isChecked() else count - 1,
                            reply.get("camera") == "sync",
                        )
                    if now >= self.pause_until:
                        rate = (
                            c.playbackOptions(q=True, framesPerSecond=True)
                            if c.play(q=True, state=True)
                            else None
                        )
                        states = reply.get("subjects") or {}
                        lines = [
                            f"{reply['level']}    frame {reply.get('frame')}    "
                            + (f"{rate:.1f} fps" if rate else f"{fps():g} fps target"),
                            f"Camera {reply.get('camera')}   Time {reply.get('timeline')}   Props {reply.get('props')}",
                        ]
                        if self.preview:
                            lines.append("UE image " + ("live" if self.preview.ready else "waiting"))
                        lines += [f"{name}   {status}" for name, status in states.items()]
                        self.info.setText("\n".join(lines))
                        self.pause_until = now + 0.2
            if now - self.last > 5:
                raise ValueError("No reply. Run DualView_UE.py in this UE level and reconnect.")
            self.bus.send(self.packet())
        except Exception as exc:
            self.stop(str(exc))

    def stop(self, message=None):
        self.timer.stop()
        if self.time_callback is not None:
            om.MMessage.removeCallback(self.time_callback)
            self.time_callback = None
        if self.bus:
            try:
                self.bus.send(dict(session=self.session, stop=True))
            finally:
                self.bus.close()
                self.bus = None
        if self.preview:
            try:
                self.preview.close()
            except Exception as exc:
                c.warning(str(exc))
            self.preview = None
        for job in self.jobs:
            if c.scriptJob(exists=job):
                c.scriptJob(kill=job, force=True)
        self.jobs.clear()
        self.mode(False)
        self.info.setText(message or "Stopped")

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)


def show():
    old = getattr(builtins, "_gemview_maya", None)
    if old and isValid(old):
        old.close()
        old.deleteLater()
    window = builtins._gemview_maya = DualView()
    window.show()
    window.raise_()


def onMayaDroppedPythonFile(*args, **kwargs):
    utils.executeDeferred(show)
    return True


if __name__ == "__main__":
    onMayaDroppedPythonFile()
