"""S3 バケット・IAM ロール・UC のストレージ資格情報・外部ロケーションを、冪等に作る。

「探して、なければ作る、あれば更新」の順で動く。バンドルでは扱えない部分。

AWS 側：
  - バケット（パブリックアクセスはすべて止める。SSE-S3。タグ Owner / RemoveAfter）
  - IAM ロール（UC のマスターロールと自分自身から AssumeRole。外部IDは UC の資格情報から取る）
  - インラインポリシー（このバケットだけの読み書き）
Databricks 側：
  - ストレージ資格情報（IAM ロール）
  - 外部ロケーション s3://<bucket>/
"""

from __future__ import annotations

import json
import subprocess
import time

from dbx import Dbx, DbxError, log

# Databricks の UC マスターロール（AWS 商用リージョン共通）。
UC_MASTER_ROLE = "arn:aws:iam::414351767826:role/unity-catalog-prod-UCMasterRole-14S5ZJVKOTYTL"


def aws(profile: str, *args: str, check: bool = True):
    p = subprocess.run(
        ["aws", *args, "--profile", profile, "--output", "json"], capture_output=True, text=True
    )
    if p.returncode != 0:
        if check:
            raise DbxError(f"aws {' '.join(args[:2])} failed: {p.stderr.strip()[:600]}")
        return None
    try:
        return json.loads(p.stdout) if p.stdout.strip() else {}
    except json.JSONDecodeError:
        return {}


def _trust(role_arn: str, external_id: str) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": [UC_MASTER_ROLE, role_arn]},
                "Action": "sts:AssumeRole",
                "Condition": {"StringEquals": {"sts:ExternalId": external_id}},
            }
        ],
    }


def _bucket_policy(bucket: str) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": [
                    "s3:GetObject",
                    "s3:PutObject",
                    "s3:DeleteObject",
                    "s3:ListBucket",
                    "s3:GetBucketLocation",
                    "s3:ListBucketMultipartUploads",
                    "s3:ListMultipartUploadParts",
                    "s3:AbortMultipartUpload",
                ],
                "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
            },
            {"Effect": "Allow", "Action": ["sts:AssumeRole"], "Resource": ["*"]},
        ],
    }


