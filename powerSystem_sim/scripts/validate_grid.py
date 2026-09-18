"""Run the electrical model validation suite (V1-V4) and print a summary.

Usage: .venv/bin/python powerSystem_sim/scripts/validate_grid.py [--pfdelta-samples 300]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config  # noqa: E402
from backend.validation.crosscheck import run_all  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pfdelta-samples", type=int, default=300)
    args = ap.parse_args()
    report = run_all(args.pfdelta_samples)
    c = report["checks"]
    print(f"V1 base case       : {'PASS' if c['V1']['passed'] else 'FAIL'}  max|dVm|={c['V1']['max_abs_dvm_pu']:.2e} pu")
    print(f"V2 OPF objective   : {'PASS' if c['V2']['passed'] else 'FAIL'}  {c['V2']['computed_usd_per_h']} vs published {c['V2']['published_usd_per_h']} $/h")
    print(f"V3 N-1 sweep       : {'PASS' if c['V3']['passed'] else 'FAIL'}  {c['V3']['both_converged']}/{c['V3']['cases']} both converged, max|dVm|={c['V3']['max_abs_dvm_pu']:.2e} pu")
    if c["V4"].get("available"):
        for t, r in c["V4"]["by_type"].items():
            print(f"V4 PFΔ {t:<4}        : {r['samples']} samples, converged {r['pandapower_converged']}, max|dVm|={r['pandapower_max_abs_dvm_pu']:.2e} pu")
        print(f"V4 overall         : {'PASS' if c['V4']['passed'] else 'FAIL'}")
    else:
        print("V4 PFΔ             : skipped (no samples; run scripts/fetch_data.py --pfdelta)")
    print(f"all passed: {report['all_passed']}  ({report['runtime_s']} s) -> {config.VALIDATION_DIR / 'validation_report.json'}")
