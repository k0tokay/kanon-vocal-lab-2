# 日本語の自然さ：条件異音と句末の F0

`app/app_core/speak.py`（規則 ja-1.1.4、`timing = ja`、学習 F0）の上に、日本語の条件異音と句末の F0 の規則を足し、ja-1.1.4 と聴き比べ・数値で比べた。話者は `noygmae-a-v1-0-0`。

## 実行

    build-mac/py.sh experiments/ja-natural/jvs_allophones.py   # JVS 女性 51 名の異音の測定 → results/jvs-allophones.json（約 2 分）
    build-mac/py.sh experiments/ja-natural/compare_allo.py     # 規則ごとの合成と z → results/compare-allo.json
    build-mac/py.sh experiments/ja-natural/listen.py           # 聴き比べページ → out/listen.html
    build-mac/py.sh experiments/ja-natural/render.py "文" out.wav g=fric N_place=1   # 1文
    build-mac/py.sh experiments/ja-natural/question_rec.py local/2026-11-29/recordings/kotokay-question-ending.m4a      # 疑問文の句末の測定 → results/question-rec.json
    build-mac/py.sh experiments/ja-natural/question_compare.py local/2026-11-29/recordings/kotokay-question-ending.m4a  # 「比べる」用 → out/question.compare.json

`build-mac/py.sh` は main の checkout のもの。JVS の音声と `prosody-jvs.pkl`、`f0-model.pkl`、`consonant-articulation/out/jvs-measures.pkl` は main の checkout から読む（`jvs_allophones.MAIN`）。`out/` は git に入れない。

## ファイル

| ファイル | 中身 |
|---|---|
| `allophones.py` | 条件異音の規則。`apply(units, spans, segments, allo)`、`write_seg(segments)`、`patch_score(seqs, segments)` の純粋な関数。設定 dict は `OFF`（＝ja-1.1.4）と `ALLO`（提案） |
| `f0_rules.py` | 句末の F0 規則。`learned_f0(text, units, spans, segments, model, F0_RULES)` が `speak.apply_learned` の代わり |
| `render.py` | 文 → 分節 → 規則 → 譜面 → wav（`speak` の関数をそのまま使う） |
| `jvs_allophones.py` | JVS の 100 文で、文脈ごとの子音の測定 |
| `compare_allo.py` | 規則を1つずつ入れた合成を、JVS と z で比べる |
| `ctx_own.py` | 5文にない文脈（ん の後の z・r、母音・摩擦の前の N）を自作文で測る |
| `listen.py` | 聴き比べページ |
| `ja120.py` | **ja-1.2.0**（採用した規則）を、`speak.py` が走らせる順に並べた `intermediate(text, model)` |
| `question_rec.py` | 本人の録音の疑問文の句末を測る（境界は手で付けた `LABELS`）。同じ物差しで合成も測る |
| `question_compare.py` | 録音・ja-1.1.4・前・ja-1.2.0 の `.compare.json`（gui-core の `write_compare`） |


`ctx_own.py`（自作 6 文の文脈別の測定 → results/ctx-own.json）も同じく実行できる。

確かめたこと：`OFF` の分節は `speak.intermediate` の `.seg` と同じ文字列になる。句末規則は、コーパスの文で `speak.apply_learned` と同じ F0（差 < 1e-13 Hz）を返す。

## 1. 今の扱い（ja-1.1.4、`speak.py` と `accent.py` で同じ）

