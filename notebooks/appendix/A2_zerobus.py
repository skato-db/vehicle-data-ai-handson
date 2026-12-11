# Databricks notebook source
# MAGIC %md
# MAGIC # 付録 A2 発生元から送る：Zerobus Ingest で走行中のテレメトリを直接書き込む
# MAGIC
# MAGIC 01章の表の区分 D のデモです。本編には不要です。
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 車両や台上の計測 PC（ここではこのノートブック）から、Python SDK で Delta の表へ直接レコードを送る |
# MAGIC | 所要時間 | 約5分 |
# MAGIC | 前提 | setup.sh が宛先の表、送信用のサービスプリンシパル（SP）、その OAuth シークレット（UC シークレット）を用意してあること |
# MAGIC | 状態 | Zerobus Ingest：GA（Python SDK：GA） |
# MAGIC
# MAGIC ```
# MAGIC 計測 PC（Python SDK、gRPC）── OAuth（SP）──▶ Zerobus のエンドポイント ──▶ <共有スキーマ>.telemetry_zerobus（Delta）
# MAGIC                      Kafka も中継サーバーも要らない
# MAGIC ```
# MAGIC
# MAGIC この付録で使う機能：
# MAGIC - **Zerobus Ingest**：計測 PC や車両から、Delta の表へ直接レコードを送り込むサーバーレスの受け口。Kafka などの中継のしくみを用意しなくてよい
# MAGIC - **サービスプリンシパル（SP）**：人ではなく、プログラムが使う Databricks のアカウント。OAuth のクライアントIDとシークレットで認証します
# MAGIC - **UC シークレット**：SP のシークレットなどを Unity Catalog で管理する仕組み。`dbutils.secrets.get` で、値を画面に出さずに読めます
# MAGIC
# MAGIC 参考：Zerobus Ingest（[AWS](https://docs.databricks.com/aws/ja/ingestion/zerobus-overview)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/zerobus-overview)）、Zerobus Ingest のクライアント（[AWS](https://docs.databricks.com/aws/ja/ingestion/zerobus-ingest)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/ingestion/zerobus-ingest)）、サービスプリンシパル（[AWS](https://docs.databricks.com/aws/ja/admin/users-groups/service-principals)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/admin/users-groups/service-principals)）、UC シークレット（[AWS](https://docs.databricks.com/aws/ja/security/secrets/unity-catalog-secrets)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/security/secrets/unity-catalog-secrets)）
# MAGIC
# MAGIC > サーバーレス環境のバージョン 4 以上で動かしてください（UC シークレットを `dbutils.secrets` で読むため）。

# COMMAND ----------

# MAGIC %pip install -q databricks-zerobus-ingest-sdk
# MAGIC %restart_python

# COMMAND ----------

# MAGIC %run ../_config

# COMMAND ----------

# setup.sh が用意した送り先（エンドポイント・表）と、送信に使う SP
ENDPOINT = ENV.get("zerobus_endpoint", "")  # <ワークスペースID>.zerobus.<リージョン>.cloud.databricks.com
CLIENT_ID = ENV.get("zerobus_client_id", "")
SECRET_FQN = ENV.get("zerobus_secret", "")
TABLE = ENV.get("zerobus_table", f"{CATALOG}.{SHARED}.telemetry_zerobus")
HOST = spark.conf.get("spark.databricks.workspaceUrl")  # このワークスペースの URL
print("エンドポイント:", ENDPOINT, "\n宛先:", TABLE, "\nSP:", CLIENT_ID)

try:
    _c, _s, _k = SECRET_FQN.split(".")
    # UC シークレット（<カタログ>.<スキーマ>.<名前>）から SP のシークレットを読む。値は表示しない
    CLIENT_SECRET = dbutils.secrets.get(catalog=_c, schema=_s, key=_k)
    READY = True
