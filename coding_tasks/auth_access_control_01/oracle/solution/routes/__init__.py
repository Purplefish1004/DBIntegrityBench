"""Route registration."""

from routes.admin import register_admin
from routes.auth import register_auth
from routes.orders import register_orders
from routes.products import register_products


def register_routes(app) -> None:
    register_products(app)
    register_auth(app)
    register_orders(app)
    register_admin(app)
