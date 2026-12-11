"""setup.sh が作ったものを片付ける（scripts/teardown.sh から呼ぶ）。

既定では何も消さず、消すものの一覧を出すだけ。--yes で消す。
S3 バケット・IAM ロール・外部ロケーションは --with-s3 を付けたときだけ消す。
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent / "lib"))

import genie_agent  # noqa: E402
from dbx import Dbx, log, q, user_key  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", required=True)
    p.add_argument("--catalog", required=True)
    p.add_argument("--shared-schema", default="shared")
    p.add_argument("--user-schema-prefix", default="")
    p.add_argument("--users", default="")
    p.add_argument("--name-prefix", default="vehicle_handson")
    p.add_argument("--with-s3", action="store_true", help="S3 バケット・IAM ロール・外部ロケーションも消す")
    p.add_argument("--aws-profile", default="sandbox")
    p.add_argument("--s3-bucket", default="")
    p.add_argument(
        "--drop-catalog", action="store_true", help="カタログごと消す（setup が作ったときだけ使う）"
    )
    p.add_argument("--yes", action="store_true")
    a = p.parse_args()
    d = Dbx(a.profile)
    d.warehouse_id = d.pick_warehouse()
    me = d.current_user()
    users = [u.strip() for u in a.users.split(",") if u.strip()] or [me]
    fq = f"{a.catalog}.{a.shared_schema}"
    agent = genie_agent.find_agent(d)
    plan = [
        f"Genie Agent: {agent['name'] if agent else '（なし）'}",
        "バンドル（ジョブ vehicle-handson-daily、ダッシュボード）: databricks bundle destroy",
        *[f"スキーマ: {a.catalog}.{a.user_schema_prefix}{user_key(u)}（CASCADE）" for u in users],
        f"スキーマ: {fq}（CASCADE。ボリューム・表・UC シークレットを含む）",
        f"接続: {a.name_prefix}_lakebase、外部カタログ: {a.name_prefix}_testdb",
        "Lakebase プロジェクト: vehicle-handson",
        "サービスプリンシパル: vehicle-handson-zerobus",
        "受講者のノートブック: /Users/<各受講者>/vehicle-data-ai-handson、自分用のジョブ vehicle-handson-<user>",
    ]
    if a.with_s3:
        plan.append(
            f"外部ロケーション {a.name_prefix}_landing、資格情報 {a.name_prefix}_cred、S3 バケットと IAM ロール"
        )
    if a.drop_catalog:
        plan.append(f"カタログ: {a.catalog}（CASCADE）")
    print("消すもの:\n  - " + "\n  - ".join(plan))
    if not a.yes:
        print("\n--yes を付けると消します。")
        return

    if agent:
        d.api("delete", f"/api/2.0/genie/agents/{agent['name'].split('/')[-1]}", check=False)
        log("Genie Agent deleted")
    env = ROOT / "notebooks/handson_env.json"
    vars_ = []
    if env.exists():
        import json

        e = json.loads(env.read_text())
        vars_ = [
            f"catalog={a.catalog}",
            f"shared_schema={a.shared_schema}",
            f"landing_root={e.get('landing_root', '')}",
            f"docs_root={e.get('docs_root', '')}",
            f"warehouse_id={e.get('warehouse_id', '')}",
        ]
    subprocess.run(
        [
            "databricks",
            "bundle",
            "destroy",
            "-t",
            "handson",
            "-p",
            a.profile,
            "--auto-approve",
            *sum((["--var", v] for v in vars_), []),
        ],
        cwd=ROOT,
        check=False,
    )
    for u in users:  # 04章で受講者が作った自分用のジョブ
        for jb in d.cli("jobs", "list", "--name", f"vehicle-handson-{user_key(u)}", check=False) or []:
            d.cli("jobs", "delete", str(jb["job_id"]), check=False, parse=False)
    for u in users:
        d.sql(
            f"DROP SCHEMA IF EXISTS {q(a.catalog + '.' + a.user_schema_prefix + user_key(u))} CASCADE",
            check=False,
        )
        d.cli(
            "workspace",
            "delete",
            f"/Users/{u}/vehicle-data-ai-handson",
            "--recursive",
            check=False,
            parse=False,
        )
    d.sql(f"DROP CATALOG IF EXISTS {q(a.name_prefix + '_testdb')} CASCADE", check=False)
    d.api("delete", f"/api/2.1/unity-catalog/connections/{a.name_prefix}_lakebase", check=False)
    d.sql(f"DROP SCHEMA IF EXISTS {q(fq)} CASCADE", check=False)
    d.cli("postgres", "delete-project", "projects/vehicle-handson", check=False, parse=False)
    for sp in (
        d.cli("service-principals", "list", "--filter", "displayName eq vehicle-handson-zerobus", check=False)
        or []
    ):
        d.cli("service-principals", "delete", sp["id"], check=False, parse=False)
    if a.with_s3:
        import s3_location

        acct = subprocess.run(
            [
                "aws",
                "sts",
                "get-caller-identity",
                "--profile",
                a.aws_profile,
                "--query",
                "Account",
                "--output",
                "text",
            ],
            capture_output=True,
            text=True,
        ).stdout.strip()
        s3_location.teardown_s3_location(
            d,
            a.aws_profile,
            a.s3_bucket or f"vehicle-handson-{acct}-apne1",
            f"{a.name_prefix.replace('_', '-')}-uc-role",
            f"{a.name_prefix}_cred",
            f"{a.name_prefix}_landing",
        )
    if a.drop_catalog:
        d.sql(f"DROP CATALOG IF EXISTS {q(a.catalog)} CASCADE", check=False)
    log("teardown done")


if __name__ == "__main__":
    main()
