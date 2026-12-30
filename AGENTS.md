# probes

コーディングエージェント (Claude Code・Codex など) に共通する指示の正本。`CLAUDE.md` はここを読み込むだけなので、追記はこちらへ行う。

**規約の正典は [mokume の AGENTS.md](https://github.com/mokume-metal/mokume/blob/main/AGENTS.md) である。** 食い違うときは、このファイルが優先する。

mokume を外から測る物差し (Atlas・Routine・Reach・Clause) を置く。何を置くか・並べ方・走らせ方は
[README.md](README.md) が正本で、ここでは繰り返さない。ここに置くのは、作業するときに
踏みやすいことだけである。

## 確かめるコマンド

```bash
(cd Routine && swift test)            # 既知の問題の件数が Routine/README.md と一致すること
(cd Clause && swift test)             # 同じく Clause/README.md と (約束の 1 文を値・ファイル・ポートで)
(cd Reach && swift test)              # 届くと判定した口が描けること・README の表が一覧と揃っていること
python3 scripts/verify.py --check     # Atlas の台帳の版と Package.resolved が揃っていること
python3 -m unittest discover -s scripts -p 'test_*.py'   # scripts の読み取りと判定 (GPU 不要)
python3 scripts/filing.py check       # 検査が名指しする mokume の起票が、再現と骨格を持つこと (CI でも回る)
python3 scripts/stress.py --repeat 2  # 反復・検証レイヤ・同時実行で落ちず、指紋が揃うこと
python3 Atlas/scripts/examples.py --check   # 例 157 本の Package.swift が正本と揃っていること
python3 Atlas/scripts/examples.py --build   # 例 157 本が組めること (版上げ・Support を触ったとき)
```

## 踏みやすいこと

- **`swift test` は CI では回らない。** 画素を読むので Metal が要り、GitHub の Linux の
  runner には無い。CI (`pr-policy`) が見るのは PR タイトルと起票の骨格 (`filing.py check`) だけなので、Routine・Clause を
  触った PR は手元で回した結果 (既知の問題の件数) を本文に書く。
- **赤くなった `withKnownIssue` は、直った約束である。** 壊したのではない。版上げの後なら
  `.claude/skills/probes-bump/` の手順で包みを外す。版を上げていないのに赤いなら、検査の
  側を疑う。
- **Atlas の例を 1 本ずつ `swift build` して回らない。** 例ごとに `.build` ができ、157 本で約 110GB を
  食った。まとめて組むのは `examples.py --build` で、置き場を共有する。
- **生成物を手で書かない。**
  - Atlas の例 157 本の `Package.swift` は `python3 Atlas/scripts/examples.py` が書く。
  - `Atlas/README.md` の `<!-- verify:… -->` の区間は `python3 scripts/verify.py --write-readme` が書く。
  - `Reach/README.md` の `<!-- reach:… -->` の区間は `(cd Reach && REACH_WRITE_README=1 swift test)` が書く。
- **画素を見る 2 本 (Routine・Reach) の `Stage.swift` で絵を読んだら、`fingerprint` を通す。**
  `scripts/stress.py` は、その指紋を実行をまたいで突き合わせる。通さずに読んだ絵は、決定論の
  判定から漏れる (ADR-0007)。
- **書き込むスクリプトがある。**
  - `scripts/bump.py` は全部の `Package.swift` と `Package.resolved` を書き換える。
  - `scripts/watch.py` は `--dry-run` を付けないと Issue を立てる。
- **`scripts/` は mokume-metal/works の写しである。** 特に `mokume_api.py` の名前の起こし方は、
  works の側と同じでないと台帳の区分がずれる。変えるときは両方を直す。起票をする `filing.py` だけは
  probes のもので、works には写さない。
- **「手本にあるのに mokume に無い」だけでは mokume へ起票しない。** mokume は機能を実需で
  足す (mokume ADR-0022 決定 6)。works の作品 2 本以上が手で書いたか、規範から導ける欠けに
  限る ([ADR-0004](docs/decisions/0004-reach-reference-coverage.md))。
- **mokume の不具合は mokume 側へ起票する。約束は [`docs/filing.md`](docs/filing.md)、段取りは
  `.claude/skills/probes-file/` にある (ADR-0012)。**
  - 起票の前に調べきる。単独の再現・main・反復・陰性対照と境界・重複の 5 つである。
  - 再現は `Repros/` に mokume だけで閉じたファイルとして置き、検査が走らせる。本文にはそれをそのまま貼る。
    手で写さない。
  - 本文は `scripts/filing.py draft` で組む。区間の印で囲んだ骨格を欠くと、`pr-policy` が落ちる。
  - 比べる絵 (経路 2 つと差分・動きなら GIF) も添える。`PROBES_SHOTS` で書き出して `scripts/shots.py` で組み、
    Chrome で添付に上げる手順は `.claude/skills/probes-evidence/` にある。
- **絵と動きの証跡は GitHub の添付に上げる。** Gyazo に置いた絵は一斉に 404 になった
  (mokume-metal/works#80・#5)。リポジトリには画像をコミットしない。
- **設計の判断は [`docs/decisions/`](docs/decisions/) に残す。**
