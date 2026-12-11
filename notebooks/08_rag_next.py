# Databricks notebook source
# MAGIC %md
# MAGIC # 08 RAG エージェント（持ち帰りの課題）
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | 仕様書を自分で分割して索引を作り、検索して答える RAG エージェントを作る流れを知り、別の教材に進む |
# MAGIC | 所要時間 | 約5分（案内のみ）。教材の全体は約2時間20分 |
# MAGIC
# MAGIC ## 07章の Genie Agent との違い
# MAGIC
# MAGIC | | Genie Agent（07章） | 自分で作る RAG エージェント（08章） |
# MAGIC |---|---|---|
# MAGIC | 仕様書の扱い | ボリュームを付けるだけ（解析・索引は Databricks が自動） | `ai_parse_document` → 分割 → Vector Search の索引を自分で作る |
# MAGIC | 調整できること | 指示、サンプルの質問、SQL の例 | 分割の仕方、埋め込みのモデル、検索の方法、プロンプト、評価 |
# MAGIC | 向いている場面 | データと文書をまたいで、すぐ使いたい | 文書の量が多い、答えの質を評価しながら作り込みたい |
# MAGIC
# MAGIC ## 教材
# MAGIC - リポジトリ：`skato-db/databricks-rag-handson`（GitHub）。README の手順に沿って進めます。
# MAGIC - この教材の仕様書（共有スキーマの `spec_docs` ボリューム、`gold_spec_doc_insights`）を、そのまま題材に使えます。
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - 05章（参考、後日）：MDF4 の走行ログを Lakeflow Spark Declarative Pipelines でデコードし、Gold（走行ごとの指標、1秒ごとの集約）にします。02章の CSV と同じ列になります（`docs/data-contract.md`）。
