"""Test package marker.

Makes ``tests`` importable as a package so that ``from tests.conftest import ...``
works regardless of how pytest is invoked (bare ``pytest`` in CI vs
``python -m pytest`` locally, which additionally puts the repo root on
``sys.path``).
"""