| 項目 | 今の扱い |
|---|---|
| `ONSET` | OpenJTalk の子音 → VTL の記号。拗音は子音 + 短い `j`（40 ms）。r → `4`（はじき） |
| `JA_ONSET` | sh → `s\`、ch → `ts\`、j → `dz\`、w → `u`（短い円唇の u） |
| j の語中 | 母音の後の j は `z\`（摩擦）。ほかは `dz\` |
| hi | `C`（[ç]）。hy も `C` |
| fu | `f` に `phi` のタグ。譜面で唇歯の摩擦を両唇（`ll-labial-fricative`）に替える（[ɸ]） |
| `PALATALIZE` | `palatal_i`（既定は切）のとき、k g n m b p r + i に短い `j` を足す |
| `moraic_nasal` | 後ろが p b m → `m`、t d n ts ch j s z r ny → `n`、ほか（母音、k g、h、y、w、文末）→ `N`（VTL の `N` は軟口蓋の閉鎖 [ŋ]） |
| 促音 | `cl` を次の子音に足して長い閉鎖・摩擦にする。文末は無音 |
| 無声化 | OpenJTalk の大文字（A I U E O）。`keep`：母音の形のまま声門を開く（`devoiced`、子音にも `devoiced-onset`） |
| u | `M`（[ɯ]） |
| z | いつも `z`（摩擦） |
| g、b、d | いつも破裂（`timing = ja`：閉鎖は分節の中ほどで短い） |
| 長母音 | OpenJTalk が同じ母音を2つ出す（とうきょう → t o o ky o o）。分節も2つ |
| を・は・へ | OpenJTalk が o・wa・e と読む |

## 2. 日本語の条件異音と、VTL での表し方

| 異音 | 条件（規則） | VTL での表し方 | 状態 |
|---|---|---|---|
| ガ行鼻濁音 [ŋ] | 句の2モーラ目以降、母音の後 | 分節 `N`（話者にある `tb-velar-closure` ＋ 軟口蓋） | 実装（`g=nasal`） |
| ガ行の摩擦化 [ɣ] | 同上 | `g` の譜面で `tb-velar-closure` → `tb-velar-fricative`、声門 `voiced-plosive` → `voiced-fricative` | 実装（`g=fric`） |
| ザ行の語頭 [dz] / 語中 [z] | ポーズ・ん・っの後は [dz]、母音の後は [z] | VTL に `dz` がないので `d`（40 %）＋ `z`（60 %） | 実装（`z_affricate`） |
| ジャ行の語頭 [dʑ] / 語中 [ʑ] | 同上 | `dz\` / `z\` | 既にある |
| ハ行 [ç] [ɸ] [h] | イ段・拗音は [ç]、フは [ɸ] | `C`、`f` ＋ `phi` | 既にある |
| ハ行の有声化 [ɦ] | 母音の間 | 声門 `h` → `breathy` | 実装（`h_voiced`） |
| サ・タ行のイ段・ウ段 | シ [ɕ]、チ [tɕ]、ツ [ts]、ス [sɯ] | `s\`、`ts\`、`ts`、`M` | 既にある |
| 撥音の同化：両唇・歯茎・軟口蓋 | p b m の前 [m]、t d n r の前 [n]、k g の前 [ŋ] | `m` `n` `N` | 既にある |
| 撥音の同化：硬口蓋 [ɲ] | ch j ny の前 | 硬口蓋の閉鎖の形が話者にない（今は `n`） | 未実装（形が要る） |
| 撥音の鼻母音 [Ṽ] [ɰ̃] | 母音、s z sh h y w の前 | 母音の分節（前の母音か `M`）＋ 譜面で軟口蓋を 0.3 cm² 開く（`nasal-vowel`） | 実装（`N_place`、`N_vowel`） |
| 文末の撥音 [ɴ] | ポーズの前 | 口蓋垂の形が話者にない。代わりに `M` の鼻母音 | 代わりを実装（`N_final`） |
| 促音 | 次の子音の閉鎖・摩擦を伸ばす | `cl` を次の分節に足す | 既にある |
| 母音の無声化 | 無声子音に挟まれた i u、文末の「す」。続けては無声化しない | OpenJTalk の判定のまま（確かめた：きつつき → k I ts u ts U k i、です・ます → s U） | 既にある |
| ラ行のはじき音の変種 | ポーズ・んの後は閉鎖が長い（JVS：17 ms 対 母音の後 10 ms） | タグ `tap-firm` で `contact_s`・`contact_cm2` を変える | 実装（`r_initial`） |
| 語中の有声破裂の弱まり | 母音の間の b → [β] | `ll-labial-closure` → `ll-labial-fricative` | 実装（`b=fric`）。d は [ð] の形がなく未実装 |
| 長母音・連母音 | 同じ母音の2モーラ | 分節を2つのまま（1つにすると F0 の点が3つに減る） | 変えない |
| を・は・へ | — | OpenJTalk の読み | 既にある |

### 話者に足りない形（話者ファイルは書き換えていない）

| 形 | 要る異音 | 今 |
|---|---|---|
| `tb-uvular-closure(a\|i\|u)` | 文末の撥音 [ɴ] | ない（VTL の `x`、`r`、`R` が使う `tb-uvular-fricative` もない） |
| `tb-palatal-closure(a\|i\|u)` | ch j ny の前の撥音 [ɲ]、ニャ行 | ない |
| もっと狭い `tb-velar-fricative` | 語中のガ行 [ɣ] | ある形は開きすぎ（下の表：1–7.8 kHz の落ち込み −1 dB、JVS −29 dB） |

新しい形が要るなら、`noygmae-a-v1-1-0` を新しく作る案になる（v1-0-0 は上書きしない）。下の数値では、どれも今すぐは要らない。

## 3. 数値：JVS 女性 51 名は何を使っているか（`jvs_allophones.py`）

voiceactress100 の 100 文、強制アラインメントの境界で測った文脈ごとの中央値。`dip_mid`＝子音の 1–7.8 kHz の最低値（次の母音比、dB）、`voice_min`＝80–500 Hz の最低値、`lenited`＝`dip_mid` が −25 dB より浅い割合。N は前の母音比の 500–4000 Hz の最低値（`N_dip`）と 80–500 Hz（`N_low`）。

| 文脈 | dip_mid | voice_min | lenited | 読み取り |
|---|---:|---:|---:|---|
| b（母音の後） | −39.8 | −10.5 | 0.1 | ほぼ破裂 |
| g（母音の後） | −29.1 | −8.4 | 0.3 | b より弱い。m n（−16、0.9）ほど鼻音でもない：弱い破裂が主で、一部が [ɣ] か [ŋ] |
| m・n（母音の後） | −16.2 / −16.5 | −1.3 / −0.5 | 0.9 | 鼻音の目安 |
| z（母音の後 / ん の後） | −22.3 / −28.7 | | 0.6 / 0.3 | ん の後の方が破擦 |
| j（母音の後 / ん の後） | −21.5 / −25.6 | | 0.6 / 0.5 | 同じ向き（弱い） |
| r（母音の後 / ん の後）、閉鎖 ms | 10 / 17 ms | | | ん の後の方が長い |
| h（母音の後）、voice_min | | −24.9 | | 半ば無声 |
| N の前が母音 / s h y w / k g / p b m / t d n r（`N_dip`） | −8.9 / −10.0 / −11.5 / −12.2 / −11.9 | | | 母音・摩擦の前は口の閉じが弱い |

## 4. 数値：規則ごとの合成と JVS（`compare_allo.py`、`ctx_own.py`）

同じ測り方で、合成（noygmae-a-v1-0-0、学習 F0）を JVS の中央値と比べた。コーパスの5文（001 009 012 013 017）と、5文にない文脈を含む自作 6 文。トークンは少ない（1〜3）。

| 規則 | 対象 | JVS | ja-1.1.4 | 規則あり | 判定 |
|---|---|---:|---:|---:|---|
| `g=fric` [ɣ] | g（母音の後）dip_mid | −29.1 | −30.0 | −1.0 | **効かない**（開きすぎ。1.1.4 が JVS に最も近い） |
| `g=nasal` [ŋ] | 同 voice_min / 0.08 kHz 帯 | −8.4 / −3.0 | −10.3 / −4.6 | −2.3 / +1.3 | **効かない**（鼻音が強すぎ。JVS の主流ではない） |
| `b=fric` [β] | b（母音の後）dip_mid | −39.8 | −42.8 | −7.3 | **効かない**（JVS の b は破裂） |
| `h_voiced` [ɦ] | h（母音の後）voice_min | −24.9 | −24.6 | −5.6 | **効かない**（1.1.4 で既に合う） |
| `r_initial` | r（ん の後）閉鎖 ms | 17 | 22 | 27 | **効かない**（1.1.4 で既に長すぎ） |
| `z_affricate` [dz] | z（ん の後）lenited / 閉鎖 ms | 0.3 / 23 | 1.0 / 33 | 0.0 / 17 | **効いた**（種類が JVS の主流に合う。dip_mid は −39.6 で深すぎ、voice_min −9.6 は有声すぎ） |
| `N_place`（前の母音） | N（s h y w の前）`N_dip` / `N_low` | −10.0 / 0.9 | −1.1 / 6.9 | −2.3 / 3.0 | 少し |
| `N_place` ＋ `N_vowel=M` [ɰ̃] | 同 | −10.0 / 0.9 | −1.1 / 6.9 | −7.9 / 2.9 | **効いた** |
| 同 | N（母音の前、自作 3 例） | −8.9 / 0.7 | −11.9 / 3.1 | −14.2 / 1.0 | どちらとも言えない（閉じが強め、低域は合う） |
| 同 | 「単一」の N、z（compare.py の測り方、次の母音比） | — | dip_mid −12.7、dip_500_4k −8.5 | −2.0、−3.9 | **効いた** |
| `N_final` [ɯ̃] | 文末の N | — | — | — | 数値なし（JVS 側はポーズと混ざる）。聴いて決める |

compare.py の全量の平均 |z|（216 量、5文）：ja-1.1.4 1.283、`N_place` 1.141、`N_place+M` 1.149、提案 1.145。ほかの規則は 1.26〜1.33（±0.03 は文全体の音量の正規化による揺れ）。差はほぼ「単一」の N 1 トークンで、全体の改善とは言えない。

**提案（`ALLO`）**：`z_affricate` ＋ `N_place` ＋ `N_vowel = M`。ほかは切（`OFF` のまま）。

## 5. 聴き比べ

`out/listen.html`（`listen.py` で作る。65 個の wav）。

- 文ごとに、ja-1.1.4、その文の分節を変える規則を1つずつ、提案（全部）。太字が変わった分節。
- コーパスの5文と、規則ごとの自作 6 文（g、z、N、r、h、b）。
- 後半は F0 の句末規則のオン・オフ（8 文、条件異音は提案）。

聴取はまだしていない（決めてほしいことの 1）。

## F0 予測

### 今の学習 F0 の弱点（world-decomposition の README から）

| 弱点 | 根拠 |
|---|---|
| 学習データが朗読の平叙文だけ（voiceactress100、20〜82 モーラ、51 名の平均） | 会話文の盲検は「微妙」（prosody-free） |
| 疑問文の句末上昇がない | 学習データにも規則にもない。「そうですか？」の「か」は文中で最も低い（−4.1 半音） |
| 一語文・短い文の振れ幅が小さい | 「はい」は ±0.7 半音（学習で最も短い文は 20 モーラ） |
| 読点への依存が強い | 読点なしで相関 0.89 → 0.81、RMSE 1.69 → 2.15。実際の入力の読点は JVS のポーズと違う |
| 振れ幅は平均化で縮む | 係数 1.29 を一律に掛けて戻している（文ごとではない） |
| モーラ内の形がない | 母音の中央に1点ずつ置いて PCHIP でつなぐだけ。句末の上昇・遅下がりの形はモーラ内で表せない |
| 継続長は規則のまま | モーラ長の相関 0.50（VOICEVOX 0.76）。F0 に次ぐ要因（factor.py の T） |
| アクセントの誤り | OpenJTalk の複合語・固有名詞。plus で 1.8 → 1.3 % |

頭高の遅下がりは学習 F0 が表せている（第2モーラが高い。JVS と同じ）。

### 改善の案（効きそうな順）

| 順 | 観点 | 案 | 重さ | 担当 |
|---:|---|---|---|---|
| 1 | 句末の規則 | 疑問（？）の句末上昇 | 軽い | このセッションで実装（`question_rise`） |
| 2 | 句末の規則 | 短い文の振れ幅の下限 | 軽い | このセッションで実装（`short_range`） |
| 3 | データ | JVS nonpara30 の女性 1530 文（JSUT の本文）を足す。話者ごとに正規化 | 数時間 | Codex（C1） |
| 4 | モデル | 系列モデル、モーラごとに3点、継続長も同時に | 数時間 | Codex（C2） |
| 5 | 素性 | 読点（ポーズ）を予測して足す | 数時間 | Codex（C3） |
| 6 | 素性 | 文の種類（？！）、助詞の種類、文末の終助詞（よ・ね）を素性に | C1 と組 | Codex（C1 のデータが要る） |
| 7 | 振れ幅 | 一律 1.29 でなく、呼気段落の長さで変える | 軽い | データが要る（C1 の後） |

Codex への作業指示は `local/2026-11-29/ja-natural-F0-Codex作業指示.md`（このワークツリーの `local/`。main の checkout には書けなかった）。

### 実装した軽い改善（`f0_rules.py`）

| 規則 | 中身 | 数値 |
|---|---|---|
| `question_lengthen` | 「？」「?」で終わる呼気段落の最後のモーラを 1.55 倍に（伸ばすのは最後の分節＝母音か ん）。分節の段階で、異音と F0 の前に | 最後のモーラ 1.35 → 2.09 モーラ（下の録音で 2.09 倍） |
| `question_rise` | 「？」「?」で終わる呼気段落（読点・句点ごとに OpenJTalk のポーズと対応させる）の最後のモーラ：母音の 25 %（の は 65 %）まで平ら、終わりで +7 半音 | 「そうですか？」の「か」の終わり −4.1 → +2.9 半音、「本当に？」−2.6 → +3.6（ja-1.2.0 前の 35 % での値） |
| `short_range` | 20 モーラ未満の文は、学習した形のまま、母音中央の SD を 2.5 半音まで広げる（4 倍まで） | 「はい」±0.7 → ±2.5 半音。「ありがとう」（SD が足りている）は変わらない |

最初は短い文を Fujisaki の規則と混ぜたが、5 モーラの「ありがとう」で学習 F0 の形（振れ幅 8.9 半音）を崩したのでやめた。

コーパスの文（20 モーラ以上の平叙文）は、どちらの規則でも変わらない（作りから）。だから 100 文の採点（相関 0.89 / RMSE 1.69）は同じ。疑問文・短い文の参照の録音がないので、数値の改善は確かめられない。聴いて決める。

`learned_f0` は `speak.apply_learned` と同じ値を返す（両方の規則を切ったとき）。gui-core が移すときは、`intermediate()` の `apply_learned(...)` の代わりに `learned_f0(sentence["text"], ...)` を呼ぶ。

### 疑問文の句末：本人の録音（`question_rec.py`）

録音（`local/2026-11-29/recordings/kotokay-question-ending.m4a`、git に入れない）の 4 文から、疑問の呼気段落 5 つ。境界は手で付けた（JVS で学習した HMM は、雑音の多いこの録音では崩れた）。F0 は呼気段落の中央値に対する半音。「中心」は最後の母音の中央。

| 句末 | 最後のモーラ | 他のモーラ比 | 1つ前の比 | 終わり−中心 | 減衰部まで−中心 | 上がり始め（母音の割合） |
|---|---|---|---|---|---|---|
| そうです**か**？ | 285 ms | 2.38 | 0.62（す は無声） | +8.5 | +8.8 | 0.47 |
| 本当**に**？ | 210 ms | 2.42 | 1.10 | +4.2 | +4.2 | 0.34（n の間から上がり始めている） |
| そうな**の**？ | 215 ms | 2.15 | 1.05 | +1.8 | +3.2 | 0.80 |
| 誰から聞いた**の**？ | 175 ms | 1.46 | 0.75 | +1.0 | +5.6 | 0.68 |
| どうした**の**？ | 230 ms | 2.06 | 1.25 | +8.9 | +5.3 | 0.70 |
| 平均 | | **2.09** | 0.95 | +4.9 | **+5.4** | |

- 長さ：疑問文の最後のモーラは他の約 2.1 倍。1つ前のモーラは伸びない。
- 平叙文との比較：録音に平叙文はない。代わりに JVS 女性 51 名の 100 文で、文末のモーラは他の **1.41 倍**（中央値、4623 文）、読点の前は 1.87 倍。今の合成（`to_segments` の 1.35 倍）は平叙文の文末に合っている。疑問文はその 1.5 倍ほど。
- 上昇：中心から終わりまで +4〜+9 半音。「の？」の上昇は遅く、声が弱まる減衰部に入ってから上がる（2 例）。「か？」は大きい（1 例）。
- 「の？」「か？」「に？」：上がり始めは「の」が遅い（0.68〜0.80）、「か」「に」が早い（0.34〜0.47）。量の違いは 1〜3 例ずつで決められない。
- 疑問詞の有無（誰・どう）による違いは、この 2 例では見えない。
- 減衰部の F0 は Harvest が不確か（「どうしたの」は最後の 70 ms で 111 → 約 200 Hz に跳ぶ。オクターブ誤りの可能性がある）。

規則を同じ物差しで測った値：

| | 最後のモーラ比 | 終わり−中心 | 上がり始め（か・に / の） |
|---|---|---|---|
| 録音 | 2.09 | +4.9（減衰部まで +5.4） | 0.34〜0.47 / 0.68〜0.80 |
| 前（伸長なし、35 % から） | 1.33 | +5.2〜+5.6 | 0.51 / 0.47〜0.53 |
| ja-1.2.0 | 2.04〜2.09 | +5.3〜+6.8 | 0.47〜0.48 / 0.72〜0.74 |

- +7 半音（終わりの節の値。PCHIP と最後 30 ms の中央値で、測ると +5〜+7）は録音と合っていたので変えない。
- 変えたのは、伸長（1.55 倍）と、上がり始め（25 %、の は 65 %）。

### 「比べる」で聴く（`question_compare.py`）

条件は 4 つ、すべて音声ファイル（規則はまだ話者の設定ではないので）。A 録音（本人）、B ja-1.1.4（今のアプリ）、C 前（提案の異音＋上昇のみ）、D ja-1.2.0。音量はピークを揃えた。ファイルは `out/`（git に入れない。録音由来）。

    build-mac/py.sh experiments/ja-natural/question_compare.py local/2026-11-29/recordings/kotokay-question-ending.m4a
    app/start.sh --compare "$PWD/.claude/worktrees/ja-natural-ba40a8/experiments/ja-natural/out/question.compare.json"   # main の checkout で（gui-core がマージされた後。それまでは gui-core のワークツリーの app/start.sh）

## ja-1.2.0：採用した規則（2026-11-29、ユーザーが聴いて「入れてよし」）

ja-1.1.4 に足すもの。設定はすべて `allophones.ALLO` と `f0_rules.F0_RULES`。走らせる順は `ja120.intermediate`。

| 順 | 規則 | 関数（純粋） | 中身 | 設定 |
|---|---|---|---|---|
| 1 | 疑問文の最後のモーラを伸ばす | `f0_rules.question_lengthen(text, units, spans, segments, F0_RULES)` → (segments, spans) | 「？」で終わる呼気段落の最後のモーラ × 1.55 | `question`, `question_stretch` |
| 2 | ザ行の破擦化 [dz] | `allophones.apply(units, spans, segments, ALLO)` | ポーズ・ん・っ の後の z を d + z | `z_affricate` |
| 3 | 撥音の鼻母音化 [ɰ̃] | 同上 ＋ `allophones.patch_score` | 母音・摩擦音の前の ん を M（`nasal-vowel` タグで軟口蓋を開く） | `N_place`, `N_vowel="M"` |
| 4 | 短い文の振れ幅 | `f0_rules.learned_f0(...)` の中の `short_range` | 20 モーラ未満で、母音中央の SD を 2.5 半音まで | `short`, `short_full`, `short_sd`, `short_max_gain` |
| 5 | 疑問文の句末の上昇 | `f0_rules.learned_f0(...)` の中の `question_rise` | 最後の母音の 25 %（の は 65 %）まで平ら、終わりで中心 +7 半音 | `rise_st`, `rise_from`, `rise_from_no` |

採らなかったもの（`ALLO` で切ってある）：g の摩擦化・鼻音化、b の摩擦化、語頭の r、h の有声化、文末の ん の鼻母音化。理由は 4 節。

## gui-core が `speak.py` に移すもの

`ja120.intermediate` が順番どおりの手本。

1. `to_segments` の直後に `f0_rules.question_lengthen`（`text` が要る）。
2. `allophones.apply` をその後に（設定 `allo` を `SETTINGS` に足す）。
3. `write_seg` を `allophones.write_seg` に（タグの timing を足すだけ）。
4. `Generator.generate` で、`patch_score` の後に `allophones.patch_score`。
5. F0 は `f0_rules.learned_f0`（`apply_learned` の代わり）。
6. `RULES` に `ja-1.2.0`。

## 注意

- トークンが少ない（コーパス 5 文、自作 6 文）。自作文に JVS の録音はなく、JVS の文脈ごとの中央値と比べただけ。
- 測り方は consonant-articulation の measure.py。アラインメントは HMM なので、短い子音で境界がずれる。
- z は統計の外れであって、聞こえの良さではない。採否はユーザーが聴いて決めた（ja-1.2.0）。
- 疑問文の数値は 1 人・5 句末。か・に は 1 例ずつ。
- voiceactress100 の本文（`VA100`）が手元になかったので、100 文での合成はしていない（JVS 側の 100 文の測定はアラインメントだけで足りる）。
