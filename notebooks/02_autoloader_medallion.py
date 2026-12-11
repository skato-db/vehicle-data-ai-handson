# Databricks notebook source
# MAGIC %md
# MAGIC # 02 S3 に毎日届く走行サマリーを Auto Loader で増分取り込みし、1日の電力量と電費を出す
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | Auto Loader で「新しく届いたファイルだけ」を取り込み、Bronze → Silver → Gold で1日の電力量と電費を出す |
# MAGIC | 所要時間 | 約30分 |
# MAGIC | 前提 | 00章を実行済み（自分の取り込み元フォルダに CSV がある） |
# MAGIC
# MAGIC いまの運用（例）：BEV の走行 CSV を S3 に上げ、Lambda で集計して HTML のダッシュボードで1日単位の電力量を見る。
# MAGIC ここでは同じことを、Lambda もローカル PC もなしに、Databricks の中だけで行います。
# MAGIC
# MAGIC この章で使う機能：
# MAGIC - **Auto Loader**：クラウドストレージ（S3 など）のフォルダに届いた**新しいファイルだけ**を見つけて取り込む仕組み。どこまで取り込んだかを覚えておくので、同じファイルを二度読みません
# MAGIC - **メダリオンアーキテクチャ**：データを Bronze（届いたまま）→ Silver（型をそろえ、重複を除いたもの）→ Gold（分析に使う指標）の3段に分けて作る考え方
# MAGIC - **`read_files`**：ファイルを SQL の1文で表として読む関数
# MAGIC
# MAGIC 参考：Auto Loader（[AWS](https://docs.databricks.com/aws/ja/ingestion/cloud-object-storage/auto-loader/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/cloud-object-storage/auto-loader/)）、メダリオンアーキテクチャ（[AWS](https://docs.databricks.com/aws/ja/lakehouse/medallion)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/lakehouse/medallion)）、read_files（[AWS](https://docs.databricks.com/aws/ja/sql/language-manual/functions/read_files)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/sql/language-manual/functions/read_files)）
# MAGIC
# MAGIC ```
# MAGIC S3（またはボリューム）  ── Auto Loader ──▶ bronze_trip_summary（届いたままの行＋ファイル名・取り込み時刻）
# MAGIC                                            ▶ silver_trip_summary（型をそろえ、走行IDで重複を除く）
# MAGIC                                            ▶ gold_trip_summary（台帳と結合、仕込みを見つけるフラグ）
# MAGIC                                            ▶ gold_daily_energy（1日×車両の電力量と電費）
# MAGIC ```

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

from pyspark.sql import functions as F

# チェックポイント：Auto Loader が「どのファイルまで取り込んだか」を記録する場所（自分の work ボリューム）
CHECKPOINT = f"{WORK}/_checkpoints/bronze_trip_summary"
# スキーマの保存先：最初に読んだ CSV の列の形を覚えておく場所
SCHEMA_LOC = f"{WORK}/_schemas/bronze_trip_summary"
print("取り込み元:", SOURCE_PATH)
print("チェックポイント:", CHECKPOINT)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Bronze：Auto Loader で取り込む
# MAGIC
# MAGIC - `cloudFiles` が Auto Loader です。どのファイルを取り込んだかを**チェックポイント**に覚えるので、次に動かすと新しいファイルだけを読みます。
# MAGIC - `trigger(availableNow=True)` は「今あるものを全部取り込んだら止まる」動かし方です。毎日のバッチにも、ジョブ（04章）にも使えます。
# MAGIC - 列の型はいったん文字列で受け、Silver でそろえます（届くデータの形が変わっても Bronze は壊れない）。
# MAGIC
# MAGIC 参考：Auto Loader のオプション（[AWS](https://docs.databricks.com/aws/ja/ingestion/cloud-object-storage/auto-loader/options)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/cloud-object-storage/auto-loader/options)）、チェックポイントと増分の取り込み（[AWS](https://docs.databricks.com/aws/ja/ingestion/cloud-object-storage/auto-loader/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/cloud-object-storage/auto-loader/)）

# COMMAND ----------

BRONZE = f"{CATALOG}.{MY_SCHEMA}.bronze_trip_summary"


