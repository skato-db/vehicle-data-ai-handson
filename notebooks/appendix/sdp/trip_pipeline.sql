-- 付録 A4：02章（Bronze → Silver → Gold）を、Lakeflow Spark Declarative Pipelines（SDP）のパイプラインにしたもの。
-- このファイルは、付録 A4 のノートブックが作るパイプラインのソースです。
-- ${landing} と ${raw} は、パイプラインの設定（configuration）で渡す値です（自分のボリュームのパス）。
-- 表は、パイプラインの既定のスキーマ（<自分のスキーマ>_sdp）に作られます。

-- 1. Bronze：取り込み元のフォルダに届いた CSV を、新しいファイルの分だけ追記する（裏で Auto Loader が動く）
CREATE OR REFRESH STREAMING TABLE bronze_trip_summary (
  -- データ品質の約束（expectation）：走行ID がない行は、取り込むが件数を記録する（WARN）
  CONSTRAINT trip_id_present EXPECT (trip_id IS NOT NULL)
)
COMMENT '走行サマリーの CSV を届いたまま追記した表（1行＝1走行）'
AS SELECT
  *,
  _metadata.file_name              AS _file_name,
  _metadata.file_modification_time AS _file_mtime,
  current_timestamp()              AS _ingested_at
FROM STREAM read_files(
  '${landing}/trip_summary/',
  format => 'csv',
  header => true,
  pathGlobFilter => 'trip_summary_*.csv',
  schemaHints => 'trip_date DATE, start_time TIMESTAMP, end_time TIMESTAMP'
);

-- 2. Silver：走行IDで1行にする（同じ走行が2回届いたら、ファイルの更新時刻が新しい方にする）
CREATE OR REFRESH STREAMING TABLE silver_trip_summary
COMMENT '走行サマリー（1行＝1走行）。trip_id ごとに、いちばん新しいファイルの行だけを残したもの';

CREATE FLOW silver_trip_summary_cdc AS AUTO CDC INTO silver_trip_summary
FROM STREAM(bronze_trip_summary)
KEYS (trip_id)
SEQUENCE BY _file_mtime
COLUMNS * EXCEPT (_rescued_data)
STORED AS SCD TYPE 1;

-- 3. 試験台帳：全件が入った1ファイルを、マテリアライズドビューで読む
CREATE OR REFRESH MATERIALIZED VIEW test_ledger
COMMENT '試験台帳（1行＝1試験）'
AS SELECT test_id, CAST(test_date AS DATE) AS test_date, vehicle_id, scenario, evaluation_item, ecu_sw_version
FROM read_files('${raw}/ledger/test_ledger.csv', format => 'csv', header => true);

-- 4. Gold：走行ごとの指標（台帳と結合し、仕込みを見つけるフラグを付ける）
CREATE OR REFRESH MATERIALIZED VIEW gold_trip_summary (
  -- 距離が 0 以下の走行は、Gold に入れない（DROP ROW）
  CONSTRAINT positive_distance EXPECT (distance_km > 0) ON VIOLATION DROP ROW
)
COMMENT '1行＝1走行の指標。台帳（評価項目）と結合し、仕込みを見つけるためのフラグを付けたもの'
AS SELECT
  s.*,
  l.evaluation_item,
  s.torque_limit_events >= 2                                AS is_torque_limited,
  s.slip_events > 10                                        AS is_high_slip,
  s.scenario IN ('regen', 'city') AND s.regen_ratio < 0.10  AS is_low_regen,
  s.fault_flag_count > 0                                    AS has_fault
FROM silver_trip_summary s
LEFT JOIN test_ledger l USING (test_id);

-- 5. Gold：1日×車両の電力量と電費（電費＝正味の電力量（kWh）×1000 ÷ 距離（km））
CREATE OR REFRESH MATERIALIZED VIEW gold_daily_energy
COMMENT '1日×1車両の電力量（kWh）と電費（Wh/km）'
AS SELECT
  trip_date, vehicle_id,
  count(*)                                                   AS trips,
  round(sum(distance_km), 2)                                 AS distance_km,
  round(sum(energy_consumed_kwh), 3)                         AS energy_consumed_kwh,
  round(sum(energy_regen_kwh), 3)                            AS energy_regen_kwh,
  round(sum(energy_net_kwh), 3)                              AS energy_net_kwh,
  round(sum(energy_net_kwh) * 1000 / sum(distance_km), 1)    AS efficiency_wh_per_km,
  round(sum(energy_regen_kwh) / sum(energy_consumed_kwh), 3) AS regen_ratio,
  sum(torque_limit_events)                                   AS torque_limit_events,
  sum(slip_events)                                           AS slip_events,
  sum(fault_flag_count)                                      AS fault_flag_count,
  max(max_motor_temp_c)                                      AS max_motor_temp_c
FROM gold_trip_summary
GROUP BY trip_date, vehicle_id;
