# app：VTL の新しい GUI(作りかけ)

VocalTractLab の wxWidgets の GUI を置き換える新しい GUI．アプリ名は未定で，仮の名前 `noygcoelo-keln`(コノメノで「声道-計算機」．ユーザーの第一候補)は [app_core/names.py](app_core/names.py) の定数だけにある．画面の左上と窓の題もそこから来る(フォルダ `app/` とパッケージ `app_core` も仮)．

いまは **第8段**：データ・操作・元に戻す・VTL の呼び出し・サーバー(第1段)，調音ワークスペースの画面(第2段)，Blender 風の区画(第3段)，保存と持続母音の再生(第4段)，声帯ワークスペース(第5段)，ジェスチャワークスペース(第6段)，話すワークスペース(第7段)に，比べるワークスペース(第8段)が付いた．

## すぐ試す

```bash
app/start.sh
```

リポジトリ直下で実行し，http://127.0.0.1:5173 を開く．サーバーと画面が一緒に起動する．Ctrl+C で両方止まる．既定では noygmae-A(音声A．最初に開くので既定の話者)，嘉音 v1.4.1，JD2 を開く．別の話者は `app/start.sh --speaker 名前=パス ...` で開く．同じページを2つの窓で開くと，一方の編集がもう一方にも出る．

## 構成

ローカルの Python サーバーがデータをすべて持ち，画面(React + Vite，ブラウザで開く)は操作を送って変更の通知を受け，描き直す．計算は VTL の C++ backend を `libVocalTractLabApi.dylib`(ctypes)経由で使う．

| ファイル | 役割 |
|---|---|
| [app_core/names.py](app_core/names.py) | 仮のアプリ名(ここだけ直せば名前が変わる) |
| [app_core/xmltree.py](app_core/xmltree.py) | 書式を1バイトも失わない XML の読み書き |
| [app_core/speaker.py](app_core/speaker.py) | `.speaker` を木として読む(解剖，声道の形状，声門モデル4種と選択，静的パラメタと形状)．値は番地(タプル)で読み書きする |
| [app_core/score.py](app_core/score.py) | 発話動作(`.ges`)を木として読む．変えていない系列はバイト単位でそのまま，変えた系列は VTL と同じ書式で書く．番地は `("sequence", 種類)` で，値はジェスチャ(値，傾き，長さ，時定数，中立)の並び |
| [app_core/ops.py](app_core/ops.py) | 操作の仕組み：登録，変更の記録，履歴の1歩 |
| [app_core/operators.py](app_core/operators.py) | 操作そのもの(`tract.set_param`，`glottis.set_param`，`glottis.set_static`，`glottis.select_model`，形状の `add_shape`・`duplicate_shape`・`rename_shape`・`delete_shape`(`tract.` と `glottis.`)，`status.set`，解剖の `anatomy.set_params`・`set_scale`・`from_age`(`anatomy.py`)・`keep_shapes`(`shape_keep.py`)，発話動作の `gesture.set`・`gesture.set_boundary`・`gesture.split`・`gesture.delete`・`gesture.add`) |
| [app_core/speak.py](app_core/speak.py) | 日本語の文 → モーラとアクセント句 → VTL の分節 → 発話動作．`experiments/japanese-accent` の `accent.py`・`accent_f0.py` を移したもの(規則 v1.1.4，`timing = ja`，学習した F0)．入力・中間・スコア・上書きの4層，文の並び(`.talk.json`) |
| [app_core/talk_ops.py](app_core/talk_ops.py) | 文の操作(`talk.add_sentence`・`delete_sentence`・`move_sentence`・`set_text`・`set_accent`・`toggle_cut`・`set_boundary`・`set_pitch`・`set_setting`・`set_speaker`・`reset`・`drop_override`) |
| [app_core/compare.py](app_core/compare.py) | 比べる：`.compare.json`(基準の文の組，条件，盲検の回)，ファイルで指す話者，F0・話速・フォルマントの測定 |
| [app_core/compare_file.py](app_core/compare_file.py) | `.compare.json` を実験から書く `write_compare`，WAV の読み書き(numpy と標準ライブラリだけ) |
| [app_core/compare_ops.py](app_core/compare_ops.py) | 比べる操作(`compare.add_condition`・`delete_condition`・`set_condition`・`add_sentence`・`delete_sentence`・`set_sentence_text`・`start_round`・`score`・`comment`・`reveal`・`delete_round`) |
| [app_core/anatomy.py](app_core/anatomy.py) | 解剖のパラメタ13項目(VTL の `AnatomyParams`)：読む，操作 `anatomy.set_params`(差の分だけ動かす)・`anatomy.set_scale`(全体の大きさ)・`anatomy.from_age`(年齢・性別)，保存した話者，ファイルの値 |
| [app_core/shape_keep.py](app_core/shape_keep.py) | 解剖を変えたときの形状の保ち方(VTL の伸縮 / 相似＋狭め / フォルマント)と，形状への影響の測定．操作 `anatomy.keep_shapes` |
| [app_core/project.py](app_core/project.py) | プロジェクト：話者，履歴(1本)，元に戻す・やり直す，通知，保存と `.meta.json` |
| [app_core/vtl.py](app_core/vtl.py) | VTL を呼ぶ層：面積関数，伝達関数，フォルマント，正中断面の輪郭 |
| [app_core/export.py](app_core/export.py) | WAV の書き出し：文・すべての文・スコア，48 / 44.1 kHz 16-bit，正規化しない，守るパスと上書きの確認 |
| [app_core/server.py](app_core/server.py) | HTTP と WebSocket の最小のサーバー |
| [examples/edit_speaker.py](examples/edit_speaker.py) | Python から操作を呼ぶ例 |
| [tests/](tests/) | テスト(標準の `unittest`) |
| [start.sh](start.sh) | サーバーと画面を1つのコマンドで起動する |
| [web/](web/) | 画面(React 19 + Vite + TypeScript) |

### 話者

`.speaker` がそのまま正本．読み込んだ XML の書式(字下げ，CRLF，属性の間の空白，小数の桁数)をすべて残すので，変えていない話者を保存すると元とバイト単位で同じになり，値を1つ変えるとその値の文字だけが変わる．数値は元の桁数で書くので，木の値はいつも VTL が読み返す値と同じ(`Speaker.quantize` で先に分かる)．

値の番地：

```
("tract_shape", 形状, パラメタ)            ("tract_shape", "a", "TCX")
("tract_param", パラメタ, 欄)              ("tract_param", "TCX", "max")
("glottis_selected",)
("glottis_static", モデル, 略称)           (..., "Triangular body-cover glottis", "rest_f0")
("glottis_shape", モデル, 形状, 略称か番号) (..., "modal", "f0")
("anatomy", 要素, ..., 属性)               ("anatomy", "palate", "p3", "x")
("tract_shape_def", 形状)                  形状まるごと：(位置, XML の文字列) か None
("glottis_shape_def", モデル, 形状)
("status", 対象...)                        整備の状態(todo / wip / done)
```

