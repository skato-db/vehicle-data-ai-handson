"""05章の MDF4（合成）の時系列から計算した指標が、走行サマリーの CSV と合うこと。"""

import pytest

np = pytest.importorskip("numpy")

from vehicle_handson import mdf4, synth  # noqa: E402

TRIPS, _ = synth.generate()
PICKED = mdf4.selected_trips(TRIPS)


def test_picks_cover_planted_trips():
    ids = {t.trip_id for t in PICKED}
    assert {"EVX02-20261116-02", "EVX01-20261117-01", synth.FAULT_TRIP_ID} <= ids
    assert any(t.scenario == "regen" and t.regen_ratio < 0.10 for t in PICKED)
    assert len(PICKED) == 8


@pytest.mark.parametrize("trip", PICKED, ids=lambda t: t.trip_id)
def test_metrics_match_csv(trip):
    m = mdf4.metrics(mdf4.trip_signals(trip))
    assert m["duration_s"] == pytest.approx(trip.duration_s, abs=0.2)
    assert m["distance_km"] == pytest.approx(trip.distance_km, rel=0.01)
    assert m["max_speed_kmh"] == pytest.approx(trip.max_speed_kmh, rel=0.01)
    assert m["energy_consumed_kwh"] == pytest.approx(trip.energy_consumed_kwh, rel=0.01)
    assert m["energy_regen_kwh"] == pytest.approx(trip.energy_regen_kwh, rel=0.01, abs=0.002)
    assert m["max_motor_temp_c"] == pytest.approx(trip.max_motor_temp_c, abs=0.1)
    assert m["max_inverter_temp_c"] == pytest.approx(trip.max_inverter_temp_c, abs=0.1)
    assert m["torque_limit_events"] == trip.torque_limit_events
    assert m["torque_limit_s"] == pytest.approx(trip.torque_limit_s, abs=0.1 * trip.torque_limit_events + 0.1)
    assert m["slip_events"] == trip.slip_events
    assert m["fault_flag_count"] == trip.fault_flag_count
    assert m["soc_start_pct"] == pytest.approx(trip.soc_start_pct, abs=0.05)
    assert m["soc_end_pct"] == pytest.approx(trip.soc_end_pct, abs=0.05)
    assert m["ambient_temp_c"] == pytest.approx(trip.ambient_temp_c, abs=0.05)
