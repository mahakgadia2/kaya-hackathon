"""Reset the database to the synthetic Data Centre Alpha demo case (spec section 15). Repeatable.

    python scripts/reset_demo.py            # case created, documents attached (steps 1-2)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from equiva.workflow import orchestrator as o  # noqa: E402

if __name__ == "__main__":
    print(o.bootstrap_demo())
