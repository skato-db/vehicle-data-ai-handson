# Databricks notebook source
# MAGIC %md
# MAGIC # 04 02章と03章を Lakeflow Jobs でつなぎ、ファイルが届いたら自動で流す
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 「S3 に CSV が置かれたら、取り込み → 集計 → 仕様書の要約まで自動で流れる」ところまでを見る |
# MAGIC | 所要時間 | 約15分 |
# MAGIC | 前提 | 02章・03章を一度実行済み（自分のスキーマに表とチェックポイントがある） |
# MAGIC | 状態 | Lakeflow Jobs のファイル到着トリガー：GA |
# MAGIC
# MAGIC ```
# MAGIC 取り込み元フォルダに CSV が届く ──(ファイル到着トリガー)──▶ ジョブ
# MAGIC     タスク1 ingest_trip_summary：02章のノートブック（Auto Loader → Bronze/Silver/Gold）
# MAGIC     タスク2 summarize_spec_docs：03章のノートブック（新しい PDF だけ要約）
# MAGIC ```
# MAGIC
# MAGIC 共有のジョブ `vehicle-handson-daily`（setup.sh で作成）も同じ形です。ここでは**自分用のジョブ**を作って試します。

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

import os
import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs

w = WorkspaceClient()
NB_DIR = os.getcwd().replace("/Workspace", "", 1)  # このノートブックのフォルダ
JOB_NAME = f"vehicle-handson-{USER_KEY}"
print("ノートブックの場所:", NB_DIR, "\n監視するフォルダ:", SOURCE_PATH)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. ジョブを作る（同じ名前があれば更新）
# MAGIC - トリガー：`file_arrival`（フォルダに新しいファイルが届いたら起動。最短 1 分間隔で起動）
# MAGIC - コンピュート：サーバーレス（クラスタを用意しない）
# MAGIC - パラメーター：カタログ、スキーマ（ノートブックのウィジェットに渡される）

# COMMAND ----------

settings = jobs.JobSettings(
    name=JOB_NAME,
    max_concurrent_runs=1,
    queue=jobs.QueueSettings(enabled=True),
    trigger=jobs.TriggerSettings(
        pause_status=jobs.PauseStatus.UNPAUSED,
        file_arrival=jobs.FileArrivalTriggerConfiguration(url=SOURCE_PATH + "/", min_time_between_triggers_seconds=60),
    ),
    parameters=[
        jobs.JobParameterDefinition(name="catalog", default=CATALOG),
        jobs.JobParameterDefinition(name="shared_schema", default=SHARED),
        jobs.JobParameterDefinition(name="my_schema", default=MY_SCHEMA),
    ],
    tasks=[
        jobs.Task(task_key="ingest_trip_summary",
                  notebook_task=jobs.NotebookTask(notebook_path=f"{NB_DIR}/02_autoloader_medallion")),
        jobs.Task(task_key="summarize_spec_docs",
                  depends_on=[jobs.TaskDependency(task_key="ingest_trip_summary")],
                  notebook_task=jobs.NotebookTask(notebook_path=f"{NB_DIR}/03_spec_docs_ai")),
    ],
    tags={"project": "vehicle-data-ai-handson"},
)
existing = [j for j in w.jobs.list(name=JOB_NAME)]
if existing:
    job_id = existing[0].job_id
    w.jobs.reset(job_id, settings)
else:
    job_id = w.jobs.create(**settings.as_shallow_dict()).job_id
print(f"ジョブ: {w.config.host}/jobs/{job_id}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. 「翌々日分」（2026-12-03）の CSV を置く
# MAGIC
# MAGIC トリガーは、作られた直後に一度フォルダを見て「今あるファイル」を覚えます。それより後に届いたファイルで動きます。
# MAGIC そのため、ジョブの作成から 90 秒待ってから置きます。置いたら、ジョブの画面を開いて待ちます（1〜2分で実行が始まります）。

# COMMAND ----------

time.sleep(90)  # トリガーが最初にフォルダを見終わるのを待つ
before = {r.run_id for r in w.jobs.list_runs(job_id=job_id, limit=5)}
name = "trip_summary_20261203.csv"
dbutils.fs.cp(f"{RAW}/trip_summary_future/{name}", f"{SOURCE_PATH}/{name}")
print("置いた:", f"{SOURCE_PATH}/{name}", time.strftime("%H:%M:%S"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. 実行の開始から完了まで待つ（最大 10 分）

# COMMAND ----------

run = None
deadline = time.time() + 600
while time.time() < deadline:
    runs = [r for r in w.jobs.list_runs(job_id=job_id, limit=5) if r.run_id not in before]
    if runs:
        run = w.jobs.get_run(runs[0].run_id)
        state = run.state.life_cycle_state.value
        print(time.strftime("%H:%M:%S"), "実行", run.run_id, state, run.trigger.value if run.trigger else "")
        if state in ("TERMINATED", "INTERNAL_ERROR", "SKIPPED"):
            print("結果:", run.state.result_state.value if run.state.result_state else None)
            break
    else:
        print(time.strftime("%H:%M:%S"), "トリガー待ち…")
    time.sleep(20)

# COMMAND ----------

display(spark.sql("SELECT * FROM gold_daily_energy WHERE trip_date >= '2026-12-02' ORDER BY trip_date, vehicle_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. 片付け（自分用のジョブを止める）
# MAGIC ハンズオンの後もファイルが置かれるたびに起動してしまうので、トリガーを止めておきます。削除する場合は `w.jobs.delete(job_id)` を実行します。

# COMMAND ----------

settings.trigger.pause_status = jobs.PauseStatus.PAUSED
w.jobs.reset(job_id, settings)
print("トリガーを止めた:", JOB_NAME)

# COMMAND ----------

# MAGIC %md
# MAGIC ## ポイント
# MAGIC - ファイル到着トリガーは、外部ロケーション（S3）かボリュームのフォルダを見ます。ファイルイベントを有効にした外部ロケーションなら、ファイル数が多くても速く検知できます。
# MAGIC - Auto Loader のチェックポイントがあるので、ジョブが何回動いても、同じファイルを二度取り込みません。
# MAGIC - 本番では、ジョブを Declarative Automation Bundles（`resources/daily.job.yml`）で管理し、Git から配布します。
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - **06章**：Genie App Builder で、Gold の表から走行の振り返りアプリを作る
