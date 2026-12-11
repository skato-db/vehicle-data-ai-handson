# Databricks notebook source
# MAGIC %md
# MAGIC # 付録 A1 外部の DB：コピーしないで読む（Federation）と、差分で取り込む（Lakeflow Connect）
# MAGIC
# MAGIC 01章の表の区分 A（Federation）と B（Lakeflow Connect：DB）のデモです。本編（02章〜）には不要なので、興味があれば実行してください。
# MAGIC
# MAGIC ## 前半：Lakehouse Federation（模擬の試験管理DB＝Lakebase）
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 外部の DB（ここではワークスペースの中の Lakebase Postgres を試験管理DBに見立てる）を、コピーせずに SQL で読む |
# MAGIC | 所要時間 | 約10分（前半 5分、後半は読むだけ 5分） |
# MAGIC | 前提 | setup.sh が Lakebase のプロジェクト `vehicle-handson` と UC の接続を作ってあること |
# MAGIC | 状態 | Lakehouse Federation（PostgreSQL）：GA／Lakebase Postgres：Public Preview |
# MAGIC
# MAGIC ```
# MAGIC Lakebase（Postgres）test_mgmt.vehicles / parts_master / ecu_software
# MAGIC     ▲ 毎回その場で読む（パスワードは UC シークレット。接続にだけ渡し、受講者には見せない）
# MAGIC UC の接続 vehicle_handson_lakebase ── 外部カタログ（作れる環境なら）／remote_query（作れない環境でも）
# MAGIC ```
# MAGIC
# MAGIC この付録で使う機能：
# MAGIC - **Lakebase Postgres**：Databricks が管理する PostgreSQL。アプリの業務データなどを置く、普通の DB として使えます（ここでは試験管理DB の代わり）
# MAGIC - **Lakehouse Federation**：外部の DB を、データをコピーせずに Databricks の SQL で直接読む仕組み
# MAGIC - **接続（connection）**：外部の DB の場所と認証情報を、Unity Catalog に登録したもの。使える人を権限で決めます
# MAGIC - **外部カタログ（foreign catalog）**：接続先の DB を、Unity Catalog のカタログとして見せる仕組み（`カタログ.スキーマ.表` で読める）
# MAGIC - **`remote_query`**：接続を使って、外部の DB に SQL をそのまま送る関数（外部カタログを作らなくても使える）
# MAGIC - **UC シークレット**：パスワードなどを Unity Catalog で管理する仕組み。値は見せずに、接続にだけ使わせられます
# MAGIC
# MAGIC 参考：Lakebase Postgres（[AWS](https://docs.databricks.com/aws/ja/oltp/projects/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/oltp/projects/)）、Lakehouse Federation（[AWS](https://docs.databricks.com/aws/ja/query-federation/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/query-federation/)）、PostgreSQL の Federation（[AWS](https://docs.databricks.com/aws/ja/query-federation/postgresql)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/query-federation/postgresql)）、remote_query（[AWS](https://docs.databricks.com/aws/ja/sql/language-manual/functions/remote_query)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/sql/language-manual/functions/remote_query)）、UC シークレット（[AWS](https://docs.databricks.com/aws/ja/security/secrets/unity-catalog-secrets)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/security/secrets/unity-catalog-secrets)）

# COMMAND ----------

# MAGIC %run ../_config

# COMMAND ----------

# setup.sh が作った UC の接続と外部カタログの名前（handson_env.json から）
CONN = ENV.get("federation_connection", "")
FCAT = ENV.get("federation_catalog", "")
assert CONN, "UC の接続がありません。setup.sh を --skip lakebase なしで実行してください。"
print("接続:", CONN, " 外部カタログ:", FCAT or "（なし。remote_query で読む）")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. 試験管理DB の車両の表を読む
# MAGIC 外部カタログがあれば `<外部カタログ>.test_mgmt.vehicles` のように普通の表として読めます。
# MAGIC 外部カタログを作る権限がない環境では、`remote_query` で同じ接続を使ってクエリを直接送ります。

# COMMAND ----------

def pg(sql):
    """試験管理DB に SQL を送る。外部カタログがあれば普通の表として、なければ remote_query で読む。"""
    if FCAT:
        return spark.sql(sql.replace("test_mgmt.", f"`{FCAT}`.test_mgmt."))
    q = sql.replace("\\", "\\\\").replace("'", "\\'")  # Spark SQL の文字列の中に入れるためのエスケープ
    return spark.sql(f"SELECT * FROM remote_query('{CONN}', database => 'databricks_postgres', query => '{q}')")


