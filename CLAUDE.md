# vehicle-data-ai-handson — 開発ルール

## 原則

1. **受講者が上から実行すれば通る**ノートブック。日本語。各章の頭に目的と所要時間、終わりに「次に見るもの」。
2. **新しいワークスペースへ冪等に再現**：`scripts/setup.sh --profile <p> --catalog <c>` だけで全部が揃う。手作業の構築はしない。
3. **名前に社名・顧客名を入れない**（リポジトリ、スキーマ、App、ジョブ、データ、文書）。題材は架空の EV-X。
4. **シークレットは UC シークレット**（`<catalog>.<schema>.<name>`）。値は表示・ログ・コミットしない。
5. 既存の無関係なリソース（既存のカタログの権限など）を変えない。

## 構成

```
databricks.yml / resources/     # バンドル：ジョブ（ファイル到着）、ダッシュボード
notebooks/                      # 受講者のノートブック（Databricks の .py 形式）。_config が共通の設定
  handson_env.json              # setup.sh が作る（コミットしない）
src/vehicle_handson/            # 合成データ（synth.py）と仕様書（docs.py）の生成
src/dashboards/                 # AI/BI ダッシュボードの JSON
data/seed, data/docs            # 生成したデータ（コミットする。setup はこれを置くだけ）
scripts/setup.sh, teardown.sh   # 冪等な準備と片付け（Python は標準ライブラリだけ、CLI を呼ぶ）
scripts/lib/                    # dbx（CLI ラッパー）、s3_location、genie_agent
docs/                           # data-contract（列の約束）、feature-status（GA/Preview）
tests/                          # pytest（データの仕込み、文書と走行IDの整合、Genie の定義）
```

## テスト

- `python -m pytest -q`、`ruff check .`、`ruff format --check .`。pre-push フック（`git config core.hooksPath .githooks`）で強制。
- データや文書を変えたら、仕込みのテスト（`tests/test_synth.py`、`tests/test_docs.py`）を先に直す。
- ノートブックを変えたら、`python3 scripts/run_notebook_test.py --profile <p> <ノートブック>` で上から流して確かめる。

## ブランチ

- GitHub Flow。`main` に直接コミットしない。PR でマージする。
- コミットの末尾に `Co-authored-by: Isaac <no-reply@databricks.com>`。
