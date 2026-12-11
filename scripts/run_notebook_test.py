"""ノートブックを1回きりの実行（サーバーレス）で上から流し、結果を表示する（教材の動作確認用）。

python3 scripts/run_notebook_test.py --profile auto-demo 00_setup 02_autoloader_medallion ...
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent / "lib"))
from dbx import Dbx  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--profile", required=True)
    p.add_argument(
        "--root", default="", help="ノートブックのフォルダ（既定 /Users/<自分>/vehicle-data-ai-handson）"
    )
    p.add_argument("notebooks", nargs="+")
    a = p.parse_args()
    d = Dbx(a.profile)
    root = a.root or f"/Users/{d.current_user()}/vehicle-data-ai-handson"
    ok = True
    for nb in a.notebooks:
        body = {
            "run_name": f"vehicle-handson-test-{nb.replace('/', '-')}",
            "tasks": [{"task_key": "t", "notebook_task": {"notebook_path": f"{root}/{nb}"}}],
        }
        p2 = subprocess.run(
            [
                "databricks",
                "jobs",
                "submit",
                "--json",
                json.dumps(body),
                "-p",
                a.profile,
                "-o",
                "json",
                "--timeout",
                "40m",
            ],
            capture_output=True,
            text=True,
        )
        try:
            run = json.loads(p2.stdout)
        except json.JSONDecodeError:
            print(f"NG  {nb}: {p2.stderr.strip()[-600:]}")
            ok = False
            continue
        st = run.get("state", {})
        res = st.get("result_state")
        task_run = run["tasks"][0]["run_id"]
        msg = ""
        if res != "SUCCESS":
            out = d.cli("jobs", "get-run-output", str(task_run), check=False) or {}
            msg = (out.get("error") or "") + "\n" + (out.get("error_trace") or "")[-1500:]
            ok = False
        dur = int((run.get("end_time", 0) - run.get("start_time", 0)) / 1000)
        print(
            f"{'OK ' if res == 'SUCCESS' else 'NG '} {nb}  {res}  {dur}s  {run.get('run_page_url', '')}\n{msg}".rstrip()
        )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
