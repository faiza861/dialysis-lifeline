# Contributing

1. Fork, create a branch, make a small change.
2. `python -m unittest discover -s tests -t .` must pass. Add a test for anything that touches a safety rule (infection group, double booking, early sessions, report trust, routes both ways, roles).
3. Keep the stack: Python standard library server, plain HTML/CSS/JS, scikit-learn/pandas/numpy/scipy only.
4. Never commit patient data, `data/`, certificates, keys or passwords.
5. If you change a planning assumption (water limits, 3-hour rule, slots), say so in `SAFETY.md` and `CHANGELOG.md`.
