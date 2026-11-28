"""Tiny test runner: pytest is not installed in the deployment venv.

Runs every unittest.TestCase in tests/ plus module-level test_* functions
(the legacy style used by tests/test_operations.py).

Usage: python tests/run_tests.py [-v]
"""
import importlib.util
import inspect
import sys
import unittest
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_modules():
    mods = []
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        spec = importlib.util.spec_from_file_location(f"t_{path.stem}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mods.append((path.name, mod))
    return mods


def main():
    verbose = "-v" in sys.argv
    failures, passed = [], 0
    loader = unittest.TestLoader()
    for name, mod in load_modules():
        suite = loader.loadTestsFromModule(mod)
        res = unittest.TextTestRunner(verbosity=2 if verbose else 1).run(suite)
        passed += res.testsRun - len(res.failures) - len(res.errors)
        for case, tb in res.failures + res.errors:
            failures.append(f"{name}::{case.id().split('.')[-1]}\n{tb}")
        funcs = [(n, f) for n, f in vars(mod).items()
                 if n.startswith("test_") and inspect.isfunction(f)]
        for fn_name, fn in funcs:
            try:
                fn()
                passed += 1
                if verbose:
                    print(f"{name}::{fn_name} ... ok")
            except Exception:
                failures.append(f"{name}::{fn_name}\n{traceback.format_exc()}")

    print("\n" + "=" * 70)
    print(f"passed: {passed}  failed: {len(failures)}")
    for f in failures:
        print("\n--- FAIL ---\n" + f)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
