#!/usr/bin/env python3
"""Explicit GitHub Copilot SDK prompt transport."""

from __future__ import annotations

import sys
import os
from pathlib import Path

if __name__ == "__main__" and any(arg in {"--help", "-h"} for arg in sys.argv[1:]):
    print(
        "usage: invoke-copilot-prompt.py <topic> [options]\n\n"
        "--help and -h are reserved tokens and never launch a task.\n"
        "For files with these names, use ./--help or ./-h.\n\n"
        "Explicit GitHub Copilot SDK only; no legacy CLI fallback.\n"
        "The invoking Host supplies exactly one binding from the approved task:\n"
        "  --sdk-task-binding PATH    Consultant or scoped version-4 Worker\n"
        "  --sdk-review-binding PATH  Fresh prompt-only Reviewer\n\n"
        "Select the model, effort, admitted ledger, artifact and terminal receipt.\n"
        "A binding is not permission. Check launch, data and billing approval separately.\n"
        "See docs/sdk-execution.md: Explicit Copilot read-only execution and Copilot scoped Host file tools."
    )
    raise SystemExit(0)


_RUNTIME_NAMESPACE = Path(os.path.abspath(sys.argv[0] if __name__ == "__main__" else __file__)).parent
sys.path.insert(0, str(_RUNTIME_NAMESPACE))  # Import the selected adjacent participant.

from provider_prompt import launch


if __name__ == "__main__":
    raise SystemExit(launch("copilot", sys.argv[1:], runtime_namespace=_RUNTIME_NAMESPACE))
