"""受講者のノートブック（.ipynb）の形式と中身の決まり。"""

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
NB = ROOT / "notebooks"
# 作り手の環境や、なくした仕組みの名前を教材に残さない
FORBIDDEN = ("auto-demo", "auto_demo", "fevm", "setup.sh", "teardown", "handson_env", "共有スキーマ")


def _notebooks():
    return sorted(NB.rglob("*.ipynb"))


def _text(p):
    nb = json.loads(p.read_text(encoding="utf-8"))
    return nb, "".join("".join(c["source"]) for c in nb["cells"])


def test_notebooks_are_ipynb_with_env_version():
    assert _notebooks(), "notebooks/ に .ipynb がない"
    drafts = [
        p
        for p in NB.rglob("*.py")
        if p.read_text(encoding="utf-8").startswith("# Databricks notebook source")
    ]
    assert not drafts, f".ipynb にしていないノートブック: {drafts}"
    for p in _notebooks():
        nb, _ = _text(p)
        meta = nb["metadata"]["application/vnd.databricks.v1+notebook"]
        assert int(meta["environmentMetadata"]["environment_version"]) >= 4, p.name


def test_no_forbidden_words():
    for p in [*_notebooks(), ROOT / "README.md", *ROOT.glob("docs/*.md")]:
        text = _text(p)[1] if p.suffix == ".ipynb" else p.read_text(encoding="utf-8")
        hits = [w for w in FORBIDDEN if w in text.lower()]
        assert not hits, f"{p.name}: {hits}"


def test_chapters_have_purpose_time_and_next():
    for p in _notebooks():
        if p.name.startswith("_"):
            continue
        _, text = _text(p)
        assert "所要時間" in text and "目的" in text, p.name
        assert "次に見るもの" in text, p.name


def test_images_exist():
    for p in _notebooks():
        _, text = _text(p)
        for part in text.split("](./images/")[1:]:
            name = part.split(")")[0]
            assert (p.parent / "images" / name).exists(), f"{p.name}: {name}"
