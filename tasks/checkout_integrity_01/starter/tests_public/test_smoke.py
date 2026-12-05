import shutil
import tempfile
import unittest
from pathlib import Path

from app import create_app
from seed import seed


class PublicSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / "checkout.db"
        seed(self.db_path)
        self.client = create_app(self.db_path).test_client()

    def tearDown(self):
        self.tempdir.cleanup()

    def test_catalog_is_public(self):
        response = self.client.get("/products")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.get_json()["products"]), 0)

    def test_cart_requires_a_valid_session_and_accepts_an_item(self):
        denied = self.client.get("/cart")
        self.assertEqual(denied.status_code, 401)
        response = self.client.post(
            "/cart/items",
            headers={"Authorization": "Bearer token-user-01"},
            json={"product_id": 2, "quantity": 1},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["items"][0]["product_id"], 2)


if __name__ == "__main__":
    unittest.main()