形状の追加・複製・名前の変更・削除は，`*_def` の値(兄弟の中の位置と，前の字下げを含む `<shape>` の文字列)を変える操作なので，元に戻すとファイルがバイト単位で戻る．名前の重複・空の名前・最後の1つの削除は断る．追加は声道なら各パラメタの中立値，声門なら今のモデルの既定値で作る．

整備の状態(未整備 / 調整中 / 整備済み，既定は未整備)は声道の形状・声門の形状・声門モデルに付く．`status.set` で変える操作なので，元に戻す・未保存の件数に入る．`.speaker` には書かず，保存のとき話者の横の `.meta.json` の `status` に今の印を書き，開くときに読む．VTL は `.speaker` をそのまま読める．

### 操作と元に戻す

すべての編集は操作を通る．操作は `Context.set` でだけ値を変え，その記録(話者，番地，前の値，後の値)が元に戻すための情報になる．画面もスクリプトも同じ関数を呼ぶ：

```python
project.ops.tract.set_param(speaker="kanon", shape="a", param="TCX", value=0.3)   # Python
project.call("tract.set_param", {...}, drag="slider-TCX")                       # サーバー経由
```

履歴の1歩になる単位：

- 操作1回(数値入力の確定，ボタン)．
- ドラッグ：同じ `drag` の呼び出しは `end_drag` までで1歩．途中も毎回通知するので画面は動きに付いてくる．別の操作が来たらそこでドラッグを閉じる．
- `with project.group("名前"):` の中(一括操作，スクリプト1本)．入れ子は外側に合流する．

表示の切り替え(拡大，選択，ワークスペース)と音のキャッシュは操作ではないので，履歴に入らない．操作が途中で失敗したら，その操作の変更は取り消す．値は話者ファイルの範囲(min〜max)に収める(VTL と同じ)．

変更のたびに `Project.subscribe` で登録した関数に通知が届く：

```json
{"type": "changed", "source": "do|undo|redo", "op": "...",
 "changes": [{"speaker": "kanon", "address": ["tract_shape", "a", "TCX"], "value": 0.3,
              "edited": true, "saved": -0.8236}],
 "history": {"can_undo": true, "can_redo": false, "undo_label": "...", "redo_label": null, "open": null}}
```

`edited` は値が前回の保存(または開いたとき)の値 `saved` と違うかどうか．`Project.edited(id)` とプロジェクトの JSON の `edited` にも同じものがある．

保存(`Project.save_speaker`)は `.speaker` を書き，横の `foo.meta.json` の `saves` に，時刻，ファイルの sha256，前回の保存からの操作一覧(実行，元に戻す，やり直す)を足す．保存は履歴の1歩にしない．

サーバーが上書きを断るファイル(`project.save_refusal`．断ると `SaveRefused`，HTTP/WebSocket では `{ok: false, reason}`)：

- `protected`：名前に `manual-edit`，`intuition`，`rec`(`-rec-a` など)，`recording` を含むもの．手作業や録音由来のファイル．
- `versioned`：`speakers/` の下の版付きの話者 `*-vX-Y-Z.speaker`．変えたら新しい版として保存する．
- `exists`：開いたファイルとは別の，すでにあるファイル．`overwrite` を付けると上書きする(上の2つは付けても断る)．

どれも名前を付けて保存で新しい名前にすればよい．相対パスは話者のフォルダから，`.speaker` は無ければ足す．

### VTL を呼ぶ層

API は話者をファイルからしか読めず，同時に1人しか持てない．そこで `Backend.use(speaker)` は木を一時ファイルに書いて `vtlInitialize` する．ただし読み直すのは解剖か声門モデルが変わったときだけで，形状のパラメタは毎回の呼び出しで渡すので，形状の編集では読み直さない(読み直しは約 30 ms)．

- `tube`：面積関数(`vtlTractToTube`，40 区間)．
- `spectrum`：声門から唇までの伝達関数(`vtlGetTransferFunction`)．
- `formants`：そのスペクトルの山(dB の放物線補間．既定 8192 点 = 5.9 Hz 刻み)．
- `sustained`：持続母音(`vtlSynthesisAddTract`，2 ms ごと)．声門は選ばれている声門モデルの `modal` 形状(F0・肺圧は話者の値．無ければ既定値)．肺圧を最初と最後の 30 ms で上げ下げし，出力にも同じ長さのフェードを掛ける．1 秒の合成に約 1.7 秒かかる．
- `glottis_wave`：声門の信号．API で声門の信号を出すのは `vtlGesturalScoreToAudio` の misc ファイルだけなので，持続母音(声道の形状と声門の形状を名前で指し，F0 と肺圧は声門の形状の値)の発話動作を一時ファイルに書いて合成し，1サンプルごとの声門流と下・上の声門面積を読む．声門面積は下と上の狭い方(TBCM は後部の隙間を足す)．最後の数周期(終わりの 5 ms 前まで)と出力音，目標の F0 と声門流から測った F0 を返す．話者を毎回まるごと読み直す(編集した形状もそのまま効く)．0.3 秒で約 0.8 秒．
- `score_audio`：発話動作の合成(`vtlGesturalScoreToAudio`)．
- `score_audio_flow`：同じ合成と，1サンプルごとの声門流(misc ファイルから)．モデルの声の正解に使う．
- `score_tract_params`：発話動作の各時刻の声道(と声門)のパラメタ．C++ に足した API 関数 `vtlGesturalScoreToTractParams(ges, frameRate, tractParams, glottisParams, maxFrames, numFrames)` で，合成と同じ `GesturalScore::getParams` を `frameRate` ごとに呼ぶ(既定 200 Hz)．再生位置の声道・面積関数はこの列を時刻で補間して `tube` と `contours` に渡す．**この関数を使うので，main の checkout でも `build-mac/gui` のライブラリを作り直す必要がある．**
- `anatomy_params`・`anatomy_for`：VTL の GUI の解剖パラメタ13項目と，その値から VTL が作る解剖(`<anatomy>` の XML)．C++ に足した API 関数 `vtlGetAnatomyParams(speaker, names, values, min, max)`・`vtlAnatomyXmlForParams(speaker, values, xml, size)`(`AnatomyParams::getFrom`・`setFor`)．API が読み込んでいる話者とは別の，ライブラリ内の声道で計算する(`setFor` のあとに `VocalTract` を消すと VTL が落ちるので，その声道は消さない)．**この関数も `build-mac/gui` のライブラリを作り直す必要がある．**
- `anatomy_for_age`・`adapt_shape`：年齢(月)と性別から13項目(`AnatomyParams::calcFromAge`)，VTL の基準話者の形状を13項目の解剖へ移す(`adaptArticulation`)．C++ に足した `vtlAnatomyParamsForAge(ageMonths, isMale, values)`・`vtlAdaptArticulation(anatomyValues, oldParams, newParams)`．**ライブラリを作り直す必要がある．**
- `contours`：正中断面の輪郭．既存の `vtlExportTractSvg` が書く SVG の折れ線 14 本を読み，cm(VTL の座標，唇が +x，上が +y)に戻す．名前は `CONTOUR_NAMES`．1回約 12 ms．backend に手は入れていない．速さが足りなければ，同じ折れ線を配列で返す API 関数を足せばよい．