display(pg("SELECT vehicle_id, model_code, build_phase, tire_size, rdyn_m, updated_at FROM test_mgmt.vehicles ORDER BY vehicle_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. 取り込んだデータ（Gold）と、その場で読んだ DB を結合する
# MAGIC ソフトの版の履歴（DB）と、走行の指標（02章の Gold）を結合します。DB の側はコピーしていないので、DB を更新すれば次のクエリにすぐ反映されます。

# COMMAND ----------

# DB の「ソフトの版の履歴」をその場で読み、Gold の走行と結合する
sw = pg("SELECT vehicle_id, sw_version, applied_on, note FROM test_mgmt.ecu_software")
sw.createOrReplaceTempView("ecu_software_live")
trips = f"{CATALOG}.{SHARED}.gold_trip_summary"
display(spark.sql(f"""
SELECT t.vehicle_id, t.ecu_sw_version, s.applied_on, s.note,
       count(*) AS trips, sum(t.torque_limit_events) AS torque_limit_events, sum(t.slip_events) AS slip_events
FROM {trips} t JOIN ecu_software_live s
  ON s.vehicle_id = t.vehicle_id AND s.sw_version = t.ecu_sw_version
GROUP BY ALL ORDER BY t.vehicle_id, s.applied_on"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. 部品マスタ
# MAGIC 不具合報告 DR-2026-034（EVX03 のインバーター過熱）に出てくる「ポンプ用コネクタ」を探してみましょう。

# COMMAND ----------

display(pg("SELECT * FROM test_mgmt.parts_master WHERE part_name LIKE '%ポンプ%'"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## ポイント
# MAGIC - **向いている**：毎回最新を少しだけ読む（マスタ、台帳）。コピーしないので、鮮度の管理が要りません。
# MAGIC - **向いていない**：大量の履歴を何度も集計する。DB に負荷がかかるので、B（Lakeflow Connect）で取り込みます。
# MAGIC - 権限は UC で管理します（接続の `USE CONNECTION`、外部カタログの `SELECT`）。DB のパスワードは UC シークレットに入れ、接続にだけ使わせます。
# MAGIC

# COMMAND ----------

# MAGIC %md
# MAGIC ## 後半：Lakeflow Connect で DB の変更を差分（CDC）で取り込む
# MAGIC
# MAGIC 状態：PostgreSQL コネクタは **Public Preview**（利用の申請が要る）／SQL Server は GA。
# MAGIC
# MAGIC **Lakeflow Connect（DB のコネクタ）**：DB の変更ログを読み続け、変わった行だけを Delta の表に反映する、Databricks が管理する取り込みの仕組みです。
# MAGIC
# MAGIC 参考：Lakeflow Connect（[AWS](https://docs.databricks.com/aws/ja/ingestion/lakeflow-connect/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/lakeflow-connect/)）、PostgreSQL のコネクタ（[AWS](https://docs.databricks.com/aws/ja/ingestion/lakeflow-connect/postgresql)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/lakeflow-connect/postgresql)）、Lakebase の Lakehouse Sync（[AWS](https://docs.databricks.com/aws/ja/oltp/projects/lakehouse-sync)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/oltp/projects/lakehouse-sync)）
# MAGIC
# MAGIC > 既定では**作らずに手順とコードを見るだけ**です。DB のコネクタは、変更を拾い続ける「取り込みゲートウェイ」を
# MAGIC > クラシックのコンピュートで常時動かすため、費用がかかります。試すときは `RUN_LAKEFLOW_CONNECT = True` にし、終わったら最後のセルで片付けます。

# COMMAND ----------

RUN_LAKEFLOW_CONNECT = False  # True にすると、ゲートウェイと取り込みパイプラインを作る

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. しくみ
# MAGIC
# MAGIC ```
# MAGIC Postgres（論理レプリケーション）
# MAGIC   └─▶ 取り込みゲートウェイ（クラシックのコンピュート、常時）── 変更をステージングのボリュームへ
# MAGIC          └─▶ 取り込みパイプライン（サーバーレス、スケジュール）── ストリーミングテーブル（SCD1/2）
# MAGIC ```
# MAGIC
# MAGIC | 比べる点 | Federation（前半） | Lakeflow Connect（DB） |
# MAGIC |---|---|---|
# MAGIC | データのコピー | しない | する（Delta のストリーミングテーブル） |
# MAGIC | 鮮度 | 常に最新 | スケジュールの間隔 |
# MAGIC | DB への負荷 | クエリのたび | 変更ログを読むだけ |
# MAGIC | 履歴 | DB にあるものだけ | SCD タイプ2 で変更の履歴を残せる |
# MAGIC
# MAGIC 参考：Lakebase には、Postgres の変更を UC の Delta に流す「Lakehouse Sync」（Public Preview）もあります。Lakebase が発生元なら、こちらはゲートウェイが要りません。

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. 準備（DB 側）
# MAGIC PostgreSQL のコネクタは、論理レプリケーションのスロットとパブリケーションを使います。DB の管理者が次を行います。
# MAGIC
# MAGIC ```sql
# MAGIC -- レプリケーションの権限を持つユーザー
# MAGIC CREATE ROLE lfc_user WITH LOGIN REPLICATION PASSWORD '...';
# MAGIC GRANT USAGE ON SCHEMA test_mgmt TO lfc_user;
# MAGIC GRANT SELECT ON ALL TABLES IN SCHEMA test_mgmt TO lfc_user;
# MAGIC -- 取り込む表のパブリケーション
# MAGIC CREATE PUBLICATION lfc_pub FOR TABLE test_mgmt.vehicles, test_mgmt.ecu_software;
# MAGIC ```

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. ゲートウェイと取り込みパイプラインを作る（Python SDK）

# COMMAND ----------

from databricks.sdk import WorkspaceClient
from databricks.sdk.service import pipelines as P

w = WorkspaceClient()
# 受講者ごとに名前を分ける（同じワークスペースで何人が試しても衝突しない）
GATEWAY = f"vehicle-handson-lfc-gateway-{USER_KEY}"
PIPELINE = f"vehicle-handson-lfc-{USER_KEY}"
CONN = ENV.get("lfc_connection", ENV.get("federation_connection", ""))  # レプリケーション権限のある接続を使う

if RUN_LAKEFLOW_CONNECT:
    # 1) 取り込みゲートウェイ：DB の変更を拾い続け、ステージングのボリュームに置く（クラシックのコンピュートで常時動く）
    gw = w.pipelines.create(
        name=GATEWAY,
        gateway_definition=P.IngestionGatewayPipelineDefinition(
            connection_name=CONN,
            gateway_storage_catalog=CATALOG,
            gateway_storage_schema=MY_SCHEMA,
            gateway_storage_name=GATEWAY,
        ),
    )
    # 2) 取り込みパイプライン：ステージングから Delta の表へ反映する（サーバーレス）
    ing = w.pipelines.create(
        name=PIPELINE,
        catalog=CATALOG,
        schema=MY_SCHEMA,
        serverless=True,
        ingestion_definition=P.IngestionPipelineDefinition(
            ingestion_gateway_id=gw.pipeline_id,
            objects=[
                P.IngestionConfig(table=P.TableSpec(
                    source_catalog="databricks_postgres", source_schema="test_mgmt", source_table=t,
                    destination_catalog=CATALOG, destination_schema=MY_SCHEMA, destination_table=f"lfc_{t}"))
                for t in ("vehicles", "ecu_software")
            ],
        ),
    )
    w.pipelines.start_update(ing.pipeline_id)
    print("作った:", gw.pipeline_id, ing.pipeline_id)
else:
    print("RUN_LAKEFLOW_CONNECT=False のため作りません（コードだけ確認してください）")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. 片付け（作ったときだけ）

# COMMAND ----------

if RUN_LAKEFLOW_CONNECT:
    for p in w.pipelines.list_pipelines(filter=f"name LIKE 'vehicle-handson-lfc%{USER_KEY}'"):
        w.pipelines.delete(p.pipeline_id)
        print("消した:", p.name)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 次に見るもの
# MAGIC - 本編に戻る：**02章**（Auto Loader）
# MAGIC - ほかの付録：`A2_zerobus`（発生元から送る）、`A3_python_data_source`（独自の API を読む）
