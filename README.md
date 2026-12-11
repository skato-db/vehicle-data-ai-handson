# vehicle-data-ai-handson

車両の試験データ（走行サマリーの CSV、仕様書の PDF。MDF4 は後日）を、Databricks で取り込み・加工し、AI でアプリとエージェントにするハンズオン教材。
題材は架空の試験車 **EV-X**（車両ID `EVX01`〜`EVX03`、機種コード `EVX-*`）。データと文書はすべて合成。

## 章

| 章 | ノートブック | 内容 | 時間 |
|---|---|---|---|
| 00 | `00_setup` | 自分のスキーマ、データの全体像 | 10分 |
| 01 | `01_extraction_overview` | データ抽出の方式の整理（MECE）と選び方（読むだけ） | 15分 |
| 02 | `02_autoloader_medallion` | S3 の CSV を Auto Loader で増分取り込み → Bronze/Silver/Gold、1日の電力量と電費 | 30分 |
| 03 | `03_spec_docs_ai` | 仕様書の PDF を `ai_parse_document` → `ai_query` で日本語の要約・要点 | 25分 |
| 04 | `04_jobs_file_arrival` | 02と03を Lakeflow Jobs でつなぎ、ファイル到着トリガーで自動実行 | 15分 |
| 05 | （後日） | MDF4（物理値）を impulse の `mdf_signals` で並列に読み、Gold（走行ごとの指標）にする。バスロギング＋DBC は付録で `mdf4-lakeflow`（別に開発中）を使う予定 | 30分 |
| 06 | `06_app_builder` | Genie App Builder で振り返りアプリ（Beta。使えない環境は AI/BI ダッシュボード） | 25分 |
| 07 | `07_genie_agent` | Genie Agent（表・仕様書のボリューム・GitHub の MCP）を API で呼び、アプリにつなぐ | 30分 |
| 08 | `08_rag_next` | RAG エージェント（`skato-db/databricks-rag-handson` への案内） | 5分 |

付録（任意。01章の表の各方式のデモ）：

| ノートブック | 内容 | 時間 |
|---|---|---|
| `appendix/A1_federation_lakeflow_connect` | Lakehouse Federation で Lakebase（模擬の試験管理DB）をコピーせずに読む。Lakeflow Connect（CDC）は手順とコード | 10分 |
| `appendix/A2_zerobus` | Zerobus Ingest の Python SDK で走行テレメトリを送る | 5分 |
| `appendix/A3_python_data_source` | Python Data Source で独自の API（架空の台上試験機）を読む | 5分 |

各機能の GA/Preview 状況は [docs/feature-status.md](docs/feature-status.md)、CSV の列と走行IDの決まりは [docs/data-contract.md](docs/data-contract.md) にまとめた。

## 準備（講師）

必要なもの：Databricks CLI（1.22 以上）、Python 3.10 以上、`psql`（Lakebase の初期データを入れる）、S3 を使うなら AWS CLI。

```bash
# 例：S3 を使う（外部ロケーションを作る権限があるワークスペース）
aws sso login --sso-session <セッション>
scripts/setup.sh --profile <p> --catalog <c> --storage s3 --aws-profile <aws のプロファイル> \
  --users a@example.com,b@example.com

# 例：S3 の代わりに UC ボリュームを使う（外部ロケーションを作れないワークスペース）
scripts/setup.sh --profile <p> --catalog <c> --storage volume
```

主な引数（`scripts/setup.sh --help`）：

| 引数 | 既定 | 意味 |
|---|---|---|
| `--shared-schema` | `shared` | 共有スキーマ（ダミーデータ、共有の Gold、Genie Agent が見る表） |
| `--user-schema-prefix` | （空） | 受講者のスキーマは `<c>.<接頭辞><メールの@より前>` |
| `--users` | 自分 | 受講者（カンマ区切り）。スキーマとノートブックのコピーを作る |
| `--storage` | `volume` | `s3`：S3＋外部ロケーション／`volume`：UC ボリュームで代える |
| `--learner-group` | `account users` | UC と Genie Agent を共有するグループ |
| `--grant-catalog` | なし | 既存のカタログにも `USE CATALOG` を付ける（既定は、setup が作ったカタログだけ） |
| `--env-version` | `4` | 受講者のノートブックのサーバーレスの環境のバージョン（.ipynb にして取り込み、版を決めておく。1 のままだと VARIANT や UC シークレットが使えない） |
| `--skip` | なし | 指定した処理（`lakebase,zerobus,genie,job,notebooks,mcp` から選択）を飛ばす |

setup.sh は何度流しても同じ状態になる（「探して、なければ作る、あれば更新」）。作るもの：

- カタログ（なければ）、共有スキーマ、受講者のスキーマ、ボリューム（`raw`、`spec_docs`、`work`、`landing`）
- ダミーデータ（`data/` の CSV と PDF）
- S3 バケット・IAM ロール・ストレージ資格情報・外部ロケーション（`--storage s3`）
- Lakebase のプロジェクト `vehicle-handson`（模擬の試験管理DB）と UC の接続（パスワードは UC シークレット）
- Zerobus の宛先の表と送信用のサービスプリンシパル（OAuth シークレットは UC シークレット）
- バンドル：ジョブ `vehicle-handson-daily`（ファイル到着トリガー）、ダッシュボード `EV-X 走行の振り返り`
- Genie Agent `EV-X 試験データ アシスタント`（API。バンドルの `genie_agents` は CLI 1.29 以上が要るため）
- 受講者のホームに、ノートブックのコピー `/Users/<user>/vehicle-data-ai-handson`

記録は `.setup-report.json`（コミットしない）。

注意：
- `--storage s3` には、メタストアの CREATE STORAGE CREDENTIAL・CREATE EXTERNAL LOCATION・CREATE CATALOG が要る（FEVM のワークスペースなら、FEVM の「metastore permission」の `external_data_source` で一時的に付けられる）。IAM ロールの信頼ポリシーの反映に数分かかることがあり、setup.sh は最大約7分待つ。
- 外部ロケーションでファイルイベントを有効にしていないと、ジョブの画面にトリガーの注意が出る。ファイルの数が少ないうちは、フォルダの一覧を見る方法で問題なく動く。

## 受講者

`/Users/<自分>/vehicle-data-ai-handson/` を開き、`00_setup` から順に上から実行する（サーバーレス）。

## 片付け

```bash
scripts/teardown.sh --profile <p> --catalog <c> --shared-schema <s> --user-schema-prefix <接頭辞>        # 一覧を出すだけ
scripts/teardown.sh --profile <p> --catalog <c> --shared-schema <s> --user-schema-prefix <接頭辞> --yes  # 消す
#   S3・IAM・外部ロケーションも消すときは --with-s3 --aws-profile <aws のプロファイル>
```

## 開発

```bash
uv venv && uv pip install -e '.[dev,docs]'
python -m pytest -q && ruff check . && ruff format --check .
python -m vehicle_handson.cli data --out data/seed   # CSV を作り直す（seed 固定）
python -m vehicle_handson.cli docs --out data/docs   # 仕様書の HTML と PDF を作り直す（plutoprint）
python3 scripts/run_notebook_test.py --profile <p> 00_setup 02_autoloader_medallion   # ノートブックを上から流して確かめる
```

ルールは [CLAUDE.md](CLAUDE.md)。
