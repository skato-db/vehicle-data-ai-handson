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
# MAGIC
# MAGIC この章で使う機能：
# MAGIC - **Genie Agent（旧 Genie Space）**：テーブル・文書・指示を登録しておくと、業務の言葉の質問に、SQL を書いて答えてくれる対話型の分析アシスタント
# MAGIC - **Chat mode**：質問を1本の SQL にして、テーブルから答えるモード（速い・決まった形）
# MAGIC - **Agent mode**：複数の手順を考えながら、テーブル・ボリュームの文書・外部ツールを組み合わせて調べ、引用つきのレポートで答えるモード
# MAGIC - **ボリュームのファイルの分析**：ボリュームを付けるだけで、Databricks が PDF などを自動で解析・索引付けし、Agent mode の答えに使えるようにする機能
# MAGIC - **MCP コネクタ**：GitHub や Slack などの外部サービスを、Genie Agent が必要なときだけ呼び出すための接続（Unity Gateway で権限を管理）
# MAGIC - **Server-Sent Events（SSE）**：サーバーが答えを少しずつ送ってくる HTTP の形式。長く考える Agent mode の途中経過を受け取れます
# MAGIC
# MAGIC 参考：Genie Agents（[AWS](https://docs.databricks.com/aws/ja/genie-agents/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/)）、ボリュームのファイルの分析（[AWS](https://docs.databricks.com/aws/ja/genie-agents/volumes)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/volumes)）、MCP のツールとソースをつなぐ（[AWS](https://docs.databricks.com/aws/ja/genie-agents/external-tools)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/external-tools)）、Genie Agents の API（[AWS](https://docs.databricks.com/aws/ja/genie-agents/conversation-api)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/conversation-api)）、API で Genie Agent を管理する（[AWS](https://docs.databricks.com/aws/ja/genie-agents/manage-using-api)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/manage-using-api)）

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

# MAGIC %run ./_genie_client

# COMMAND ----------

assert GENIE_AGENT_ID, "Genie Agent の ID がありません。setup.sh を実行してください。"
# Genie Agent の定義（付けてあるテーブル・ボリューム・MCP・指示）を API で読む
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
# MAGIC
# MAGIC Genie Agent の画面（ソースにテーブル・ボリューム・MCP が付いている）：
# MAGIC
# MAGIC ![Genie Agent のソース](./images/07_genie_agent_sources.png)
# MAGIC
# MAGIC Agent mode での答えの例：
# MAGIC
# MAGIC ![Genie Agent の Agent mode の答え](./images/07_genie_agent_answer.png)

# COMMAND ----------

# MAGIC %md
# MAGIC ### 画面での操作：Genie Agent を自分で作るとき
# MAGIC
# MAGIC この章の Genie Agent は setup.sh が API で作りました。画面で同じものを作るときは、次の手順です。
# MAGIC
# MAGIC 1. 左のメニューの **Genieエージェント** → 右上の **新規** を押します。
# MAGIC 2. 「Genieエージェントに何を実行させますか？」が出たら、作りたい内容を書いて送るか（Genie が表を探して下書きを作る）、
# MAGIC    下の **Connect sources manually** を押して自分で表を選びます。
# MAGIC
# MAGIC    ![新規の Genie エージェント](./images/07_ui_new_agent.png)
# MAGIC
# MAGIC 3. **データの接続** で `vehicle_handson.gold` などと検索し、`gold_trip_summary`・`gold_daily_energy`・`gold_spec_doc_insights`・`test_ledger` を選んで **手動で作成** を押します。
# MAGIC
# MAGIC    ![データの接続で表を選ぶ](./images/07_ui_connect_data.png)
# MAGIC
# MAGIC 4. 右上の **設定する** → **リソース** で、**ナレッジを追加**（＋追加）からボリューム `spec_docs` を、**コネクター** の **＋追加** から **GitHub** を付けます。
# MAGIC    ボリュームは「Synced」になると（Databricks が PDF を解析し終えると）答えに使えます。
# MAGIC 5. **指示** タブに答え方（例：数値を確かめてから文書番号と版を添える）、**例** タブにサンプルの質問や SQL の例を入れます。
# MAGIC 6. チャットの入力欄の左下が **エージェント**（Agent mode）になっていることを確かめて質問します。
# MAGIC
# MAGIC 参考：Genie Agent を作る（[AWS](https://docs.databricks.com/aws/ja/genie-agents/set-up)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/set-up)）

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. API で呼ぶ（Agent mode）
# MAGIC 答えは Server-Sent Events（SSE）で少しずつ返ります。途中で Genie が実行した SQL も見えます。
# MAGIC 呼び出しの中身は `_genie_client` ノートブックの `ask_agent` 関数にあります。

# COMMAND ----------

# 新しい会話を始めて質問する（conversation_id を渡さない）
r = ask_agent(GENIE_AGENT_ID, "走行 EVX02-20261116-02 でトルクが制限された理由は？データの数値と、関係する仕様書・不具合報告の文書番号を挙げて説明して。")
print("状態:", r["status"], " 会話:", r["conversation_id"])
print(r["answer"])

# COMMAND ----------

# MAGIC %md
# MAGIC 同じ会話で続けて聞きます（前の答えを覚えています）。

# COMMAND ----------

# 同じ会話の続き：前の答えの conversation_id を渡すと、文脈を覚えたまま答える
r2 = ask_agent(GENIE_AGENT_ID, "その対策のあと、同じ車両の登坂ではどうなった？", conversation_id=r["conversation_id"])
print(r2["answer"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. API で呼ぶ（Chat mode：テーブルだけ、SQL で答える）
# MAGIC 速く、決まった形の答えが欲しいとき（アプリの集計など）は Chat mode を使います。ファイルと MCP は使いません。

# COMMAND ----------

# Chat mode：Databricks SDK の genie API。答えの SQL と文章が返る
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

# GitHub について聞くと、Agent mode が MCP の GitHub ツールを呼ぶ（[MCP] の行に出る）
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
# MAGIC
# MAGIC 参考：OAuth でのユーザーの認証（U2M）（[AWS](https://docs.databricks.com/aws/ja/dev-tools/auth/oauth-u2m)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/auth/oauth-u2m)）、サービスプリンシパルの認証（M2M）（[AWS](https://docs.databricks.com/aws/ja/dev-tools/auth/oauth-m2m)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/auth/oauth-m2m)）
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
# MAGIC
# MAGIC ![App Builder のアプリから Genie Agent に質問](./images/06_app_builder_chat.png)
# MAGIC
# MAGIC - この経路は Chat mode です（AppKit の `genie()` プラグイン）。テーブル（`gold_spec_doc_insights` の要約を含む）への質問はこれで足ります。
# MAGIC - 仕様書（ボリューム）や MCP も使う Agent mode が要るときは、次の B のように、サーバー側で `/responses` を呼ぶエンドポイントを足します。

# COMMAND ----------

print("Genie Agent の ID:", GENIE_AGENT_ID)

# COMMAND ----------

# MAGIC %md
# MAGIC ### B. AppKit の例（コードで書く）
# MAGIC **AppKit**：Databricks Apps を TypeScript と React で作るためのフレームワーク。Genie・SQL・Lakebase などにつなぐ部品（プラグイン）がそろっています。
# MAGIC
# MAGIC 参考：Databricks Apps の Genie（[AWS](https://docs.databricks.com/aws/ja/dev-tools/databricks-apps/genie)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/databricks-apps/genie)）、Databricks Apps（[AWS](https://docs.databricks.com/aws/ja/dev-tools/databricks-apps/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/databricks-apps/)）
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
