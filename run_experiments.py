"""Run the V2 experiments and save the results to a NEW folder under results/.

    python run_experiments.py                 # calibrate, then E1, E2, E3 on the test seeds
    python run_experiments.py --quick         # tiny run (a few seeds) just to check the setup

Protocol: C's parameters are chosen on the calibration seeds only, frozen, and then
every experiment runs on the separate test seeds. Everything is SIMULATED: results
describe performance inside the simulator, not on real roads.
"""
import argparse
import time
from pathlib import Path

from dialysis.v2 import experiments as ex
from dialysis.v2.config import V2Config

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="DialysisLifeline V2 experiments")
    parser.add_argument("--quick", action="store_true", help="tiny run on separate throw-away seeds, just to check the setup")
    parser.add_argument("--out", default=str(HERE / "results"))
    args = parser.parse_args()

    cfg = V2Config().validate()
    calibration = ex.read_seeds(HERE / "experiments" / "seeds" / "calibration_seeds.txt")
    test = ex.read_seeds(HERE / "experiments" / "seeds" / "test_seeds.txt")
    if set(calibration) & set(test):
        raise SystemExit("Calibration and test seeds must not overlap.")
    if args.quick:   # throw-away seeds, so the real test seeds are never touched by a quick check
        calibration, test = [9001, 9002, 9003], [9101, 9102, 9103, 9104, 9105]

    started = time.time()
    print(f"Calibrating policy C on {len(calibration)} calibration seeds ...")
    cal = ex.calibrate(calibration, cfg)
    for label, p in cal["selected"].items():
        print(f"  {label}: lam={p['lam']} beta={p['beta']} leg_min={p['leg_min']} "
              f"(success {p['success_coverage']:.1f}%, failed {p['failed_rate']:.1f}%)")
    print(f"Running E1 (staleness) on {len(test)} test seeds ...")
    e1 = ex.e1_staleness(test, cfg)
    print("Running E2 (search comparison) ...")
    e2 = ex.e2_search(test[:10], cfg)
    print("Running E3 (policy comparison) ...")
    e3 = ex.e3_policies(test, cfg, cal["selected"])
    info = ex.provenance(cfg, calibration_seeds=calibration, test_seeds=test,
                         quick=args.quick, seconds=round(time.time() - started, 1))
    run = ex.save_run(args.out, dict(run_info=info, calibration=cal, e1_staleness=e1,
                                     e2_search=e2, e3_policies=e3),
                      cfg, "quick" if args.quick else "")
    print(f"Saved to {run}  ({info['seconds']} s)")


if __name__ == "__main__":
    main()
