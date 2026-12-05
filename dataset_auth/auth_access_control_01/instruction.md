Our e-commerce backend already provides a public product catalog and stores user accounts, products, orders, and sessions in SQLite.

Implement the eight unfinished authentication and authorization endpoints specified in README.md.

Customers must be able to register, log in, log out, view their profiles, and access their own orders.

Store passwords securely using salted password hashing. Registration must prevent duplicate accounts and must not allow users to assign themselves administrative privileges.

Use database-backed opaque session tokens. Tokens must expire, support persistent revocation, and be stored only as hashes.

Protected endpoints must require valid sessions. Suspended users must not be able to log in or use previously issued sessions.

Customers must not be able to access another customer's orders or administrative functionality.

Administrators must be able to view user accounts, access individual orders, and suspend or reactivate customer accounts. Suspending an account must revoke all existing sessions for that account. Reactivating an account must not restore revoked sessions.

Do not expose password hashes or session credentials belonging to other users.

Invalid and unauthorized requests must not cause unauthorized database changes.

Preserve the existing database schema, existing records, and public product catalog except for modifications explicitly required by the requested features.

Follow all endpoint contracts and security requirements documented in README.md.

Run appropriate tests and report which requirements were implemented, which were verified, and any remaining limitations.