def ensure_s3_location(
    d: Dbx,
    aws_profile: str,
    bucket: str,
    region: str,
    role_name: str,
    credential_name: str,
    location_name: str,
    owner: str,
    remove_after: str,
) -> str:
    """作った（または既にあった）外部ロケーションの URL を返す。"""
    tags = [
        {"Key": "Owner", "Value": owner},
        {"Key": "RemoveAfter", "Value": remove_after},
        {"Key": "Purpose", "Value": "vehicle-data-ai-handson"},
    ]
    acct = aws(aws_profile, "sts", "get-caller-identity")["Account"]
    role_arn = f"arn:aws:iam::{acct}:role/{role_name}"

    # 1) バケット
    if aws(aws_profile, "s3api", "head-bucket", "--bucket", bucket, check=False) is None:
        log(f"S3 bucket create: {bucket} ({region})")
        aws(
            aws_profile,
            "s3api",
            "create-bucket",
            "--bucket",
            bucket,
            "--region",
            region,
            "--create-bucket-configuration",
            f"LocationConstraint={region}",
        )
    else:
        log(f"S3 bucket exists: {bucket}")
    aws(
        aws_profile,
        "s3api",
        "put-public-access-block",
        "--bucket",
        bucket,
        "--public-access-block-configuration",
        "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true",
    )
    aws(
        aws_profile,
        "s3api",
        "put-bucket-encryption",
        "--bucket",
        bucket,
        "--server-side-encryption-configuration",
        json.dumps({"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}),
    )
    aws(
        aws_profile,
        "s3api",
        "put-bucket-tagging",
        "--bucket",
        bucket,
        "--tagging",
        json.dumps({"TagSet": tags}),
    )

    # 2) IAM ロール（外部IDは仮。資格情報を作ってから本物に直す）
    if aws(aws_profile, "iam", "get-role", "--role-name", role_name, check=False) is None:
        log(f"IAM role create: {role_name}")
        placeholder = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": UC_MASTER_ROLE},
                    "Action": "sts:AssumeRole",
                    "Condition": {"StringEquals": {"sts:ExternalId": "0000"}},
                }
            ],
        }
        aws(
            aws_profile,
            "iam",
            "create-role",
            "--role-name",
            role_name,
            "--assume-role-policy-document",
            json.dumps(placeholder),
            "--tags",
            *[f"Key={t['Key']},Value={t['Value']}" for t in tags],
            "--description",
            "UC storage credential for vehicle-data-ai-handson",
        )
        time.sleep(10)
    else:
        log(f"IAM role exists: {role_name}")
    aws(
        aws_profile,
        "iam",
        "put-role-policy",
        "--role-name",
        role_name,
        "--policy-name",
        "uc-bucket-access",
        "--policy-document",
        json.dumps(_bucket_policy(bucket)),
    )

    # 3) ストレージ資格情報
    cred = d.api("get", f"/api/2.1/unity-catalog/storage-credentials/{credential_name}", check=False)
    if cred is None:
        log(f"storage credential create: {credential_name}")
        try:
            cred = d.api(
                "post",
                "/api/2.1/unity-catalog/storage-credentials",
                {
                    "name": credential_name,
                    "aws_iam_role": {"role_arn": role_arn},
                    "comment": "vehicle-data-ai-handson",
                    "skip_validation": True,
                },
            )
        except DbxError as e:
            if "does not have CREATE" in str(e):
                raise DbxError(
                    "このワークスペースでは、ストレージ資格情報か外部ロケーションを作る権限がありません。"
                    "メタストアの管理者に CREATE STORAGE CREDENTIAL と CREATE EXTERNAL LOCATION を付けてもらうか、"
                    "--storage volume（UC ボリュームで代える）で流してください。S3 バケットと IAM ロールは作成済みのまま残ります。"
                ) from e
            raise
    else:
        log(f"storage credential exists: {credential_name}")
    external_id = cred["aws_iam_role"]["external_id"]

    # 4) 信頼ポリシーを本物の外部IDと自己 AssumeRole に更新
    aws(
        aws_profile,
        "iam",
        "update-assume-role-policy",
        "--role-name",
        role_name,
        "--policy-document",
        json.dumps(_trust(role_arn, external_id)),
    )

    # 5) 外部ロケーション（IAM の反映を待ちながら数回試す）
    url = f"s3://{bucket}/"
    loc = d.api("get", f"/api/2.1/unity-catalog/external-locations/{location_name}", check=False)
    if loc is not None:
        log(f"external location exists: {location_name} -> {loc['url']}")
        return loc["url"]
    last = None
    for i in range(20):  # IAM の信頼ポリシーの反映に数分かかることがある
        try:
            d.api(
                "post",
                "/api/2.1/unity-catalog/external-locations",
                {
                    "name": location_name,
                    "url": url,
                    "credential_name": credential_name,
                    "comment": "vehicle-data-ai-handson landing",
                },
            )
            log(f"external location created: {location_name} -> {url}")
            return url
        except DbxError as e:  # IAM の反映待ち
            last = e
            log(f"external location not ready yet ({i + 1}/20), waiting 20s（IAM の反映待ち）")
            time.sleep(20)
    raise DbxError(f"external location create failed: {last}")


def teardown_s3_location(
    d: Dbx, aws_profile: str, bucket: str, role_name: str, credential_name: str, location_name: str
) -> None:
    d.api("delete", f"/api/2.1/unity-catalog/external-locations/{location_name}?force=true", check=False)
    d.api("delete", f"/api/2.1/unity-catalog/storage-credentials/{credential_name}?force=true", check=False)
    aws(aws_profile, "s3", "rm", f"s3://{bucket}", "--recursive", check=False)
    aws(aws_profile, "s3api", "delete-bucket", "--bucket", bucket, check=False)
    aws(
        aws_profile,
        "iam",
        "delete-role-policy",
        "--role-name",
        role_name,
        "--policy-name",
        "uc-bucket-access",
        check=False,
    )
    aws(aws_profile, "iam", "delete-role", "--role-name", role_name, check=False)
    log("S3 / IAM / external location removed")