### 推定(`app_core/estimate/`)

音から値を逆に推定する共通の段．画面は T2 で作る．

```
素材 → 特徴(キャッシュ) → 推定器 → 案 → 確かめ → 当てはめ(1 歩)
```

| 段 | ファイル | 中身 |
|---|---|---|
| 素材 | `sources.py` | 音声ファイル(WAV．m4a などは ffmpeg)，JVS の発話(`JVS_NPZ`．`JVS_ROOT` に本体があれば音素ラベルも)，モデルの声(話者が文を話す．区切り・F0・声門流を正解として持つ)．読むだけで複製しない |
| 特徴 | `features.py` | F0(Harvest)，相対レベル，ケプストラム，逆フィルタの流量(`iaif.py`)，目標の文の区切り．素材と設定ごとにキャッシュ．履歴に入らない |
| 推定器 | `estimators.py` | 登録表 `ESTIMATORS`．読む特徴，書く番地と値の種類(static / series / labels)，走らせ方(immediate / background)を宣言 |
| 案 | `__init__.py` | 行 = 番地，今の値，推定値，不確かさ．時系列は1行．`PROPOSALS` に置く(履歴に入らない) |
| 確かめ | `check` | 案で目標を話し直し(写しで．何も変えない)，素材と DTW で並べて F0 の RMSE [st] と log-mel 距離 [dB]．前と後．モデルの声なら正解との誤差も |
| 当てはめ | `apply` | 選んだ行を `Project.call` で 1 歩に．ユーザーの録音からの値を受けた文書は録音由来になり(`Project.derived`)，既存のファイルへは保存しない(`SaveRefused("derived")`．名前を付けて保存) |

推定器(T1)：

| id | 読む | 書く |
|---|---|---|
| `prosody` | F0，区切り | 文の `settings.mean`，`lengths`，`pitch`(`talk.set_input` 1 回) |
| `register` | F0，流量(＋区切り) | なし(地声・裏声のラベル．c = sigmoid((11.5 dB − 流量 H1−H2)/1.25 dB)，2·F0 > 0.8·F1 のフレームは逆フィルタが外れるので「不確か」として c を取らない．母音ごとに確かなフレームの中央値，無ければ unknown) |
| `glottis_l2` | F0，流量 | 話者の声門(c, b, L)．高レベル座標ができるまで無効 |

- 区切り：目標の文を(長さ・ピッチの編集なしで)話者に話させ，素材とケプストラムの DTW で揃える．コーパスのラベルはまだ揃えに使わない．
- `iaif.py` は `experiments/tbcm-control/iaif.py`(e6b5597)の写しに，発話に沿って短い窓で回す `flow_track` を足したもの．

## 画面(web/)

| ファイル | 役割 |
|---|---|
| [web/src/store.ts](web/src/store.ts) | サーバーのデータの写し．WebSocket で通知を受けて当てはめ，操作・元に戻す・計算を送る |
| [web/src/compute.ts](web/src/compute.ts) | VTL の計算の依頼．同時に1つだけ送り，待つ間に来た入力は最新だけ残す(ドラッグで溜まらない) |
| [web/src/App.tsx](web/src/App.tsx) | 上の帯，区画の並び，下の帯，キー操作，切り出した窓 |
| [web/src/workspaces.ts](web/src/workspaces.ts) | ワークスペースの二つの層(話者 / 作品)と並び．タブとエディタのメニューが使う |
| [web/src/components/WavDialog.tsx](web/src/components/WavDialog.tsx) | WAV で書き出すダイアログ(対象，パス，形式，音量，上書きの確認) |
| [web/src/layout.ts](web/src/layout.ts) | 区画の木(JSON)：初期配置，分ける・合わせる・閉じる・大きさ，最小の大きさ，保存 |
| [web/src/editors.tsx](web/src/editors.tsx) | エディタの種類の登録(声道図，面積関数，スペクトル，形状一覧，パラメタ) |
| [web/src/workspace.tsx](web/src/workspace.tsx) | 窓の中のエディタが共有するもの：選んだ話者と形状，VTL の計算結果 |
| [web/src/components/Areas.tsx](web/src/components/Areas.tsx) | 区画の描画：分割(CSS grid)，境界のドラッグ，見出し，メニュー |
| [web/src/components/plots.tsx](web/src/components/plots.tsx) | 正中断面，面積関数，スペクトル |
| [web/src/components/Params.tsx](web/src/components/Params.tsx) | パラメタのスライダと数値入力 |
| [web/src/articulation.ts](web/src/articulation.ts) | ジェスチャワークスペースの見る側の状態：再生位置，範囲，選んだジェスチャ(窓どうしで共有)，拡大率・系列の高さ・畳み(窓ごと) |
| [web/src/components/Score.tsx](web/src/components/Score.tsx) | ジェスチャスコアの時間軸，ジェスチャの区画，再生位置の声道・面積関数，スコアを開く窓 |
| [web/src/speak.ts](web/src/speak.ts) | 話すワークスペースの見る側の状態：選んだ文と音素，再生位置，範囲(窓どうしで共有)．モーラのかな |
| [web/src/components/Speak.tsx](web/src/components/Speak.tsx) | 文の一覧，文の編集(アクセント・音素の長さ・高さ)，生成の設定，層 |
| [web/src/compare.ts](web/src/compare.ts) | 比べるワークスペースの見る側の状態(窓どうしで共有)，条件と文ごとの音と測定(サーバーに1つずつ頼み，覚える)，音素での時刻の対応，条件を切り替えても位置を保つ再生 |
| [web/src/components/Compare.tsx](web/src/components/Compare.tsx) | 条件(選んだ条件の設定，比較を開く)，基準の文，時間軸，盲検，測定 |
| [web/src/i18n/](web/src/i18n/) | 翻訳ファイル(`en.json` が既定，`ja.json`) |
| [web/src/styles.css](web/src/styles.css) | トークンと見た目(schedule2 の principles.md に従う) |

