"""Local command-line entry point for product reconciliation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from core.reconcile import reconcile
from infrastructure.cache import DuplicateImportError


def build_parser() -> argparse.ArgumentParser:
    project_root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Reconcile a farmer extract with a product catalogue.")
    parser.add_argument("--catalogue", type=Path, default=project_root / "data" / "input" / "Product Details XL.xls")
    parser.add_argument("--farmer", type=Path, default=project_root / "data" / "input" / "Farmer Extract XL.xls")
    parser.add_argument("--config", type=Path, default=project_root / "config.yaml")
    parser.add_argument("--output", type=Path, default=project_root / "output")
    parser.add_argument(
        "--override-import",
        action="store_true",
        help="Explicitly allow reprocessing an import that was previously committed.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    project_root = Path(__file__).resolve().parent
    try:
        result = reconcile(
            args.catalogue,
            args.farmer,
            project_root=project_root,
            output_dir=args.output,
            config_path=args.config,
            override_import=args.override_import,
        )
    except DuplicateImportError as error:
        print(
            f"Error: {error}\nUse --override-import to intentionally rerun the same input sheets.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
