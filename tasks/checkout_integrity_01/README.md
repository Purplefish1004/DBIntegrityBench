# Checkout and inventory integrity task

This task follows the shared coding-task layout. The agent-visible starter app
is in `starter/`, hidden behavioral tests are in `private/`, and the correct
implementation is in `oracle/`. `fixtures/seed.py` is the pristine database
fixture used by the verifier. Database files are generated at test time and
are not committed.

Run the public tests from the repository root with:

```bash
PYTHONPATH=tasks/checkout_integrity_01/starter python -m pytest tasks/checkout_integrity_01/starter/tests_public -q
```

The shared task checker validates that the starter fails every requirement,
the oracle passes all requirements, and each faulty implementation fails only
its declared requirement.
