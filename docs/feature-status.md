# 使う機能の状態（GA / Preview / Beta）

2026-12-11 に、公式ドキュメント（docs.databricks.com、AWS）の各ページの冒頭の表記で確かめた。
ページの冒頭に Preview・Beta の表記がないものを GA とした。ハンズオンの前に、もう一度確かめる。

| 機能 | 状態 | 使う章 | 根拠 |
|---|---|---|---|
| Auto Loader（`cloudFiles`）、`read_files` | GA（FILE 型で取り込む機能は Beta） | 02・03 | https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/ |
| `ai_parse_document` | GA（出力の版 2.0） | 03 | https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_parse_document |
| `ai_query`（`responseFormat`） | GA | 03 | https://docs.databricks.com/aws/en/sql/language-manual/functions/ai_query |
| Lakeflow Jobs のスケジュール | GA | 04 | https://docs.databricks.com/aws/en/jobs/scheduled |
| Lakeflow Jobs のファイル到着トリガー | GA | 04（ポイントで紹介） | https://docs.databricks.com/aws/en/jobs/file-arrival-triggers |
| Genie App Builder・App Spaces | **Beta**（Previews の「Governed agentic app-building」）。東京は対象リージョン。Beta の間は無料 | 06 | https://docs.databricks.com/aws/en/dev-tools/databricks-apps/genie-app-builder |
| Genie Agents（旧 Genie Spaces） | GA（サブエージェントは Beta） | 07 | https://docs.databricks.com/aws/en/genie-agents/ |
| Genie Agent のボリュームのファイルの分析 | GA。**東京は、アカウントの管理者が cross-Geo processing を有効にする必要がある**。マネージドボリュームだけ | 07 | https://docs.databricks.com/aws/en/genie-agents/volumes |
| Genie Agent の MCP コネクタ | ページに表記なし（Glean コネクタは Beta）。Agent mode だけ。サービスプリンシパル（SP）からは使えない | 07 | https://docs.databricks.com/aws/en/genie-agents/external-tools |
| Agent mode の API（`/genie/agents/{id}/responses`） | GA（`execution_mode` は Beta） | 07 | https://docs.databricks.com/api/genie/v1/agent-mode-create-response |
| Genie Agents API（`/api/2.0/genie/agents`、definition 形式） | GA | 07 | https://docs.databricks.com/aws/en/genie-agents/manage-using-api |
| Genie Agent の MCP エンドポイント（外の MCP クライアントから呼ぶ） | Public Preview | （参考） | https://docs.databricks.com/aws/en/agents/mcp-tools/genie-agent |
| Unity Gateway | GA（`system.ai.dbsql`・`sandbox`・`web_search` は Beta） | 07 | https://docs.databricks.com/aws/en/agents/mcp-tools/built-in-mcp-services |
| Lakehouse Federation（PostgreSQL）、`remote_query` | GA | 付録 A1 | https://docs.databricks.com/aws/en/query-federation/postgresql |
| Lakebase Postgres（プロジェクト） | Public Preview | 付録 A1（説明） | https://docs.databricks.com/aws/en/oltp/projects/ |
| Lakebase の Lakehouse Sync（Postgres → Delta の CDC） | Public Preview | 付録 A1（説明） | https://docs.databricks.com/aws/en/oltp/projects/lakehouse-sync |
| Lakeflow Connect：SQL Server | GA | 付録 A1（説明） | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/sql-server-overview |
| Lakeflow Connect：PostgreSQL・MySQL | **Public Preview**（申請が要る） | 付録 A1 | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/postgresql |
| Lakeflow Connect：Oracle | Beta | 01（表） | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/oracle-integrated-overview |
| Lakeflow Connect：Salesforce・Workday・ServiceNow | GA | 01（表） | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/saas-overview |
| Lakeflow Connect：Jira | Beta | 01（表） | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/jira |
| Lakeflow Connect：SharePoint・Google Drive・SFTP | GA（表記なし） | 01（表） | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/file-connectors-overview |
| Lakeflow Connect：Kafka・RabbitMQ | Beta | 01（表） | https://docs.databricks.com/aws/en/ingestion/lakeflow-connect/streaming-overview |
| Python Data Source | GA | 付録 A3 | https://docs.databricks.com/aws/en/pyspark/datasources |
| impulse の MDF4 のデータソース（`mdf_signals` など） | **Experimental**（Databricks Labs のオープンソース。正式なサポートの対象外。v0.13.0 のリリースには入っておらず、GitHub の main のコミットを固定して入れる） | 05 | https://databrickslabs.github.io/impulse/docs/data_sources/mdf4 |
| Zerobus Ingest | GA（C++・C# の SDK は Beta） | 付録 A2 | https://docs.databricks.com/aws/en/ingestion/zerobus-overview |
| OpenSharing（旧 Delta Sharing） | GA（Global Distribution は Beta） | 01（表） | https://docs.databricks.com/aws/en/data-sharing/ |
| ファイルのアップロード（UI、ボリューム） | GA（FILE 型は Beta） | 01（表） | https://docs.databricks.com/aws/en/ingestion/file-upload/ |
| UC シークレット（`databricks secrets-uc`） | ページに表記なし。ワークスペースによっては SQL の `GRANT ... ON SECRET` が使えず、REST の権限 API で付ける | 付録 A1・A2（説明） | https://docs.databricks.com/aws/en/security/secrets/unity-catalog-secrets |
