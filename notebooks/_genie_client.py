# Databricks notebook source
# MAGIC %md
# MAGIC # Genie Agent を API で呼ぶための小さな関数（`%run ./_genie_client` で読み込む）
# MAGIC
# MAGIC - **Agent mode**：`POST /api/2.0/genie/agents/{id}/responses`（Server-Sent Events で少しずつ返る）。
# MAGIC   ボリュームのファイル（仕様書）や MCP（GitHub など）を使えるのは Agent mode だけです。
# MAGIC - **Chat mode**：`POST /api/2.0/genie/spaces/{id}/start-conversation`（SQL で答える。テーブルだけ）。
# MAGIC - 認証はノートブックを動かしている人の権限です（データの権限もその人のものが使われます）。
# MAGIC
# MAGIC 参考：Genie Agents の API（[AWS](https://docs.databricks.com/aws/ja/genie-agents/conversation-api)／[Azure](https://learn.microsoft.com/ja-jp/azure/databricks/genie-agents/conversation-api)）

# COMMAND ----------

import json
import requests
from databricks.sdk import WorkspaceClient

_w = WorkspaceClient()


def _headers():
    # ノートブックの実行者の認証ヘッダー（トークンは表示しない）
    h = _w.config.authenticate()
    h["Content-Type"] = "application/json"
    return h


def _sse(resp):
    """Server-Sent Events を (event, data) に分ける。data は複数行のことがある。"""
    event, buf = None, []
    for raw in resp.iter_lines(delimiter=b"\n"):
        line = raw.decode("utf-8").rstrip("\r")
        if line == "":
            if buf:
                yield event, json.loads("\n".join(buf))
            event, buf = None, []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            buf.append(line[5:].lstrip())
    if buf:
        yield event, json.loads("\n".join(buf))


def ask_agent(agent_id, question, conversation_id=None, verbose=True, timeout=600):
    """Agent mode で質問し、最後の答え（Markdown）と途中の動き（SQL・MCP の呼び出し）を返す。"""
    body = {"input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": question}]}]}
    if conversation_id:
        body["conversation_id"] = conversation_id
    url = f"{_w.config.host}/api/2.0/genie/agents/{agent_id}/responses"  # Agent mode の API
    final, steps, conv, status = None, [], conversation_id, None
    with requests.post(url, headers=_headers(), json=body, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        for event, data in _sse(r):
            # 1つの手順（SQL の実行、MCP の呼び出し、サインインの要求など）が終わるたびに届く
            if event == "response.output_item.done":
                item = data.get("item", {})
                t = item.get("type")
                step = None
                if t == "function_call":
                    step = ("SQL", json.loads(item.get("arguments", "{}")).get("query", item.get("arguments")))
                elif t == "mcp_call":
                    step = ("MCP", f"{item.get('server_label')}.{item.get('name')} ({item.get('status')})")
                elif t == "elicitation":
                    step = ("要対応", f"{item.get('elicitation_type')}: {item.get('message')} {item.get('url', '')}")
                if step:
                    steps.append(step)
                    if verbose:
                        print(f"[{step[0]}] {str(step[1])[:300]}")
            # 最後のイベント：最終的な答え（Markdown）を取り出す
            if event in ("response.completed", "response.incomplete", "response.failed"):
                resp = data.get("response", data)
                status, conv = resp.get("status"), resp.get("conversation_id", conv)
                texts = []
                for item in resp.get("output", []):
                    if item.get("type") == "message" and item.get("role") == "assistant":
                        for c in item.get("content", []):
                            if c.get("type") == "output_text" and c.get("text"):
                                texts.append(c["text"])
                final = "\n\n".join(texts) or json.dumps(resp.get("error", {}), ensure_ascii=False)
    return {"answer": final, "steps": steps, "conversation_id": conv, "status": status}


def ask_chat(space_id, question, timeout_s=300):
    """Chat mode（SQL の答え）。SDK の genie API を使う。"""
    msg = _w.genie.start_conversation_and_wait(space_id, question)
    out = {"conversation_id": msg.conversation_id, "status": str(msg.status), "sql": None, "text": None}
    for a in msg.attachments or []:
        if a.query:
            out["sql"] = a.query.query
        if a.text:
            out["text"] = a.text.content
    return out
