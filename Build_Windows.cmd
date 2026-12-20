@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if not defined MAYA_LOCATION set "MAYA_LOCATION=%ProgramFiles%\Autodesk\Maya2026"
if not defined VCToolsInstallDir (
  for /f "usebackq tokens=*" %%V in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSROOT=%%V"
)
if not defined VCToolsInstallDir call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat"
where cl >nul 2>nul || goto error
if not exist bin mkdir bin
if not exist build mkdir build
cl /nologo /std:c++20 /O2 /MT /EHsc /permissive- /utf-8 /DUNICODE /D_UNICODE native\capture.cpp /Fo:build\capture.obj /Fe:bin\DualViewCapture.exe /link d3d11.lib windowsapp.lib user32.lib /DYNAMICBASE /NXCOMPAT
if errorlevel 1 goto error
if "%~1"=="capture" goto done
if not exist "%MAYA_LOCATION%\include\maya\MFnPlugin.h" goto error
cl /nologo /std:c++17 /O2 /MD /EHsc /utf-8 /DNT_PLUGIN /DREQUIRE_IOSTREAM /D_BOOL /DNOMINMAX /DWIN32_LEAN_AND_MEAN /DLUV24_SHARED /I"%MAYA_LOCATION%\include" /LD native\Level.cpp /Fo:build\level.obj /link /implib:build\level.lib /out:bin\dualViewGpuView.mll /libpath:"%MAYA_LOCATION%\lib" /export:initializePlugin /export:uninitializePlugin OpenMaya.lib OpenMayaRender.lib Foundation.lib d3d11.lib /DYNAMICBASE /NXCOMPAT
if errorlevel 1 goto error
copy /y "native\dualViewLevel.fx" "bin\" >nul || goto error
copy /y "native\dualViewLevel.ogsfx" "bin\" >nul || goto error
:done
echo DualView build OK
popd
exit /b 0
:error
echo Build failed. Check x64 MSVC, Windows SDK, MAYA_LOCATION and Maya headers and libraries.
popd
exit /b 1
