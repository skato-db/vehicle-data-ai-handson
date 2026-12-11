# Databricks notebook source
# MAGIC %md
# MAGIC # 07 Genie Agent：テーブルと仕様書のボリュームを付け、API で呼ぶ
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | Genie Agent（旧 Genie Space）に、Gold のテーブル・仕様書のボリューム・外部の MCP を付け、「この走行でトルクが制限された理由は？」に、データと仕様書の両方から答えさせる。API で呼び、アプリにつなぐ |
# MAGIC | 所要時間 | 約25分 |
# MAGIC | 前提 | setup.sh が Genie Agent `EV-X 試験データ アシスタント` を作成済み。02・03章の共有の Gold テーブルがあること |
# MAGIC | 状態 | Genie Agents：GA／Agent mode の API：GA（`execution_mode` は Beta）／Unity Gateway：GA／ボリュームのファイルの分析：GA（東京リージョンではアカウント管理者が cross-Geo processing を有効にする必要あり）／MCP の Genie Agent エンドポイント：Public Preview |
# MAGIC
# MAGIC ```
# MAGIC Genie Agent
# MAGIC  ├─ テーブル：gold_trip_summary、gold_daily_energy、test_ledger、gold_spec_doc_insights
# MAGIC  ├─ ボリューム：spec_docs（仕様書の PDF。Databricks が自動で解析・索引付け）
# MAGIC  ├─ MCP：system.ai.github（使うときだけ GitHub を読む）
# MAGIC  └─ 指示：答え方（数値→文書番号と版を添える）、サンプルの質問、SQL の例
# MAGIC 呼び方：Agent mode  POST /api/2.0/genie/agents/{id}/responses（ファイル・MCP も使う、SSE）
# MAGIC         Chat mode   POST /api/2.0/genie/spaces/{id}/start-conversation（テーブルだけ、SQL）
# MAGIC ```

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

# MAGIC %run ./_genie_client

# COMMAND ----------

assert GENIE_AGENT_ID, "Genie Agent の ID がありません。setup.sh を実行してください。"
agent = _w.api_client.do("GET", f"/api/2.0/genie/agents/{GENIE_AGENT_ID}")
res = agent["definition"]["resources"]
print("名前:", agent["display_name"])
print("画面:", f"{_w.config.host}/genie/rooms/{GENIE_AGENT_ID}")
print("テーブル:", [t["identifier"].split(".")[-1] for t in res.get("tables", [])])
print("ボリューム:", [v["path"] for v in res.get("volumes", [])])
print("MCP:", [m["mcp_connection"] for m in res.get("mcp_connections", []) or []])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. まず画面で質問する
# MAGIC 上の「画面」の URL を開き、チャット欄の **Agent mode** を有効にして、次を聞いてみましょう。
# MAGIC - 「トルク制限がいちばん多かった走行はどれ？理由も仕様書から教えて」
# MAGIC - 「EAX-SW 2.3.0 と 2.4.0 で、登坂のモーター温度とトルク制限の回数を比べて。何が変わった？」
# MAGIC - 「回生の割合が 10% 未満の走行を一覧にして。原因は？」
# MAGIC
# MAGIC 答えに、テーブルの数値と、仕様書（文書番号・版・ページ）の引用が出てくるかを見ます。

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. API で呼ぶ（Agent mode）
# MAGIC 答えは Server-Sent Events で少しずつ返ります。途中で Genie が実行した SQL も見えます。

# COMMAND ----------

r = ask_agent(GENIE_AGENT_ID, "走行 EVX02-20261116-02 でトルクが制限された理由は？データの数値と、関係する仕様書・不具合報告の文書番号を挙げて説明して。")
print("状態:", r["status"], " 会話:", r["conversation_id"])
print(r["answer"])

# COMMAND ----------

# MAGIC %md
# MAGIC 同じ会話で続けて聞きます（前の答えを覚えています）。

# COMMAND ----------