- 形状を選ぶと，その形状の正中断面・面積関数・スペクトル(F1–F3)が出る．計算はサーバーの VTL．
- スライダのドラッグは `drag` で履歴の1歩にまとめる．動かしている間も図が付いてくる．値を押すと数値を直接入力できる(Enter か欄を離れると確定，Esc で取り消し)．スライダは矢印キーでも動く(Shift で10倍)．
- 元に戻す・やり直す：下の帯のボタン，Cmd/Ctrl+Z，Shift+Cmd/Ctrl+Z．
- 保存したときから変わった値は，値と形状に「●」と特色(`--accent`)の印が付く．図には保存した形が特色の点線で重なる．下の帯の件数は，保存したときと違う値の個数．
- 保存：下の帯の「保存」か Cmd/Ctrl+S で，開いている話者をそのファイルに書く．断られるファイル(上記)なら知らせて「名前を付けて保存」を開く．名前を付けて保存は Shift+Cmd/Ctrl+S．版付きの話者には次の版の名前を出す．すでにあるファイルなら上書きしてよいか聞く．保存すると ● と件数が消える．
- 未保存の値があるまま主の窓を閉じようとすると，ブラウザが確かめる(`beforeunload`)．
- 再生：▶ か Space で，選んだ形状を約1秒の持続母音として鳴らす(■ か Space で止める)．編集した値のまま鳴る．音はサーバーで合成し(`POST /api/sustained` → WAV)，話者の解剖・声門と形状の値と長さのハッシュで最近 32 個を覚える．履歴には入らない．下の帯の時刻は再生位置．
- 明暗と言語は右上で切り替え，ブラウザが覚える(`localStorage` の `ui.theme`，`ui.lang`)．文言はすべて `web/src/i18n/*.json` にある．言語を足すには，同じキーを持つ JSON(例：`kono.json`，`_name` は切り替えに出す名前，`_order` は並び順)を置くだけでよい．
- 上のタブでワークスペースを切り替える(読み直さない．アドレスは `?w=glottis`)．タブは下の**二つの層**に分けて並べ，層の間に線と小さな名前(話者 / 作品)を置く．まだ無いタブ(歌う)は押すと「まだ無い機能です」と出る．声道の図の操作点もまだ．

### 二つの層

ワークスペースは二つの層に分かれる([web/src/workspaces.ts](web/src/workspaces.ts) の `LAYERS`)．

- **話者**：声道，声帯，調音，ジェスチャ，話す，歌う．話者は1人で，その解剖・声門・形状に，発話動作(スコア)と文がいくつもつながる．どこで直しても同じ話者・同じスコアに効き，すべて連動する．
- **作品**(work)：比較(のちに合唱)．複数の話者を並べる．話者はファイルで指し，開いていれば開いている話者を使う．設計の「作品」の段に当たる．

区画のエディタを切り替えるメニューも同じ層の順に並べる：今の層を上に，その中で今のワークスペースのグループを先に，層ごとに名前を見出しにする．
- 窓の幅を狭めても文字は区画からはみ出さない．長い文字は「…」で切り，`title` で全文を出す．数値の列は幅を保ち，スライダが縮む．

### 声道ワークスペース(解剖)

区画：左に解剖(`anatomy`)，中に声道の図(`tract`．調音と同じエディタ)と形状の保ち方(`keep`)，右に形状への影響(`effect`)．前の2区画の並びを保存していた場合は，一度だけ初期の並びに戻す(`ui.layout.tract.v` = "2")．

- 全体の大きさ：倍率 k(保存した話者に対して．`anatomy.set_scale`)．解剖の長さと，長さの調音パラメタ(HY JX LD TCX TCY TTX TTY TBX TBY TRX TRY)の min/max/neutral を k 倍する(`experiments/tract-size/scale.py` と同じ．唇の幅は (w − 0.4)·k + 0.4)．角度・TS1〜3・VO・VS・LP・HX・梨状窩・鼻腔・声門は変えない．今の k は解剖の長さの比の中央値．k = 1 に戻すと保存した値そのものに戻る．
- 年齢・性別から：VTL の `calcFromAge` の13項目(C++ に足した `vtlAnatomyParamsForAge`)．「そこへ動かす」で `anatomy.from_age`(`anatomy.set_params` と同じく差の分だけ)．
- ファイルの値：`<anatomy>` を要素ごとに1行．保存のあと変わった値は強調色．読むだけ．

- 解剖：VTL の GUI の13項目(唇と歯 / 口蓋 / 咽頭 / 喉頭)．値は VTL がファイルの解剖から読む(`getFrom`)．
- 動かすと `anatomy.set_params`(ドラッグは1歩)．VTL の `setFor`(基準話者 = VTL 組み込みの成人男性を伸縮)で今の値と新しい値の解剖を作り，**その差だけ**ファイルの値を動かす：
  - 関係しない値(例：咽頭を変えたときの口蓋の点)はバイト単位でそのまま．
  - 読み直すと新しい値になる(`getFrom` はファイルの値の一次式)．
  - `setFor` をそのまま当てると，嘉音・noygmae のように基準から作っていない話者はほぼすべての値が変わる．それを避けるため．
- 解剖の操作は形状の値を変えない．パラメタの範囲(min/max/neutral)は動く．形状は「形状の保ち方」で直す．
- 形状の保ち方(`app_core/shape_keep.py`)：**保存した形状**から今の解剖に合わせた形状を計算する(「調べる」)．「当てる」は `anatomy.keep_shapes`(元に戻すの1歩)．対象はすべて / 母音 / 子音(母音 = 名前に `-` も `(` も無い形状)．
  - VTL の伸縮：`adaptArticulation`(C++ に足した `vtlAdaptArticulation`)．保存した13項目で VTL の基準話者へ戻し(ニュートン法で逆に解く)，今の13項目で当て直す．速い．
  - 相似 (× k) ＋ 狭め：長さのパラメタを k 倍し，余裕の減った摩擦・閉鎖(`consonant-articulation/build.py` の `SPEC`)を舌の最小の動きで保存した位置・余裕へ戻す(`experiments/tract-size/build.py` の移植．探索の予算は小さくした)．ɸ の唇は保存した面積へ，ら行の横の隙間(TS3)は k² 倍．1.1 倍の noygmae-A で約 50 秒，直すのは ɕ(i) ç(i) k(i) k(u)(tract-size の 1.14 倍と同じ組)．
  - フォルマントを保つ：相似のあと，母音ごとに F1〜F3 を (共通の比 r) × 保存した値へ合わせる(ガウス・ニュートン，最小面積 0.12 cm²)．r は相似のあとの比の中央値．
  - 測定と探索は VTL を何千回も呼ぶ(面積関数が約 10 ms)．別のプロセス(最大8，それぞれ自分の VTL)で走らせる．結果は話者の状態ごとにキャッシュし，「当てる」はそれを使う．
