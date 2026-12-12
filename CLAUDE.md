# vehicle-data-ai-handson — 開発ルール

## 原則

1. **受講者が上から実行すれば通る**ノートブック。日本語。各章の頭に目的と所要時間、終わりに「次に見るもの」。
2. **ノートブックだけで完結**：受講者はリポジトリを Git フォルダとしてクローンし、`00_setup` に設定（カタログ、S3 のパス）を入れて上から実行する。受講者ごとのもの（スキーマ、ボリューム、ジョブ、Genie Agent、ダッシュボード）はノートブックが冪等に作り、`99_cleanup` で消す。共有のもの（カタログ、外部ロケーション、接続）は管理者が用意する（`docs/admin-setup.md`）。AWS 前提。
6. 教材に、作り手の環境の名前（ワークスペース名、検証した日付と結果など）を書かない。受講者はこの教材が作られた経緯を知らない前提。
3. **名前に社名・顧客名を入れない**（リポジトリ、スキーマ、App、ジョブ、データ、文書）。題材は架空の EV-X。
4. **シークレットは UC シークレット**（`<catalog>.<schema>.<name>`）。値は表示・ログ・コミットしない。
5. 既存の無関係なリソース（既存のカタログの権限など）を変えない。
7. **日本語は yomiyasu で推敲する**（https://github.com/nanaism/yomiyasu 、スキル `yomiyasu`）。ノートブックの説明、docs、README、コミットや PR の説明など、日本語を書いたり直したりしたら、毎回 yomiyasu で推敲してから出す。

## 構成

```
notebooks/                      # 受講者のノートブック（.ipynb、サーバーレスの環境バージョン 4）
  _config                       # 各章の頭で %run。設定は ~/.vehicle_handson/config.json（00_setup が作る）
  lib/handson.py                # 共通の関数（設定、名前の決まり、Genie Agent の定義）。lib/trip_review.lv.json はダッシュボード
  images/                       # 画面のスクリーンショット（個人の情報は隠す）
  appendix/                     # A1・A2 は説明と要のコードだけ（実行しない）、A3 は実行できる
src/vehicle_handson/            # 合成データ（synth.py）と仕様書（docs.py）の生成
data/seed, data/docs            # 生成したデータ（コミットする。00_setup が受講者のボリュームへコピーする）
dev/                            # 開発用：nb_convert（.py → .ipynb）、run_notebook_test（上げて上から流す）
docs/                           # admin-setup（管理者の準備）、data-contract（列の約束）、feature-status（GA/Preview）
  diagrams/                     # ノートブックの図の元（HTML）。dev/render_diagrams.sh で notebooks/images の PNG にする
tests/                          # pytest（データの仕込み、文書と走行IDの整合、Genie の定義、ノートブックの形式）
```

## テスト

- `python -m pytest -q`、`ruff check .`、`ruff format --check .`。pre-push フック（`git config core.hooksPath .githooks`）で強制。
- データや文書を変えたら、仕込みのテスト（`tests/test_synth.py`、`tests/test_docs.py`）を先に直す。
- 図は Mermaid ではなく画像で埋め込む（Databricks のノートブックの Markdown は Mermaid を描かない）。元の HTML を直して `dev/render_diagrams.sh`。
- ノートブックを変えたら、`python3 dev/run_notebook_test.py --profile <p> --upload -p catalog=<c> -p s3_base=<s3> 00_setup` のあと、変えた章を流して確かめる。

## ブランチ

- GitHub Flow。`main` に直接コミットしない。PR でマージする。
- コミットの末尾に `Co-authored-by: Isaac <no-reply@databricks.com>`。