def ingest_bronze():
    """取り込み元の新しい CSV だけを Bronze に追加し、追加した行数を返す。"""
    before = spark.table(BRONZE).count() if spark.catalog.tableExists(BRONZE) else 0
    q = (
        spark.readStream.format("cloudFiles")  # cloudFiles＝Auto Loader
        .option("cloudFiles.format", "csv")  # 読むファイルの形式
        .option("header", True)  # 1行目は列名
        .option("cloudFiles.schemaLocation", SCHEMA_LOC)  # 列の形を覚えておく場所
        .option("cloudFiles.inferColumnTypes", False)  # 型は推定せず、すべて文字列で受ける
        .option("pathGlobFilter", "trip_summary_*.csv")  # 走行サマリーのファイルだけを対象にする
        .load(SOURCE_PATH)
        .select(
            "*",
            # どのファイルから来た行かを残す（後で重複を除く・調べるときに使う）
            F.col("_metadata.file_name").alias("_file_name"),
            F.col("_metadata.file_modification_time").alias("_file_mtime"),
            F.current_timestamp().alias("_ingested_at"),
        )
        .writeStream.option("checkpointLocation", CHECKPOINT)  # 取り込んだファイルの記録
        .trigger(availableNow=True)  # 今あるファイルを全部取り込んだら止まる
        .toTable(BRONZE)  # Bronze の表に追記する
    )
    q.awaitTermination()  # 取り込みが終わるまで待つ
    return spark.table(BRONZE).count() - before


