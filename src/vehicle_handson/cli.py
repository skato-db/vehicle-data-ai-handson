"""データを作るコマンド。

python -m vehicle_handson.cli data  --out data/seed
python -m vehicle_handson.cli docs  --out data/docs   # HTML を作り、plutoprint で PDF にする
python -m vehicle_handson.cli mdf4  --out data/mdf4   # 05章の MDF4（物理値）を作る（asammdf が要る）
"""

from __future__ import annotations

import argparse
import pathlib

from vehicle_handson import synth


def write_data(out: pathlib.Path, seed: int) -> None:
    trips, ledger = synth.generate(seed)
    days = synth.by_day(trips)
    seed_dir = out / "trip_summary"
    future_dir = out / "trip_summary_future"
    for d in (seed_dir, future_dir):
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.csv"):
            old.unlink()
    future = {d.isoformat() for d in synth.FUTURE_DAYS}
    for day, rows in sorted(days.items()):
        target = future_dir if day in future else seed_dir
        name = synth.trip_file_name(synth.date.fromisoformat(day))
        (target / name).write_text(synth.to_csv(rows, synth.TRIP_COLUMNS), encoding="utf-8")
    (out / "ledger").mkdir(parents=True, exist_ok=True)
    (out / "ledger" / "test_ledger.csv").write_text(
        synth.to_csv(ledger, synth.LEDGER_COLUMNS), encoding="utf-8"
    )
    print(f"trips={len(trips)} ledger={len(ledger)} days={len(days)} -> {out}")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("data")
    d.add_argument("--out", default="data/seed")
    d.add_argument("--seed", type=int, default=20261116)
    g = sub.add_parser("docs")
    g.add_argument("--out", default="data/docs")
    g.add_argument("--seed", type=int, default=20261116)
    g.add_argument("--html-only", action="store_true")
    m = sub.add_parser("mdf4")
    m.add_argument("--out", default="data/mdf4")
    m.add_argument("--seed", type=int, default=20261116)
    a = p.parse_args()
    if a.cmd == "mdf4":
        from vehicle_handson import mdf4

        names = mdf4.write_all(pathlib.Path(a.out), a.seed)
        print(f"mdf4={len(names)} -> {a.out}")
    elif a.cmd == "data":
        write_data(pathlib.Path(a.out), a.seed)
    else:
        from vehicle_handson import docs

        docs.write_docs(pathlib.Path(a.out), a.seed, html_only=a.html_only)


if __name__ == "__main__":
    main()
