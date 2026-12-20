# Contributing

Please explain how to reproduce a problem using the [three-car example](examples/README.md). Remove local paths, project names and private configuration. For changes to the bridge, run the following commands from the repository root.

```text
python -m unittest discover -s tests -v
python -m compileall -q .
```

The tests use the standard library. The shared memory check runs on Windows. A passing test suite does not cover live host APIs. For changes to either host, verify Connect, playback, Stop and reconnection in a disposable scene. For native changes, rebuild with Build_Windows.cmd and test the relevant graphics backend.

Use the project's MIT terms for contributions and retain the existing notices. Do not include SDK files, generated binaries or third-party assets.

不具合の報告には、OS・Maya・UEのバージョン、再現手順、接続欄の表示を添えてください。個人情報や本番データは取り除いてください。
