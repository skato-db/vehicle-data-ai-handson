# Databricks notebook source
# MAGIC %md
# MAGIC # 00 準備：自分のスキーマを作り、データの全体像をつかむ
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 自分の作業場所（スキーマ）を用意し、題材のデータ（走行サマリーの CSV、試験台帳、仕様書・報告書の PDF）を眺める |
# MAGIC | 所要時間 | 約10分 |
# MAGIC | 使うもの | サーバーレスのノートブック（クラスタを用意しなくても、Databricks が計算資源を自動で割り当てて動かすノートブック） |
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
# MAGIC この教材で出てくる言葉：
# MAGIC - **Unity Catalog**：表・ファイル・AI モデルなどを、`カタログ.スキーマ.名前` の3階層で管理し、権限をまとめてかける仕組み
# MAGIC - **スキーマ**：表やボリュームを入れておくフォルダのようなもの。受講者ごとに自分のスキーマを使います
# MAGIC - **ボリューム**：Unity Catalog で管理するファイル置き場（CSV・PDF などをそのまま置ける）。パスは `/Volumes/カタログ/スキーマ/ボリューム/...`
# MAGIC
# MAGIC 参考：Unity Catalog（[AWS](https://docs.databricks.com/aws/ja/data-governance/unity-catalog/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/data-governance/unity-catalog/)）、ボリューム（[AWS](https://docs.databricks.com/aws/ja/volumes/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/volumes/)）、サーバーレスのコンピュート（[AWS](https://docs.databricks.com/aws/ja/compute/serverless/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/compute/serverless/)）
# MAGIC
# MAGIC ## 画面での操作：ノートブックを開いて動かす
# MAGIC
# MAGIC 1. 左のメニューの **ワークスペース** を押し、**Users** → 自分のメールアドレス → **vehicle-data-ai-handson** を開きます。
# MAGIC 2. **00_setup** を開きます（このノートブック）。
# MAGIC 3. 右上のコンピュートのボタン（**Serverless**）を押し、**Serverless** が選ばれていることを確かめます。
# MAGIC    「環境バージョン」が **4 以上** であることも見ます（setup.sh が 4 にして配っています）。
# MAGIC 4. 上から1つずつ実行するなら、セルを選んで **Shift + Enter**。まとめて実行するなら上の **すべてを実行** を押します。
# MAGIC
# MAGIC ![コンピュートの選択（Serverless と環境バージョン）](./images/00_ui_compute.png)
# MAGIC
# MAGIC 「環境バージョン 1」と表示されたときは、右側の **環境**（つまみのアイコン）を開き、**基本環境** で **Standard v4** 以上を選んで **適用** を押します
# MAGIC （版が 1 のままだと、03章の `ai_parse_document` や付録 A2 の UC シークレットが動きません）。
# MAGIC
# MAGIC ![基本環境の版を選ぶ](./images/00_ui_env_version.png)
# MAGIC
# MAGIC 参考：サーバーレスの環境のバージョン（[AWS](https://docs.databricks.com/aws/ja/release-notes/serverless/environment-version/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/release-notes/serverless/environment-version/)）、ノートブックを実行する（[AWS](https://docs.databricks.com/aws/ja/notebooks/run-notebook)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/notebooks/run-notebook)）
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

src = f"{RAW}/trip_summary"  # setup.sh が置いた元データ（11日分）
dbutils.fs.mkdirs(SOURCE_PATH)  # 自分の取り込み元フォルダ（なければ作る）
already = {f.name for f in dbutils.fs.ls(SOURCE_PATH)}  # すでに置いてあるファイル名
copied = 0
for f in dbutils.fs.ls(src):
    # まだ置いていない CSV だけをコピーする（何度実行しても同じ結果になる）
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

# フォルダの中の CSV をまとめて読む（1行目は列名、型は自動で推定）
df = spark.read.option("header", True).option("inferSchema", True).csv(SOURCE_PATH)
print(f"{df.count()} 走行")
display(df.limit(10))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. 試験台帳と仕様書・報告書の PDF

# COMMAND ----------

# 試験台帳（1行＝1試験）
display(spark.read.option("header", True).csv(f"{RAW}/ledger/test_ledger.csv").limit(10))

# COMMAND ----------

# PDF は binaryFile 形式で読むと、1行＝1ファイル（パス、大きさ、中身）になる。ここでは一覧だけを見る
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

# 一時的なビューにして SQL で集計する（シナリオ × ソフトの版ごと）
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
