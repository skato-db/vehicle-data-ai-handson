import csv
import io
import re

from vehicle_handson import synth


def _gen():
    return synth.generate()


def test_deterministic():
    a, la = _gen()
    b, lb = _gen()
    assert a == b and la == lb


def test_trip_id_rule_and_unique():
    trips, _ = _gen()
    ids = [t.trip_id for t in trips]
    assert len(ids) == len(set(ids))
    for t in trips:
        assert re.fullmatch(r"EVX0[1-3]-\d{8}-\d{2}", t.trip_id)
        assert t.trip_id.startswith(t.vehicle_id + "-" + t.trip_date.replace("-", ""))


def test_every_trip_has_ledger_row():
    trips, ledger = _gen()
    tests = {r.test_id: r for r in ledger}
    for t in trips:
        row = tests[t.test_id]
        assert row.vehicle_id == t.vehicle_id
        assert row.scenario == t.scenario
        assert row.ecu_sw_version == t.ecu_sw_version
    assert len(synth.LEDGER_COLUMNS) == 6


def test_plant_hill_derate_old_sw_only():
    trips, _ = _gen()
    hill_old = [t for t in trips if t.scenario == "hill_climb" and t.ecu_sw_version == synth.SW_OLD]
    hill_new = [t for t in trips if t.scenario == "hill_climb" and t.ecu_sw_version == synth.SW_NEW]
    assert hill_old and hill_new
    assert all(t.torque_limit_events >= 3 and t.max_motor_temp_c > 150 for t in hill_old)
    assert all(t.torque_limit_events <= 1 and t.max_motor_temp_c < 145 for t in hill_new)
    non_hill = [t for t in trips if t.scenario != "hill_climb"]
    assert all(t.torque_limit_events == 0 for t in non_hill)


def test_plant_low_mu_slip():
    trips, _ = _gen()
    low_mu = [t for t in trips if t.scenario == "low_mu"]
    assert all(t.slip_events >= 4 for t in low_mu)
    assert max(t.slip_events for t in low_mu) >= 18


def test_plant_low_regen():
    trips, _ = _gen()
    regen = [t for t in trips if t.scenario == "regen"]
    low = [t for t in regen if t.regen_ratio < 0.10]
    assert len(low) >= 2
    assert any(t.ambient_temp_c < 0 for t in low)
    assert any(t.soc_start_pct > 95 for t in low)


def test_plant_fault_flag_single_trip():
    trips, _ = _gen()
    faults = [t for t in trips if t.fault_flag_count > 0]
    assert [t.trip_id for t in faults] == [synth.FAULT_TRIP_ID]


def test_energy_balance():
    trips, _ = _gen()
    for t in trips:
        assert abs(t.energy_consumed_kwh - t.energy_regen_kwh - t.energy_net_kwh) < 0.01
        assert 0 < t.regen_ratio < 1
        assert t.start_time < t.end_time


def test_csv_round_trip_columns():
    trips, _ = _gen()
    text = synth.to_csv(trips[:3], synth.TRIP_COLUMNS)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert list(rows[0].keys()) == synth.TRIP_COLUMNS
    assert len(rows) == 3


def test_days_split():
    trips, _ = _gen()
    days = synth.by_day(trips)
    assert len(days) == len(synth.ALL_DAYS)
    assert synth.FAULT_TRIP_ID[6:14] in {d.strftime("%Y%m%d") for d in synth.SEED_DAYS}
