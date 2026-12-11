# Databricks notebook source
# MAGIC %md
# MAGIC # 03 仕様書・報告書の PDF を読み、日本語で要約と要点を抜き出す
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | S3 に置かれた PDF を `ai_parse_document` で読み、`ai_query` で日本語の要約と要点（対象の機能、変更点、不具合、関連する走行ID）を表にする |
# MAGIC | 所要時間 | 約25分 |
# MAGIC | 前提 | 00章を実行済み |
# MAGIC
# MAGIC ```
# MAGIC PDF（S3／ボリューム） ─ Auto Loader(binaryFile) ─▶ bronze_spec_docs（ファイルの中身）
# MAGIC        ─ ai_parse_document ─▶ silver_spec_docs（ページ・表を含むテキスト）
# MAGIC        ─ ai_query（日本語、決まった形の JSON） ─▶ gold_spec_doc_insights（要約・要点・走行ID・要求ID）
# MAGIC ```
# MAGIC
# MAGIC > `ai_summarize` は英語向けの関数なので使いません。日本語の要約は `ai_query` に指示（プロンプト）と出力の形を渡して作ります。

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

from pyspark.sql import functions as F

CHECKPOINT = f"{WORK}/_checkpoints/bronze_spec_docs"
print("仕様書の場所:", DOCS_ROOT, " / LLM:", LLM)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Bronze：PDF をファイルのまま取り込む（新しいファイルだけ）
# MAGIC Auto Loader は CSV だけでなく PDF（`binaryFile`）も増分で取り込めます。版が上がった文書が届くと、その文書だけが処理されます。

# COMMAND ----------

