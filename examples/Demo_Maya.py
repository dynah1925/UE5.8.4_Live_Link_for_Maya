"""Drop on a blank Y-up Maya scene. Builds three proxies, camera keys and a film timeline."""

import math
from maya import cmds as c, utils


def make_demo():
    if c.file(q=True, sn=True) or c.file(q=True, modified=True) or c.ls(type="mesh"):
        raise RuntimeError("Use File > New Scene in Maya. Run before editing the new scene.")
    if c.upAxis(q=True, axis=True) != "y":
        raise RuntimeError("Use a Y-up scene.")
    c.currentUnit(time="film", linear="cm")
    c.playbackOptions(minTime=1, maxTime=144, playbackSpeed=1, loop="continuous", by=1)
    nodes = [c.polyCube(n="Car_%02d_CTL" % i, w=365, h=92, d=153, ch=False)[0] for i in range(1, 4)]
    for n in nodes:
        c.move(0, 46, 0, n + ".vtx[*]", relative=True)
    cam = c.camera(name="RaceCam", farClipPlane=100000)[0]
    c.setAttr(cam + ".focalLength", 33.15)
    N = 72

    def keys(n, axis, x, f):
        c.setKeyframe(n, attribute=axis, time=f, value=x)

    for f in range(1, 2 * N + 1):
        a = 2 * math.pi * (f - 1) / N
        orbit = f > N
        for i, n in enumerate(nodes):
            s = a - i * math.pi * 2 / 3
            dep = (i - 1) * 245
            x = 115 * math.cos(s) + 70 * (i - 1) if orbit else 272 * math.sin(s)
            for ax, v in zip(
                ("tx", "ty", "tz", "ry"), (x, 10000, dep + 24 * math.sin(s * 2), -4 * math.cos(s * 2))
            ):
                keys(n, ax, v, f)
        yaw = math.radians(90 + 63 * math.sin(a) if orbit else 113)
        distance = 1320 + 85 * math.cos(a) if orbit else 1490
        height = 1110 + 245 * math.cos(a) if orbit else 1210
        for ax, v in zip(
            ("tx", "ty", "tz", "rx", "ry"),
            (
                -distance * math.cos(yaw),
                10060 + height,
                -distance * math.sin(yaw),
                -math.degrees(math.atan2(height, distance)),
                -90 - math.degrees(yaw),
            ),
        ):
            keys(cam, ax, v, f)
    c.currentTime(1)
    c.select(clear=True)
    c.warning("Demo ready. Choose Panels > Perspective > " + cam + " in the left Maya panel.")


def onMayaDroppedPythonFile(*args, **kwargs):
    utils.executeDeferred(make_demo)
    return True


if __name__ == "__main__":
    onMayaDroppedPythonFile()