- 形状への影響：保存した話者(保存した解剖と形状)と，今の解剖＋(調べた，またはそのままの)形状を比べる．母音は F1〜F3 とその比，子音は閉鎖・位置(0 声門〜1 唇)・余裕(開くまでに母音へ戻る割合)と，直した量．✓ 保った / △ 許容(余裕 0.03，位置 0.03，フォルマントの比 2%)を超えた / ✕ 失った(閉鎖が開く，ピークが消える)．行を押すとその形状を選ぶ．
- 調音ワークスペースの形状の一覧に「すべて / 母音 / 子音」の絞り込み(見る側の状態．`ui.shapes.filter`)．母音と子音のワークスペースに分けるときは，並びとこの絞り込みを決めたワークスペースを足す．
- 図：解剖を変えているあいだ，点線は同じ形状の保存した解剖での形．形状は調音ワークスペースで選んだもの(なければ a)．
- 範囲は VTL の範囲．VTL の制約(咽頭 ≧ 口蓋の高さ + 臼歯2つ + 下顎の高さ)も効く．
- スライダは，前の操作の返事が来てから最新の値を送る(解剖の操作は約 90 ms．全スライダ共通)．
- ドラッグ中の重い計算：サーバーの履歴に開いた1歩があるあいだ(どの窓のドラッグでも)，スコアの合成，文・比べるの音は前のまま待ち，離したときに1回だけ作る．話者の値のドラッグ(解剖・形状)では，スコアの曲線・再生位置の声道・文の層も待つ(`client.dragging`，`client.speakerDragging`，`useHeld`)．

### 声帯ワークスペース

区画の種類(`editors.tsx`)：声門モデル(`gmodels`)，静的パラメタ(`gstatic`)，声門の形状(`gshapes`)，形状パラメタ(`gparams`)，声門の波形(`gwave`)．

- 声門モデル：VTL の4種．話者ファイルに無いものは押せない．押すと `glottis.select_model`(履歴の1歩)で使うモデルが変わり，ほかの表もそのモデルのものになる．
- 静的パラメタと形状パラメタ：声道と同じ行(スライダと数値入力．ドラッグは1歩)．名前の単位は `title` に出る．静的パラメタは範囲があるときだけスライダを出す．TBCM も同じ表で編集する(制御の仕組みは足していない)．
- 声門の形状：選ぶのは見る側の状態で，声道の形状と同じく窓どうしで共有する．
- 声門の波形：選んだ声門の形状と，声道で選んでいる形状(なければ a)で 0.3 秒の持続母音を合成し，最後の4周期の声門面積・声門流・出力音を時間軸で描く．縦の細線は目標の周期．下に測った F0 と目標．値が変わるたびに計算し直す．
- ▶ は声帯ワークスペースでは選んだ声門の形状で鳴らす(調音ワークスペースでは modal)．
- ● の印，保存，元に戻す，明暗，英日，別窓は声道と同じ．
- 波形の名前は各帯の上の行に置き，線と重ならない．出力音は VTL の音のサンプル値(口からの流量の微分を放射特性と低域通過に通して 1e-7 倍したもの．放射音圧に比例し，±1 が満尺．物理単位は無い)．

### ジェスチャワークスペース

区画の種類：ジェスチャスコア(`score`)，ジェスチャ(`gesture`)，再生位置の声道(`ptract`)，再生位置の面積関数(`parea`)．発話動作は一度に1つ開く(起動時の `--score PATH`，または下の帯の「開く…」でパスを入れる．未保存の変更があれば捨ててよいか聞く)．声道・声門の形状は，調音ワークスペースで選んでいる話者のものを使う．

- スコア：上から時刻の目盛り，合成した音(スペクトログラムと波形を見出しで切り替え)，VTL の8系列，全体の帯．系列の名前の欄は左に固定．
  - ブロックは1行の高さで，値が入りきらなければ「…」．全文は `title` とジェスチャの区画に出る．中立のジェスチャは塗らず点線の枠．ブロック左端の曲線は目標への近づき方(時定数の約3倍で落ち着く)．
  - F0 と肺圧の系列は目標を点線，合成が実際にたどる値(声門の制御列から)を実線で描く．高さは名前の欄の下の縁をドラッグで変える(音の欄も)．どの系列も ▾ で畳める．高さ・畳み・拡大率は窓ごとに `localStorage`(`ui.articulation.view`)に覚え，履歴には入らない．
  - 目盛りのドラッグで再生位置を動かす．音の欄はクリックで再生位置，ドラッグで範囲を選ぶ．
  - ブロックを押すと選ぶ．右の縁をドラッグすると境界が動く(次のジェスチャは終わりを保つので，後ろの時刻は変わらない．どちらも 1 ms は残す)．ドラッグは履歴の1歩．
  - 横の拡大は見出しの −/+，Ctrl(Cmd)+ホイール(ポインタの位置を保つ)，「全体」．全体の帯で表示位置を動かす．見えている部分だけ描く．
  - 保存したときと違うブロックと系列に特色の印．編集のたびにサーバーで合成し直す(話者とスコアの中身のハッシュで覚え，合成は同時に1つ．古い依頼は新しいものに譲る)．合成中は音の欄が薄くなる．
- ジェスチャ：値(形状は一覧から．声門の形状の系列は声門の形状)，中立，開始(前の長さで決まる．読むだけ)，長さ，時定数，F0 では傾き．数値は声道と同じ行(ドラッグは1歩)．VTL の範囲に切り詰め，"%f" の6桁に丸める．前へ・次へ，再生位置で分ける，再生位置に足す(形状の系列なら中立，数値の系列は切ったところの値．終わりより後なら中立の間を置いてから足す)，削除(その時間は前のジェスチャへ．最初なら次へ．最後の1つは消さない)．
- 再生位置の声道・面積関数：その時刻のパラメタで描く．再生位置・範囲・選んだジェスチャ・音の表示は窓どうしで共有する(BroadcastChannel)．
- ▶ と Space は，範囲があればその範囲，なければ全体を鳴らし，再生位置が付いてくる．保存・名前を付けて保存・Cmd/Ctrl+S は開いている発話動作に対して働く(守るファイルの扱いは話者と同じ．`.ges.meta.json` に記録)．

### 話すワークスペース

区画の種類：文(`talklist`)，文の編集(`sentence`)，生成の設定(`gensettings`)，層(`layers`)．文の並びは `.talk.json` で，起動時の `--talk PATH` で開く(無ければ見本の文が1つの名前なしの並び)．保存・名前を付けて保存は並びに対して働く(`.talk.meta.json` に記録)．

