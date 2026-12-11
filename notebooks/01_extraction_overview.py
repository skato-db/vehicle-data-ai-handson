# Databricks notebook source
# MAGIC %md
# MAGIC # 01 データ抽出の方式の整理（MECE）
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 「どのデータを、どの方式で Databricks に入れる（または入れずに読む）か」を、2つの軸で漏れなく重なりなく整理する |
# MAGIC | 所要時間 | 約15分（読むだけ。各方式のデモは付録 `appendix/`） |
# MAGIC | 前提 | 00章を実行済み |
# MAGIC
# MAGIC ## 2つの軸
# MAGIC - **データを動かすか**：コピーしない（その場で読む）／取り込む
# MAGIC - **誰が動かすか**：Databricks が取りに行く／発生元から送る
# MAGIC
# MAGIC 分類は公式の「データの取り込みの概要（Lakeflow Connect）」に沿っています。
# MAGIC 参考：データの取り込みの概要（[AWS](https://docs.databricks.com/aws/ja/ingestion/overview)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/overview)）

# COMMAND ----------

# MAGIC %md
# MAGIC ## 方式の一覧
# MAGIC
# MAGIC | 区分 | 方式（何をするものか） | 向いているデータの例 | 状態（2026-12-11 時点） | デモ | 参考ドキュメント |
# MAGIC |---|---|---|---|---|---|
# MAGIC | **A. コピーしない・その場で読む** | Lakehouse Federation：外部の DB を、コピーせずに Databricks の SQL で直接読む仕組み | 試験管理DB、部品マスタの RDB。毎回最新を少し読む | GA（PostgreSQL） | 付録 A1 | [AWS](https://docs.databricks.com/aws/ja/query-federation/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/query-federation/) |
# MAGIC |  | OpenSharing（旧 Delta Sharing）：表やファイルを、コピーを渡さずに他の組織へ共有する仕組み | 他部門や取引先とのデータのやり取り | GA（Global Distribution は Beta） | 説明のみ | [AWS](https://docs.databricks.com/aws/ja/data-sharing/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/data-sharing/) |
# MAGIC |  | MCP（Model Context Protocol）：AI エージェントが外部のサービス（GitHub など）を、必要なときだけ呼び出す共通の約束ごと | GitHub、Slack、Google Drive、社内の SaaS | Unity Gateway は GA。Genie Agent の MCP コネクタは各コネクタの表記による（Glean は Beta） | 07章 | [AWS](https://docs.databricks.com/aws/ja/agents/mcp-tools/built-in-mcp-services)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/agents/mcp-tools/built-in-mcp-services) |
# MAGIC | **B. 取りに行く：マネージド** | Lakeflow Connect（DB）：業務 DB の変更（CDC＝変更データの取り込み）を、Databricks が管理するコネクタで差分だけ取り込む | 業務DBの変更を差分で取り込む | SQL Server：GA、PostgreSQL・MySQL：Public Preview、Oracle：Beta | 付録 A1（読むだけ） | [AWS](https://docs.databricks.com/aws/ja/ingestion/lakeflow-connect/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/lakeflow-connect/) |
# MAGIC |  | Lakeflow Connect（SaaS）：Salesforce などの業務アプリのデータを、用意されたコネクタで取り込む | Salesforce、Jira、Workday など | Salesforce・Workday・ServiceNow：GA、Jira：Beta（コネクタごとに違う） | 説明のみ | [AWS](https://docs.databricks.com/aws/ja/ingestion/lakeflow-connect/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/lakeflow-connect/) |
# MAGIC |  | Lakeflow Connect（ファイル）：SharePoint などに置かれた文書を取り込む | SharePoint、Google Drive、SFTP | GA（ページに Preview の表記なし） | 説明のみ | [AWS](https://docs.databricks.com/aws/ja/ingestion/lakeflow-connect/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/lakeflow-connect/) |
# MAGIC |  | Lakeflow Connect（ストリーミング）：Kafka などのメッセージを流れてくるそばから取り込む | Kafka、RabbitMQ | Kafka・RabbitMQ：Beta。Kinesis は構造化ストリーミング／SDP で読む | 説明のみ | [AWS](https://docs.databricks.com/aws/ja/ingestion/lakeflow-connect/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/lakeflow-connect/) |
# MAGIC | **C. 取りに行く：コード** | Auto Loader：クラウドストレージのフォルダに届いた新しいファイルだけを、自動で見つけて取り込む仕組み。`read_files` は同じことを SQL の1文で行う関数 | S3 に毎日置かれる CSV、PDF、MDF4 | GA（FILE 型での取り込みは Beta） | **本編 02・03章** | [AWS](https://docs.databricks.com/aws/ja/ingestion/cloud-object-storage/auto-loader/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/cloud-object-storage/auto-loader/) |
# MAGIC |  | Python Data Source：独自の API や機器を、`spark.read.format("名前")` で読めるようにする自作のコネクタ | 独自の API や機器 | GA | 付録 A3 | [AWS](https://docs.databricks.com/aws/ja/pyspark/datasources)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/pyspark/datasources) |
# MAGIC | **D. 発生元から送る** | Zerobus Ingest：車両や計測 PC から、Delta の表へ直接レコードを送り込むサーバーレスの受け口（Kafka などの中継が要らない） | 試験車や台上の計測 PC から、走りながらテレメトリを送る | GA（C++・C# の SDK は Beta） | 付録 A2 | [AWS](https://docs.databricks.com/aws/ja/ingestion/zerobus-overview)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/zerobus-overview) |
# MAGIC |  | ファイルのアップロード：画面からボリュームや表へ、手元のファイルを置く | 手元の Excel や単発の CSV | GA | 説明のみ | [AWS](https://docs.databricks.com/aws/ja/ingestion/file-upload/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/file-upload/) |
# MAGIC
# MAGIC 状態は公式ドキュメントの各ページの表記で確かめました（一覧と根拠の URL はリポジトリの `docs/feature-status.md`）。
# MAGIC Preview・Beta の機能は、ワークスペースの **Previews** ページで有効にする必要がある場合があります。

