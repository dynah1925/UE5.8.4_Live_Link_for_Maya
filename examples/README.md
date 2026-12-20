# 車3台で接続を試す

作業用にパッケージをもう1つ展開してください。デモはMayaのフレーム範囲とUEの表示モードを変更します。どちらも保存しないテストシーンを使います。

1. このフォルダの `three-cars.json` を1階層上にコピーして `profile.json` にします。既存設定の上書きは避けてください。
2. [準備](../README.md)を終えたUEで **File → New Level** から新しい一時レベルを作り、Perspectiveを1画面で開きます。**File → Execute Python Script** から `examples/Demo_UE.py` を1回だけ実行。道路と赤・緑・黄の車ができたら、同じメニューから1階層上の `DualView_UE.py` を実行します。
3. MayaでYアップの **新規シーン** を開き、変更を加える前に `examples/Demo_Maya.py` をドロップ。車の当たりを示す箱3個とカメラができます。
4. 左右2つの3Dビューを並べ、左で **Panels → Perspective → RaceCam** を選択します。末尾に数字が付く場合があります。画面が空なら視点とフレーム1を確認してください。
5. `DualView_Maya.py` をドロップ。対象のUEを選択し、**Maya camera** と **Preview prop transforms** をオンにします。補助EXEをビルド済みなら **UE preview in right Maya panel** もオンにします。
6. **Connect** を押し、**Camera sync** と **Props 3** を確認して再生。1〜72で3台が移動し、73〜144でカメラも回り込みます。映像が出るまで数秒かかる場合があります。
7. 終了時は再生を止め、**Stop** → UEで `Stop_UE.py`。デモ用の両シーンは保存せず閉じてください。UEでは必要に応じて表示を **Lit** に戻し、GキーでGame Viewを切り替えます。

UEのデモアクターは一時的なものです。配布物にMayaやUEのプロジェクト、外部アセットは含めていません。
