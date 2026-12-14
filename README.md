# vehicle-data-ai-handson

車両の試験データ（走行サマリーの CSV、仕様書の PDF、MDF4 の計測ファイル）を、Databricks で取り込み・加工し、AI でアプリとエージェントにするハンズオン教材。
題材は架空の試験車 **EV-X**（車両ID `EVX01`〜`EVX03`、機種コード `EVX-*`）。データと文書はすべて合成。

## 章

| 章 | ノートブック | 内容 | 時間 |
|---|---|---|---|
| 00 | `00_setup` | 設定を入れ、自分のスキーマ・ボリュームを作り、データを置いて眺める | 15分 |
| 01 | `01_extraction_overview` | データ抽出の方式の整理（MECE）と選び方（読むだけ） | 15分 |
| 02 | `02_autoloader_medallion` | S3 の CSV を Auto Loader で増分取り込み → Bronze/Silver/Gold、1日の電力量と電費 | 30分 |
| 03 | `03_spec_docs_ai` | 仕様書の PDF を `ai_parse_document` でテキストにし、`ai_query` で日本語に要約 | 15分 |
| 04 | `04_jobs_schedule` | 02と03を Lakeflow Jobs でつなぎ、毎朝 6:00 に自動で流す（スケジュール） | 15分 |
| 05 | `05_mdf4_impulse` | MDF4（物理値）を impulse の `mdf_signals` で並列に読み、SQL で走行ごとの指標にして、CSV の値と比べる（impulse は Experimental） | 25分 |
| 06 | `06_app_builder` | Genie App Builder で振り返りアプリ（Beta。使えない環境は AI/BI ダッシュボード） | 25分 |
| 07 | `07_genie_agent` | Genie Agent（表・仕様書のボリューム・GitHub の MCP）を API で呼び、アプリにつなぐ | 30分 |
| 08 | `08_rag_next` | RAG エージェント（別の教材への案内） | 5分 |
| 99 | `99_cleanup` | 自分で作ったものを片付ける | 3分 |

付録（任意。01章の表の各方式）：

| ノートブック | 内容 | 時間 |
|---|---|---|
| `appendix/A1_federation_lakeflow_connect` | Lakehouse Federation（外部の DB をコピーせずに読む）と Lakeflow Connect（CDC）の説明と要のコード（読むだけ） | 10分 |
| `appendix/A2_zerobus` | Zerobus Ingest で走行テレメトリを直接送る仕組みと、Python SDK の要のコード（読むだけ） | 5分 |
| `appendix/A3_python_data_source` | Python Data Source で独自の API（架空の台上試験機）を読む | 5分 |
| `appendix/A4_sdp_pipeline` | 02章の Bronze → Silver → Gold を、1つの Lakeflow Spark Declarative Pipelines のパイプラインにして動かす（ソースは `appendix/sdp/trip_pipeline.sql`。画面の「ジョブとパイプライン」で確かめられる） | 15分 |

各機能の GA/Preview 状況は [docs/feature-status.md](docs/feature-status.md)、CSV の列と走行IDの決まりは [docs/data-contract.md](docs/data-contract.md) にまとめた。

## 進め方（受講者）

1. ワークスペースの自分のホームで **作成** → **Git フォルダ** を押し、このリポジトリをクローンする。
2. `notebooks/00_setup` を開き、サーバーレスのコンピュート（環境バージョン 4 以上）で上から実行する。
   入力欄に、管理者から聞いた **カタログ** と **S3 のパス** を入れる。設定は自分のホームの `.vehicle_handson/config.json` に保存され、以降の章は自動で読む。
3. 01 から順に、各章を上から実行する。
4. 終わったら `notebooks/99_cleanup` で、自分が作ったもの（スキーマ、ボリューム、S3 のファイル、ジョブ、Genie Agent、ダッシュボード）を消す。

受講者ごとに作るもの：

| もの | 名前 |
|---|---|
| スキーマ | `<カタログ>.vehicle_handson_<メールの@より前>`（接頭辞は 00_setup で変えられる） |
| 外部ボリューム `landing` | `<S3 のパス>/<カタログ>/<自分のスキーマ名>/`（CSV と PDF が「届く」場所） |
| マネージドボリューム `work`・`spec_docs` | 元データの控え／Genie Agent が読む PDF |
| ジョブ（04章） | `vehicle-handson-<自分のスキーマ名>`（毎朝 6:00 のスケジュール。04章の最後で止める） |
| ダッシュボード（06章）・Genie Agent（07章） | 名前の末尾に `（<自分のスキーマ名>）` |

どれも名前で探して「なければ作る、あれば更新する」ので、何度実行しても1つだけです。スキーマ名を変えて実行すると、スキーマごとに別のものができます。

## 準備（管理者）

受講者全員で共有するもの（カタログ、S3 の外部ロケーション、任意で MCP の接続）を一度だけ用意し、権限を付ける。
手順は [docs/admin-setup.md](docs/admin-setup.md)。受講者に伝えるのは、カタログの名前と S3 のパスの2つ。

ノートブックは `.ipynb`（サーバーレスの環境バージョン 4 を記録してある）。`.py` で取り込むと環境バージョン 1 になり、03章の `ai_parse_document` が動かないため。

## 開発

```bash
uv venv && uv pip install -e '.[dev,docs]'
python -m pytest -q && ruff check . && ruff format --check .
python -m vehicle_handson.cli data --out data/seed   # CSV を作り直す（seed 固定）
python -m vehicle_handson.cli docs --out data/docs   # 仕様書の HTML と PDF を作り直す（plutoprint）
python -m vehicle_handson.cli mdf4 --out data/seed/mdf4   # 05章の MDF4 を作り直す（asammdf）
dev/render_diagrams.sh                                       # docs/diagrams の図（HTML）を PNG にする
python3 dev/nb_convert.py notebooks/<名前>.py                 # 下書きの .py を .ipynb（環境バージョン 4）にする
python3 dev/run_notebook_test.py --profile <p> --upload -p catalog=<c> -p s3_base=s3://<bucket>/<prefix> 00_setup
python3 dev/run_notebook_test.py --profile <p> 02_autoloader_medallion 03_spec_docs_ai   # 上から流して確かめる
```

ルールは [CLAUDE.md](CLAUDE.md)。