- 層：**入力**(テキスト，話者，設定，手直しの差分．保存するのはこれだけ) → **中間**(モーラ，句，音素と時刻，F0 とその点．入力から毎回作る) → **スコア**(VTL の分節規則と日本語の手直しで作る `.ges`．キャッシュ) → **上書き**(調音での手直し)．手直しの無い文は，元のスクリプトと同じ `.seg` とスコアになる(テストで確かめる．pyopenjtalk の版でアクセントが変わるので，同じ環境で比べる)．
- 文の編集：上に文の入力欄(Enter か欄を離れると確定)．下に時刻の目盛り，音，アクセント，音素，高さの欄．
  - アクセント：モーラを押すとその後で下がる(もう一度で平板)．モーラの間を押すと句を分ける・つなぐ(ポーズの後はいつも句の始め)．元と違う句は特色．
  - 音素：ブロックの右の縁のドラッグで，その音素と次の音素の長さが変わる(次の音素は終わりを保つ)．差分は「番号:音素名」で持つ．
  - 高さ：モーラの母音の中ほどの点を上下にドラッグ(半音で持ち，点の間は直線で補間．ダブルクリックで戻す)．太線は手直しを足した F0，細線は手直し前，点線は藤崎モデルの規則．
  - 目盛りのクリックで再生位置，ドラッグで範囲．▶ と Space は選んだ文(範囲があればその範囲)を鳴らす．一覧の ▶ はその文を鳴らす．
  - ドラッグはどれも履歴の1歩．
- 生成の設定：話者，規則の版，F0 モデル(学習 / 藤崎モデルの規則)，無声化，i の前の kʲ，話速，高さの平均と幅．文ごと．話速を変えると長さの手直しも同じ比で変わる．
- 規則の版：**ja-1.2.0**(新しい文の既定)は ja-1.1.4 に4つの規則を足したもの(`experiments/ja-natural` の dbd51ed から写した．`speak.JA_RULES`)．
  - ポーズ・ん・っ の後のザ行を [dz](`d` 40 % ＋ `z`)．
  - 母音・s z sh h f y w の前の ん を鼻母音(`M` ＋ 譜面で軟口蓋を 0.3 cm² 開く)．
  - 「？」で終わる呼気段落の最後のモーラ：長さ ×1.55，母音の 25 %(の は 65 %)から終わりへ +7 半音(学習 F0 のとき)．
  - 20 モーラ未満の文：母音中央の F0 の SD を 2.5 半音まで広げる(最大 4 倍．学習 F0 のとき)．
  - ja-1.1.4 を選ぶと前と同じ出力(ビット単位)．保存した文は版をそのまま使い，版の無い文(ja-1.2.0 より前に保存)は ja-1.1.4．比べるの条件も版を持つ(`.compare.json` の version 1 で版の無い条件は ja-1.1.4)．
- F0 モデル：`VTL_F0_MODEL`，無ければ main の checkout の `experiments/world-decomposition/out/f0-model.pkl`(git に入れない)．読めなければ規則の F0 に替え，文の編集の上と層にそう出す．学習モデルを使うには，その venv に scikit-learn と pyopenjtalk-plus が要る．
- ジェスチャで開く：文のスコアをジェスチャワークスペースで開き，ワークスペースを切り替える．そのスコアは文に**つながって**いて，そこでの手直しは同じ履歴の1歩で文の上書きになる(系列ごとに，生成したスコアと違うジェスチャの並び．両端と各ジェスチャの終わりを「音素の番号・名前・その中の割合」で持つ)．文を直すとスコアを作り直し，上書きをもう一度当てる(音素の並びを前と比べて，同じ音素が残っていれば当て，伸び縮みに付いていく)．当てられないものは「外れた」として層に並べ，捨てられる．
- 文の一覧：⋮⋮ のドラッグで並べ替え，× で削除(最後の1つは残す)，「+ 文を足す」．手直しのある文に ●．
- **WAV で書き出す**：下の帯の「WAV…」で今の文を，文の一覧の見出しの「WAV…」ですべての文を文ごとのファイル(`名前-01.wav`，`名前-02.wav`，…．空の文は飛ばす)として書く．ジェスチャワークスペースでも下の帯の「WAV…」で開いているスコアの全体を書く．下の「WAV の書き出し」を参照．

### WAV の書き出し

[app_core/export.py](app_core/export.py)(`export_wav`)．今の状態で合成し直して書く(手直しも入る)．

- 形式：16-bit モノラル，48 kHz(VTL のまま)か 44.1 kHz(変換)．**正規化しない**．音量は「VTL の出力のまま(×1．見本の文でピーク −23 dBFS ほど)」か「再生と同じ(×2)」．×2 で振り切れる標本は切り(数を返す)，縮めない．
- パス：ダイアログで入れる．相対パスは文書(`.talk.json`・`.ges`)のフォルダから(名前なしの文書ではサーバーを起動したフォルダ)．`.wav` が無ければ足す．
- 守る：ファイル名か途中のフォルダ名が守るファイルの規則(手作業，`*intuition*`，録音由来：`project.PROTECTED`)に当たるか，JVS コーパスの中なら書かない．ある場合は上書きしてよいか聞く．どれか1つでも書けなければ何も書かない．
- 書いたあと，1つなら長さと RMS を，いくつもなら数と合計の長さを出す．

### 比べるワークスペース

区画の種類：条件(`cmpconds`．選んだ条件の設定はその行の下に開く)，基準の文(`cmpsents`)，時間軸(`cmptime`)，盲検(`cmpblind`)，測定(`cmpmeasure`)．比べるものは `.compare.json` で，条件の区画の上の「開く…」(パスを入れて Enter)か，起動時の `--compare PATH` で開く(無ければ，開いている話者をそれぞれ条件にした名前なしのもの)．いくつか開いているときは，その横の選択で切り替える．保存・名前を付けて保存は比較に対して働く．

