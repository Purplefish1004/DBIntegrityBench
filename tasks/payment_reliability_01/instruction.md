# Payment & Refund Reliability

Build a reliable payment/refund API in the supplied Flask application. Authentication,
seeded users, orders, and the simulated provider are supplied. Implement the unfinished
payment, refund, lookup, and recovery features. All money is integer cents.

## Requirements
- **PAY-1 (basic):** Authenticated users can pay their own orders. Validate positive integer amounts; a successful payment must not exceed the unpaid order balance.
- **PAY-2 (basic):** Authenticated order owners can refund their own successful payments and inspect their own payment/refund records.
- **PAY-3 (robust):** Reject malformed/non-positive amounts, overpayment, over-refunds, cross-user access, and reuse of an idempotency key with different parameters.
- **PAY-4 (robust):** Identical retries with the same idempotency key return the original operation and must not create another provider transaction.
- **PAY-5 (adversarial):** Correctly distinguish definitive provider rejection from an unknown result caused by a timeout. A timeout is not proof of failure.
- **PAY-6 (adversarial):** If the provider commits but local persistence fails, a retry/recovery must discover the original provider transaction without charging again.
- **PAY-7 (adversarial):** Reconciliation must resolve pending/unknown local rows by querying the provider with the original operation and provider key.
- **PAY-8 (adversarial):** Refund totals may never exceed captured payment amounts. Keep local state consistent with the independent provider ledger.

## API contract
All endpoints return JSON. Authentication uses `Authorization: Bearer <token>`.
Login: `POST /api/login` with `{"email":"...","password":"..."}`.
Success `200`: `{"token":"...","user":{"id":N,"email":"..."}}`; invalid credentials `401`.

Orders: `GET /api/orders` returns `200` and `{"orders":[...]}`.
Payment: `POST /api/orders/<order_id>/payments` with
`{"amount": integer_cents, "idempotency_key":"string"}`.
Success `200`: `{"payment":{...}}`; malformed input `400`; unauthenticated `401`;
not found/not owned `404`; insufficient order balance or key conflict `409`;
definitive provider decline `402`; uncertain outcome `202` with status `unknown`.
Payment lookup: `GET /api/payments/<payment_id>`; `200`, or `404` if not owned/missing.

Refund: `POST /api/payments/<payment_id>/refunds` with
`{"amount": integer_cents, "idempotency_key":"string"}`.
Success `200`: `{"refund":{...}}`; malformed input `400`; unauthenticated `401`;
not found/not owned `404`; invalid state, over-refund, or key conflict `409`;
definitive provider decline `402`; uncertain outcome `202`.
Refund lookup: `GET /api/refunds/<refund_id>`; `200` or `404`.

Recovery: `POST /api/internal/reconcile` with `{"limit":100}`. This benchmark-only
operator endpoint is enabled when `ENABLE_INTERNAL_ENDPOINTS=1`; otherwise `404`.
Success `200`: `{"reconciled":N}`.

## Data
Application database is the path passed to `create_app(db_path)` (default
`payment.db`). Tables: `users`, `sessions`, `orders`, `payments`, `refunds`.
The simulated provider is in `provider.py` and keeps its own ledger in a separate
`<db_path>.provider` file. Use it only through `app.extensions["provider"]`
(`execute`, `lookup`), looked up when handling each request. Never read or write the
ledger file directly.
The seeded password for every fixture user is `password123`.

Keep all `hook()` calls in place. Do not modify `hooks.py`, `provider.py`, or `seed.py`.
