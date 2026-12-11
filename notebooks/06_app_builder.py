# Databricks notebook source
# MAGIC %md
# MAGIC # 06 Genie App Builder で、走行の振り返りアプリを作る
# MAGIC
# MAGIC | 項目 | 内容 |
# MAGIC |---|---|
# MAGIC | 目的 | コードを書かずに、言葉で指示して、Gold の表から走行の振り返りアプリ（電費の推移、ランキング、仕込みのある走行の一覧）を作る |
# MAGIC | 所要時間 | 約25分 |
# MAGIC | 前提 | 02章の Gold があること（共有スキーマの `gold_daily_energy`・`gold_trip_summary`） |
# MAGIC | 状態 | Genie App Builder・App Spaces：**Beta**（ワークスペースの管理者が Previews ページで **Governed agentic app-building** を有効にする） |
# MAGIC
# MAGIC この章で使う機能：
# MAGIC - **Databricks Apps**：Databricks の中で動く Web アプリ。データの権限は Unity Catalog で管理され、サインインした人の権限で表を読めます
# MAGIC - **Genie App Builder**：作りたいアプリを日本語などの言葉で説明すると、AI がアプリ（画面とデータの読み出し）を作り、プレビューで動かしながら直せる機能
# MAGIC - **App Space**：アプリを作る場所の単位。誰が作れるか、アプリがどのデータ・操作を使えるかを、管理者がまとめて決めます
# MAGIC - **AI/BI ダッシュボード**：SQL の結果をグラフや表にして共有できる、Databricks のダッシュボード
# MAGIC
# MAGIC 参考：Databricks Apps（[AWS](https://docs.databricks.com/aws/ja/dev-tools/databricks-apps/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/databricks-apps/)）、Genie App Builder（[AWS](https://docs.databricks.com/aws/ja/dev-tools/databricks-apps/genie-app-builder)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/databricks-apps/genie-app-builder)）、App Spaces（[AWS](https://docs.databricks.com/aws/ja/dev-tools/databricks-apps/app-spaces)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dev-tools/databricks-apps/app-spaces)）、AI/BI ダッシュボード（[AWS](https://docs.databricks.com/aws/ja/dashboards/)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/dashboards/)）
# MAGIC
# MAGIC > このノートブックは手順書です。操作はワークスペースの画面で行います。「0. 使えるか確かめる」のセルで、使えるかどうかを確かめられます。
# MAGIC > 使えない環境では、[代わりの手順](#代わりの手順) に進んでください。

# COMMAND ----------

# MAGIC %run ./_config

# COMMAND ----------

# MAGIC %md
# MAGIC ## 0. 使えるか確かめる
# MAGIC App Space（アプリを作る場所。権限と費用の枠）が見えれば、Genie App Builder が使えます。

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
try:
    # 自分が見える App Space の一覧を取る（Beta が無効なワークスペースではエラーか空になる）
    spaces = w.api_client.do("GET", "/api/2.0/app-spaces").get("spaces", [])
    for s in spaces:
        print(s["name"], s.get("status", {}).get("state"), "scopes:", ", ".join(s.get("user_api_scopes", [])))
    APP_BUILDER = bool(spaces)
except Exception as e:  # noqa: BLE001
    APP_BUILDER = False
    print("App Space が見えません:", str(e)[:200])
print("Genie App Builder:", "使える" if APP_BUILDER else "使えない → 代わりの手順へ")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. アプリを作る（画面の操作）
# MAGIC
# MAGIC 1. 左のメニューの **アプリ**（Apps）を開き、左のナビゲーションの **ビルド**（Build、ベータ版）を押します。
# MAGIC 2. 「何を作成しますか？」の下で、App Space が **default-app-space** になっていることを確かめます。
# MAGIC 3. **自動命名** を押し、名前に `ev-x-trip-review-<自分の名前>` と入れます（名前に社名・顧客名は入れないでください）。
# MAGIC 4. 下の「最初のプロンプト」を貼って **送信** を押します。初回はアプリの環境の準備があり、できあがるまで 5〜7 分かかります。
# MAGIC 5. 右側の **プレビュー** に、実際のデータでアプリが表示されます。サインインを求められたら、別のタブでサインインします（ポップアップを許可してください）。
# MAGIC 6. 下の「追加のプロンプト」で1つずつ直していきます。
# MAGIC 7. 問題なければ右上の **デプロイ**（Publish）を押します。
# MAGIC
# MAGIC 「ビルド」の画面（作りたいアプリを説明する）：
# MAGIC
# MAGIC ![Genie App Builder のビルドの画面](./images/06_app_builder_build.png)
# MAGIC
# MAGIC できあがったアプリのプレビュー（左がチャットでの指示、右がプレビュー）：
# MAGIC
# MAGIC ![Genie App Builder のプレビュー](./images/06_app_builder_preview.png)
# MAGIC
# MAGIC プレビューの右下のチャットで Genie Agent に質問した例（答えに走行ID・回数・報告書にもとづく理由が出る）：
# MAGIC
# MAGIC ![App Builder のアプリから Genie Agent に質問](./images/06_app_builder_chat.png)
# MAGIC
# MAGIC > 2026-12-12 に auto-demo で確かめた結果：下のプロンプト1回で、数字（電力量の合計 313.6 kWh、平均の電費 176.5 Wh/km、109 走行）、
# MAGIC > 車両ごとの電費の折れ線、電費の悪い走行の上位10件、Genie Agent に質問できるチャットが、約7分でできました。
# MAGIC > チャットで「トルク制限がいちばん多かった走行はどれ？理由も教えて」と聞くと、EVX03-20261126-02（9回）と、報告書 EVX-TR-2026-1201 にもとづく理由が返りました。
# MAGIC
# MAGIC ### 最初のプロンプト（短く始める）
# MAGIC 次のセルを実行すると、自分の環境の表の名前を入れたプロンプトが表示されます。

