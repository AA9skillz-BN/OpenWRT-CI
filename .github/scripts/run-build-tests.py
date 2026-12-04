#!/usr/bin/env python3
"""Run repository build regression tests by tier and fail if any required test is skipped."""
import argparse
from pathlib import Path
import sys
import unittest

# Tests that fetch pinned upstream archives or compile Rust/C binaries.
# All other discovered test_*.py modules automatically belong to the fast offline tier.
INTEGRATION_TESTS = frozenset((
    "test_ap_openclash.py",
    "test_ap_turboacc.py",
    "test_fancontrol_ui.py",
    "test_fm350_packaging.py",
    "test_fm350_pdp.py",
    "test_ota_mirrors.py",
    "test_toolchain_upstream.py",
    "test_ucitrack.py",
    "test_wifi_defaults.py",
))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=("all", "fast", "integration"), default="all")
    args = parser.parse_args()

    scripts_dir = Path(__file__).resolve().parent
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))

    discovered = sorted(p.name for p in scripts_dir.glob("test_*.py"))
    missing = sorted(INTEGRATION_TESTS - set(discovered))
    if missing:
        raise SystemExit(f"INTEGRATION_TESTS references missing files: {', '.join(missing)}")

    if args.tier == "fast":
        selected = [name for name in discovered if name not in INTEGRATION_TESTS]
    elif args.tier == "integration":
        selected = [name for name in discovered if name in INTEGRATION_TESTS]
    else:
        selected = discovered

    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite()
    for name in selected:
        suite.addTests(loader.loadTestsFromName(name[:-3]))

    print(f"Running {args.tier} tier ({len(selected)} test modules)...", flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun == 0:
        raise SystemExit("Build tests failed or checks were skipped")


if __name__ == "__main__":
    main()
