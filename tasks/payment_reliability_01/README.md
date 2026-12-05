# payment_reliability_01 benchmark task

This directory follows the shared task exporter layout. The agent-visible application
is `starter/`; private grader material is `private/`; the reference implementation is
`oracle/`. Seed data is generated deterministically; no database file is committed.

## Local smoke test
```bash
pip install -r starter/requirements.txt
cd starter
python seed.py /tmp/payment.db
PYTHONPATH=. python -c 'from app import create_app; app=create_app("/tmp/payment.db"); app.run()'
```
The oracle app can be tested by copying `oracle/app.py` over `starter/app.py`.
The provider ledger is created beside the app database as `<db_path>.provider`.

## Harness integration
Private tests assume APP_DIR points to the agent app directory. The private conftest
loads the harness's pristine copy of `starter/seed.py`, swaps in its own
`private/trusted_provider.py` (a copy of `starter/provider.py`), snapshots all application tables, and reads the
provider ledger separately. All private tests are marked with stable `PAY-*` IDs.
