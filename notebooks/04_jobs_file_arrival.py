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
# MAGIC この章で使う機能：
# MAGIC - **Lakeflow Jobs**：ノートブックや SQL などの処理を「タスク」として並べ、順番・スケジュール・失敗時の再実行を管理する仕組み（旧 Databricks Workflows）
# MAGIC - **ファイル到着トリガー**：指定したフォルダ（S3 の外部ロケーションやボリューム）に新しいファイルが届いたら、ジョブを自動で起動する仕組み
# MAGIC - **Databricks SDK for Python**：Databricks の操作（ジョブの作成など）を Python から行うためのライブラリ
# MAGIC
# MAGIC 参考：Lakeflow Jobs（[AWS](https://docs.databricks.com/aws/ja/jobs/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/jobs/)）、ファイル到着トリガー（[AWS](https://docs.databricks.com/aws/ja/jobs/file-arrival-triggers)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/jobs/file-arrival-triggers)）、Databricks SDK for Python（[AWS](https://docs.databricks.com/aws/ja/dev-tools/sdk-python)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/sdk-python)）
# MAGIC
# MAGIC 共有のジョブ `vehicle-handson-daily`（setup.sh で作成）も同じ形です。ここでは**自分用のジョブ**を作って試します。
# MAGIC
# MAGIC 共有のジョブの画面（タスクの流れ）：
# MAGIC
# MAGIC ![共有のジョブ vehicle-handson-daily のタスク](./images/04_job_tasks.png)

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

import os
import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs

w = WorkspaceClient()  # ノートブックを動かしている人の権限で Databricks を操作する
NB_DIR = os.getcwd().replace("/Workspace", "", 1)  # このノートブックのフォルダ（02章・03章も同じフォルダにある）
JOB_NAME = f"vehicle-handson-{USER_KEY}"  # 自分用のジョブの名前
print("ノートブックの場所:", NB_DIR, "\n監視するフォルダ:", SOURCE_PATH)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 画面での操作：同じジョブを画面で作る
# MAGIC
# MAGIC 下の「1.」のセルは、次の画面の操作を Python で行っています。画面で作るときは、次の手順で同じジョブができます
# MAGIC （**どちらか一方**で作ってください。両方で作ると、同じファイルで2つのジョブが動きます）。
# MAGIC
# MAGIC 1. 左のメニューの **ジョブとパイプライン** → 右上の **作成** → **ジョブ** を押します。
# MAGIC
# MAGIC    ![作成 → ジョブ](./images/04_ui_create_menu.png)
# MAGIC
# MAGIC 2. 上のジョブ名（「新規ジョブ…」）を押して、`vehicle-handson-<自分の名前>` に変えます。
# MAGIC 3. 「最初のタスクを追加する」で **ノートブック** を押し、次のように入れて **タスクを作成** を押します。
# MAGIC    - タスク名：`ingest_trip_summary`
# MAGIC    - パス：**ワークスペース** → Users → 自分 → vehicle-data-ai-handson → **02_autoloader_medallion** → **確認**
# MAGIC    - コンピュート：**サーバーレス**（そのまま）
# MAGIC
# MAGIC    ![ノートブックのタスク](./images/04_ui_task_form.png)
# MAGIC
# MAGIC 4. **タスクを追加** → **ノートブック** で、2つ目のタスクを作ります。
# MAGIC    - タスク名：`summarize_spec_docs`、パス：**03_spec_docs_ai**、依存先：`ingest_trip_summary`
# MAGIC 5. 右側の **ジョブパラメーター** → **パラメーターを編集** で、`catalog`・`shared_schema`・`my_schema` を入れます（値は下の「1.」のセルの出力と同じ）。
# MAGIC 6. 右側の **スケジュールとトリガー** → **トリガーを追加** を押し、次のように入れて **作成** を押します。
# MAGIC    - タイプ：**ファイル到着**
# MAGIC    - ストレージの場所：S3 なら **Cloud storage** を選び `s3://<バケット>/users/<自分の名前>/trip_summary/`、ボリュームなら **Volumes** を選んでフォルダを指定（下のセルの「監視するフォルダ」と同じ）
# MAGIC    - **Test trigger** で、そのフォルダが読めるかを確かめられます
# MAGIC
# MAGIC    ![ファイル到着のトリガー](./images/04_ui_trigger.png)
# MAGIC
# MAGIC 参考：ジョブを作る（[AWS](https://docs.databricks.com/aws/ja/jobs/configure-job)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/jobs/configure-job)）、ノートブックのタスク（[AWS](https://docs.databricks.com/aws/ja/jobs/notebook)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/jobs/notebook)）

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. ジョブを作る（同じ名前があれば更新）
# MAGIC - トリガー：`file_arrival`（フォルダに新しいファイルが届いたら起動。最短 1 分間隔で起動）
# MAGIC - コンピュート：サーバーレス（クラスタを用意しない）
# MAGIC - パラメーター：カタログ、スキーマ（ノートブックのウィジェット＝入力欄に渡される）
# MAGIC
# MAGIC 参考：ジョブのパラメーター（[AWS](https://docs.databricks.com/aws/ja/jobs/job-parameters)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/jobs/job-parameters)）、サーバーレスのジョブ（[AWS](https://docs.databricks.com/aws/ja/jobs/run-serverless-jobs)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/jobs/run-serverless-jobs)）

# COMMAND ----------