# COMMAND ----------

# MAGIC %md
# MAGIC ## 選び方の目安
# MAGIC
# MAGIC ```
# MAGIC データは毎回最新を少しだけ見ればよい？ ──はい──▶ A（Federation／MCP）。コピーしないのでデータは常に最新
# MAGIC        │いいえ（履歴をためたい、重い集計をしたい）
# MAGIC        ▼
# MAGIC 発生元から送れる（車両・台上の計測 PC にコードを置ける）？ ──はい──▶ D（Zerobus）。中継のサーバーが要らない
# MAGIC        │いいえ
# MAGIC        ▼
# MAGIC マネージドのコネクタがある（DB、SaaS、SharePoint）？ ──はい──▶ B（Lakeflow Connect）。差分取り込みやスキーマ変化への対応を任せられる
# MAGIC        │いいえ
# MAGIC        ▼
# MAGIC C（Auto Loader／Python Data Source）。S3 のファイルや独自の API
# MAGIC ```
# MAGIC
# MAGIC このハンズオンの題材に当てはめると：
# MAGIC
# MAGIC | データ | 方式 | 章 |
# MAGIC |---|---|---|
# MAGIC | 毎日 S3 に届く走行サマリーの CSV、仕様書の PDF | C：Auto Loader | 02・03 |
# MAGIC | 試験管理DB（車両・部品・ソフトの版） | A：Federation（必要なら B：Lakeflow Connect で差分をためる） | 付録 A1 |
# MAGIC | 走行中のテレメトリ | D：Zerobus | 付録 A2 |
# MAGIC | GitHub のリポジトリ（ソフトの変更履歴など） | A：MCP（Genie Agent から使うときだけ読む） | 07章 |
# MAGIC | 台上試験機の独自 API | C：Python Data Source | 付録 A3 |
# MAGIC | MDF4 の走行ログ | C：Auto Loader＋SDP（mdf4-lakeflow） | 05（後日） |

# COMMAND ----------

# MAGIC %md
# MAGIC ## 次に見るもの
# MAGIC - 興味のある方式のデモ（付録 A1 〜 付録 A3）。どれも5分ほどで、順番は自由です。
# MAGIC - **02章**：S3 の CSV を Auto Loader で取り込む（区分 C）
