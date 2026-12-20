# Setup on another Windows PC

Target configuration — Maya 2026.3, Unreal Editor 5.8.4, Windows 11 x64. Both applications run on one machine under the same Windows account. Install a separate copy on each workstation. The preview and control channel use local shared memory. Skeletal subjects use Autodesk's separately installed Live Link integration.

## Connect without compiling

1. Extract the whole folder. In Unreal, enable Python Editor Script Plugin, Editor Scripting Utilities, Sequencer Scripting and Live Link, then restart.
2. In an open level outside Play mode, select an unpiloted Perspective pane. Run **File → Execute Python Script → DualView_UE.py**.
3. Drop **DualView_Maya.py** on the Maya viewport. Select the matching UE project and PID, enable camera sync, then **Connect**. If there is no local build, leave both image options off. Move the left perspective camera and watch the UE editor.
4. **Stop** disconnects Maya. Execute **Stop_UE.py** to remove the UE callback. Run the receiver again when changing levels. Use test scenes first. Do not save or edit driven objects during preview. Restoration is best effort. No animation keys are recorded in UE.

## Native build

The GitHub source tree excludes compiled files. Use Visual Studio 2022 Build Tools, the x64 Desktop development with C++ workload, a Windows SDK with C++/WinRT, and an x64 developer prompt. Run from the package root.

```bat
Build_Windows.cmd capture
```

This builds **bin/DualViewCapture.exe** for a right-hand monitor. Keep the main UE window visible, within 4096 × 2304 and with the viewport toolbar shown. Keep unrelated private panels outside the captured editor. Use two side-by-side Maya model panels. Reconnect after moving dividers, resizing or changing DPI. The capture helper reads the selected UE window locally.

For the optional left Viewport 2.0 background, run **Build_Windows.cmd** without arguments. Set **MAYA_LOCATION** in the prompt to a folder with matching Maya 2026 headers under **include/maya** and import libraries under **lib**. The default is the Maya 2026 installation under Program Files. The full build adds **dualViewGpuView.mll** and both shader files. Restart Maya before replacing a loaded plugin. Use DirectX 11 or OpenGL Core Profile. Both apps need two horizontal panes. If the views are reversed, stop and enable **Swap UE viewport order**. The left overlay is experimental.

## Scene bindings

Copy **profile.example.json** to **profile.json** beside the scripts. Remove unused entries. Restart both scripts after editing. Keep profiles private.

- **Props** — full Maya DAG paths, centimeters, matching origins, forward along +X, and unique UE actor labels. Use detached Movable actors, without physics, negative scale or other animation drivers. Only world position and rotation are previewed. Y-up maps XYZ to XZY. Z-up maps XYZ to X, −Y, Z.
- **Time** — open and pause a Level Sequence. Enable **Follow Maya time**. The receiver maps absolute frame time using the sequence tick resolution. Set the desired display rate in both applications. Frame 0 maps to frame 0.
- **Skeletons** — install matching Autodesk Unreal Live Link for Maya components. Load the Maya plugin, enable its UE support, and add the Maya Live Link Message Bus source in UE. Use the full joint path and its leaf name for automatic registration. For custom names register manually. Assign each subject to a compatible skeleton via a Live Link controller or animation blueprint and enable editor updates. A ready subject does not verify retargeting.

The [two recordings](../README.md) show a test level captured frame by frame. A separate GUI test measured 24.00 fps on the Maya timeline with the right-hand preview enabled. Results vary with scene load. See [measurements](Performance.md) and [credits](../NOTICE.md).