r2 = ask_agent(GENIE_AGENT_ID, "その対策のあと、同じ車両の登坂ではどうなった？", conversation_id=r["conversation_id"])
print(r2["answer"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. API で呼ぶ（Chat mode：テーブルだけ、SQL で答える）
# MAGIC 速く、決まった形の答えが欲しいとき（アプリの集計など）は Chat mode を使います。ファイルと MCP は使いません。

# COMMAND ----------

c = ask_chat(GENIE_AGENT_ID, "車両ごとの平均の電費（Wh/km）を教えて")
print("SQL:\n", c["sql"])
print("答え:", c["text"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. 外部の MCP（GitHub）を使う：使うときだけ読む
# MAGIC
# MAGIC 01章の表の区分 A「MCP」です。データを取り込まずに、Genie Agent が必要なときだけ GitHub を読みます。
# MAGIC - Databricks 提供の GitHub コネクタ（`system.ai.github`、Unity Gateway で管理）。既定では公開リポジトリだけを読みます。
# MAGIC - MCP は **Agent mode のときだけ**動き、**人の権限**で動きます（サービスプリンシパルからは使えません）。
# MAGIC - 答えの代わりに「要対応: oauth_login ... https://...」と出たら、その URL を開いて GitHub にサインインし、もう一度実行してください。

# COMMAND ----------

m = ask_agent(GENIE_AGENT_ID, "GitHub の danielhrisca/asammdf リポジトリの最新のリリースの版と日付、主な変更点を3行で教えて。")
print("状態:", m["status"])
print(m["answer"])

# COMMAND ----------

# MAGIC %md
# MAGIC 同じ会話で、テーブル（Gold）と GitHub を組み合わせます。

# COMMAND ----------

m2 = ask_agent(GENIE_AGENT_ID, "いまの asammdf の版で MDF 4.3 の Zstandard 圧縮は読める？うちの登坂の走行ログ（トルク制限が出た走行）を読むときの注意点もあれば。",
               conversation_id=m["conversation_id"])
print(m2["answer"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. 外から呼ぶとき（curl）
# MAGIC ノートブックの外（自分の PC、別のシステム）からは、OAuth（ユーザー：U2M、サービス：M2M）のトークンで呼びます。
# MAGIC
# MAGIC ```bash
# MAGIC curl -N -X POST "https://<ワークスペース>/api/2.0/genie/agents/<Genie Agent の ID>/responses" \
# MAGIC   -H "Authorization: Bearer $(databricks auth token -p <プロファイル> | jq -r .access_token)" \
# MAGIC   -H "Content-Type: application/json" \
# MAGIC   -d '{"input":[{"type":"message","role":"user","content":[{"type":"input_text","text":"トルク制限が多い走行は？"}]}]}'
# MAGIC ```
# MAGIC
# MAGIC - サービスプリンシパルから呼ぶと、MCP のコネクタは使われません（人の権限が要るため）。
# MAGIC - 答えに使われるデータは、呼んだ人の Unity Catalog の権限の範囲だけです。

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. アプリにつなぐ
# MAGIC
# MAGIC ### A. Genie App Builder のアプリにつなぐ（06章のアプリ）
# MAGIC App Builder が作るアプリは AppKit でできていて、既定の App Space では、サインインした人の権限で `genie` の API を使えます。
# MAGIC App Builder で06章のアプリを開き、次のように頼みます（ID は下のセルで表示）。
# MAGIC
# MAGIC > 右下に Genie Agent（ID: `<下に表示>`）に質問できるチャットを付けて。質問と一緒に、選んでいる走行IDを渡して。
# MAGIC
# MAGIC - 2026-12-12 に auto-demo で、App Builder のアプリからこの Genie Agent に質問し、答え（走行ID、回数、報告書にもとづく理由、SQL）が返ることを確かめました。
# MAGIC - この経路は Chat mode です（AppKit の `genie()` プラグイン）。テーブル（`gold_spec_doc_insights` の要約を含む）への質問はこれで足ります。
# MAGIC - 仕様書（ボリューム）や MCP も使う Agent mode が要るときは、次の B のように、サーバー側で `/responses` を呼ぶエンドポイントを足します。

# COMMAND ----------

print("Genie Agent の ID:", GENIE_AGENT_ID)

# COMMAND ----------

# MAGIC %md
# MAGIC ### B. AppKit の例（コードで書く）
# MAGIC App Builder が使えない環境や、Agent mode を使いたいときの例です。`databricks apps init --features genie` で雛形を作り、次を足します。
# MAGIC
# MAGIC `databricks.yml`（アプリのリソースに Genie Agent を付ける）
# MAGIC ```yaml
# MAGIC resources:
# MAGIC   apps:
# MAGIC     trip_review:
# MAGIC       name: ev-x-trip-review
# MAGIC       source_code_path: ./src/app
# MAGIC       user_api_scopes: [dashboards.genie]
# MAGIC       resources:
# MAGIC         - name: genie-space
# MAGIC           genie_space: {name: ev-x-agent, space_id: <Genie Agent の ID>, permission: CAN_RUN}
# MAGIC ```
# MAGIC
# MAGIC `server/server.ts`（Chat mode は `genie()` プラグイン。Agent mode は独自のエンドポイントで、サインインした人のトークンを使って中継）
# MAGIC ```typescript
# MAGIC import { createApp, server, analytics, genie } from "@databricks/appkit";
# MAGIC
# MAGIC const app = await createApp({ plugins: [server(), analytics(), genie()] });
# MAGIC app.server.post("/api/agent", async (req, res) => {
# MAGIC   const token = req.header("x-forwarded-access-token");          // サインインした人のトークン
# MAGIC   const r = await fetch(`https://${process.env.DATABRICKS_HOST}/api/2.0/genie/agents/${process.env.DATABRICKS_GENIE_SPACE_ID}/responses`, {
# MAGIC     method: "POST",
# MAGIC     headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
# MAGIC     body: JSON.stringify({ input: [{ type: "message", role: "user", content: [{ type: "input_text", text: req.body.question }] }],
# MAGIC                            conversation_id: req.body.conversationId }),
# MAGIC   });
# MAGIC   res.setHeader("Content-Type", "text/event-stream");
# MAGIC   for await (const chunk of r.body!) res.write(chunk);           // SSE をそのまま流す
# MAGIC   res.end();
# MAGIC });
# MAGIC ```
# MAGIC
# MAGIC 画面は `@databricks/appkit-ui/react` の `GenieChat`（Chat mode）か、`/api/agent` を呼ぶ自前の部品にします。
# MAGIC
# MAGIC ## 次に見るもの
# MAGIC - **08章**：RAG のエージェントを作る（別の教材への案内）
