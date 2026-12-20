

# UE 5.8.4 Live Link for Maya

**Mayaで車やカメラにキーを打ち、UEの映像をMayaの右画面で確認。**<br>
Windows 11 x64 ｜ Maya 2026.3 ｜ Unreal Engine 5.8.4 ｜ [MIT](LICENSE)

**[Windows版のダウンロード（Releases）](https://github.com/dynah1925/UE5.8.4_Live_Link_for_Maya/releases)**　右画面にUE映像を表示する場合は、ビルド済みの `UE5.8.4_Live_Link_for_Maya-Win64.zip` を選びます。

[日本語の図解ガイド（PDF）](docs/Guide_JA.pdf) · [車3台のサンプル](examples/README.md) · [24fpsの計測記録](docs/Performance.md) · [English setup](docs/English.md)

| 車3台の位置・回転を同期 | カメラを回り込ませる |
|:---:|:---:|
| ![MayaのキーでUE上の赤、緑、黄の車を動かす](docs/media/props.gif) | ![MayaのカメラでUEの車を周回する](docs/media/camera.gif) |

Mayaで評価したキーをUEに送り、UEビューポートをコマごとに収録しました。各GIFは72コマ・3秒でループします。下部には送信した座標やカメラ角度を表示しています。

## まずはカメラをつなぐ

1. Windows版、または **Code → Download ZIP** で取得したソース版をフォルダごと展開します。MayaとUEは同じPC・同じWindowsユーザーで起動します。別のPCにも一式を移して使えます。
2. UEの **Edit → Plugins** で Python Editor Script Plugin、Editor Scripting Utilities、Sequencer Scripting、Live Link を有効にし、再起動します。
3. レベルを開き、Playを停止。Perspectiveビューのカメラ固定を解除し、**File → Execute Python Script** で `DualView_UE.py` を実行します。
4. MayaでPerspectiveビューを開き、`DualView_Maya.py` をビューポートにドロップ。対象のUEを選び、最初は映像・背景をオフにし、**Maya camera → UE work view** をオンにして **Connect**。左の視点を動かすとUEが追従します。
5. 終了はMayaの **Stop**。UEの待受も終えるには `Stop_UE.py` を実行します。レベル変更後は手順3から再接続します。

## 必要な機能を追加する

- **右画面のUE映像**　Windows版は展開後そのまま使えます。ソース版は `Build_Windows.cmd capture` で補助EXEを作ります。Mayaに左右2つの3Dビューを並べ、**UE preview in right Maya panel** をオンにします。左の背景も重ねる場合は [ビルド手順](docs/English.md#native-build) を参照してください。
- **車・小物**　[設定例](profile.example.json) を同じ階層の `profile.json` にコピー。使わない行は削除して、MayaのフルパスとUEの一意なアクターラベルを指定します。親のないMovableアクターが対象です。**Preview prop transforms** で位置と回転をプレビューします。最大32件です。
- **キャラクター**　対応するAutodesk Unreal Live Link for Mayaが別途必要です。ジョイントとSubjectの対応を最大16件設定できます。UE側でもMessage Busソースと骨格への割り当てが必要です。
- **時間**　Mayaの時間単位をfilm（24 fps）、再生速度をリアルタイムにします。UEでシーケンスを開いて一時停止し、**Follow Maya time** をオンにします。

設定変更時は両スクリプトを再実行してください。初回は作業用コピーで試し、プレビュー中の保存や同じアクターへの同時編集は避けてください。UEへのキーの自動記録、PC間の映像転送には対応していません。

## 実測値と使用PC

**Maya再生は平均24.00 fps**。2画面で右にUE映像を表示し、車3台とカメラを同期したテストで、連続144フレームを確認しました。別の送受信テストではUEから144件すべての応答を確認しました。UEの描画速度や本番シーンでの性能は構成によって変わります。

| 検証環境 | dynah1925 のPC |
|---|---|
| CPU | Intel Core i9-13900F（24コア / 32スレッド） |
| GPU | NVIDIA GeForce RTX 4070 Ti 12 GB・ドライバー617.42 |
| メモリ / OS | 64 GB・Windows 11 Home（ビルド26300） |

## クレジット

原作 [Live Unreal Viewport for Maya](https://github.com/5hyuns/live-unreal-viewport-for-maya) — **5hyuns**<br>
改造・移植・図解・デモ — **dynah1925**

[原作者のライセンス原文](LICENSES/5hyuns-MIT.txt) と [公開版のMITライセンス](LICENSE) を同梱しています。無料で利用・改造・再配布・商用利用できます。複製物や主要部分には著作権表示と許諾文を残してください。[配布範囲と権利表記](NOTICE.md)

This is an independent, community-maintained integration. Autodesk and Epic Games software is distributed separately.
