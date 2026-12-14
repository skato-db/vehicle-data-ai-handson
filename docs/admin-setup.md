# 管理者の準備（参考）

受講者全員で**共有するもの**を、管理者が一度だけ用意します。受講者ごとのもの（スキーマ、ボリューム、表、ジョブ、Genie Agent、ダッシュボード）は、受講者が `00_setup` 以降のノートブックで自分で作ります。

受講者に伝えるのは次の2つです。

| 値 | 例 | 00_setup の入力欄 |
|---|---|---|
| カタログの名前 | `handson` | `catalog` |
| 外部ロケーションの中の S3 のパス | `s3://my-bucket/vehicle-handson` | `s3_base` |

受講者は、`<s3_base>/<カタログ>/<自分のスキーマ名>/` を自分の外部ボリューム `landing` として作り、リポジトリの `data/` をそこへコピーします（管理者がデータを置く必要はありません）。外部ボリュームはほかの外部ボリュームと同じ場所やその上下の場所を使えません。パスにカタログとスキーマの名前が入るので、受講者がスキーマ名を変えても、1つの外部ロケーションの下で重なりません。

すでに使えるカタログ・外部ロケーションがあれば、それを使ってかまいません。下の 3. の権限だけを付けてください。

## 1. S3 と IAM ロール（AWS）

参考：S3 への接続（[AWS](https://docs.databricks.com/aws/ja/connect/unity-catalog/cloud-storage/s3/s3-external-location-manual)）、ストレージ資格情報（[AWS](https://docs.databricks.com/aws/ja/connect/unity-catalog/cloud-storage/storage-credentials)）

1. S3 バケットを用意します（ワークスペースと同じリージョン。例 `ap-northeast-1`）。
2. IAM ロールを作り、次のポリシーを付けます（`<bucket>` を置き換え）。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": [
           "s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket", "s3:GetBucketLocation",
           "s3:ListBucketMultipartUploads", "s3:ListMultipartUploadParts", "s3:AbortMultipartUpload"
         ],
         "Resource": ["arn:aws:s3:::<bucket>", "arn:aws:s3:::<bucket>/*"]
       },
       {"Effect": "Allow", "Action": ["sts:AssumeRole"], "Resource": ["arn:aws:iam::<アカウントID>:role/<ロール名>"]}
     ]
   }
   ```

3. Databricks で **カタログ** → **外部データ** → **資格情報** → **資格情報を作成** を押し、ロールの ARN を入れて、ストレージ資格情報を作ります。
   画面に出る **外部 ID** を控えます。
4. IAM ロールの信頼ポリシーを次のようにします（Unity Catalog のロールと、ロール自身が引き受けられるようにする）。

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": {"AWS": [
         "arn:aws:iam::414351767826:role/unity-catalog-prod-UCMasterRole-14S5ZJVKOTYTL",
         "arn:aws:iam::<アカウントID>:role/<ロール名>"
       ]},
       "Action": "sts:AssumeRole",
       "Condition": {"StringEquals": {"sts:ExternalId": "<外部 ID>"}}
     }]
   }
   ```

   上の Unity Catalog のロールの ARN は、商用の AWS の場合です。GovCloud などでは異なります（参考のページを確かめてください）。信頼ポリシーが反映されるまで数分かかることがあります。

## 2. 外部ロケーションとカタログ

