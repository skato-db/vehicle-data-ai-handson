# Databricks notebook source
# MAGIC %md
# MAGIC # 付録 A3 取りに行く（コード）：Python Data Source で独自の API を読む
# MAGIC
# MAGIC 01章の表の区分 C（カスタムのコネクタ）のデモです。本編には不要です。
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | マネージドのコネクタがない独自の機器・API（ここでは架空の台上試験機）を、`spark.read.format("...")` で読めるようにする |
# MAGIC | 所要時間 | 約5分 |
# MAGIC | 状態 | Python Data Source API：GA |
# MAGIC
# MAGIC ```
# MAGIC 台上試験機の API（ここでは関数で模擬）── DataSource / DataSourceReader（Python）──▶ spark.read.format("bench")
# MAGIC ```
# MAGIC
# MAGIC 実際の API なら、`read()` の中で `requests` を呼びます。パーティションを分けると、Spark が並列に読みます。
# MAGIC
# MAGIC **Python Data Source**：`DataSource`（名前と列の形）と `DataSourceReader`（読み方）の2つのクラスを書くと、独自の API や機器を `spark.read.format("名前")` で読めるようになる仕組みです。
# MAGIC
# MAGIC 参考：Python Data Source（[AWS](https://docs.databricks.com/aws/ja/pyspark/datasources)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/pyspark/datasources)）

# COMMAND ----------

# MAGIC %run ../_config

# COMMAND ----------

from pyspark.sql.datasource import DataSource, DataSourceReader, InputPartition


class BenchPartition(InputPartition):
    """1つのパーティション＝1台の試験機。Spark はパーティションごとに並列に read() を呼ぶ。"""
    def __init__(self, bench_id):
        self.bench_id = bench_id


class BenchReader(DataSourceReader):
    def __init__(self, options):
        self.benches = options.get("benches", "BENCH-1,BENCH-2").split(",")
        self.points = int(options.get("points", "50"))

    def partitions(self):
        # 試験機の数だけパーティションを作る
        return [BenchPartition(b) for b in self.benches]  # 台ごとに並列に読む

    def read(self, partition):
        # 本物なら、ここで試験機の API（requests など）を呼んで測定値を取る。ここでは計算で作る
        import math
        import random
        from datetime import datetime, timedelta

        rnd = random.Random(partition.bench_id)
        t0 = datetime(2026, 11, 20, 9, 0)
        for i in range(self.points):
            rpm = 1000 + i * 180
            torque = 330 * min(1.0, 4000 / max(rpm, 1)) + rnd.uniform(-3, 3)
            eff = 0.86 + 0.08 * math.exp(-((rpm - 6000) / 4000) ** 2) + rnd.uniform(-0.005, 0.005)
            yield (partition.bench_id, t0 + timedelta(seconds=i * 10), float(rpm), round(torque, 1), round(eff, 4))


class BenchDataSource(DataSource):
    """架空の台上試験機（eAxle の効率マップ）を読む Data Source。"""

    @classmethod
    def name(cls):
        return "bench"

    def schema(self):
        return "bench_id string, ts timestamp, motor_rpm double, torque_nm double, efficiency double"

    def reader(self, schema):
        return BenchReader(self.options)


spark.dataSource.register(BenchDataSource)  # 登録すると spark.read.format("bench") で使える

# COMMAND ----------

df = spark.read.format("bench").option("benches", "BENCH-1,BENCH-2,BENCH-3").option("points", "40").load()
print("台の数＝パーティションの数:", len(BenchReader({"benches": "BENCH-1,BENCH-2,BENCH-3"}).partitions()))
display(df.groupBy("bench_id").agg({"efficiency": "max", "torque_nm": "max"}))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 表にして残す
# MAGIC 読んだものは普通の DataFrame なので、そのまま Delta の表に書けます。定期的に読むなら、04章のジョブに入れます。

# COMMAND ----------

# 読んだ結果を自分のスキーマの Delta の表に保存する
df.write.mode("overwrite").saveAsTable(f"{CATALOG}.{MY_SCHEMA}.bench_efficiency")
display(spark.table("bench_efficiency").orderBy("bench_id", "motor_rpm").limit(10))

# COMMAND ----------

# MAGIC %md
# MAGIC ## ポイント
# MAGIC - Python Data Source では、読み込み（バッチ・ストリーミング）と書き込みを Python で書けます。社内のライブラリをそのまま使えます。
# MAGIC - MDF4 を `spark.read.format("mdf4")` で読む入口も、同じしくみを使い、mdf4-lakeflow で作る予定です（05章、後日）。
# MAGIC - コミュニティのコネクタは `pyspark-data-sources` などのパッケージとして配られています。
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - 本編に戻る：**02章**（S3 の CSV を Auto Loader で増分取り込みする）
# MAGIC - ほかの付録：`A1_federation_lakeflow_connect`、`A2_zerobus`
