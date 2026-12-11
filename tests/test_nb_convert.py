import json
import pathlib

import nb_convert

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_split_cells_kinds():
    src = (
        "# Databricks notebook source\n# MAGIC %md\n# MAGIC # 見出し\n# MAGIC 本文\n\n# COMMAND ----------\n\n"
        "# MAGIC %run ./_config\n\n# COMMAND ----------\n\nx = 1  # コメント\nprint(x)\n"
    )
    cells = nb_convert.split_cells(src)
    assert [c["type"] for c in cells] == ["markdown", "code", "code"]
    assert cells[0]["source"] == "# 見出し\n本文"
    assert cells[1]["source"] == "%run ./_config"
    assert cells[2]["source"].startswith("x = 1")


def test_all_notebooks_convert_with_env_version():
    for p in [*ROOT.glob("notebooks/*.py"), *ROOT.glob("notebooks/appendix/*.py")]:
        nb = json.loads(nb_convert.convert_file(p, "4"))
        meta = nb["metadata"]["application/vnd.databricks.v1+notebook"]
        assert meta["environmentMetadata"]["environment_version"] == "4"
        assert nb["cells"], p
        # 元の .py のセルの数と、変換後のセルの数が同じ
        n_src = p.read_text().count("# COMMAND ----------") + 1
        assert len(nb["cells"]) == n_src, p.name
