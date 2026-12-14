"""Databricks のソース形式（.py）のノートブックを .ipynb に変える。

目的：取り込むときにサーバーレスの環境のバージョンを決めておく
（.py のまま取り込むと「環境バージョン 1」になり、VARIANT や UC シークレットが使えない）。
"""

from __future__ import annotations

import json

HEADER = "# Databricks notebook source"
SEP = "# COMMAND ----------"
MAGIC = "# MAGIC"


def _strip_magic(line: str) -> str:
    if line.startswith(MAGIC + " "):
        return line[len(MAGIC) + 1 :]
    if line.startswith(MAGIC):
        return line[len(MAGIC) :]
    return line


def split_cells(source: str) -> list[dict]:
    """ソースをセルに分ける。返り値は {"type": "markdown"|"code", "source": str} のリスト。"""
    body = source.split("\n", 1)[1] if source.startswith(HEADER) else source
    cells = []
    for chunk in body.split("\n" + SEP + "\n"):
        text = chunk.strip("\n")
        if not text:
            continue
        lines = text.split("\n")
        if all(ln.startswith(MAGIC) for ln in lines):
            inner = [_strip_magic(ln) for ln in lines]
            if inner[0].strip() == "%md":
                cells.append({"type": "markdown", "source": "\n".join(inner[1:])})
            elif inner[0].startswith("%md "):
                cells.append({"type": "markdown", "source": "\n".join([inner[0][4:], *inner[1:]])})
            else:  # %run、%pip などのマジックコマンド
                cells.append({"type": "code", "source": "\n".join(inner)})
        else:
            cells.append({"type": "code", "source": text})
    return cells


def to_ipynb(source: str, name: str, environment_version: str = "4") -> dict:
    cells = []
    for c in split_cells(source):
        src = c["source"].split("\n")
        src = [ln + "\n" for ln in src[:-1]] + [src[-1]]
        if c["type"] == "markdown":
            cells.append({"cell_type": "markdown", "metadata": {}, "source": src})
        else:
            cells.append(
                {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": src}
            )
    return {
        "cells": cells,
        "metadata": {
            "application/vnd.databricks.v1+notebook": {
                "environmentMetadata": {"base_environment": "", "environment_version": environment_version},
                "language": "python",
                "notebookName": name,
            },
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 0,
    }


def convert_file(path, environment_version: str = "4") -> str:
    """.py のパスを受け取り、.ipynb の JSON 文字列を返す。"""
    import pathlib

    p = pathlib.Path(path)
    return json.dumps(
        to_ipynb(p.read_text(encoding="utf-8"), p.stem, environment_version), ensure_ascii=False
    )


if __name__ == "__main__":
    import pathlib
    import sys

    # 使い方：python3 dev/nb_convert.py notebooks/xx.py [...]  → 同じ場所に .ipynb を書き、.py を消す
    for arg in sys.argv[1:]:
        src = pathlib.Path(arg)
        src.with_suffix(".ipynb").write_text(convert_file(src) + "\n", encoding="utf-8")
        src.unlink()
        print("->", src.with_suffix(".ipynb"))
