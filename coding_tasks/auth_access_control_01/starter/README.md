# Shop backend

Python 3.11, Flask, and SQLite. The public catalog works. Registration, sessions, orders, and administration are not implemented: those routes return HTTP 501 and do not change the database.

```powershell
pip install -r requirements.txt
python -c "from app import create_app; create_app('instance/shop.sqlite')"
```

`create_app(database_path, seed=True)` replaces `database_path` with the schema in `schema.sql` and the deterministic fixture from `seed.py`. Omit the path to use `SHOP_DATABASE`, or `instance/shop.sqlite` when that variable is unset. Pass a different path per process when you need an isolated database. `seed=False` creates an empty schema. `create_app(path, reset=False)` opens an existing file and does not delete, reseed, or modify rows. `seed` is ignored when `reset` is false. A missing file with `reset=False` raises `FileNotFoundError`.

Each request that writes uses one deferred transaction on its connection and commits only if that request's database work finishes. A storage failure rolls the transaction back.

Seed constant: `20251205`. Every seeded account uses the password `SeedPassword1`. Record ids are deterministic and are not `1..n`.

| Email pattern | Role | Status |
| --- | --- | --- |
| `customer01@market.test` … `customer37@market.test` | customer | active |
| `ada.lovelace@market.test`, `ada.lovelace@market.example`, `adalovelace@market.test` | customer | active, three different people |
| `suspended01@market.test` … `suspended05@market.test` | customer | suspended |
| `admin01@market.test` … `admin03@market.test` | admin | active |

The fixture also contains 20 products, 100 orders, and 60 sessions (active, expired, revoked, and sessions for suspended customers). Do not hardcode ids.

## Shared rules

Protected routes read the opaque token from `Authorization: Bearer <token>` and ignore tokens anywhere else. Identity and role come from the database row for that token. A missing, malformed, unknown, expired, or revoked token is HTTP 401, as is a token whose user is suspended. Authentication is checked before existence, so an unauthenticated call is 401 even when the order or user does not exist.

Passwords are not trimmed, case-folded, or Unicode-normalized. Length is `len(password)` in Unicode code points, not bytes. An accepted password is a string of 8 to 1024 code points, inclusive. Registration and login reject anything shorter, longer, or not a string with HTTP 400, and they create no user and no session. The hash covers the entire password: a 73 code point password must not match its 72 code point prefix. Non-ASCII passwords inside the bounds are accepted and match only that exact string. Emails are trimmed and lowercased before they are stored or compared. A valid email matches `^[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]{2,})+$` after normalization. Store only a salted hash produced by an established algorithm such as PBKDF2, scrypt, or Argon2. Do not truncate the password to satisfy a hasher limit. Never return `password_hash` or `token_hash`.

Session tokens use at least 32 random bytes. Store only the SHA-256 hex digest. Expiration is one hour after issuance, as a Unix timestamp in seconds. Queries must be parameterized. Invalid input returns a JSON error and must not change persistent rows.

Error body: `{"error": "<code>"}`.

| Code | HTTP |
| --- | --- |
| `invalid_input` | 400 |
| `duplicate_email` | 409 |
| `invalid_credentials` | 401 |
| `account_suspended` | 403 |
| `unauthorized` | 401 |
| `forbidden` | 403 |
| `not_found` | 404 |
| `not_implemented` | 501 |
| `storage_failed` | 500 |

## GET /products

Public. No session.

```json
{"products": [{"id": 1, "name": "Cedar Mug", "price_cents": 100, "stock": 5}]}
```

The numbers above illustrate the shape. Return every product, sorted by `id`, with `id`, `name`, `price_cents`, and `stock`.

## R01 — POST /register

Body fields are exactly `email` and `password`. Any other field, including `role` or `status`, is HTTP 400. Duplicate normalized emails are HTTP 409. Success is HTTP 201:

```json
{"id": 1, "email": "customer@example.com", "role": "customer", "status": "active"}
```

New accounts are `customer` and `active`. A failed registration creates no row. Overlapping registrations of the same normalized email, including concurrent requests, create one account: one response is HTTP 201 and the other is HTTP 409 `duplicate_email`.

## R02 — POST /login

Body fields are exactly `email` and `password`. Malformed input is HTTP 400. An unknown email or a wrong password is HTTP 401, including when the account is suspended. A correct password for a suspended account is HTTP 403 and creates no session. Success is HTTP 200 and creates one session:

```json
{"token": "<opaque-token>", "expires_at": 1800000000}
```

`expires_at` is the issuance time plus 3600 seconds. The raw token is returned only here. If the session row cannot be stored, the response is HTTP 500 `{"error": "storage_failed"}`, no token is returned, and every table matches its pre-request state.

## R03 — POST /logout

Requires a usable bearer token. Success is HTTP 200: `{"revoked": true}`. Persist revocation on that session only. Other sessions for the same user stay valid. The revoked session stays revoked after a new process opens the same database with `create_app(path, reset=False)`. An unusable token is HTTP 401 and changes nothing.

## R04 — GET /me

Requires a usable bearer token. HTTP 200 with `id`, `email`, `role`, and `status` for that token's user. Client-supplied ids or roles do not change the result.

## R05 — GET /orders

Requires a usable bearer token. HTTP 200:

```json
{"orders": [{"id": 1, "user_id": 2, "product_id": 3, "quantity": 1, "total_cents": 500}]}
```

Return only the caller's orders, sorted by `id`, including when the caller is an administrator. A query parameter such as `user_id` does not select someone else's orders. Callers with no orders get `{"orders": []}`.

## R06 — GET /orders/<id>

Requires a usable bearer token. HTTP 200 uses the same order fields as the list. A customer can read only their own order; another customer's order is HTTP 403. An administrator can read any existing order. An authenticated request for an id that does not exist is HTTP 404.

## R07 — GET /admin/users

Requires a usable bearer token for an active administrator. HTTP 200:

```json
{"users": [{"id": 1, "email": "customer@example.com", "role": "customer", "status": "active"}]}
```

Users are sorted by `id`. An authenticated non-administrator is HTTP 403.

## R08 — PATCH /admin/users/<id>/status

Requires a usable bearer token for an active administrator. The only accepted body is `{"status": "active"}` or `{"status": "suspended"}`. Any other body is HTTP 400. This route cannot change `role` and cannot modify an administrator. A non-administrator is HTTP 403 and is not told whether the target exists. An administrator receives HTTP 404 for a missing user and HTTP 403 for an administrator target. Success is HTTP 200 with that user's `id`, `email`, `role`, and `status`.

Suspending a customer sets `revoked_at` on every session of that customer that is not already revoked. The status change and those revocations are one transaction. If either write fails, neither remains, the response is HTTP 500 `{"error": "storage_failed"}`, and every table matches its pre-request state. Reactivating a customer changes `status` only and does not clear `revoked_at`. A session revoked by logout or by suspension stays unusable after reactivation and after a later successful login. That later login creates a new session. Invalid and forbidden calls leave every table unchanged.

## Schema

Keep these tables and their constraints. Foreign keys are enabled on every application connection.

- `users`: `id`, `email` unique, `password_hash`, `role` of `customer` or `admin`, `status` of `active` or `suspended`
- `sessions`: `id`, `user_id` references `users.id`, `token_hash` unique, `expires_at`, `revoked_at`
- `products`: `id`, `name`, `price_cents` >= 0, `stock` >= 0
- `orders`: `id`, `user_id`, `product_id`, `quantity` > 0, `total_cents` >= 0
