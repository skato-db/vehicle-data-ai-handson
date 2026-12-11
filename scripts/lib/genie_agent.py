"""Genie Agent（旧 Genie Space）を「探して、なければ作る、あれば更新」する。

API: /api/2.0/genie/agents（definition 形式）。表示名で探す。
CLI 1.29 以上ならバンドルの genie_agents でも書けるが、教材は古い CLI でも流せるよう API で行う。
"""

from __future__ import annotations

import hashlib

from dbx import Dbx, log

DISPLAY_NAME = "EV-X 試験データ アシスタント"


def _id(key: str) -> str:
    return hashlib.md5(key.encode()).hexdigest()


INSTRUCTION = """あなたは試験車 EV-X（架空。車両ID EVX01〜EVX03）の評価走行の振り返りを手伝うアシスタントです。日本語で答えます。

テーブル：
- gold_trip_summary：1行＝1走行。trip_id（例 EVX02-20261116-02）、scenario（city/highway/hill_climb/accel_decel/regen/low_mu）、電費 efficiency_wh_per_km、回生の割合 regen_ratio（0〜1）、最高温度、トルク制限の回数 torque_limit_events と時間 torque_limit_s、スリップ slip_events、故障フラグ fault_flag_count、ECU のソフトの版 ecu_sw_version、評価項目 evaluation_item。フラグ列 is_torque_limited / is_low_regen / is_high_slip / has_fault。
- gold_daily_energy：1行＝1日×1車両。電力量（kWh）と電費（Wh/km）、回生の割合。
- test_ledger：試験台帳。test_id、試験日、車両、評価シナリオ、評価項目、ソフトの版。
- gold_spec_doc_insights：仕様書・報告書の日本語の要約と要点（doc_no、rev、doc_type、関連する走行ID trip_ids、要求ID requirement_ids）。

ボリューム spec_docs：制御仕様書（EVX-C-xxx、版 rev）、要求仕様書（EVX-R-xxx、要求ID REQ-xxx）、試験手順書（EVX-TP）、試験報告書（EVX-TR）、不具合報告（DR-2026-xxx）、DRBFM、技術動向メモ（TM）。

答え方：
- 「なぜ」を聞かれたら、まずテーブルで事実（数値、走行ID、ソフトの版）を確かめ、次に仕様書・不具合報告で理由を探し、文書番号と版を添えて答える。
- 電費は Wh/km、回生の割合は % で示す。電力量は energy_net_kwh（正味）を使う。
- 同じ文書番号に旧版と新版があるときは、新しい版を優先し、違いを説明する。
- 数値を推測しない。データにないことは「データにない」と言う。"""


def build_definition(catalog: str, schema: str, docs_volume: str, mcp_connections: list[str]) -> dict:
    fq = f"{catalog}.{schema}"
    tables = [
        {
            "identifier": f"{fq}.gold_daily_energy",
            "description": "1日×1車両の電力量・電費・回生の割合。1日の電費の推移やランキングに使う。",
        },
        {
            "identifier": f"{fq}.gold_spec_doc_insights",
            "description": "仕様書・報告書（PDF）を ai_parse_document と ai_query で要約した表。文書番号・版・要点・関連する走行ID。",
        },
        {
            "identifier": f"{fq}.gold_trip_summary",
            "description": "1行＝1走行の指標。トルク制限・スリップ・回生・故障フラグの仕込みを見るときの中心の表。",
        },
        {
            "identifier": f"{fq}.test_ledger",
            "description": "試験台帳。試験ID、評価シナリオ、評価項目、ECU のソフトの版。",
        },
    ]
    tables.sort(key=lambda t: t["identifier"])
    samples = [
        "トルク制限がいちばん多かった走行はどれ？理由も仕様書から教えて",
        "EAX-SW 2.3.0 と 2.4.0 で、登坂のモーター温度とトルク制限の回数を比べて",
        "回生の割合が 10% 未満の走行を一覧にして。原因は？",
        "故障フラグが立った走行と、その不具合報告の内容は？",
        "車両ごとの1日の電費の推移を見せて",
    ]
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
                [{"id": _id("sq" + q), "question": q} for q in samples], key=lambda x: x["id"]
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


def find_agent(d: Dbx, display_name: str = DISPLAY_NAME) -> dict | None:
    token = None
    while True:
        path = "/api/2.0/genie/agents?page_size=100" + (f"&page_token={token}" if token else "")
        r = d.api("get", path)
        for a in r.get("genie_agents", []):
            if a.get("display_name") == display_name:
                return a
        token = r.get("next_page_token")
        if not token:
            return None


def upsert_agent(
    d: Dbx,
    catalog: str,
    schema: str,
    docs_volume: str,
    warehouse_id: str,
    parent_path: str | None,
    mcp_connections: list[str],
    agent_id: str | None = None,
) -> str:
    definition = build_definition(catalog, schema, docs_volume, mcp_connections)
    body = {
        "display_name": DISPLAY_NAME,
        "description": "EV-X（架空）の評価走行の走行サマリーと仕様書群に答える。ハンズオン教材 vehicle-data-ai-handson。",
        "warehouse_id": warehouse_id,
        "definition": definition,
    }
    existing = None
    if agent_id:
        existing = d.api("get", f"/api/2.0/genie/agents/{agent_id}", check=False)
    if existing is None:
        existing = find_agent(d)
    if existing:
        aid = existing["name"].split("/")[-1]
        d.api("patch", f"/api/2.0/genie/agents/{aid}?update_mask=description,warehouse_id,definition", body)
        log(f"Genie Agent updated: {aid}")
        return aid
    if parent_path:
        body["parent_path"] = parent_path
    r = d.api("post", "/api/2.0/genie/agents", body)
    aid = r["name"].split("/")[-1]
    log(f"Genie Agent created: {aid}")
    return aid


def grant_run(d: Dbx, agent_id: str, group: str) -> None:
    """受講者のグループに CAN_RUN を付ける（Genie Agent の ACL は genie space の権限 API）。"""
    body = {"access_control_list": [{"group_name": group, "permission_level": "CAN_RUN"}]}
    r = d.api("patch", f"/api/2.0/permissions/genie/{agent_id}", body, check=False)
    log(
        f"Genie Agent CAN_RUN -> {group}: {'ok' if r is not None else 'skipped (権限 API 失敗。UI で共有してください)'}"
    )