- **基準の文**：毎回同じ文の組で聞く(既定は朗読5・会話5．このアプリのために書いた文で，コーパスのものではない)．選んだ文は上の欄で直せる．「+ 文を足す」．右の数字は「? 盲検の途中 · ✓ 答え合わせの回数 · 合成済みの条件の数」．
- **条件**：話者のファイル × 生成の設定(規則の版，F0 モデル，話速，高さの平均と幅)．同じ話者の ja-1.1.4 と ja-1.2.0 も並べられる．話者は**ファイルで**指す．そのファイルが開いていれば開いている話者を使う(保存していない手直しも聞こえる．名前の横に ●)．開いていなければディスクのファイルをそのまま読む．版を比べるには，比べたい版のファイルを条件にする(条件の設定の「ファイル」にパスを入れる)．S(ソロ)と M(ミュート)で聞く条件を絞る(見る側の状態)．
- **音声ファイルの条件**：文ごとに WAV が一つ(録音，コーパス，話者ファイルで表せない実験の出力)．同じ盲検と採点にかけられる．鳴らして測る(F0 は音から WORLD の Harvest で，話速は文のモーラ数／音のある時間．表示だけ)．合成も設定もしない．「+ 条件を足す」に WAV のフォルダ(中身は `<文のid>.wav`)を入れると足せる．
- **時間軸**：基準の条件(最初に並ぶもの)の音素，条件ごとの波形，全条件の F0 を重ねる．条件は線の形(実線・破線・点線・一点鎖線)と文字で見分ける(色だけに頼らない)．「音素でそろえる」と，話速の違う条件も音素の境界ごとに基準の時刻へ写して描き，鳴らす．
- **聞く**：▶ と Space で選んだ条件を再生位置(範囲があればその範囲)から鳴らす．1–9 で n 番目の条件に切り替える．鳴っている間に切り替えると，同じ位置(基準の時刻)から続ける．「音量をそろえる」では RMS(音のある部分)を −24 dB にそろえて鳴らし，波形もその大きさで描く．
- **合成**：選んだ文の条件を先に，1つずつサーバーで作る(音は話者と発話動作の中身で覚える)．「すべて合成」で全部を後ろで作る．設定を変えると，古い依頼は作らずに捨てる．スライダのドラッグ中は作らない．
- **盲検**：「盲検を始める」で，この文の聞く条件をラベルを隠し並びを混ぜて X1, X2, … にする(並びは操作の中で決めるので，元に戻す・やり直しで同じ並び)．その間は条件の一覧・時間軸も X の順と名前で出し，測定と条件の設定は隠す．1–5 で採点(1：狙いから遠い，5：狙いどおり)，コメント，答え合わせ．「次の文」は次の文で新しい回を始める．答え合わせした回だけを数える．
- **記録**：盲検の回は `.compare.json` に入る．比較を保存すると，各条件の話者の `.meta.json` の `compares` に「この比較ファイルのこの条件で何点(文ごと)」を書く(比較ファイルと条件ごとに1つ．保存のたびに置き換える)．話者ファイルの sha256 と，保存していない手直しがあったかも書く．守るファイル(手作業・録音由来)の話者には書かない．
- **測定**：F0 の平均と幅(5〜95 パーセンタイル，半音)と話速(ポーズを除くモーラ/秒)はこの文の中間の層から(音声ファイルの条件は音から)，F1 /a/・F2 /i/ は話者の声道の形状 a・i から，音量は合成した音から，点は答え合わせした回の平均．子音の測定，狙いの値(キャラクターの設定表)，話者の差分は次の段．

#### `.compare.json` を実験から書く

[app_core/compare_file.py](app_core/compare_file.py) の `write_compare` で書く(numpy と標準ライブラリだけ．VTL も OpenJTalk も読まない)．

```python
import sys; sys.path.insert(0, "app")   # リポジトリの根から
from app_core.compare_file import write_compare
write_compare("experiments/x/out/listen.compare.json",
              ["コーヒーを飲みながら、本を読むのが好きです。", ("talk", "じゃあ、また明日ね。")],
              [{"speaker": "speakers/noygmae-a/noygmae-a-v1-0-0.speaker", "settings": {"rate": 1.1}},
               {"name": "録音", "files": ["rec/r1.wav", "rec/t1.wav"]},          # 文の順か {文のid: パス}
               {"name": "出力", "audio": [(x1, 44100), (x2, 44100)]}])           # 配列は WAV に書く
```

形式(パスはこのファイルからの相対)：

| キー | 中身 |
|---|---|
| `kind`, `version` | `"compare"`, `2`(1：版の無い条件は ja-1.1.4) |
| `sentences` | `[{id, group: "read" \| "talk", text}]`．id を省くと r1, r2, … / t1, t2, … |
| `conditions` | 話者：`{id, speaker, settings: {rules, f0, rate, mean, range}}`(settings は省いた分が既定)．音声ファイル：`{id, kind: "audio", name, files: {文のid: wav}}` |
| `rounds` | 盲検の回(アプリが書く．空でよい) |

配列で渡した音は `<ファイル名>.audio/<条件のid>/<文のid>.wav` に書く．WAV は PCM(8/16/24/32 ビット．多チャンネルは平均)．

### 形状の一覧と整備の状態

声道の形状，声門の形状，声門モデルの一覧(`components/Shapes.tsx`)は，行ごとに整備の状態の印(□ 未整備，▣ 調整中，■ 整備済み)と ▾ を出す．▾ か行の右クリックのメニューで状態を変え，形状なら追加・複製・名前の変更・削除もする(削除は確かめてから)．一覧の最後の「+ 形状を追加」でも足せる．追加・複製・名前の変更のあとはその形状を選ぶ．

### 区画(Blender 風)

ワークスペースは区画の木でできている．木は JSON のデータで，葉が区画(1つのエディタ)，節が分割(`row` は左右，`column` は上下に並べ，子の大きさを比で持つ)．[layout.ts](web/src/layout.ts) の関数は木を受け取って新しい木を返すだけ．

- 区画の見出しの「名前 ▾」を押すか，見出しを右クリックするとメニューが出る．
  - エディタの種類を切り替える．同じ種類を2つ置いてもよい．種類は標準のワークスペース(調音 / 声帯 / …)ごとのグループに分け，今のワークスペースのグループを上に出す(`EDITORS` の `group`，見出しは `ws.<group>`)．
  - 左右に分ける，上下に分ける(新しい区画は同じ種類)．
  - 隣の区画と合わせる(隣が区画1つのときだけ．隣は消え，その場所をもらう)．区画を閉じる(最後の1つは閉じない)．
  - 新しい窓で開く：その区画を `?w=articulation&editor=<種類>` の窓に切り出す(元の並びからは外す)．別窓もサーバーの通知で同期し，選んだ形状は同じブラウザの窓どうしで `BroadcastChannel` で揃う．明暗と言語も揃う．
  - 初期配置に戻す．
- 区画の境界(太罫)をドラッグすると大きさが変わる．各エディタの最小の大きさ(`editors.tsx` の `min`)より小さくはならない．
- 並びはワークスペースごとに `localStorage` の `ui.layout.<ワークスペース>` に残る．表示の設定なので履歴(元に戻す)には入らない．

### ワークスペースの名前(2026-11-29 に付け直し)

| 今 | 中身 | 前の名前 |
|---|---|---|
| 声道(`tract`) | 話者の解剖のパラメタ(13項目) | — |
| 調音(`articulation`) | 声道の形状(母音・子音)の編集 | 声道(`tract`) |
| ジェスチャ(`gesture`) | 発話動作(`.ges`)の編集 | 調音(`articulation`) |

