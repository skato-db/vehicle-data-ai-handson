"""教材の動作確認用（開発者向け）：ノートブックを1回きりの実行（サーバーレス）で上から流し、結果を表示する。

受講者は使いません。受講者はリポジトリを Git フォルダとしてクローンし、ノートブックを開いて実行します。

例：
  # リポジトリの notebooks/ と data/ をワークスペースへ上げる（Git フォルダのクローンの代わり）
  python3 dev/run_notebook_test.py --profile <p> --upload
  # 00_setup に設定を渡して流し、続けて各章を流す
  python3 dev/run_notebook_test.py --profile <p> -p catalog=<c> -p s3_base=s3://<bucket>/<prefix> 00_setup
  python3 dev/run_notebook_test.py --profile <p> 02_autoloader_medallion 03_spec_docs_ai
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "dev"))
import nb_convert  # noqa: E402


def cli(profile: str, *args: str, check: bool = True) -> dict | list | None:
    p = subprocess.run(["databricks", *args, "-p", profile, "-o", "json"], capture_output=True, text=True)
    if p.returncode != 0:
        if check:
            sys.exit(f"databricks {' '.join(args[:3])} が失敗しました: {p.stderr.strip()[-600:]}")
        return None
    return json.loads(p.stdout) if p.stdout.strip() else None


def upload(profile: str, root: str) -> None:
    """notebooks/ と data/ を一時フォルダにまとめ、ワークスペースの root へ上げる。"""
    with tempfile.TemporaryDirectory() as tmp:
        stage = pathlib.Path(tmp) / "repo"
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")
        shutil.copytree(REPO / "notebooks", stage / "notebooks", ignore=ignore)
        shutil.copytree(REPO / "data", stage / "data", ignore=ignore)
        # 下書きの .py のノートブックがあれば、.ipynb（環境バージョン 4）にしてから上げる
        for py in (stage / "notebooks").rglob("*.py"):
            if py.read_text(encoding="utf-8").startswith(nb_convert.HEADER):
                py.with_suffix(".ipynb").write_text(nb_convert.convert_file(py), encoding="utf-8")
                py.unlink()
        p = subprocess.run(
            ["databricks", "workspace", "import-dir", str(stage), root, "--overwrite", "-p", profile],
            capture_output=True,
            text=True,
        )
        if p.returncode != 0:
            sys.exit(p.stderr.strip()[-600:])
    print("上げた:", root)


def run(profile: str, root: str, nb: str, params: dict) -> bool:
    task = {"notebook_path": f"{root}/notebooks/{nb}"}
    if params:
        task["base_parameters"] = params
    body = {
        "run_name": f"vehicle-handson-test-{nb.replace('/', '-')}",
        "tasks": [{"task_key": "t", "notebook_task": task}],
    }
    p = subprocess.run(
        [
            "databricks",
            "jobs",
            "submit",
            "--json",
            json.dumps(body),
            "-p",
            profile,
            "-o",
            "json",
            "--timeout",
            "40m",
        ],
        capture_output=True,
        text=True,
    )
    try:
        r = json.loads(p.stdout)
    except json.JSONDecodeError:
        print(f"NG  {nb}: {p.stderr.strip()[-600:]}")
        return False
    res = r.get("state", {}).get("result_state")
    msg = ""
    if res != "SUCCESS":
        out = cli(profile, "jobs", "get-run-output", str(r["tasks"][0]["run_id"]), check=False) or {}
        msg = (out.get("error") or "") + "\n" + (out.get("error_trace") or "")[-1500:]
    dur = int((r.get("end_time", 0) - r.get("start_time", 0)) / 1000)
    print(
        f"{'OK ' if res == 'SUCCESS' else 'NG '} {nb}  {res}  {dur}s  {r.get('run_page_url', '')}\n{msg}".rstrip()
    )
    return res == "SUCCESS"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--profile", required=True)
    a.add_argument(
        "--root", default="", help="ワークスペースのフォルダ（既定 /Users/<自分>/vehicle-data-ai-handson）"
    )
    a.add_argument("--upload", action="store_true", help="先に notebooks/ と data/ を上げる")
    a.add_argument("-p", "--param", action="append", default=[], help="ウィジェットの値 key=value")
    a.add_argument("notebooks", nargs="*")
    args = a.parse_args()
    me = cli(args.profile, "current-user", "me")["userName"]
    root = args.root or f"/Users/{me}/vehicle-data-ai-handson"
    if args.upload:
        upload(args.profile, root)
    params = dict(kv.split("=", 1) for kv in args.param)
    ok = all([run(args.profile, root, nb, params) for nb in args.notebooks])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
