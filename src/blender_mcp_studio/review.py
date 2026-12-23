"""Human-only review command."""

import json
import sys

from .core import inspect, record_review


def main():
    args = sys.argv[1:]
    try:
        if len(args) not in (1, 5):
            raise ValueError(
                "Expected FILE [SHA256 approve|reject|revise REVIEWER REASON]"
            )
        result = inspect(args[0]) if len(args) == 1 else record_review(*args)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
