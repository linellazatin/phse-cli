#!/usr/bin/env python3
"""Backward-compatibility shim for the bootstrap CLI.

The implementation lives in ``phse.bootstrap`` so the ``phse-bootstrap``
console script resolves from installed wheels (``scripts/`` is not
packaged). Kept for source-checkout use:

    python -m scripts.bootstrap_data          # Default: DMC, FGEN
    python -m scripts.bootstrap_data DMC FGEN GCASH  # Specific symbols
    python -m scripts.bootstrap_data --all     # All listed companies
"""

if __name__ == "__main__":
    from phse.bootstrap import app

    app()