settings = jobs.JobSettings(
    name=JOB_NAME,
    max_concurrent_runs=1,  # 同時に動かすのは1つだけ（重なったら待たせる）
    queue=jobs.QueueSettings(enabled=True),  # 実行中に次のファイルが届いたら、終わってから動かす
    trigger=jobs.TriggerSettings(
        pause_status=jobs.PauseStatus.UNPAUSED,  # トリガーを有効にする
        # 自分の取り込み元フォルダを見張る。前回の起動から 60 秒以上空ける
        file_arrival=jobs.FileArrivalTriggerConfiguration(url=SOURCE_PATH + "/", min_time_between_triggers_seconds=60),
    ),
    # ジョブのパラメーターは、同じ名前のウィジェットとしてノートブックに渡される
    parameters=[
        jobs.JobParameterDefinition(name="catalog", default=CATALOG),
        jobs.JobParameterDefinition(name="shared_schema", default=SHARED),
        jobs.JobParameterDefinition(name="my_schema", default=MY_SCHEMA),
    ],
    # タスク：02章（取り込み → Gold）が終わったら 03章（仕様書の要約）。コンピュートを書かないとサーバーレスで動く
    tasks=[
        jobs.Task(task_key="ingest_trip_summary",
                  notebook_task=jobs.NotebookTask(notebook_path=f"{NB_DIR}/02_autoloader_medallion")),
        jobs.Task(task_key="summarize_spec_docs",
                  depends_on=[jobs.TaskDependency(task_key="ingest_trip_summary")],
                  notebook_task=jobs.NotebookTask(notebook_path=f"{NB_DIR}/03_spec_docs_ai")),
    ],
    tags={"project": "vehicle-data-ai-handson"},
)
# 同じ名前のジョブがあれば設定を上書きし、なければ作る（何度実行しても1つだけ）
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
before = {r.run_id for r in w.jobs.list_runs(job_id=job_id, limit=5)}  # 置く前からある実行（区別するため）
src_name = "trip_summary_20261203.csv"
# トリガーは「前に見たことのあるファイル名」では動かない。やり直しのときは、時刻を付けた別の名前で置く
# （中身は同じ。Silver が走行IDで重複を除くので、結果は変わらない）
already = {f.name for f in dbutils.fs.ls(SOURCE_PATH)}
name = src_name if src_name not in already else f"trip_summary_20261203_{time.strftime('%H%M%S')}.csv"
dbutils.fs.cp(f"{RAW}/trip_summary_future/{src_name}", f"{SOURCE_PATH}/{name}")  # 新しいファイルが届いたことにする
print("置いた:", f"{SOURCE_PATH}/{name}", time.strftime("%H:%M:%S"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. 実行の開始から完了まで待つ（最大 10 分）

# COMMAND ----------

run = None
deadline = time.time() + 600  # 最大 10 分待つ
while time.time() < deadline:
    # 置いた後に始まった実行だけを探す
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
    time.sleep(20)  # 20 秒ごとに状態を見る

# COMMAND ----------

# MAGIC %md
# MAGIC ファイル到着で起動した実行は、ジョブの「実行」タブで「トリガー：ファイル到着」と表示されます（共有のジョブの例）：
# MAGIC
# MAGIC ![ファイル到着で起動した実行](./images/04_job_runs.png)

# COMMAND ----------

# ジョブが 12/03 のファイルを取り込んだので、自分の Gold に 12/03 の行が増えている
display(spark.sql("SELECT * FROM gold_daily_energy WHERE trip_date >= '2026-12-02' ORDER BY trip_date, vehicle_id"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. 片付け（自分用のジョブを止める）
# MAGIC ハンズオンの後もファイルが置かれるたびに起動してしまうので、トリガーを止めておきます。削除する場合は `w.jobs.delete(job_id)` を実行します。

# COMMAND ----------

settings.trigger.pause_status = jobs.PauseStatus.PAUSED  # トリガーを止める（ジョブは残る）
w.jobs.reset(job_id, settings)
print("トリガーを止めた:", JOB_NAME)

# COMMAND ----------

# MAGIC %md
# MAGIC ## ポイント
# MAGIC - ジョブの画面に「This trigger may not work as expected（ファイルイベントの設定を直してください）」と出ることがあります。外部ロケーションでファイルイベント（クラウドの通知でファイルの追加を知らせる仕組み）を有効にしていないときの注意で、ファイルの数が少ないうちはフォルダの一覧を見る方法で問題なく動きます。
# MAGIC - ファイル到着トリガーは、外部ロケーション（S3）かボリュームのフォルダを見ます。ファイルイベントを有効にした外部ロケーションなら、ファイル数が多くても速く検知できます。
# MAGIC - Auto Loader のチェックポイントがあるので、ジョブが何回動いても、同じファイルを二度取り込みません。
# MAGIC - 本番では、ジョブを Declarative Automation Bundles（旧 Databricks Asset Bundles。ジョブやパイプラインの定義を YAML で書き、Git で管理してワークスペースへ配る仕組み。この教材では `resources/daily.job.yml`）で管理します。
# MAGIC
# MAGIC 参考：ファイルイベント（[AWS](https://docs.databricks.com/aws/ja/connect/unity-catalog/cloud-storage/manage-external-locations)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/connect/unity-catalog/cloud-storage/manage-external-locations)）、Declarative Automation Bundles（[AWS](https://docs.databricks.com/aws/ja/dev-tools/bundles/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/bundles/)）
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - **06章**：Genie App Builder で、Gold の表から走行の振り返りアプリを作る
