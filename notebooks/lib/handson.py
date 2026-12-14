"""ハンズオンのノートブックが共通で使う関数（ノートブックから import する普通の Python ファイル）。

- 設定（カタログ、S3 のパスなど）の保存と読み込み
- 受講者ごとの名前の決まり
- Genie Agent の定義と、作成・更新
"""

from __future__ import annotations

import hashlib
import json
import os
import re

# ---------------------------------------------------------------- 設定と名前

#: 設定の既定値。00_setup のウィジェットで変えられる。
DEFAULTS = {
    "catalog": "",  # 必須：受講者全員で使うカタログ（管理者が用意）
    "s3_base": "",  # 必須：外部ロケーションの中の S3 のパス（例 s3://my-bucket/vehicle-handson）
    "schema_prefix": "vehicle_handson_",  # 自分のスキーマ名の接頭辞。スキーマ名は <接頭辞><自分の名前>
    "llm_endpoint": "",  # 空なら、使えるものから自動で選ぶ
    "warehouse_id": "",  # 空なら、使える SQL ウェアハウスから自動で選ぶ
    "mcp_connection": "",  # 任意：Genie Agent に付ける MCP（例 system.ai.github）
}

#: ジョブなどの名前の接頭辞
NAME_PREFIX = "vehicle-handson"

#: LLM を自動で選ぶときの、好む順（名前にこの文字列を含むもの。同じ順位なら名前の新しそうなもの）
LLM_PREFERENCE = ("claude-sonnet", "claude-opus", "claude", "gpt", "gemini", "llama")


def user_key(email: str) -> str:
    """メールアドレスから、名前に使える短い文字列を作る（taro.yamada@example.com → taro_yamada）。"""
    return re.sub(r"[^0-9a-z]+", "_", email.split("@")[0].lower()).strip("_")


def config_path(email: str) -> str:
    """自分の設定ファイルの場所（ワークスペースの自分のホーム。どのノートブックからも同じ場所）。"""
    return f"/Workspace/Users/{email}/.vehicle_handson/config.json"


def load_config(email: str) -> dict:
    p = config_path(email)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return {**DEFAULTS, **json.load(f)}
    return dict(DEFAULTS)


def save_config(email: str, cfg: dict) -> str:
    p = config_path(email)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return p


def derived(cfg: dict, email: str) -> dict:
    """設定から、スキーマ名・ボリュームのパスなど、決まった名前を作る。"""
    key = user_key(email)
    schema = cfg.get("schema") or f"{cfg['schema_prefix']}{key}"
    vol = f"/Volumes/{cfg['catalog']}/{schema}"
    return {
        "user_key": key,
        "schema": schema,
        # 外部ボリューム landing の実体（S3）。カタログとスキーマごとに別のパスにする
        # （外部ボリュームは、ほかの外部ボリュームと同じ場所や、その上下の場所を使えないため）
        "landing_url": cfg["s3_base"].rstrip("/") + f"/{cfg['catalog']}/{schema}/",
        "landing": f"{vol}/landing",  # 外部ボリューム（S3）：CSV と PDF が届く場所
        "work": f"{vol}/work",  # マネージドボリューム：元データの控え
        "spec_docs": f"{vol}/spec_docs",  # マネージドボリューム：Genie Agent が読む仕様書の PDF
        # ジョブ・Genie Agent・ダッシュボードの名前。スキーマごとに別の名前にする（名前で探して作り直す・消す）
        "job_name": f"{NAME_PREFIX}-{schema}",
        "agent_name": f"EV-X 試験データ アシスタント（{schema}）",
        "dashboard_name": f"EV-X 走行の振り返り（{schema}）",
        # 付録 A4 の SDP のパイプラインと、その表を作るスキーマ
        "pipeline_name": f"{NAME_PREFIX}-sdp-{schema}",
        "sdp_schema": f"{schema}_sdp",
    }


