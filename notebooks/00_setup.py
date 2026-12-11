# Databricks notebook source
# MAGIC %md
# MAGIC # 00 準備：自分のスキーマを作り、データの全体像をつかむ
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 自分の作業場所（スキーマ）を用意し、題材のデータ（走行サマリーの CSV、試験台帳、仕様書・報告書の PDF）を眺める |
# MAGIC | 所要時間 | 約10分 |
# MAGIC | 使うもの | サーバーレスのノートブック |
# MAGIC
# MAGIC ## 題材
# MAGIC 架空の試験車 **EV-X**（車両ID `EVX01`〜`EVX03`）がテストコースで評価走行をしています。
# MAGIC
# MAGIC ```
# MAGIC  MDF4 の走行ログ ──(参考：mdf4-lakeflow で後日)──▶ Gold（走行ごとの指標）
# MAGIC                                                     │ 1日1ファイルの CSV として S3 に届く
# MAGIC                                                     ▼
# MAGIC  02章 Auto Loader で増分取り込み ─▶ Bronze ─▶ Silver ─▶ Gold（1日の電力量と電費）
# MAGIC  03章 仕様書・報告書の PDF ─▶ ai_parse_document ─▶ ai_query（日本語の要約・要点）
# MAGIC  04章 02と03をジョブでつなぎ、ファイルが届いたら自動で流す
# MAGIC  06章 Genie App Builder で振り返りアプリ   07章 Genie Agent を API で呼ぶ
# MAGIC ```
# MAGIC
# MAGIC 上から順に実行してください。

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. 自分の取り込み元フォルダに、初日〜11日目の CSV を置く
# MAGIC
# MAGIC 実際の運用では、試験のたびに走行サマリーの CSV が S3 に置かれます。ここでは、元データ（`raw` ボリューム）から
# MAGIC 自分用のフォルダへコピーして、それを再現します。何度実行しても同じ結果になります。

# COMMAND ----------

src = f"{RAW}/trip_summary"
dbutils.fs.mkdirs(SOURCE_PATH)
already = {f.name for f in dbutils.fs.ls(SOURCE_PATH)}
copied = 0
for f in dbutils.fs.ls(src):
    if f.name.endswith(".csv") and f.name not in already:
        dbutils.fs.cp(f.path, f"{SOURCE_PATH}/{f.name}")
        copied += 1
print(f"コピーした: {copied} ファイル（既にあった: {len(already)}）→ {SOURCE_PATH}")
display(dbutils.fs.ls(SOURCE_PATH))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. 走行サマリー（1日1ファイル）の中身を見る
# MAGIC
# MAGIC 列の意味は `docs/data-contract.md` にあります。主な列：
# MAGIC
# MAGIC | 列 | 意味 |
# MAGIC |---|---|
# MAGIC | `trip_id` | 走行ID（`<車両ID>-<YYYYMMDD>-<連番>`）。仕様書・報告書にもこの ID が出てくる |
# MAGIC | `scenario` | 市街地 `city`、高速 `highway`、登坂 `hill_climb`、急加減速 `accel_decel`、回生 `regen`、低μ路 `low_mu` |
# MAGIC | `energy_net_kwh` / `efficiency_wh_per_km` | 正味の電力量と電費 |
# MAGIC | `regen_ratio` | 回生の割合（回生で戻した電力量 ÷ 駆動に使った電力量） |
# MAGIC | `torque_limit_events` / `slip_events` / `fault_flag_count` | トルク制限の回数、スリップの件数、故障フラグの件数 |

# COMMAND ----------

df = spark.read.option("header", True).option("inferSchema", True).csv(SOURCE_PATH)
print(f"{df.count()} 走行")
display(df.limit(10))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. 試験台帳と仕様書・報告書の PDF

# COMMAND ----------

display(spark.read.option("header", True).csv(f"{RAW}/ledger/test_ledger.csv").limit(10))

# COMMAND ----------

docs = spark.read.format("binaryFile").option("recursiveFileLookup", True).load(DOCS_ROOT).select("path", "length")
print(f"仕様書・報告書: {docs.count()} 本")
display(docs)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. 「仕込み」を先に眺める
# MAGIC
# MAGIC このデータには、答えのある「仕込み」が4つ入っています。後の章で、データと仕様書の両方から理由をたどります。
# MAGIC
# MAGIC 1. 登坂でモーター温度が上がり、トルクが制限される
# MAGIC 2. 低μ路でスリップする
# MAGIC 3. 回生の割合が低い走行がある
# MAGIC 4. 特定の走行で故障フラグが出る

# COMMAND ----------

df.createOrReplaceTempView("trips_preview")
display(spark.sql("""
SELECT scenario, ecu_sw_version, count(*) AS trips,
       round(avg(efficiency_wh_per_km),1) AS avg_wh_per_km,
       round(avg(regen_ratio)*100,1)      AS avg_regen_pct,
       max(max_motor_temp_c)              AS max_motor_temp_c,
       sum(torque_limit_events)           AS torque_limit_events,
       sum(slip_events)                   AS slip_events,
       sum(fault_flag_count)              AS fault_flags
FROM trips_preview GROUP BY ALL ORDER BY scenario, ecu_sw_version"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 次に見るもの
# MAGIC - **01章**：データを Databricks に入れる方式の整理（`01_extraction_overview`）
# MAGIC - **02章**：この CSV を Auto Loader で増分取り込みし、Bronze → Silver → Gold にする（`02_autoloader_medallion`）
