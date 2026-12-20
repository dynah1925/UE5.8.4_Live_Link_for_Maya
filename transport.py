"""Windows transport, viewport crop and Y-up camera conversion for DualView."""

import ctypes as ct
from ctypes import wintypes as wt
import json
import math
import mmap
import os
from pathlib import Path
import struct
import subprocess
import time
import uuid
import zlib

CAPACITY = 4096 * 2304 * 4
HERE = Path(__file__).resolve().parent
SEQ = struct.Struct("<I")
FRAME = struct.Struct("<Iiii")
DEST = struct.Struct("<6i4xQ")
COUNTERS = struct.Struct("<6I")
OVERLAY = CAPACITY + 128
LINE = struct.Struct("<4fI")
MAX_MSG = 16352
PACK = struct.Struct("<IIdI")


def ue_windows():
    user = ct.WinDLL("user32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
    user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
    user.IsWindowVisible.argtypes = [wt.HWND]
    found = []

    @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def collect(hwnd, _):
        if not user.IsWindowVisible(hwnd):
            return True
        title = ct.create_unicode_buffer(512)
        if not user.GetWindowTextW(hwnd, title, len(title)):
            return True
        pid = wt.DWORD()
        user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        proc = kernel.OpenProcess(0x1000, False, pid)
        if proc:
            try:
                path, size = ct.create_unicode_buffer(2048), wt.DWORD(2048)
                if kernel.QueryFullProcessImageNameW(proc, 0, path, ct.byref(size)):
                    if Path(path.value).name.lower() == "unrealeditor.exe":
                        found.append((title.value, hwnd, pid.value))
            finally:
                kernel.CloseHandle(proc)
        return True

    user.EnumWindows(collect, 0)
    return sorted(found, key=lambda w: ("unreal editor" not in w[0].lower(), w[0]))


class Capture:
    def __init__(self, hwnd, pid, fps=30):
        name = "Local\\DualViewFrame_" + uuid.uuid4().hex
        self.mem = mmap.mmap(-1, OVERLAY + 648, tagname=name)
        self.lines = ()
        self.last = 0
        self.dest = None
        self.set_fps(fps)
        self.name = name
        exe = HERE / "bin" / "DualViewCapture.exe"
        self.proc = subprocess.Popen(
            [str(exe), str(hwnd), str(pid), str(os.getpid()), name],
            creationflags=subprocess.CREATE_NO_WINDOW,
            cwd=str(HERE),
        )

    def set_fps(self, fps):
        SEQ.pack_into(self.mem, 4, fps)

    def present(self, host=0, rect=(0, 0, 0, 0), size=(0, 0)):
        # A zero destination requests the CPU path used for cropping and fallback.
        request = (*rect, *size, host)
        if self.dest == request:
            return
        seq = (SEQ.unpack_from(self.mem, 8)[0] + 2) & 0xFFFFFFFE
        SEQ.pack_into(self.mem, 8, seq | 1)
        DEST.pack_into(self.mem, 12, *request)
        SEQ.pack_into(self.mem, 8, seq)
        self.dest = request

    def counters(self):
        return COUNTERS.unpack_from(self.mem, 80)

    def draw(self, lines):
        lines = tuple(lines[:32])
        if self.lines == lines:
            return
        data = b"".join(LINE.pack(*line) for line in lines)
        seq = (SEQ.unpack_from(self.mem, OVERLAY)[0] + 2) & 0xFFFFFFFE
        SEQ.pack_into(self.mem, OVERLAY, seq | 1)
        self.mem[OVERLAY + 8 : OVERLAY + 8 + len(data)] = data
        SEQ.pack_into(self.mem, OVERLAY + 4, len(lines))
        SEQ.pack_into(self.mem, OVERLAY, seq)
        self.lines = lines

    def close(self):
        if self.mem:
            SEQ.pack_into(self.mem, 0, 1)
            self.mem.close()
            self.mem = None

    def read(self):
        seq, w, h, state = FRAME.unpack_from(self.mem, 64)
        rc = self.proc.poll()
        if rc is not None:
            reason = {
                0: "UE を開いて再接続",
                11: "UE を再選択",
                12: "Windows キャプチャ非対応",
                13: "UE のウィンドウを小さくしてください",
                16: "キャプチャエラー 0x%08X" % (state & 0xFFFFFFFF),
            }
            raise RuntimeError(reason.get(rc, "キャプチャ停止 (%s)" % rc))
        if state == 2:
            return "minimized"
        if seq == self.last or seq & 1 or not 0 < w * h * 4 <= CAPACITY or min(w, h) < 1:
            return None
        data = self.mem[128 : 128 + w * h * 4]
        if seq != SEQ.unpack_from(self.mem, 64)[0]:
            return None
        self.last = seq
        return w, h, data


class Channel:
    """Local memory only. Separate direction per page. No files or command execution."""

    def __init__(self, ue_pid, receiver=False):
        self.mem = mmap.mmap(-1, 32768, tagname="Local\\DualView_v1_" + str(ue_pid))
        self.tx, self.rx = (16384, 0) if receiver else (0, 16384)

    def send(self, message):
        raw = json.dumps(message, allow_nan=False, separators=(",", ":")).encode("utf8")
        if len(raw) > MAX_MSG:
            raise ValueError("Message too large")
        pos = self.tx
        version = (SEQ.unpack_from(self.mem, pos)[0] + 2) & 0xFFFFFFFE
        SEQ.pack_into(self.mem, pos, version | 1)
        self.mem[pos + 32 : pos + 32 + len(raw)] = raw
        PACK.pack_into(self.mem, pos, version, len(raw), time.monotonic(), zlib.crc32(raw))

    def read(self, age=2.5):
        pos = self.rx
        ver, n, stamp, crc = PACK.unpack_from(self.mem, pos)
        if ver & 1 or not 0 < n <= MAX_MSG or not 0 <= time.monotonic() - stamp < age:
            return None
        raw = self.mem[pos + 32 : pos + 32 + n]
        if SEQ.unpack_from(self.mem, pos)[0] != ver or zlib.crc32(raw) != crc:
            return None
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except ValueError:
            pass

    def close(self):
        self.mem.close()


def unit(v):
    length = math.hypot(*v)
    if length < 1e-9:
        raise ValueError("Zero camera axis")
    return [a / length for a in v]


def camera_axes(matrix, zup=False):
    # UE component space with the default axis mapping is (Maya X, Maya Z, Maya Y).
    def axis(x, y, z):
        return [x, -y, z] if zup else [x, z, y]

    return [axis(*matrix[12:15]), unit(axis(*[-i for i in matrix[8:11]])), unit(axis(*matrix[4:7]))]


def angles(forward, up):
    # UE FRotator (pitch, yaw, roll) from local +X forward and +Z up.
    x, y, z = unit(forward)
    pitch = math.atan2(z, math.hypot(x, y))
    yaw = math.atan2(y, x) if math.hypot(x, y) > 1e-7 else 0.0
    a, b, c = unit(up)
    roll = math.atan2(
        -a * math.sin(yaw) + b * math.cos(yaw),
        c * math.cos(pitch) - (a * math.cos(yaw) + b * math.sin(yaw)) * math.sin(pitch),
    )
    return [math.degrees(t) for t in (pitch, yaw, roll)]


def fit_fov(hfov, aspect, viewport_aspect):
    # Center crop only the wider dimension, keeping the entire Maya gate visible.
    return math.degrees(
        2 * math.atan(math.tan(math.radians(hfov) * 0.5) * max(1.0, viewport_aspect / aspect))
    )


def gate(rect, aspect):
    x, y, w, h = rect
    if aspect <= 0:
        return rect
    W, H = min(w, round(h * aspect)), min(h, round(w / aspect))
    return x + (w - W) // 2, y + (h - H) // 2, W, H