def pick_llm(endpoints: list[dict], preferred: str = "") -> str:
    """使う LLM のエンドポイントを選ぶ。

    endpoints は {"name", "task", "ready", "foundation_model"} の一覧（00_setup がワークスペースから集める）。
    preferred があればそれを使う。なければ、準備ができているチャット用の基盤モデル（Databricks が用意した
    Foundation Model APIs）から、LLM_PREFERENCE の順に選ぶ。特定の名前には頼らない。
    """
    if preferred:
        return preferred
    chat = [e["name"] for e in endpoints if e["task"] == "llm/v1/chat" and e["ready"] and e["foundation_model"]]
    if not chat:
        raise ValueError("使える LLM のエンドポイントがありません。00_setup の入力欄 llm_endpoint に名前を入れてください。")

    def rank(name: str) -> tuple[int, list[int]]:
        hit = [i for i, k in enumerate(LLM_PREFERENCE) if k in name]
        # 名前の中の数字を版として比べ、新しい版を先にする（5-5 は 5 より、5 は 4-8 より新しい）
        version = [-int(x) for x in re.findall(r"\d+", name)] + [1]
        return (hit[0] if hit else len(LLM_PREFERENCE), version)

    return sorted(chat, key=rank)[0]


# ---------------------------------------------------------------- Genie Agent


def _id(key: str) -> str:
    """Genie Agent の定義の中で使う ID（32 桁の16進数）。同じ文字列からは同じ ID になる。"""
    return hashlib.md5(key.encode()).hexdigest()


INSTRUCTION = """あなたは試験車 EV-X（架空。車両ID EVX01〜EVX03）の評価走行の振り返りを手伝うアシスタントです。日本語で答えます。

テーブル：
- gold_trip_summary：1行＝1走行。trip_id（例 EVX02-20261116-02）、scenario（city/highway/hill_climb/accel_decel/regen/low_mu）、電費 efficiency_wh_per_km、回生の割合 regen_ratio（0〜1）、最高温度、トルク制限の回数 torque_limit_events と時間 torque_limit_s、スリップ slip_events、故障フラグ fault_flag_count、ECU のソフトの版 ecu_sw_version、評価項目 evaluation_item。フラグ列 is_torque_limited / is_low_regen / is_high_slip / has_fault。
- gold_daily_energy：1行＝1日×1車両。電力量（kWh）と電費（Wh/km）、回生の割合。
- test_ledger：試験台帳。test_id、試験日、車両、評価シナリオ、評価項目、ソフトの版。
- spec_docs_summary：仕様書・報告書の日本語の要約（file_name、doc_type、summary_ja）。file_name は <文書番号>_<内容>_rev<版>。

ボリューム spec_docs：制御仕様書（EVX-C-xxx、版 rev）、要求仕様書（EVX-R-xxx、要求ID REQ-xxx）、試験手順書（EVX-TP）、試験報告書（EVX-TR）、不具合報告（DR-2026-xxx）、DRBFM、技術動向メモ（TM）。

答え方：
- 「なぜ」を聞かれたら、まずテーブルで事実（数値、走行ID、ソフトの版）を確かめ、次に仕様書・不具合報告で理由を探し、文書番号と版を添えて答える。
- 電費は Wh/km、回生の割合は % で示す。電力量は energy_net_kwh（正味）を使う。
- 同じ文書番号に旧版と新版があるときは、新しい版を優先し、違いを説明する。
- 数値を推測しない。データにないことは「データにない」と言う。"""

TABLE_DESCRIPTIONS = {
    "gold_daily_energy": "1日×1車両の電力量・電費・回生の割合。1日の電費の推移やランキングに使う。",
    "gold_trip_summary": "1行＝1走行の指標。トルク制限・スリップ・回生・故障フラグの仕込みを見るときの中心の表。",
    "spec_docs_summary": "仕様書・報告書（PDF）を ai_parse_document と ai_query で日本語に要約した表。ファイル名に文書番号と版が入る。",
    "test_ledger": "試験台帳。試験ID、評価シナリオ、評価項目、ECU のソフトの版。",
}

SAMPLE_QUESTIONS = [
    "トルク制限がいちばん多かった走行はどれ？理由も仕様書から教えて",
    "EAX-SW 2.3.0 と 2.4.0 で、登坂のモーター温度とトルク制限の回数を比べて",
    "回生の割合が 10% 未満の走行を一覧にして。原因は？",
    "故障フラグが立った走行と、その不具合報告の内容は？",
    "車両ごとの1日の電費の推移を見せて",
]


