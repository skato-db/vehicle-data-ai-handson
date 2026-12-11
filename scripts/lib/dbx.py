"""databricks CLI を呼ぶ薄いラッパー（標準ライブラリだけで動く）。

- 認証は CLI のプロファイルに任せる。トークンは扱わない・表示しない。
- シークレットの値は一時ファイル（0600）経由で渡し、コマンドラインやログに出さない。
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass


class DbxError(RuntimeError):
    pass


def log(msg: str) -> None:
    print(f"[setup] {msg}", flush=True)


@dataclass
class Dbx:
    profile: str
    warehouse_id: str | None = None
    dry_run: bool = False

    # ---- CLI ----
    def cli(self, *args: str, json_body: dict | None = None, check: bool = True, parse: bool = True):
        cmd = ["databricks", *args, "-p", self.profile]
        tmp = None
        if json_body is not None:
            fd, tmp = tempfile.mkstemp(suffix=".json")
            os.chmod(tmp, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(json_body, f)
            cmd += ["--json", f"@{tmp}"]
        if parse:
            cmd += ["-o", "json"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True)
        finally:
            if tmp:
                os.unlink(tmp)
        if p.returncode != 0:
            if check:
                raise DbxError(f"{' '.join(args[:3])} failed: {p.stderr.strip()[:800]}")
            return None
        if not parse:
            return p.stdout
        out = p.stdout.strip()
        return json.loads(out) if out else {}

    def api(self, method: str, path: str, body: dict | None = None, check: bool = True):
        return self.cli("api", method, path, json_body=body, check=check)

    # ---- SQL（ステートメント実行 API） ----
    def sql(self, statement: str, check: bool = True) -> list[list]:
        if self.dry_run:
            log(f"(dry-run) SQL: {statement[:160]}")
            return []
        body = {
            "warehouse_id": self.warehouse_id,
            "statement": statement,
            "wait_timeout": "50s",
            "on_wait_timeout": "CONTINUE",
            "format": "JSON_ARRAY",
            "disposition": "INLINE",
        }
        r = self.api("post", "/api/2.0/sql/statements", body)
        sid = r["statement_id"]
        while r["status"]["state"] in ("PENDING", "RUNNING"):
            time.sleep(2)
            r = self.api("get", f"/api/2.0/sql/statements/{sid}")
        state = r["status"]["state"]
        if state != "SUCCEEDED":
            msg = r["status"].get("error", {}).get("message", state)
            if check:
                raise DbxError(f"SQL failed: {msg[:600]}\n  -> {statement[:300]}")
            log(f"SQL skipped ({msg[:200]})")
            return []
        return r.get("result", {}).get("data_array", []) or []

    # ---- 便利関数 ----
    def current_user(self) -> str:
        return self.cli("current-user", "me")["userName"]

    def workspace_host(self) -> str:
        """~/.databrickscfg からプロファイルのホストを読む（トークンは読まない）。"""
        import configparser

        cfg = configparser.ConfigParser()
        cfg.read(os.environ.get("DATABRICKS_CONFIG_FILE", os.path.expanduser("~/.databrickscfg")))
        if self.profile in cfg and cfg[self.profile].get("host"):
            return cfg[self.profile]["host"].rstrip("/")
        raise DbxError(f"profile {self.profile} の host が ~/.databrickscfg にありません")

    def pick_warehouse(self) -> str:
        whs = self.cli("warehouses", "list")
        whs = [w for w in whs if w.get("enable_serverless_compute")] or whs
        if not whs:
            raise DbxError("SQL warehouse がありません。--warehouse-id で指定してください")
        running = [w for w in whs if w.get("state") == "RUNNING"]
        starter = [w for w in whs if "Starter" in w.get("name", "")]
        return (starter or running or whs)[0]["id"]

    def fs_cp(self, src: str, dst: str, recursive: bool = False) -> None:
        if self.dry_run:
            log(f"(dry-run) cp {src} -> {dst}")
            return
        args = ["fs", "cp", "--overwrite", src, dst]
        if recursive:
            args.insert(2, "-r")
        self.cli(*args, parse=False)

    def upsert_uc_secret(self, catalog: str, schema: str, name: str, value: str, comment: str) -> None:
        """UC シークレットを作る（あれば値を更新）。値は表示しない。"""
        full = f"{catalog}.{schema}.{name}"
        exists = self.api("get", f"/api/2.1/unity-catalog/secrets/{full}", check=False) is not None
        if exists:
            self.api("patch", f"/api/2.1/unity-catalog/secrets/{full}?update_mask=value", {"value": value})
            log(f"UC secret updated: {full}")
        else:
            self.api(
                "post",
                "/api/2.1/unity-catalog/secrets",
                {
                    "catalog_name": catalog,
                    "schema_name": schema,
                    "name": name,
                    "value": value,
                    "comment": comment,
                },
            )
            log(f"UC secret created: {full}")


def q(ident: str) -> str:
    """識別子を `...` で囲む（ドットで区切られた各部分）。"""
    return ".".join(f"`{p}`" for p in ident.split("."))


def lit(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def user_key(email: str) -> str:
    """メールアドレスから、スキーマ名に使える短い名前を作る（例：taro.yamada@x → taro_yamada）。"""
    local = email.split("@")[0].lower()
    return "".join(c if c.isalnum() else "_" for c in local).strip("_")