参考：外部ロケーション（[AWS](https://docs.databricks.com/aws/ja/connect/unity-catalog/cloud-storage/external-locations)）、カタログの作成（[AWS](https://docs.databricks.com/aws/ja/catalogs/create-catalog)）

必要な権限：メタストアの `CREATE EXTERNAL LOCATION`、`CREATE CATALOG`（とストレージ資格情報の `CREATE EXTERNAL LOCATION`）。

```sql
-- S3 のパスを外部ロケーションとして登録する（受講者の外部ボリュームは、この下に作られる）
CREATE EXTERNAL LOCATION IF NOT EXISTS vehicle_handson_landing
  URL 's3://<bucket>/vehicle-handson/'
  WITH (STORAGE CREDENTIAL <ストレージ資格情報>)
  COMMENT 'vehicle-data-ai-handson の受講者の landing';

-- 受講者全員で使うカタログ（既存のものを使ってもよい）
CREATE CATALOG IF NOT EXISTS handson COMMENT 'ハンズオン';
```

任意：本番でファイル到着のトリガー（フォルダにファイルが届いたらジョブを起動する）を使うなら、外部ロケーションで **ファイルイベント** を有効にすると、ファイルが多くても速く検知できます。ハンズオンの04章はスケジュールを使うので、要りません。
参考：ファイルイベント（[AWS](https://docs.databricks.com/aws/ja/connect/unity-catalog/cloud-storage/manage-external-locations)）

## 3. 受講者に付ける権限

受講者をグループ（例 `handson-users`）にまとめ、グループに付けます。

```sql
-- カタログ：使う、自分のスキーマを作る
GRANT USE CATALOG, CREATE SCHEMA ON CATALOG handson TO `handson-users`;

-- 外部ロケーション：自分の外部ボリュームを作る、ファイルを読み書きする
GRANT CREATE EXTERNAL VOLUME, READ FILES, WRITE FILES ON EXTERNAL LOCATION vehicle_handson_landing TO `handson-users`;
```

受講者は自分で作ったスキーマの持ち主になるので、その中の表・ボリュームの権限は要りません。ほかの受講者のスキーマは見えません。

そのほかに要るもの：

| もの | 内容 | 使う章 |
|---|---|---|
| サーバーレスのコンピュート | ノートブックとジョブ。環境バージョン 4 以上が選べること | 全部 |
| ストリーミングテーブル・マテリアライズドビュー | 02・03章の表は、作ると裏でサーバーレスのパイプラインが1つずつできる。受講者が自分のスキーマの中で作れること | 02・03・04 |
| SQL ウェアハウス | 受講者に `CAN USE`。サーバーレスのウェアハウスがよい。00_setup は、受講者が使えるウェアハウスを自動で選ぶ（サーバーレスで動いているものを優先）。ハンズオン用のウェアハウスを使わせたいときは、その ID を `warehouse_id` として受講者に伝える | 06・07 |
| 基盤モデル（Foundation Model APIs） | チャット用の基盤モデルのエンドポイントを使えること。00_setup が、ワークスペースにあるものから自動で選ぶ（決まった名前には頼らない）。使うモデルを決めたいときは、その名前を `llm_endpoint` として受講者に伝える | 03 |
| AI 関数 | `ai_parse_document`・`ai_query` が使えるリージョン。パートナーのモデルを使う AI 機能が有効なこと | 03 |
| ワークスペースの権限 | Databricks SQL の利用、ジョブの作成（既定で可） | 04・06・07 |
| GitHub への接続 | 05章で、サーバーレスのノートブックから `pip install` で GitHub の impulse を入れる。接続できないときは、impulse の wheel を作ってボリュームに置き、受講者に `READ VOLUME` を付ける | 05 |

## 4. プレビューと設定（ワークスペースの管理者）

**設定** → **プレビュー** で有効にします。状態は [feature-status.md](feature-status.md) を見てください。

| 項目 | 内容 | 使う章 |
|---|---|---|
| Governed agentic app-building（Genie App Builder・App Spaces） | Beta。無効ならダッシュボードで代える（06章のフォールバック） | 06 |
| Genie Agent の Agent mode・ボリュームのファイルの分析 | ボリュームの PDF を読み、MCP を使う | 07 |
| cross-Geo processing（アカウント管理者） | 東京など、モデルがない地域で、ボリュームのファイルの分析を使うとき | 07 |

## 5. 任意：MCP（GitHub）

07章で、Genie Agent に GitHub の MCP を付けるときだけ要ります。

1. **カタログ** → **外部データ** → **接続** で、GitHub の MCP の接続（例 `system.ai.github`）が使えることを確かめます。
2. 受講者に、その接続の利用の権限を付けます。
3. 受講者は 00_setup の入力欄 `mcp_connection` に接続の名前を入れます（空なら MCP なしで進みます）。

参考：MCP のツールとソースをつなぐ（[AWS](https://docs.databricks.com/aws/ja/genie-agents/external-tools)）

## 6. 参考：付録 A1・A2 を実際に動かすとき

付録はコードの説明だけで、動かさなくても進められます。動かすときに管理者が用意するもの：

- **A1（Federation）**：外部の DB（PostgreSQL など）へのネットワークの経路、DB の読み取り用ユーザー、`CREATE CONNECTION` の権限。パスワードは UC シークレットに入れ、接続から `{{secrets/<カタログ>.<スキーマ>.<名前>}}` で参照します。
- **A1（Lakeflow Connect の PostgreSQL）**：Public Preview の申請、DB の論理レプリケーション、ゲートウェイ用のクラシックのコンピュート。
- **A2（Zerobus）**：宛先の表、送信用のサービスプリンシパルと OAuth シークレット（UC シークレットに入れる）、表への `SELECT, MODIFY`。

## 7. 片付け

受講者は `99_cleanup` で自分のものを消します。そのあと管理者は、必要なら次を消します。

```sql
DROP EXTERNAL LOCATION vehicle_handson_landing;   -- 中のファイルは S3 に残る
DROP CATALOG handson CASCADE;                     -- ハンズオンのためだけに作ったとき
```

S3 の `vehicle-handson/` の下、ストレージ資格情報、IAM ロールは、AWS と Databricks の画面で消します。