def build_definition(catalog: str, schema: str, docs_volume: str, mcp_connections: list[str]) -> dict:
    """Genie Agent の定義（definition）を作る。

    API の決まり：リストは決まった順に並べる（tables は identifier の順、その他は id の順）。
    ID は 32 桁の16進数で、エージェントの中で重ならないこと。
    """
    fq = f"{catalog}.{schema}"
    tables = sorted(
        [{"identifier": f"{fq}.{name}", "description": desc} for name, desc in TABLE_DESCRIPTIONS.items()],
        key=lambda t: t["identifier"],
    )
    sqls = [
        (
            "トルク制限の多い走行の上位",
            f"SELECT trip_id, vehicle_id, ecu_sw_version, max_motor_temp_c, torque_limit_events, "
            f"torque_limit_s FROM {fq}.gold_trip_summary WHERE torque_limit_events > 0 "
            f"ORDER BY torque_limit_events DESC, torque_limit_s DESC LIMIT 10",
        ),
        (
            "ソフトの版ごとの登坂の比較",
            f"SELECT ecu_sw_version, count(*) AS trips, round(avg(max_motor_temp_c),1) AS avg_max_motor_temp_c, "
            f"round(avg(torque_limit_events),1) AS avg_torque_limit_events FROM {fq}.gold_trip_summary "
            f"WHERE scenario = 'hill_climb' GROUP BY ecu_sw_version ORDER BY ecu_sw_version",
        ),
    ]
    definition = {
        "config": {
            "sample_questions": sorted(
                [{"id": _id("sq" + q), "question": q} for q in SAMPLE_QUESTIONS], key=lambda x: x["id"]
            )
        },
        "resources": {
            "tables": tables,
            "volumes": [
                {
                    "path": docs_volume.rstrip("/") + "/",
                    "description": "架空の機種 EVX の仕様書群（PDF）。フォルダは種類ごと（control_spec、requirement、test_procedure、"
                    "test_report、defect、drbfm、tech_memo）。ファイル名は <文書番号>_<内容>_rev<版>.pdf。"
                    "トルク制限・回生・スリップ・故障フラグの理由や要求ID、試験の判定を調べるときに引用する。",
                }
            ],
        },
        "instructions": {
            "text_instruction": {"id": _id("ti"), "content": INSTRUCTION},
            "example_question_sqls": sorted(
                [{"id": _id("ex" + q), "question": q, "sql": s} for q, s in sqls], key=lambda x: x["id"]
            ),
        },
    }
    if mcp_connections:
        definition["resources"]["mcp_connections"] = [{"mcp_connection": m} for m in sorted(mcp_connections)]
    return definition


def find_agent_id(api, display_name: str) -> str:
    """表示名が同じ Genie Agent の ID を返す（なければ空）。api は WorkspaceClient().api_client.do。"""
    token = ""
    while True:
        r = api("GET", "/api/2.0/genie/agents", query={"page_size": 100, **({"page_token": token} if token else {})})
        for a in r.get("genie_agents", []):
            if a.get("display_name") == display_name:
                return a["name"].split("/")[-1]
        token = r.get("next_page_token", "")
        if not token:
            return ""


def upsert_agent(api, display_name: str, warehouse_id: str, definition: dict, agent_id: str = "") -> str:
    """Genie Agent を作る（同じ表示名があれば更新する）。api は WorkspaceClient().api_client.do。ID を返す。"""
    body = {
        "display_name": display_name,
        "description": "EV-X（架空）の評価走行の走行サマリーと仕様書群に答える（ハンズオン教材）。",
        "warehouse_id": warehouse_id,
        "definition": definition,
    }
    if agent_id:
        try:
            api("GET", f"/api/2.0/genie/agents/{agent_id}")
        except Exception:  # noqa: BLE001  消されていたら作り直す
            agent_id = ""
    agent_id = agent_id or find_agent_id(api, display_name)  # 同じ名前のものがあれば、それを更新する
    if agent_id:
        api("PATCH", f"/api/2.0/genie/agents/{agent_id}?update_mask=description,warehouse_id,definition", body=body)
        return agent_id
    r = api("POST", "/api/2.0/genie/agents", body=body)
    return r["name"].split("/")[-1]
