# Contributing

This is a personal prototype of shadow mode triage rules (AIP-124). Issues and
small pull requests are welcome.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[test]" \
  --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt
pytest -q
```

- Tests must not need network access or a token.
- Do not change the reported backtest numbers or the demo media unless you
  regenerate them and say how.
- The prototype must stay read only toward GitHub.