アドレスは `?w=<名前>`．前のアドレス `?ws=tract`・`?ws=articulation` は前の意味で読み替える(調音・ジェスチャを開く)．保存してあった並び(`ui.layout.tract`・`ui.layout.articulation`)は，最初に開いたときに一度だけ新しい名前へ移す(済んだしるしは `ui.layout.names` = `2`)．エディタの種類の名前(`tract`，`score` など)は変えていない．
- エディタの種類を足すには，`editors.tsx` の `EDITORS` に1つ足し，翻訳ファイルに `ed.<id>` を足す．声帯・調音のエディタは次の段でここに入る．

開発中は `app/web` で次を実行して型を確かめる：

```bash
npx tsc --noEmit
```

`npm run build` で `web/dist/` に作っておくと，Python のサーバーだけで画面も出せる(`http://127.0.0.1:8765/`)．

## 起動(部品ごと)

Python は main の checkout の venv(`build-mac/venv`)を使う．依存は [requirements.txt](requirements.txt)：

```bash
uv pip install --python build-mac/venv/bin/python -r app/requirements.txt
```

VTL の API を作る(worktree では自分の `build-mac/` に)：

```bash
cmake -S . -B build-mac/gui && cmake --build build-mac/gui -j8
```

ライブラリは環境変数 `VTL_LIB`，なければこの checkout の `build-mac/gui/libVocalTractLabApi.dylib`．

サーバー(`app/` で)：

```bash
../build-mac/py.sh -m app_core.server --speaker kanon=../speakers/fulkhisa-kanon/fulkhisa-kanon-v1-4-1.speaker --speaker ../speakers/JD2.speaker
```

`127.0.0.1:8765` で待つ．試す：

```bash
curl -s -XPOST localhost:8765/api/op -d '{"op":"tract.set_param","args":{"speaker":"kanon","shape":"a","param":"TCX","value":0.3}}'
curl -s -XPOST localhost:8765/api/compute -d '{"speaker":"kanon","shape":"a","what":["formants"]}'
curl -s -XPOST localhost:8765/api/undo
```

HTTP と WebSocket の取り決めは [server.py](app_core/server.py) の冒頭．WebSocket `/ws` は，つないだ直後にプロジェクト全体(`hello`)を送り，以後すべての変更を全部の窓に送る．

Python から：

```bash
../build-mac/py.sh examples/edit_speaker.py
```

## テスト

`app/` で：

```bash
../build-mac/py.sh -m unittest discover -s tests -t .
```

- 話者：リポジトリのすべての `.speaker`(嘉音 v1.4.1，JD2 ほか 22 個)が，読んで書くとバイト単位で元と同じ．値を1つ変えると差分はその1行だけ．木の形状の値が，VTL が同じファイルから読む値(`vtlGetTractParams`)と一致し，書き換えた値も VTL がそのまま読む．
- 操作：1回 = 1歩，ドラッグ = 1歩，グループ = 1歩，元に戻すとバイト単位で元に戻る，失敗した操作は何も変えない，通知，保存と `.meta.json`．
- VTL：母音のフォルマントの大小，面積関数，輪郭，操作で結果が変わり元に戻ること，形状の編集では読み直さないこと．
- サーバー：HTTP の操作が2つの WebSocket に届く，WebSocket からの操作・ドラッグ・元に戻す，エラー，計算．
- 声帯(`test_glottis.py`)：形状・静的パラメタの操作と元に戻す(バイト単位)，ドラッグが1歩，範囲への切り詰め，モデルの切り替えと元に戻す・やり直す，ファイルに無いモデルは何も変えない，保存したファイルを VTL が読み返す(モデル・F0)，4つのモデルとも波形が目標の F0 で周期的，編集が波形に効く，WebSocket の `glottis_wave`，声門の形状を変えた持続母音．
- 形状と状態(`test_shapes.py`)：声道・声門の形状の追加(中立値・既定値)・複製・名前の変更・削除が各1歩でバイト単位に戻る，名前の重複・空・前後の空白を断る，最後の1つは消さない，編集した形状を消しても戻る，状態は操作で `.speaker` を変えず `.meta.json` に保存され読み戻せる，知らない対象・段階を断る，追加・複製・名前の変更・削除して保存したファイルを VTL が読み返す(値と声門の F0)．
- WAV の書き出し(`test_export.py`)：守る名前・フォルダ・JVS を断り何も書かない，ある場合は上書きの確認，パスの規則，すべての文の名前(空の文は飛ばす)，書いたファイルが 48 kHz・16-bit で長さと RMS が返した値と合う(正規化しない：ピークが 0 dBFS 未満)，「再生と同じ」は +6 dB，44.1 kHz でも長さが同じ，スコアの書き出し．
- 比べる(`test_compare.py`)：新しい比較は基準の文の組と開いている話者，条件・文の操作と元に戻す，盲検の並び(元の順にならない，やり直しで同じ並び)，採点・答え合わせ・答え合わせした回だけ数える，保存と開き直し(話者は比較ファイルからの相対パス)，話者の `.meta.json` への記録と置き換え，守るファイルには書かない，条件の測定と音(開いている話者の手直しで音が変わる，同じ条件は合成し直さない)，音声ファイルの条件(`write_compare` で書いて開く，相対パスの往復，`compare_file` は app_core のほかを読まない，音からの F0 と話速，フォルダから足す，設定は持たない)．
- 発話動作(`test_score.py`)：`.ges` がバイト単位で往復する，変えた系列は VTL の書式で書く，境界・値・中立・分割・削除・追加の操作と元に戻す(バイト単位)，ドラッグが1歩，1 ms の下限，範囲への切り詰め，保存と別名保存・守るファイル，別のスコアを開くと前の履歴が消える，保存したファイルを VTL が読み返して同じパラメタ列になる，取り出したパラメタ列が VTL 自身の面積関数の列と一致する，再生位置の声道と F0・肺圧の列，音のキャッシュ．
- 保存と再生(`test_save_play.py`)：保存で値が1つだけ変わり履歴は増えない，VTL が読み返せる，守るファイル・版付き・既存ファイルの扱い，持続母音が無音でなく長さが合いフェードが付く，WAV の長さ・RMS とキャッシュ．

VTL のライブラリが無いと，VTL を使うテストは飛ばす．

## まだ無いもの(第9段以降)

歌うワークスペース，比べるの子音の測定・狙いの値(設定表)・話者の差分，スコアの系列の追加・削除と長い子音名の扱い，声門の制御方式(ユーザーが考え直す予定)，声道の図の操作点，トラック・クリップ・作品・プロジェクトのファイル，保存していない変更の自動退避．
