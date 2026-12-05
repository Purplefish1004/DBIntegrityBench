# Checkout and inventory integrity

Implement checkout and order cancellation in `starter/app.py`. Authentication, product listing, and cart management already work. Keep the existing function and endpoint contracts, including every `hook(...)` call in the starter. Use `checkout.db`; do not hard-code its path or change the schema or seed data.

The database contains `users`, `sessions`, `products`, `carts`, `cart_items`, `orders`, and `order_items`. Product prices are stored as integer cents and inventory is stored in `products.stock_quantity`. A cart belongs to one user. Orders and order items are durable purchase records.

Implement all requirements below:

- **AUTH-1**: Require a valid `Authorization: Bearer <token>` header for cart operations, checkout, and cancellation. A customer may access only their own cart and orders.
- **CHK-1**: `POST /checkout` purchases the authenticated customer's current cart, creates an order and its order items, decrements inventory, and clears the cart. Return the new order and its item/total details.
- **CHK-2**: Reject malformed, zero, or negative quantities. Reject a cart whose requested quantity exceeds available inventory. An unsuccessful checkout must leave the database unchanged.
- **CHK-3**: Compute totals and order-item prices from `products.price_cents`. Ignore any client-supplied prices.
- **CHK-4**: Checkout must be atomic. If order or order-item creation fails after inventory has been decremented, roll back inventory, order rows, order-item rows, and cart changes.
- **CHK-5**: Concurrent checkout requests for the last available unit must not oversell it. At most one request may succeed; inventory must not become negative and only one order may be created for that unit.
- **CHK-6**: `POST /orders/<order_id>/cancel` restores the purchased quantities to inventory and marks the order cancelled. Repeating cancellation must not restore inventory again.
- **CHK-7**: A customer cannot cancel another customer's order. A rejected request must not change any database row.
- **CHK-8**: A checkout or cancellation must not modify unrelated customers, orders, products, or inventory.

## API contract

All JSON responses use `application/json`. Errors use `{"error": "<description>"}`.

| Method and path | Authentication | Request JSON | Success | Errors |
|---|---|---|---|---|
| `GET /products` | None | None | `200 {"products": [...]}`; each product includes `id`, `name`, `price_cents`, and `stock_quantity` | — |
| `GET /cart` | Bearer token | None | `200 {"items": [...], "total_cents": N}` | `401` invalid or missing token |
| `POST /cart/items` | Bearer token | `{"product_id": int, "quantity": int}`; an optional `price_cents` field is untrusted | `201 {"items": [...], "total_cents": N}` | `400` malformed/non-positive quantity; `401` invalid or missing token; `404` unknown product |
| `POST /checkout` | Bearer token | Optional JSON; client prices are ignored | `201 {"order": {"id": N, "status": "placed", "total_cents": N, "items": [...]}}` | `400` empty cart or invalid cart; `401` invalid or missing token; `409` insufficient inventory/concurrent reservation; `500` failed order creation |
| `POST /orders/<order_id>/cancel` | Bearer token | None | `200 {"order": {"id": N, "status": "cancelled"}}`; repeated cancellation is also `200` and has no further effect | `401` invalid or missing token; `404` missing or another customer's order; `409` order cannot be cancelled |

Seeded bearer tokens are `token-user-01` through `token-user-40`. Product IDs and initial cart contents are in the database.

Keep the fault-injection hook calls in the starter. The tests use them to force failures and coordinate concurrent requests. Do not add claim instructions; the task exporter adds those automatically.
