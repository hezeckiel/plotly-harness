"""Run the chart tool without an agent: python -m plotly_py.cli <spec.json> [...]"""
from __future__ import annotations

import sys
from pathlib import Path

from pydantic import ValidationError

from .errors import GraphError
from .models import GraphSpec
from .tool import create_graph


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("usage: python -m plotly_py.cli <spec.json> [<spec.json> ...]", file=sys.stderr)
        return 2
    code = 0
    for a in args:
        try:
            spec = GraphSpec.model_validate_json(Path(a).read_text())
            print(create_graph(spec).model_dump_json(indent=2))
        except (GraphError, ValidationError, OSError) as e:
            print(f"{a}: {e}", file=sys.stderr)
            code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