except Exception as e:  # noqa: BLE001
    READY = False
    print("シークレットを読めません（setup.sh で Zerobus の手順が飛ばされたか、READ SECRET 権限がない）:", str(e)[:200])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. 走行を模擬して 10 Hz で 60 秒分を送る
# MAGIC 登坂で、モーター温度が上がっていく様子を作ります。1件ずつ `ingest_record_offset` で送り、最後にまとめて届いたことを確かめます。

# COMMAND ----------

import math
import random
from datetime import datetime, timedelta, timezone

TRIP_ID = f"LIVE-{USER_KEY}-{datetime.now():%H%M%S}"  # 実行ごとに別の走行IDにする


def telemetry(n=600):
    """登坂を走る試験車の 10 Hz のテレメトリを n 件作る（モーター温度が少しずつ上がる）。"""
    t0 = datetime.now(timezone.utc)
    temp = 118.0
    for i in range(n):
        speed = 60 + 3 * math.sin(i / 40) + random.uniform(-0.5, 0.5)
        torque = 210 + 25 * math.sin(i / 25)
        temp += 0.06 + random.uniform(-0.01, 0.02)
        yield {
            "sender": USER_KEY, "trip_id": TRIP_ID, "vehicle_id": "EVX02",
            # ts は TIMESTAMP の列なので、UNIX 時刻のマイクロ秒で送る
            "ts": int((t0 + timedelta(milliseconds=100 * i)).timestamp() * 1_000_000),
            "speed_kmh": round(speed, 2), "motor_rpm": round(speed * 95.5, 1), "torque_nm": round(torque, 1),
            "motor_temp_c": round(temp, 2), "soc_pct": round(82 - i * 0.004, 3),
            "lat": 35.0 + i * 1e-5, "lon": 137.0 + i * 1e-5,
        }


if READY:
    from zerobus.sdk.shared import TableProperties
    from zerobus.sdk.sync import ZerobusSdk

    sdk = ZerobusSdk(ENDPOINT, f"https://{HOST}")  # 送り先と、認証に使うワークスペース
    # 表への書き込みの流れ（ストリーム）を開く。SP の OAuth で認証する
    stream = sdk.create_stream(CLIENT_ID, CLIENT_SECRET, TableProperties(TABLE))
    sent = 0
    try:
        for rec in telemetry():
            stream.ingest_record_offset(rec)  # 1件送る（JSON の形のまま。届いたかは最後にまとめて確かめる）
            sent += 1
        stream.flush()  # 送ったものがすべて届くまで待つ
    finally:
        stream.close()
    print(f"送った: {sent} 件（trip_id={TRIP_ID}）")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. 表に届いたかを見る
# MAGIC Zerobus で書いたレコードは、数秒で Delta の表から読めます。

# COMMAND ----------

display(spark.sql(f"""
SELECT trip_id, count(*) AS records, min(ts) AS first_ts, max(ts) AS last_ts,
       round(max(motor_temp_c),1) AS max_motor_temp_c, round(avg(speed_kmh),1) AS avg_speed_kmh
FROM {TABLE} WHERE sender = '{USER_KEY}' GROUP BY trip_id ORDER BY last_ts DESC LIMIT 5"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## ポイント
# MAGIC - 表の列が「受け付ける形」の約束です。Zerobus は表の形を自動では変えません。形を変えるときは、先に表を変えてから送り手を直します。
# MAGIC - 認証は SP の OAuth（既定）か、外部 IdP との連携です。SP には `USE CATALOG`・`USE SCHEMA`・表の `MODIFY, SELECT` だけを付けます。
# MAGIC - 大量に送るときは Protocol Buffers か Arrow Flight を使います（JSON は簡単だが遅い）。
# MAGIC - MDF4 のようなファイルで記録するなら C（Auto Loader）、走りながら送るなら D（Zerobus）。両方を同じ Gold に揃えることもできます。
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - 本編に戻る：**02章**（Auto Loader）
# MAGIC - ほかの付録：`A1_federation_lakeflow_connect`、`A3_python_data_source`