n = ingest_bronze()
print(f"今回取り込んだ行数: {n}")
display(spark.sql("SELECT _file_name, count(*) AS rows, max(_ingested_at) AS ingested_at FROM bronze_trip_summary GROUP BY ALL ORDER BY _file_name"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Silver：型をそろえ、走行IDで重複を除く
# MAGIC 同じ日のファイルが置き直されても、走行ID（`trip_id`）ごとに一番新しく取り込んだ行だけを残します。
# MAGIC `QUALIFY` は、ウィンドウ関数（ここでは `row_number`）の結果で行を絞る SQL の書き方です。
# MAGIC
# MAGIC 参考：QUALIFY 句（[AWS](https://docs.databricks.com/aws/ja/sql/language-manual/sql-ref-syntax-qry-select-qualify)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/sql/language-manual/sql-ref-syntax-qry-select-qualify)）、CREATE TABLE AS SELECT（[AWS](https://docs.databricks.com/aws/ja/sql/language-manual/sql-ref-syntax-ddl-create-table-using)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/sql/language-manual/sql-ref-syntax-ddl-create-table-using)）

# COMMAND ----------

def build_silver():
    """Bronze（文字列）を型付きの Silver にし、trip_id ごとに最新の1行だけを残す。"""
    spark.sql("""
CREATE OR REPLACE TABLE silver_trip_summary
COMMENT '走行サマリー（1行＝1走行）。型をそろえ、trip_id で重複を除いたもの。列の定義は docs/data-contract.md を参照'
AS
SELECT
  CAST(trip_date AS DATE)                    AS trip_date,
  trip_id, vehicle_id, test_id, scenario,
  CAST(start_time AS TIMESTAMP)              AS start_time,
  CAST(end_time AS TIMESTAMP)                AS end_time,
  CAST(duration_s AS INT)                    AS duration_s,
  CAST(distance_km AS DOUBLE)                AS distance_km,
  CAST(avg_speed_kmh AS DOUBLE)              AS avg_speed_kmh,
  CAST(max_speed_kmh AS DOUBLE)              AS max_speed_kmh,
  CAST(energy_consumed_kwh AS DOUBLE)        AS energy_consumed_kwh,
  CAST(energy_regen_kwh AS DOUBLE)           AS energy_regen_kwh,
  CAST(energy_net_kwh AS DOUBLE)             AS energy_net_kwh,
  CAST(efficiency_wh_per_km AS DOUBLE)       AS efficiency_wh_per_km,
  CAST(regen_ratio AS DOUBLE)                AS regen_ratio,
  CAST(max_motor_temp_c AS DOUBLE)           AS max_motor_temp_c,
  CAST(max_inverter_temp_c AS DOUBLE)        AS max_inverter_temp_c,
  CAST(max_coolant_temp_c AS DOUBLE)         AS max_coolant_temp_c,
  CAST(torque_limit_events AS INT)           AS torque_limit_events,
  CAST(torque_limit_s AS DOUBLE)             AS torque_limit_s,
  CAST(slip_events AS INT)                   AS slip_events,
  CAST(fault_flag_count AS INT)              AS fault_flag_count,
  CAST(soc_start_pct AS DOUBLE)              AS soc_start_pct,
  CAST(soc_end_pct AS DOUBLE)                AS soc_end_pct,
  CAST(ambient_temp_c AS DOUBLE)             AS ambient_temp_c,
  ecu_sw_version, source,
  _file_name, _ingested_at
FROM bronze_trip_summary
QUALIFY row_number() OVER (PARTITION BY trip_id ORDER BY _ingested_at DESC, _file_mtime DESC) = 1
""")


build_silver()
display(spark.sql("SELECT count(*) AS trips, min(trip_date) AS first_day, max(trip_date) AS last_day FROM silver_trip_summary"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. 試験台帳（CSV、1ファイル）を読む
# MAGIC 台帳は小さく、更新も少ないので、`read_files`（ファイルを SQL で表として読む関数）でそのまま表にします。
# MAGIC
# MAGIC 参考：read_files（[AWS](https://docs.databricks.com/aws/ja/sql/language-manual/functions/read_files)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/sql/language-manual/functions/read_files)）

# COMMAND ----------

def build_ledger():
    """試験台帳の CSV（1ファイル）を read_files で読み、そのまま表にする。"""
    spark.sql(f"""
CREATE OR REPLACE TABLE test_ledger
COMMENT '試験台帳（1行＝1試験）。試験ID、試験日、車両、評価シナリオ、評価項目、ECU のソフトの版'
AS SELECT test_id, CAST(test_date AS DATE) AS test_date, vehicle_id, scenario, evaluation_item, ecu_sw_version
FROM read_files('{RAW}/ledger/test_ledger.csv', format => 'csv', header => true)
""")


build_ledger()
display(spark.table("test_ledger").limit(5))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Gold：走行ごとの指標（台帳と結合、仕込みを見つけるフラグ）と、1日の電力量・電費
# MAGIC
# MAGIC しきい値は試験手順書・要求仕様書（03章の PDF）に合わせています。
# MAGIC
# MAGIC | フラグ | 条件 | 根拠 |
# MAGIC |---|---|---|
# MAGIC | `is_torque_limited` | トルク制限 2回以上 | EVX-TP-01（0〜1回が合格） |
# MAGIC | `is_high_slip` | スリップ 10件超 | REQ-EAX-008 |
# MAGIC | `is_low_regen` | 回生の割合 10% 未満（回生評価・市街地） | REQ-REG-001/002 |
# MAGIC | `has_fault` | 故障フラグ 1件以上 | EVX-C-104 |

# COMMAND ----------

def build_gold():
    """走行ごとの Gold（台帳と結合＋フラグ）と、1日×車両の Gold（電力量と電費）を作る。"""
    # 1) 走行ごとの指標：台帳の評価項目を付け、仕込みを見つけるフラグを計算する
    spark.sql("""
CREATE OR REPLACE TABLE gold_trip_summary
COMMENT '1行＝1走行の指標。台帳（評価項目）と結合し、仕込みを見つけるためのフラグを付けたもの'
AS
SELECT s.*, l.evaluation_item,
  s.torque_limit_events >= 2                                        AS is_torque_limited,
  s.slip_events > 10                                                AS is_high_slip,
  s.scenario IN ('regen', 'city') AND s.regen_ratio < 0.10          AS is_low_regen,
  s.fault_flag_count > 0                                            AS has_fault
FROM silver_trip_summary s LEFT JOIN test_ledger l USING (test_id)
""")
    # 2) 1日×車両の集計：電費は「正味の電力量（kWh）×1000 ÷ 距離（km）」で Wh/km にする
    spark.sql("""
CREATE OR REPLACE TABLE gold_daily_energy
COMMENT '1日×1車両の電力量（kWh）と電費（Wh/km）。電費＝正味の電力量÷距離'
AS
SELECT trip_date, vehicle_id,
  count(*)                                              AS trips,
  round(sum(distance_km), 2)                            AS distance_km,
  round(sum(energy_consumed_kwh), 3)                    AS energy_consumed_kwh,
  round(sum(energy_regen_kwh), 3)                       AS energy_regen_kwh,
  round(sum(energy_net_kwh), 3)                         AS energy_net_kwh,
  round(sum(energy_net_kwh) * 1000 / sum(distance_km), 1) AS efficiency_wh_per_km,
  round(sum(energy_regen_kwh) / sum(energy_consumed_kwh), 3) AS regen_ratio,
  sum(torque_limit_events)                              AS torque_limit_events,
  sum(slip_events)                                      AS slip_events,
  sum(fault_flag_count)                                 AS fault_flag_count,
  max(max_motor_temp_c)                                 AS max_motor_temp_c
FROM gold_trip_summary GROUP BY trip_date, vehicle_id
""")


build_gold()
display(spark.sql("SELECT * FROM gold_daily_energy ORDER BY trip_date, vehicle_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ### 画面での操作：作った表をカタログで確かめる
# MAGIC
# MAGIC 1. 左のメニューの **カタログ** を押します。
# MAGIC 2. 上の検索欄に `vehicle_handson` と入れると、共有スキーマと自分のスキーマだけが表示されます。
# MAGIC 3. 自分のスキーマ → **テーブル** → **gold_daily_energy** を押します。
# MAGIC 4. **サンプルデータ** タブで中身を、**依存関係** タブで「どの表から作られたか」（Bronze → Silver → Gold のつながり）を見られます。
# MAGIC
# MAGIC ![カタログエクスプローラーで Gold の表を見る](./images/02_ui_catalog_table.png)
# MAGIC
# MAGIC 参考：カタログエクスプローラー（[AWS](https://docs.databricks.com/aws/ja/catalog-explorer/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/catalog-explorer/)）、データの系列（リネージ）（[AWS](https://docs.databricks.com/aws/ja/data-governance/unity-catalog/data-lineage)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/data-governance/unity-catalog/data-lineage)）

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. 1日の電力量と電費を見る
# MAGIC 表示されたら、表の上の「+」→「可視化」（ノートブックの結果をその場でグラフにする機能）で、`trip_date` を X 軸、`efficiency_wh_per_km` を Y 軸、`vehicle_id` をグループにした折れ線グラフを作ってみましょう。

# COMMAND ----------

display(spark.sql("""
SELECT trip_date, vehicle_id, energy_net_kwh, efficiency_wh_per_km, round(regen_ratio*100,1) AS regen_pct
FROM gold_daily_energy ORDER BY trip_date, vehicle_id"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. 「翌日分」のファイルを置いて、増分で取り込まれるのを見る
# MAGIC
# MAGIC 翌日（2026-12-02）の CSV を自分の取り込み元に置き、もう一度 Bronze → Gold を流します。
# MAGIC 取り込まれる行は**新しいファイルの分だけ**です（チェックポイントが前回までを覚えている）。
# MAGIC
# MAGIC > ジョブ（`IS_SHARED_RUN`）として動いているときは、このセクションのセルは何もしません。

# COMMAND ----------

if not IS_SHARED_RUN:
    next_file = "trip_summary_20261202.csv"
    # 元データの「翌日分」を、自分の取り込み元フォルダへコピーする（＝S3 に新しいファイルが届いたのと同じ）
    dbutils.fs.cp(f"{RAW}/trip_summary_future/{next_file}", f"{SOURCE_PATH}/{next_file}")
    print("置いた:", f"{SOURCE_PATH}/{next_file}")

# COMMAND ----------

if not IS_SHARED_RUN:
    n = ingest_bronze()  # 同じ関数をもう一度呼ぶだけ。チェックポイントのおかげで新しいファイルだけが読まれる
    print(f"今回取り込んだ行数: {n}（新しいファイルの分だけ）")
    display(spark.sql("SELECT _file_name, count(*) AS rows FROM bronze_trip_summary GROUP BY ALL ORDER BY _file_name DESC LIMIT 3"))

# COMMAND ----------

# MAGIC %md
# MAGIC Silver と Gold も作り直します（2・4 で定義した関数をもう一度呼ぶだけ）。04章では、ジョブがこれを自動で行います。

# COMMAND ----------

if not IS_SHARED_RUN:
    build_silver()
    build_gold()
    display(spark.sql("SELECT * FROM gold_daily_energy WHERE trip_date = '2026-12-02' ORDER BY vehicle_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. 仕込みを探す（答え合わせは 03・07章で仕様書と合わせて行います）

# COMMAND ----------

display(spark.sql("""
SELECT trip_id, scenario, ecu_sw_version, max_motor_temp_c, torque_limit_events, slip_events,
       round(regen_ratio*100,1) AS regen_pct, ambient_temp_c, soc_start_pct, fault_flag_count
FROM gold_trip_summary
WHERE is_torque_limited OR is_high_slip OR is_low_regen OR has_fault
ORDER BY trip_id"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 参考：同じことを Lakeflow Spark Declarative Pipelines（SDP）で書くと
# MAGIC
# MAGIC **Lakeflow Spark Declarative Pipelines（SDP、旧 Delta Live Tables）**：「どの表を、どの表から、どう作るか」を宣言して書くと、実行の順番・増分の更新・失敗時の再実行を Databricks が受け持つ仕組みです。
# MAGIC
# MAGIC 参考：Lakeflow Spark Declarative Pipelines（[AWS](https://docs.databricks.com/aws/ja/ldp/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ldp/)）
# MAGIC
# MAGIC ```sql
# MAGIC CREATE OR REFRESH STREAMING TABLE bronze_trip_summary
# MAGIC AS SELECT *, _metadata.file_name AS _file_name FROM STREAM read_files('<取り込み元>', format => 'csv', header => true);
# MAGIC
# MAGIC CREATE OR REFRESH MATERIALIZED VIEW gold_daily_energy
# MAGIC AS SELECT trip_date, vehicle_id, sum(energy_net_kwh) AS energy_net_kwh, ... FROM silver_trip_summary GROUP BY ALL;
# MAGIC ```
# MAGIC
# MAGIC SDP にすると、チェックポイントや表の作り直しの順番をパイプラインが受け持ちます。MDF4 の取り込み（05章、後日）は SDP で行います。
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - **03章**：仕様書・報告書の PDF を `ai_parse_document` で読み、`ai_query` で日本語の要約と要点を出す（`03_spec_docs_ai`）
