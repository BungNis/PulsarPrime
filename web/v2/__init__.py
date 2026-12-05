"""PulsarPrime v2 engine — the central calculator (plan: docs/plans/v2 เฟส 1 · เครื่องคำนวณกลาง).

No Flask, no web.app: everything here is importable and testable on its own. The rules live in
data/ (values + links as rows); the code only knows HOW to calculate, never WHAT a human is.
"""
