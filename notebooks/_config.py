# Databricks notebook source
# MAGIC %md
# MAGIC # 共通の設定（各章の頭で `%run ./_config` で読み込む）
# MAGIC
# MAGIC - `scripts/setup.sh` が、このノートブックと同じフォルダに `handson_env.json` を置きます（カタログ名、S3 のパスなど）。
# MAGIC - ウィジェットに値を入れると、その値が優先されます（ジョブから呼ぶときに使います）。
# MAGIC - 受講者のスキーマは `<カタログ>.<接頭辞><ユーザー名>` です（例：`handson.taro_yamada`）。
# MAGIC - **ウィジェット**：ノートブックの上に出る入力欄。ジョブから値を渡すときにも使います。
# MAGIC
# MAGIC 参考：ウィジェット（[AWS](https://docs.databricks.com/aws/ja/notebooks/widgets)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/notebooks/widgets)）

# COMMAND ----------

import json
import os
import re

# ノートブックと同じフォルダ（付録なら1つ上）にある handson_env.json を読む
_env_path = os.path.join(os.getcwd(), "handson_env.json")
if not os.path.exists(_env_path):  # 章のサブフォルダから読んだとき
    _env_path = os.path.join(os.path.dirname(os.getcwd()), "handson_env.json")
ENV = json.load(open(_env_path)) if os.path.exists(_env_path) else {}

# ウィジェット（入力欄）を用意する。ジョブから呼ばれたときは、ジョブのパラメーターが入る
for _k in ("catalog", "shared_schema", "my_schema", "source_path"):
    try:
        dbutils.widgets.get(_k)
    except Exception:  # noqa: BLE001
        dbutils.widgets.text(_k, "")


def _w(name, default=""):
    v = dbutils.widgets.get(name).strip()
    return v or default


# 自分のメールアドレスから、スキーマ名に使う短い名前を作る（例：taro.yamada@... → taro_yamada）
ME = spark.sql("SELECT current_user()").first()[0]
USER_KEY = re.sub(r"[^0-9a-z]+", "_", ME.split("@")[0].lower()).strip("_")

CATALOG = _w("catalog", ENV.get("catalog", ""))
SHARED = _w("shared_schema", ENV.get("shared_schema", "shared"))
MY_SCHEMA = _w("my_schema", ENV.get("user_schema_prefix", "") + USER_KEY)
IS_SHARED_RUN = MY_SCHEMA == SHARED  # ジョブ（共有の処理）として動いているか

# 取り込み元：S3 の方式なら s3://...、ボリュームの方式なら /Volumes/... になる
LANDING_ROOT = ENV.get("landing_root", f"/Volumes/{CATALOG}/{SHARED}/landing").rstrip("/")
DOCS_ROOT = ENV.get("docs_root", f"/Volumes/{CATALOG}/{SHARED}/spec_docs").rstrip("/")
RAW = f"/Volumes/{CATALOG}/{SHARED}/raw"  # 元データ（setup.sh が置く。読み取り専用）
WORK = f"/Volumes/{CATALOG}/{MY_SCHEMA}/work"  # チェックポイントなど
MY_LANDING = f"{LANDING_ROOT}/shared" if IS_SHARED_RUN else f"{LANDING_ROOT}/users/{USER_KEY}"
SOURCE_PATH = _w("source_path", f"{MY_LANDING}/trip_summary")
LLM = ENV.get("llm_endpoint", "databricks-claude-sonnet-4-6")
WAREHOUSE_ID = ENV.get("warehouse_id", "")
GENIE_AGENT_ID = ENV.get("genie_agent_id", "")

assert CATALOG, "カタログが決まっていません。setup.sh を実行するか、ウィジェット catalog に値を入れてください。"
spark.sql(f"USE CATALOG `{CATALOG}`")
try:
    spark.sql(f"USE SCHEMA `{MY_SCHEMA}`")
except Exception:  # noqa: BLE001  setup.sh で作っていなければ、ここで作る（CREATE SCHEMA の権限が要る）
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{CATALOG}`.`{MY_SCHEMA}`")
    spark.sql(f"USE SCHEMA `{MY_SCHEMA}`")
spark.sql(f"CREATE VOLUME IF NOT EXISTS `{CATALOG}`.`{MY_SCHEMA}`.work")

print(f"""カタログ        : {CATALOG}
共有スキーマ    : {CATALOG}.{SHARED}
自分のスキーマ  : {CATALOG}.{MY_SCHEMA}
取り込み元      : {SOURCE_PATH}
仕様書          : {DOCS_ROOT}
LLM             : {LLM}""")
