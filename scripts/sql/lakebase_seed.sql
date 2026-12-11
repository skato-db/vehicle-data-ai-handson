-- 01章の模擬の試験管理DB（Lakebase Postgres）。何度流しても同じ状態になる。
CREATE SCHEMA IF NOT EXISTS test_mgmt;

CREATE TABLE IF NOT EXISTS test_mgmt.vehicles (
  vehicle_id   text PRIMARY KEY,
  model_code   text NOT NULL,
  build_phase  text NOT NULL,
  tire_size    text NOT NULL,
  rdyn_m       numeric(5,3) NOT NULL,
  updated_at   timestamptz NOT NULL DEFAULT now()
);
INSERT INTO test_mgmt.vehicles (vehicle_id, model_code, build_phase, tire_size, rdyn_m) VALUES
  ('EVX01', 'EVX-P1', '試作1次', '235/45R19', 0.329),
  ('EVX02', 'EVX-P1', '試作1次', '225/50R18', 0.318),
  ('EVX03', 'EVX-P1', '試作1次', '225/50R18', 0.318)
ON CONFLICT (vehicle_id) DO UPDATE SET tire_size = EXCLUDED.tire_size, rdyn_m = EXCLUDED.rdyn_m;

CREATE TABLE IF NOT EXISTS test_mgmt.parts_master (
  part_no      text PRIMARY KEY,
  part_name    text NOT NULL,
  supplier     text NOT NULL,
  ecu          text,
  updated_at   timestamptz NOT NULL DEFAULT now()
);
INSERT INTO test_mgmt.parts_master (part_no, part_name, supplier, ecu) VALUES
  ('EAX-MOT-330', 'eAxle モーター 330Nm', '仕入先A（架空）', 'MCU'),
  ('EAX-INV-SIC1', 'インバーター（SiC）', '仕入先B（架空）', 'MCU'),
  ('EAX-PMP-02', '冷却水ポンプ', '仕入先C（架空）', 'TMU'),
  ('EAX-CON-PMP', 'ポンプ用コネクタ', '仕入先D（架空）', NULL),
  ('BAT-78K', '電池パック 78kWh', '仕入先E（架空）', 'BMS')
ON CONFLICT (part_no) DO NOTHING;

CREATE TABLE IF NOT EXISTS test_mgmt.ecu_software (
  vehicle_id   text NOT NULL,
  sw_version   text NOT NULL,
  applied_on   date NOT NULL,
  note         text,
  PRIMARY KEY (vehicle_id, sw_version)
);
INSERT INTO test_mgmt.ecu_software VALUES
  ('EVX01', 'EAX-SW 2.3.0', '2026-11-01', '初期'),
  ('EVX02', 'EAX-SW 2.3.0', '2026-11-01', '初期'),
  ('EVX03', 'EAX-SW 2.3.0', '2026-11-01', '初期'),
  ('EVX01', 'EAX-SW 2.4.0', '2026-11-24', 'EVX-C-101 rev3、Rdyn 更新'),
  ('EVX02', 'EAX-SW 2.4.0', '2026-11-24', 'EVX-C-101 rev3')
ON CONFLICT DO NOTHING;