q = (
    spark.readStream.format("cloudFiles")
    .option("cloudFiles.format", "binaryFile")
    .option("cloudFiles.allowOverwrites", True)  # 同じファイル名で差し替えた文書も、もう一度取り込む
    .option("pathGlobFilter", "*.pdf")
    .option("recursiveFileLookup", True)
    .load(DOCS_ROOT)
    .select(
        "path", "modificationTime", "length", "content",
        F.regexp_extract("path", r"/([a-z_]+)/[^/]+\.pdf$", 1).alias("doc_type"),
        F.regexp_extract("path", r"/([^/]+)\.pdf$", 1).alias("file_stem"),
        F.current_timestamp().alias("_ingested_at"),
    )
    .writeStream.option("checkpointLocation", CHECKPOINT)
    .trigger(availableNow=True)
    .toTable(f"{CATALOG}.{MY_SCHEMA}.bronze_spec_docs")
)
q.awaitTermination()
display(spark.sql("SELECT doc_type, count(*) AS files, sum(length) AS bytes FROM bronze_spec_docs GROUP BY ALL ORDER BY doc_type"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Silver：`ai_parse_document` でテキストにする
# MAGIC
# MAGIC - 出力は `VARIANT`（バージョン 2.0）。`document.elements` に、見出し・本文・表（HTML）などの要素が順に入ります。
# MAGIC - ここでは要素の `content` をつなげて、1文書1行のテキストにします。
# MAGIC - まだ処理していないファイルと更新されたファイルだけを処理します（`LEFT ANTI JOIN` で絞り込み、`MERGE` で反映）。

# COMMAND ----------

spark.sql("""
CREATE TABLE IF NOT EXISTS silver_spec_docs (
  path STRING, file_stem STRING, doc_type STRING, modification_time TIMESTAMP,
  page_count INT, text STRING, parse_error STRING, parsed_at TIMESTAMP)
COMMENT 'ai_parse_document でテキストにした仕様書・報告書（1行＝1ファイル）'
""")
spark.sql("""
MERGE INTO silver_spec_docs t
USING (
  WITH latest AS (
    SELECT * FROM bronze_spec_docs
    QUALIFY row_number() OVER (PARTITION BY path ORDER BY modificationTime DESC) = 1
  ),
  todo AS (
    SELECT l.* FROM latest l LEFT ANTI JOIN silver_spec_docs s
      ON s.path = l.path AND s.modification_time = l.modificationTime
  ),
  parsed AS (
    SELECT path, file_stem, doc_type, modificationTime,
           ai_parse_document(content, map('version', '2.0')) AS doc
    FROM todo
  )
  SELECT path, file_stem, doc_type, modificationTime AS modification_time,
    size(cast(doc:document:pages AS ARRAY<VARIANT>)) AS page_count,
    concat_ws('\\n\\n', transform(cast(doc:document:elements AS ARRAY<VARIANT>), e -> cast(e:content AS STRING))) AS text,
    cast(doc:error_status AS STRING) AS parse_error,
    current_timestamp() AS parsed_at
  FROM parsed
) s
ON t.path = s.path
WHEN MATCHED AND t.modification_time < s.modification_time THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
""")
display(spark.sql("SELECT file_stem, doc_type, page_count, length(text) AS chars, left(text, 120) AS head FROM silver_spec_docs ORDER BY file_stem"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Gold：`ai_query` で日本語の要約と要点を、決まった形で取り出す
# MAGIC
# MAGIC `responseFormat` に出力の形（STRUCT）を渡すと、LLM の答えがその形の JSON になります。`failOnError => false` にすると、
# MAGIC 答えは `result`（JSON の文字列）、失敗時のエラー内容は `errorMessage` に入るので、`from_json` で列にします。

# COMMAND ----------

PROMPT = """あなたは自動車の制御開発の技術文書を読む専門家です。次の文書を読み、日本語で答えてください。
- doc_no：文書番号（例 EVX-C-101、DR-2026-031）。rev：版の番号（整数）。title：表題。
- summary_ja：3文以内の要約。数値（温度、回数、割合）と結論を残す。
- target_functions：対象の機能（例：トルク制限、回生協調、トラクション制御）。
- changes：前の版や前の状態からの変更点（なければ空）。
- defects：書かれている不具合・要求の未達（なければ空）。
- trip_ids：本文に出てくる走行ID（形式 EVX0n-YYYYMMDD-nn）をすべて。
- requirement_ids：本文に出てくる要求ID（REQ-で始まる）をすべて。
- related_docs：本文に出てくる他の文書番号。
文書：
"""
INSIGHT_SCHEMA = (
    "STRUCT<doc_no:STRING, rev:INT, title:STRING, summary_ja:STRING, target_functions:ARRAY<STRING>, "
    "changes:ARRAY<STRING>, defects:ARRAY<STRING>, trip_ids:ARRAY<STRING>, requirement_ids:ARRAY<STRING>, "
    "related_docs:ARRAY<STRING>>"
)
# DDL 形式の responseFormat は、いちばん外側を1つの項目にする決まりがある
RESPONSE_FORMAT = f"STRUCT<insight:{INSIGHT_SCHEMA}>"

LIT_PROMPT = "'" + PROMPT.replace("\\", "\\\\").replace("'", "\\'") + "'"

spark.sql("""
CREATE TABLE IF NOT EXISTS gold_spec_doc_insights (
  path STRING, file_stem STRING, doc_type STRING, doc_no STRING, rev INT, title STRING, summary_ja STRING,
  target_functions ARRAY<STRING>, changes ARRAY<STRING>, defects ARRAY<STRING>, trip_ids ARRAY<STRING>,
  requirement_ids ARRAY<STRING>, related_docs ARRAY<STRING>, model STRING, error STRING, summarized_at TIMESTAMP)
COMMENT '仕様書・報告書の日本語の要約と要点（ai_query）。trip_ids で gold_trip_summary とつながる'
""")
spark.sql(f"""
MERGE INTO gold_spec_doc_insights t
USING (
  WITH todo AS (
    SELECT s.* FROM silver_spec_docs s LEFT ANTI JOIN gold_spec_doc_insights g
      ON g.path = s.path AND g.summarized_at >= s.parsed_at
  ),
  r AS (
    SELECT path, file_stem, doc_type,
      ai_query('{LLM}', concat({LIT_PROMPT}, left(text, 30000)),
               responseFormat => '{RESPONSE_FORMAT}', failOnError => false) AS out
    FROM todo
  )
  SELECT path, file_stem, doc_type,
    from_json(out.result, '{INSIGHT_SCHEMA}') AS j, out.errorMessage AS error
  FROM r
) s
ON t.path = s.path
WHEN MATCHED THEN UPDATE SET
  doc_no = s.j.doc_no, rev = s.j.rev, title = s.j.title, summary_ja = s.j.summary_ja,
  target_functions = s.j.target_functions, changes = s.j.changes, defects = s.j.defects,
  trip_ids = s.j.trip_ids, requirement_ids = s.j.requirement_ids, related_docs = s.j.related_docs,
  model = '{LLM}', error = s.error, summarized_at = current_timestamp()
WHEN NOT MATCHED THEN INSERT (path, file_stem, doc_type, doc_no, rev, title, summary_ja, target_functions, changes,
  defects, trip_ids, requirement_ids, related_docs, model, error, summarized_at)
VALUES (s.path, s.file_stem, s.doc_type, s.j.doc_no, s.j.rev, s.j.title, s.j.summary_ja, s.j.target_functions,
  s.j.changes, s.j.defects, s.j.trip_ids, s.j.requirement_ids, s.j.related_docs, '{LLM}', s.error, current_timestamp())
""")

display(spark.sql("""
SELECT doc_no, rev, doc_type, title, summary_ja, trip_ids, requirement_ids, error
FROM gold_spec_doc_insights ORDER BY doc_type, doc_no, rev"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. データと文書をつなぐ：走行IDで結合する
# MAGIC 02章の Gold（走行ごとの指標）と、この章で作った文書の表を走行IDで結合すると、「この走行について書かれた文書」が引けます。

# COMMAND ----------

trips_table = f"{CATALOG}.{MY_SCHEMA}.gold_trip_summary"
if spark.catalog.tableExists(trips_table):
    display(spark.sql(f"""
    SELECT t.trip_id, t.scenario, t.ecu_sw_version, t.torque_limit_events, t.slip_events,
           round(t.regen_ratio*100,1) AS regen_pct, t.fault_flag_count,
           collect_set(concat(d.doc_no, ' rev', d.rev)) AS docs
    FROM {trips_table} t
    JOIN gold_spec_doc_insights d ON array_contains(d.trip_ids, t.trip_id)
    GROUP BY ALL ORDER BY t.trip_id"""))
else:
    print("先に 02章を実行すると、走行の指標と文書を結合できます。")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. 版の違いを聞く（同じ文書番号の旧版と新版）

# COMMAND ----------

display(spark.sql(f"""
SELECT ai_query('{LLM}',
  concat('次の2つの版の制御仕様書の違いを、日本語の箇条書き5行以内で説明してください。数値の変更は必ず書いてください。\\n\\n【旧版】\\n',
         max(CASE WHEN file_stem LIKE '%rev2' THEN text END),
         '\\n\\n【新版】\\n', max(CASE WHEN file_stem LIKE '%rev3' THEN text END))) AS diff
FROM silver_spec_docs WHERE file_stem LIKE 'EVX-C-101_%'"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 次に見るもの
# MAGIC - **04章**：02章と03章を Lakeflow Jobs でつなぎ、S3 にファイルが届いたら自動で流す（`04_jobs_file_arrival`）
# MAGIC - **07章**：Genie Agent に、この表と仕様書のボリュームを付けて質問する
