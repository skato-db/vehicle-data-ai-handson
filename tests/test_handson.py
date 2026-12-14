import re

import handson


def _ids(defn):
    ids = [x["id"] for x in defn["config"]["sample_questions"]]
    ids += [x["id"] for x in defn["instructions"]["example_question_sqls"]]
    ids.append(defn["instructions"]["text_instruction"]["id"])
    return ids


def test_definition_rules():
    d = handson.build_definition("c", "s", "/Volumes/c/s/spec_docs", ["system.ai.github"])
    ids = _ids(d)
    assert all(re.fullmatch(r"[0-9a-f]{32}", i) for i in ids)
    assert len(ids) == len(set(ids))
    tables = [t["identifier"] for t in d["resources"]["tables"]]
    assert tables == sorted(tables)
    for key in ("sample_questions",):
        lst = [x["id"] for x in d["config"][key]]
        assert lst == sorted(lst)
    ex = [x["id"] for x in d["instructions"]["example_question_sqls"]]
    assert ex == sorted(ex)
    assert d["resources"]["volumes"][0]["path"].endswith("/")
    assert d["resources"]["mcp_connections"] == [{"mcp_connection": "system.ai.github"}]


def test_definition_without_mcp():
    d = handson.build_definition("c", "s", "/Volumes/c/s/spec_docs", [])
    assert "mcp_connections" not in d["resources"]
    assert all(t["identifier"].startswith("c.s.") for t in d["resources"]["tables"])


def test_landing_paths_do_not_overlap():
    """スキーマやカタログを変えても、外部ボリュームの場所が重ならない（同じ場所や上下の場所にならない）。"""
    base = {"s3_base": "s3://bucket/handson/", "schema_prefix": "vehicle_handson_", "catalog": "c1"}
    urls = [
        handson.derived(base, "taro.yamada@example.com")["landing_url"],
        handson.derived({**base, "schema_prefix": "vehicle_handson_test_"}, "taro.yamada@example.com")[
            "landing_url"
        ],
        handson.derived(base, "hanako.sato@example.com")["landing_url"],
        handson.derived({**base, "catalog": "c2"}, "taro.yamada@example.com")["landing_url"],
        handson.derived({**base, "schema": "my_schema"}, "taro.yamada@example.com")["landing_url"],
    ]
    assert len(set(urls)) == len(urls)
    for a in urls:
        assert a.startswith("s3://bucket/handson/") and a.endswith("/")
        for b in urls:
            assert a == b or not b.startswith(a), (a, b)


def test_resource_names_differ_by_schema():
    """スキーマが違えば、ジョブ・Genie Agent・ダッシュボードの名前も違う（上書きし合わない）。"""
    base = {"s3_base": "s3://b/h", "schema_prefix": "vehicle_handson_", "catalog": "c"}
    a = handson.derived(base, "taro@example.com")
    b = handson.derived({**base, "schema_prefix": "vehicle_handson_test_"}, "taro@example.com")
    for k in ("job_name", "agent_name", "dashboard_name"):
        assert a[k] != b[k]
        assert a["schema"] in a[k]


def test_pick_llm_without_fixed_names():
    """特定の名前に頼らず、準備ができたチャット用の基盤モデルから選ぶ。"""
    eps = [
        {"name": "my-custom-model", "task": "llm/v1/chat", "ready": True, "foundation_model": False},
        {"name": "databricks-gpt-6-sol", "task": "llm/v1/chat", "ready": True, "foundation_model": True},
        {"name": "databricks-claude-opus-5", "task": "llm/v1/chat", "ready": True, "foundation_model": True},
        {
            "name": "databricks-claude-opus-5-5",
            "task": "llm/v1/chat",
            "ready": True,
            "foundation_model": True,
        },
        {
            "name": "databricks-claude-sonnet-9",
            "task": "llm/v1/chat",
            "ready": False,
            "foundation_model": True,
        },
        {
            "name": "databricks-bge-large-en",
            "task": "llm/v1/embeddings",
            "ready": True,
            "foundation_model": True,
        },
    ]
    assert handson.pick_llm(eps) == "databricks-claude-opus-5-5"
    assert handson.pick_llm(eps, preferred="x") == "x"
    assert handson.pick_llm(eps[1:2]) == "databricks-gpt-6-sol"
    import pytest

    with pytest.raises(ValueError):
        handson.pick_llm(eps[-1:])
