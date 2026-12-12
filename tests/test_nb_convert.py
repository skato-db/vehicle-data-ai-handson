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
