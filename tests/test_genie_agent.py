import re

import genie_agent


def _ids(defn):
    ids = [x["id"] for x in defn["config"]["sample_questions"]]
    ids += [x["id"] for x in defn["instructions"]["example_question_sqls"]]
    ids.append(defn["instructions"]["text_instruction"]["id"])
    return ids


def test_definition_rules():
    d = genie_agent.build_definition("c", "s", "/Volumes/c/s/spec_docs", ["system.ai.github"])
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
    d = genie_agent.build_definition("c", "s", "/Volumes/c/s/spec_docs", [])
    assert "mcp_connections" not in d["resources"]
    assert all(t["identifier"].startswith("c.s.") for t in d["resources"]["tables"])
