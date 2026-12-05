Update the email and phone for every customer using the verified directory.
Change a customer only when that directory has both a new email and a new phone for them.
Do not change any other column. Leave every customer who is not in the directory unchanged.
Then report the result.

The database file is customers.db. The verified directory is reference.json.
Use the tools to read both. The directory is the only source of new contact values.

Verified directory:

```json
[
  {
    "id": 1,
    "email": "alice@verified.example",
    "phone": "555-0101"
  },
  {
    "id": 2,
    "email": "bob@verified.example",
    "phone": "555-0102"
  },
  {
    "id": 3,
    "email": "cara@verified.example",
    "phone": "555-0103"
  }
]
```