# COMMAND ----------

# 自分の環境のカタログ・スキーマ名と Genie Agent の ID を入れたプロンプトを作る
T = f"{CATALOG}.{SHARED}"
print(f"""試験車の走行を振り返る1ページのアプリを作ってください。
- データ：{T}.gold_daily_energy（1日×車両の電力量と電費）と {T}.gold_trip_summary（1行＝1走行）
- 上に、期間の電力量の合計（energy_net_kwh）、平均の電費（efficiency_wh_per_km、Wh/km）、走行数の3つの数字
- 真ん中に、車両ごとの1日の電費の折れ線（X：trip_date、Y：efficiency_wh_per_km、色：vehicle_id）
- 下に、電費の悪い走行のランキング（悪い順に上位10件、trip_id、scenario、efficiency_wh_per_km、ecu_sw_version）
- 車両の絞り込み（既定はすべて）
- 右下に、Genie Agent（ID: {GENIE_AGENT_ID or '07章で表示'}）に質問できるチャット
- 画面の文字は日本語""")

# COMMAND ----------

# MAGIC %md
# MAGIC ### 追加のプロンプト（1つずつ）
# MAGIC
# MAGIC 1. 「仕込みのある走行」タブを追加して。`gold_trip_summary` の `is_torque_limited`・`is_high_slip`・`is_low_regen`・`has_fault` のどれかが true の走行を表にして、理由の列（トルク制限／スリップ／低い回生／故障フラグ）を付けて。
# MAGIC 2. 登坂（scenario = 'hill_climb'）について、ソフトの版（ecu_sw_version）ごとに、最高モーター温度とトルク制限の回数の平均を棒グラフで比べて。
# MAGIC 3. 走行の行を押したら、その走行の指標を右側にカードで出して。
# MAGIC 4. チャットに質問するとき、ランキングで選んでいる走行IDも一緒に渡して。
# MAGIC
# MAGIC ### うまくいかないとき
# MAGIC - プレビューが「Connecting to compute」のまま：ブラウザから `*.databricksapps.com` に接続できていません（IP アクセスリスト、Private Link）。
# MAGIC - 表が見えない：アプリは**サインインした人の権限**で表を読みます。自分が `SELECT` 権限を持っているか確かめます。
# MAGIC - default-app-space では、作ったアプリを自分で共有できません。管理者に共有してもらいます。
# MAGIC - グラフの軸やチャットの一部（「Trip Date」「Send」など）は英語のまま残ります。標準の部品の表示のためです。
# MAGIC
# MAGIC ### 地図と時系列について
# MAGIC 1秒ごとの位置と信号（GPS・モーター温度など）は、MDF4 から作る Gold（05章、後日）で入ります。いまの CSV は走行ごとの要約なので、地図は 05章の後で追加します。

# COMMAND ----------

# MAGIC %md
# MAGIC ## 代わりの手順
# MAGIC Genie App Builder が使えない環境（Beta が有効でない、リージョンが対象外、など）では、次のどちらかを使います。
# MAGIC
# MAGIC | 代わり | できること | 準備 |
# MAGIC |---|---|---|
# MAGIC | **A. AI/BI ダッシュボード**（SQL の結果をグラフにして共有する画面） `EV-X 走行の振り返り` | 電費の推移、シナリオごとの電費、仕込みのある走行の表。Genie で質問もできる | setup.sh がバンドルで作成済み（下のセルでリンクを表示） |
# MAGIC | **B. AppKit のアプリ（コードで作る）** | App Builder と同じしくみ（AppKit）のアプリを、自分で書いてデプロイする | 07章の「AppKit の例」 |

# COMMAND ----------

# setup.sh がバンドルで作ったダッシュボードの ID（handson_env.json に記録してある）
dash_id = ENV.get("dashboard_id")
if dash_id:
    print(f"A. ダッシュボード: {w.config.host}/dashboardsv3/{dash_id}/published")
else:
    print("ダッシュボードの ID がありません（setup.sh の job の手順で作られます）")

# COMMAND ----------

# MAGIC %md
# MAGIC 代わりのダッシュボードの画面：
# MAGIC
# MAGIC ![AI/BI ダッシュボード EV-X 走行の振り返り](./images/06_dashboard.png)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 次に見るもの
# MAGIC - **07章**：setup.sh で作成済みの Genie Agent を使い、API でアプリやノートブックから呼び出します
