"""ハンズオンの環境を冪等に作る（scripts/setup.sh から呼ぶ）。

作るもの：カタログ／共有スキーマ／受講者ごとのスキーマ／ボリューム／ダミーデータ／権限／
S3 と外部ロケーション（--storage s3）／Lakebase と Federation（01章）／Zerobus の宛先（01章）／
ジョブ（バンドル）／Genie Agent／受講者のノートブック。

何度流しても同じ状態になる。既存の無関係なリソース（既存のカタログの権限など）は変えない。
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import secrets
import shutil
import string
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent / "lib"))

import genie_agent  # noqa: E402
from dbx import Dbx, DbxError, lit, log, q, user_key  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LLM_PREFERENCE = (
    "databricks-claude-sonnet-4-6",
    "databricks-claude-sonnet-4-5",
    "databricks-claude-sonnet-5",
    "databricks-gpt-5-mini",
    "databricks-meta-llama-3-3-70b-instruct",
)
LAKEBASE_PROJECT = "vehicle-handson"
ZEROBUS_SP_NAME = "vehicle-handson-zerobus"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--profile", required=True, help="databricks CLI のプロファイル")
    p.add_argument("--catalog", required=True)
    p.add_argument("--shared-schema", default="shared")
    p.add_argument(
        "--user-schema-prefix", default="", help="受講者のスキーマ名の接頭辞（例 vehicle_handson_）"
    )
    p.add_argument("--users", default="", help="受講者のメールアドレス（カンマ区切り）。空なら自分だけ")
    p.add_argument(
        "--learner-group",
        default="account users",
        help="UC の権限と Genie Agent を共有するグループ（アカウントのグループ）",
    )
    p.add_argument(
        "--workspace-group",
        default="users",
        help="ジョブ・ノートブックの権限を付けるワークスペースのグループ",
    )
    p.add_argument(
        "--grant-catalog",
        action="store_true",
        help="既存のカタログにも USE CATALOG を付ける（既定：setup が作ったカタログだけ）",
    )
    p.add_argument("--warehouse-id", default="")
    p.add_argument("--llm-endpoint", default="")
    p.add_argument(
        "--storage",
        choices=("s3", "volume"),
        default="volume",
        help="s3：S3 バケットを外部ロケーションにする／volume：UC ボリュームで代える",
    )
    p.add_argument("--aws-profile", default="sandbox")
    p.add_argument("--s3-bucket", default="")
    p.add_argument("--aws-region", default="ap-northeast-1")
    p.add_argument("--owner-tag", default="", help="S3 の Owner タグ（既定：自分のメールアドレス）")
    p.add_argument("--remove-after", default="2027-01-31", help="S3 の RemoveAfter タグ（YYYY-MM-DD）")
    p.add_argument("--name-prefix", default="vehicle_handson", help="外部ロケーションなどの名前の接頭辞")
    p.add_argument("--zerobus-client-id", default="", help="Zerobus で使う既存の SP のアプリケーションID")
    p.add_argument(
        "--skip", default="", help="飛ばす手順（カンマ区切り）: lakebase,zerobus,genie,job,notebooks,mcp"
    )
    p.add_argument(
        "--env-version", default="4", help="受講者のノートブックのサーバーレスの環境のバージョン（4 以上）"
    )
    p.add_argument("--refresh-notebooks", action="store_true", help="受講者のノートブックを上書きする")
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args(argv)


class Setup:
    def __init__(self, a):
        self.a = a
        self.skip = {s.strip() for s in a.skip.split(",") if s.strip()}
        self.d = Dbx(a.profile, dry_run=a.dry_run)
        self.me = self.d.current_user()
        self.host = self.d.workspace_host()
        self.d.warehouse_id = a.warehouse_id or self.d.pick_warehouse()
        self.c, self.s = a.catalog, a.shared_schema
        self.fq = f"{self.c}.{self.s}"
        self.users = [u.strip() for u in a.users.split(",") if u.strip()] or [self.me]
        self.created_catalog = False
        self.env: dict = {}
        prev = ROOT / "notebooks/handson_env.json"
        if prev.exists():  # 前回の値（Genie Agent の ID など）を引き継ぐ。カタログが違えば使わない
            old = json.loads(prev.read_text())
            if old.get("catalog") == self.c and old.get("shared_schema") == self.s:
                self.env.update(old)
        self.report: dict = {"workspace": self.host, "catalog": self.c, "shared_schema": self.fq}

    # ---------- 1. UC ----------
    def uc(self):
        exists = self.d.api("get", f"/api/2.1/unity-catalog/catalogs/{self.c}", check=False) is not None
        if not exists:
            log(f"catalog create: {self.c}")
            self.d.sql(f"CREATE CATALOG IF NOT EXISTS {q(self.c)}")
            self.created_catalog = True
        self.d.sql(
            f"CREATE SCHEMA IF NOT EXISTS {q(self.fq)} COMMENT 'vehicle-data-ai-handson 共有（ダミーデータ・共有の Gold）'"
        )
        for v, comment in (
            ("raw", "元データ（CSV・台帳・PDF）。setup.sh が置く"),
            ("spec_docs", "仕様書群（PDF）。Genie Agent が参照するマネージドボリューム"),
            ("work", "共有ジョブのチェックポイント"),
        ):
            self.d.sql(f"CREATE VOLUME IF NOT EXISTS {q(self.fq + '.' + v)} COMMENT {lit(comment)}")
        if self.a.storage == "volume":
            self.d.sql(
                f"CREATE VOLUME IF NOT EXISTS {q(self.fq + '.landing')} COMMENT 'S3 の代わりの取り込み元'"
            )
        for u in self.users:
            sch = f"{self.c}.{self.a.user_schema_prefix}{user_key(u)}"
            self.d.sql(f"CREATE SCHEMA IF NOT EXISTS {q(sch)} COMMENT {lit('受講者の作業スキーマ: ' + u)}")
            self.d.sql(f"CREATE VOLUME IF NOT EXISTS {q(sch + '.work')}")
            if u != self.me:
                self.d.sql(f"GRANT ALL PRIVILEGES ON SCHEMA {q(sch)} TO `{u}`")
        self.report["user_schemas"] = [
            f"{self.c}.{self.a.user_schema_prefix}{user_key(u)}" for u in self.users
        ]

    def grants(self):
        g = self.a.learner_group
        if self.created_catalog or self.a.grant_catalog:
            self.d.sql(f"GRANT USE CATALOG ON CATALOG {q(self.c)} TO `{g}`")
        else:
            log(f"既存のカタログ {self.c} の権限は変えない（--grant-catalog で付けられる）")
        self.d.sql(f"GRANT USE SCHEMA, SELECT, READ VOLUME, EXECUTE ON SCHEMA {q(self.fq)} TO `{g}`")
        if self.a.storage == "volume":
            self.d.sql(f"GRANT WRITE VOLUME ON VOLUME {q(self.fq + '.landing')} TO `{g}`")
        else:
            self.d.sql(
                f"GRANT READ FILES, WRITE FILES ON EXTERNAL LOCATION {q(self.loc_name)} TO `{g}`", check=False
            )

    # ---------- 2. 取り込み元（S3 か ボリューム） ----------
    @property
    def loc_name(self):
        return f"{self.a.name_prefix}_landing"

    def storage(self):
        if self.a.storage == "volume":
            self.landing_root = f"/Volumes/{self.c}/{self.s}/landing"
            self.docs_root = f"/Volumes/{self.c}/{self.s}/spec_docs"
            self.report["storage"] = {"mode": "volume", "landing_root": self.landing_root}
            return
        import s3_location

        acct = json.loads(
            subprocess.run(
                ["aws", "sts", "get-caller-identity", "--profile", self.a.aws_profile],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )["Account"]
        bucket = self.a.s3_bucket or f"vehicle-handson-{acct}-apne1"
        url = s3_location.ensure_s3_location(
            self.d,
            self.a.aws_profile,
            bucket,
            self.a.aws_region,
            role_name=f"{self.a.name_prefix.replace('_', '-')}-uc-role",
            credential_name=f"{self.a.name_prefix}_cred",
            location_name=self.loc_name,
            owner=self.a.owner_tag or self.me,
            remove_after=self.a.remove_after,
        )
        self.landing_root = url.rstrip("/")
        self.docs_root = f"{self.landing_root}/docs"
        self.report["storage"] = {
            "mode": "s3",
            "bucket": bucket,
            "landing_root": self.landing_root,
            "external_location": self.loc_name,
            "credential": f"{self.a.name_prefix}_cred",
            "tags": {"Owner": self.a.owner_tag or self.me, "RemoveAfter": self.a.remove_after},
        }

    # ---------- 3. データ ----------
    def data(self):
        raw = f"dbfs:/Volumes/{self.c}/{self.s}/raw"
        self.d.fs_cp(str(DATA / "seed/trip_summary"), f"{raw}/trip_summary", recursive=True)
        self.d.fs_cp(str(DATA / "seed/trip_summary_future"), f"{raw}/trip_summary_future", recursive=True)
        self.d.fs_cp(str(DATA / "seed/ledger"), f"{raw}/ledger", recursive=True)
        self.d.fs_cp(str(DATA / "docs/pdf"), f"{raw}/docs", recursive=True)
        self.d.fs_cp(str(DATA / "docs/pdf"), f"dbfs:/Volumes/{self.c}/{self.s}/spec_docs", recursive=True)
        if self.a.storage == "volume":
            self.d.fs_cp(
                str(DATA / "seed/trip_summary"),
                f"dbfs:{self.landing_root}/shared/trip_summary",
                recursive=True,
            )
        else:
            for src, dst in (
                (DATA / "seed/trip_summary", f"{self.landing_root}/shared/trip_summary/"),
                (DATA / "docs/pdf", f"{self.docs_root}/"),
            ):
                subprocess.run(
                    [
                        "aws",
                        "s3",
                        "sync",
                        str(src),
                        dst,
                        "--only-show-errors",
                        "--profile",
                        self.a.aws_profile,
                    ],
                    check=True,
                )
        log("data uploaded (raw / spec_docs / landing)")

    def pick_llm(self):
        if self.a.llm_endpoint:
            return self.a.llm_endpoint
        names = {e["name"] for e in self.d.cli("serving-endpoints", "list")}
        for n in LLM_PREFERENCE:
            if n in names:
                return n
        raise DbxError("使える LLM のエンドポイントがありません。--llm-endpoint で指定してください")

    def write_env(self):
        self.env.update(
            {
                "catalog": self.c,
                "shared_schema": self.s,
                "user_schema_prefix": self.a.user_schema_prefix,
                "landing_root": self.landing_root,
                "docs_root": self.docs_root,
                "docs_volume": f"/Volumes/{self.c}/{self.s}/spec_docs",
                "warehouse_id": self.d.warehouse_id,
                "llm_endpoint": self.pick_llm(),
                "workspace_host": self.host,
            }
        )
        (ROOT / "notebooks/handson_env.json").write_text(json.dumps(self.env, ensure_ascii=False, indent=2))
        log(f"notebooks/handson_env.json written (llm={self.env['llm_endpoint']})")

    # ---------- 4. Lakebase と Federation（01章） ----------
    def lakebase(self):
        proj = f"projects/{LAKEBASE_PROJECT}"
        if self.d.cli("postgres", "get-project", proj, check=False) is None:
            log(f"Lakebase project create: {LAKEBASE_PROJECT}（数分かかる）")
            self.d.cli(
                "postgres",
                "create-project",
                LAKEBASE_PROJECT,
                json_body={"spec": {"display_name": "vehicle-handson（01章の模擬DB）"}},
            )
        # Federation はネイティブのパスワードでつなぐ。使わないときは 5 分で止める（費用を抑える）。
        self.d.cli(
            "postgres",
            "update-project",
            proj,
            "spec.enable_pg_native_login,spec.default_endpoint_settings.suspend_timeout_duration",
            json_body={
                "spec": {
                    "enable_pg_native_login": True,
                    "default_endpoint_settings": {"suspend_timeout_duration": "300s"},
                }
            },
        )
        branch = self.d.cli("postgres", "list-branches", proj)[0]["name"]
        ep = self.d.cli("postgres", "list-endpoints", branch)[0]
        host = ep["status"]["hosts"]["host"]
        if ep["status"].get("suspend_timeout_duration") != "300s":
            self.d.cli(
                "postgres",
                "update-endpoint",
                ep["name"],
                "spec.suspend_timeout_duration",
                json_body={"spec": {"suspend_timeout_duration": "300s"}},
            )
        secret_name = "lakebase_reader_password"
        have_secret = (
            self.d.api("get", f"/api/2.1/unity-catalog/secrets/{self.fq}.{secret_name}", check=False)
            is not None
        )
        password = (
            None
            if have_secret
            else "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32))
        )
        sql = (ROOT / "scripts/sql/lakebase_seed.sql").read_text()
        if password:
            sql += (
                f"\nDO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='handson_reader') THEN "
                f"CREATE ROLE handson_reader LOGIN; END IF; END $$;\n"
                f"ALTER ROLE handson_reader WITH LOGIN PASSWORD '{password}';\n"
            )
        sql += (
            "GRANT USAGE ON SCHEMA test_mgmt TO handson_reader;\n"
            "GRANT SELECT ON ALL TABLES IN SCHEMA test_mgmt TO handson_reader;\n"
        )
        p = subprocess.run(
            [
                "databricks",
                "psql",
                "--project",
                LAKEBASE_PROJECT,
                "-p",
                self.a.profile,
                "--",
                "-v",
                "ON_ERROR_STOP=1",
                "-q",
                "-f",
                "-",
            ],
            input=sql,
            capture_output=True,
            text=True,
        )
        if p.returncode != 0:
            raise DbxError(f"Lakebase seed failed: {p.stderr[-600:]}")
        log("Lakebase seeded (test_mgmt.*)")
        if password:
            self.d.upsert_uc_secret(
                self.c, self.s, secret_name, password, "Lakebase の読み取り専用ロールのパスワード"
            )
        conn = f"{self.a.name_prefix}_lakebase"
        if self.d.api("get", f"/api/2.1/unity-catalog/connections/{conn}", check=False) is None:
            self.d.api(
                "post",
                "/api/2.1/unity-catalog/connections",
                {
                    "name": conn,
                    "connection_type": "POSTGRESQL",
                    "comment": "01章：Lakebase を模擬の試験管理DBにする",
                    "options": {
                        "host": host,
                        "port": "5432",
                        "user": "handson_reader",
                        "password": f"{{{{secrets/{self.fq}.{secret_name}}}}}",
                    },
                },
            )
            log(f"connection created: {conn}")
        fcat = f"{self.a.name_prefix}_testdb"
        g = self.a.learner_group
        self.d.sql(f"GRANT USE CONNECTION ON CONNECTION {q(conn)} TO `{g}`", check=False)
        if self.d.api("get", f"/api/2.1/unity-catalog/catalogs/{fcat}", check=False) is None:
            try:
                self.d.sql(
                    f"CREATE FOREIGN CATALOG IF NOT EXISTS {q(fcat)} USING CONNECTION {q(conn)} "
                    f"OPTIONS (database 'databricks_postgres')"
                )
                log(f"foreign catalog created: {fcat}")
            except DbxError as e:
                if "CREATE CATALOG" not in str(e):
                    raise
                log("CREATE CATALOG の権限がないので、外部カタログは作らない（01章は remote_query で読む）")
                fcat = ""
        if fcat:
            self.d.sql(f"GRANT USE CATALOG, USE SCHEMA, SELECT ON CATALOG {q(fcat)} TO `{g}`", check=False)
        self.env.update(
            {
                "lakebase_project": LAKEBASE_PROJECT,
                "lakebase_host": host,
                "federation_connection": conn,
                "federation_catalog": fcat,
            }
        )
        self.report["lakebase"] = {
            "project": LAKEBASE_PROJECT,
            "connection": conn,
            "foreign_catalog": fcat or "（権限がなく作らない。remote_query で代える）",
        }

    # ---------- 5. Zerobus（01章） ----------
    def zerobus(self):
        table = f"{self.fq}.telemetry_zerobus"
        self.d.sql(f"""CREATE TABLE IF NOT EXISTS {q(table)} (
            sender STRING, trip_id STRING, vehicle_id STRING, ts TIMESTAMP, speed_kmh DOUBLE, motor_rpm DOUBLE,
            torque_nm DOUBLE, motor_temp_c DOUBLE, soc_pct DOUBLE, lat DOUBLE, lon DOUBLE)
            COMMENT '01章：Zerobus Ingest で走行中のテレメトリを直接書き込む先'""")
        workspace_id = self.workspace_id()
        secret_name = "zerobus_client_secret"
        self.env.update(
            {
                "zerobus_endpoint": f"https://{workspace_id}.zerobus.{self.a.aws_region}.cloud.databricks.com",
                "zerobus_secret": f"{self.fq}.{secret_name}",
                "zerobus_table": table,
            }
        )
        # 送信に使う SP：--zerobus-client-id があればそれを使う。なければ作る。
        if self.a.zerobus_client_id:
            app_id = self.a.zerobus_client_id
        else:
            sps = self.d.cli("service-principals", "list", "--filter", f"displayName eq {ZEROBUS_SP_NAME}")
            sp = (
                sps[0]
                if sps
                else self.d.cli(
                    "service-principals", "create", json_body={"displayName": ZEROBUS_SP_NAME, "active": True}
                )
            )
            app_id = sp["applicationId"]
        self.env["zerobus_client_id"] = app_id
        self.report["zerobus"] = {"table": table, "client_id": app_id, "secret": f"{self.fq}.{secret_name}"}
        if self.created_catalog or self.a.grant_catalog:
            self.d.sql(f"GRANT USE CATALOG ON CATALOG {q(self.c)} TO `{app_id}`")
        else:
            log(
                f"SP {app_id} に USE CATALOG {self.c} が要る（既存のカタログなので付けない。--grant-catalog で付く）"
            )
        self.d.sql(f"GRANT USE SCHEMA ON SCHEMA {q(self.fq)} TO `{app_id}`")
        self.d.sql(f"GRANT SELECT, MODIFY ON TABLE {q(table)} TO `{app_id}`")
        have = (
            self.d.api("get", f"/api/2.1/unity-catalog/secrets/{self.fq}.{secret_name}", check=False)
            is not None
        )
        if not have:
            value = os.environ.get("ZEROBUS_CLIENT_SECRET", "")
            if not value and not self.a.zerobus_client_id:
                sp_id = self.d.cli("service-principals", "list", "--filter", f"applicationId eq {app_id}")[0][
                    "id"
                ]
                try:
                    value = self.d.api(
                        "post", f"/api/2.0/accounts/servicePrincipals/{sp_id}/credentials/secrets", {}
                    )["secret"]
                except DbxError as e:
                    raise DbxError(
                        "SP の OAuth シークレットを作る権限がありません。管理者に作ってもらい、"
                        "ZEROBUS_CLIENT_SECRET（環境変数）と --zerobus-client-id を渡して流し直してください。"
                        f"（{str(e)[:120]}）"
                    ) from e
            if not value:
                raise DbxError("ZEROBUS_CLIENT_SECRET（環境変数）が空です")
            self.d.upsert_uc_secret(
                self.c, self.s, secret_name, value, "Zerobus 送信用 SP の OAuth シークレット"
            )
        # SQL の GRANT ... ON SECRET はウェアハウスで使えないことがあるので、REST で付ける
        self.d.api(
            "patch",
            f"/api/2.1/unity-catalog/permissions/secret/{self.fq}.{secret_name}",
            {"changes": [{"principal": self.a.learner_group, "add": ["READ_SECRET"]}]},
            check=False,
        )

    def workspace_id(self) -> str:
        r = self.d.cli("metastores", "current")
        return str(r["workspace_id"])

    # ---------- 6. ジョブ（バンドル） ----------
    def job(self):
        vars_ = [
            f"catalog={self.c}",
            f"shared_schema={self.s}",
            f"landing_root={self.landing_root}",
            f"docs_root={self.docs_root}",
            f"warehouse_id={self.d.warehouse_id}",
            f"learner_group={self.a.workspace_group}",
        ]
        args = ["databricks", "bundle", "deploy", "-t", "handson", "-p", self.a.profile]
        for v in vars_:
            args += ["--var", v]
        log("bundle deploy")
        subprocess.run(args, cwd=ROOT, check=True)
        summary = json.loads(
            subprocess.run(
                [
                    "databricks",
                    "bundle",
                    "summary",
                    "-t",
                    "handson",
                    "-p",
                    self.a.profile,
                    "-o",
                    "json",
                    *sum((["--var", v] for v in vars_), []),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        job_id = summary["resources"]["jobs"]["vehicle_handson_daily"]["id"]
        dash = summary["resources"].get("dashboards", {}).get("trip_review", {})
        if dash.get("id"):
            self.env["dashboard_id"] = dash["id"]
            self.report["dashboard"] = {
                "name": "EV-X 走行の振り返り",
                "url": f"{self.host}/dashboardsv3/{dash['id']}/published",
            }
        self.env["job_id"] = job_id
        self.report["job"] = {
            "name": "vehicle-handson-daily",
            "id": job_id,
            "url": f"{self.host}/jobs/{job_id}",
        }
        rows = self.d.sql(
            f"SELECT count(*) FROM {q(self.fq + '.gold_spec_doc_insights')} WHERE summary_ja IS NOT NULL",
            check=False,
        )
        have_gold = bool(rows) and int(rows[0][0]) > 0
        if have_gold:
            log("共有の Gold は作成済み（ジョブの初回実行は省く）")
            return
        log("job run（初回。共有の Gold と仕様書の要約を作る。数分かかる）")
        subprocess.run(
            [
                "databricks",
                "bundle",
                "run",
                "vehicle_handson_daily",
                "-t",
                "handson",
                "-p",
                self.a.profile,
                *sum((["--var", v] for v in vars_), []),
            ],
            cwd=ROOT,
            check=True,
        )

    # ---------- 7. Genie Agent ----------
    def genie(self):
        mcp = [] if "mcp" in self.skip else ["system.ai.github"]
        parent = "/Workspace/Shared/vehicle-data-ai-handson"
        self.d.cli("workspace", "mkdirs", parent, parse=False)
        try:
            aid = genie_agent.upsert_agent(
                self.d,
                self.c,
                self.s,
                self.env["docs_volume"],
                self.d.warehouse_id,
                parent,
                mcp,
                self.env.get("genie_agent_id"),
            )
        except DbxError as e:
            if not mcp:
                raise
            log(f"MCP 付きで失敗したので、MCP なしで作る（{str(e)[:200]}）")
            aid = genie_agent.upsert_agent(
                self.d,
                self.c,
                self.s,
                self.env["docs_volume"],
                self.d.warehouse_id,
                parent,
                [],
                self.env.get("genie_agent_id"),
            )
            mcp = []
        genie_agent.grant_run(self.d, aid, self.a.workspace_group)
        self.env["genie_agent_id"] = aid
        self.report["genie_agent"] = {
            "id": aid,
            "url": f"{self.host}/genie/rooms/{aid}",
            "mcp_connections": mcp,
            "api": f"POST {self.host}/api/2.0/genie/agents/{aid}/responses",
        }

    # ---------- 8. 受講者のノートブック ----------
    def notebooks(self):
        self.write_env_only()
        for u in self.users:
            dst = f"/Users/{u}/vehicle-data-ai-handson"
            exists = self.d.cli("workspace", "get-status", dst, check=False) is not None
            if exists and not self.a.refresh_notebooks:
                # handson_env.json だけは最新にする
                self.d.cli(
                    "workspace",
                    "import",
                    f"{dst}/handson_env.json",
                    "--file",
                    str(ROOT / "notebooks/handson_env.json"),
                    "--format",
                    "AUTO",
                    "--overwrite",
                    parse=False,
                )
                log(f"notebooks kept: {dst}（env だけ更新。--refresh-notebooks で上書き）")
                continue
            # --refresh-notebooks：古いノートブック（名前を変えたもの）が残らないよう、消してから入れる
            if exists:
                self.d.cli("workspace", "delete", dst, "--recursive", parse=False)
            for cache in (ROOT / "notebooks").rglob("__pycache__"):  # 手元の Python のキャッシュは送らない
                shutil.rmtree(cache)
            self.d.cli("workspace", "import-dir", str(ROOT / "notebooks"), dst, "--overwrite", parse=False)
            self.import_ipynb(dst)
            log(f"notebooks imported: {dst}（環境バージョン {self.a.env_version}）")

    def import_ipynb(self, dst: str) -> None:
        """ノートブックを .ipynb にして上書きする。サーバーレスの環境のバージョンを決めておくため。"""
        import tempfile

        import nb_convert

        for py in sorted((ROOT / "notebooks").rglob("*.py")):
            rel = py.relative_to(ROOT / "notebooks").with_suffix("")
            with tempfile.NamedTemporaryFile("w", suffix=".ipynb", delete=False, encoding="utf-8") as f:
                f.write(nb_convert.convert_file(py, self.a.env_version))
                tmp = f.name
            try:
                self.d.cli(
                    "workspace",
                    "import",
                    f"{dst}/{rel.as_posix()}",
                    "--file",
                    tmp,
                    "--format",
                    "JUPYTER",
                    "--language",
                    "PYTHON",
                    "--overwrite",
                    parse=False,
                )
            finally:
                os.unlink(tmp)

    def write_env_only(self):
        (ROOT / "notebooks/handson_env.json").write_text(json.dumps(self.env, ensure_ascii=False, indent=2))

    def run(self):
        t0 = time.time()
        self.uc()
        self.storage()
        self.data()
        self.write_env()
        self.grants()
        for step in ("lakebase", "zerobus"):
            if step in self.skip:
                continue
            try:
                getattr(self, step)()
            except (DbxError, subprocess.CalledProcessError, KeyError, IndexError) as e:
                log(f"!! {step} を飛ばした: {str(e)[:300]}")
                self.report.setdefault("skipped", {})[step] = str(e)[:300]
        self.write_env_only()
        if "job" not in self.skip:
            self.job()
        if "genie" not in self.skip:
            self.genie()
        self.write_env_only()
        if "notebooks" not in self.skip:
            self.notebooks()
        self.report["elapsed_s"] = int(time.time() - t0)
        out = ROOT / ".setup-report.json"
        out.write_text(json.dumps(self.report, ensure_ascii=False, indent=2))
        print(json.dumps(self.report, ensure_ascii=False, indent=2))
        log(f"done in {self.report['elapsed_s']}s（記録: {out.name}）")


if __name__ == "__main__":
    Setup(parse_args()).run()
