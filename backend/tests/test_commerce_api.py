"""Isolated integration tests for Twiggy Genie Commerce API Phase 1.

Uses the dedicated `twiggy_genie_test` database and enforces a strict safety
guard so destructive setup/teardown never touches `twiggy_genie`.
"""

import os
import unittest
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.core.config import get_jwt_secret
from app.core.database import ensure_app_indexes, get_client, get_database
from app.main import app

TEST_DB_NAME = "twiggy_genie_test"

TEST_RESTAURANTS = [
    {
        "_id": "TR001",
        "id": "TR001",
        "name": "Green Leaf Kitchen",
        "city": "Bengaluru",
        "cuisine": "South Indian",
        "description": "Pure veg & Jain options.",
        "lat": 12.97,
        "lng": 77.59,
        "rating": 4.6,
        "open_hours": "09:00-22:00",
        "is_open": True,
        "price_band": 2,
    },
    {
        "_id": "TR002",
        "id": "TR002",
        "name": "Egg & Grill House",
        "city": "Bengaluru",
        "cuisine": "Continental",
        "description": "Egg and grill specials.",
        "lat": 12.98,
        "lng": 77.60,
        "rating": 4.2,
        "open_hours": "10:00-23:00",
        "is_open": True,
        "price_band": 3,
    },
    {
        "_id": "TR003",
        "id": "TR003",
        "name": "Midnight Closed Diner",
        "city": "Mumbai",
        "cuisine": "North Indian",
        "description": "Currently closed.",
        "lat": 19.07,
        "lng": 72.87,
        "rating": 4.8,
        "open_hours": "11:00-22:00",
        "is_open": False,
        "price_band": 2,
    },
]

TEST_DISHES = [
    {
        "_id": "TD0001",
        "id": "TD0001",
        "restaurant_id": "TR001",
        "name": "Jain Paneer Tikka",
        "veg_type": "veg",
        "jain_friendly": True,
        "spice_level": 2,
        "allergens": ["Dairy"],
        "price": 240,
        "prep_minutes": 15,
        "rating": 4.5,
    },
    {
        "_id": "TD0002",
        "id": "TD0002",
        "restaurant_id": "TR001",
        "name": "Peanut Masala Dosa",
        "veg_type": "veg",
        "jain_friendly": False,
        "spice_level": 4,
        "allergens": ["peanut"],
        "price": 180,
        "prep_minutes": 12,
        "rating": 4.3,
    },
    {
        "_id": "TD0003",
        "id": "TD0003",
        "restaurant_id": "TR002",
        "name": "Masala Omelette",
        "veg_type": "egg",
        "jain_friendly": False,
        "spice_level": 3,
        "allergens": ["egg"],
        "price": 150,
        "prep_minutes": 10,
        "rating": 4.1,
    },
    {
        "_id": "TD0004",
        "id": "TD0004",
        "restaurant_id": "TR002",
        "name": "Grilled Chicken Bowl",
        "veg_type": "nonveg",
        "jain_friendly": False,
        "spice_level": 3,
        "allergens": [],
        "price": 320,
        "prep_minutes": 20,
        "rating": 4.4,
    },
    {
        "_id": "TD0005",
        "id": "TD0005",
        "restaurant_id": "TR003",
        "name": "Closed Dal Tadka",
        "veg_type": "veg",
        "jain_friendly": True,
        "spice_level": 2,
        "allergens": [],
        "price": 210,
        "prep_minutes": 15,
        "rating": 4.7,
    },
]


def assert_safe_test_database(db_name: str) -> None:
    """Refuse any destructive test operation if the target is not a test database."""
    if db_name == "twiggy_genie" or not db_name.endswith("_test"):
        raise RuntimeError(
            f"SAFETY ABORT: Refusing destructive test operation on database '{db_name}'."
        )


def get_test_database():
    """Return the isolated test database."""
    return get_client()[TEST_DB_NAME]


class CommercePhase1Tests(unittest.TestCase):
    """End-to-end API tests against twiggy_genie_test."""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ["DATABASE_NAME"] = TEST_DB_NAME
        cls.db = get_test_database()
        assert_safe_test_database(cls.db.name)

        app.dependency_overrides[get_database] = get_test_database
        ensure_app_indexes(cls.db)

        for collection in ("restaurants", "dishes", "users", "carts"):
            cls.db[collection].delete_many({})
        cls.db.restaurants.insert_many(TEST_RESTAURANTS)
        cls.db.dishes.insert_many(TEST_DISHES)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        assert_safe_test_database(cls.db.name)
        for collection in ("restaurants", "dishes", "users", "carts"):
            cls.db[collection].delete_many({})
        app.dependency_overrides.clear()

    def setUp(self) -> None:
        assert_safe_test_database(self.db.name)
        self.db.users.delete_many({})
        self.db.carts.delete_many({})

    def _signup(
        self,
        email: str = "asha@example.com",
        password: str = "StrongPass123!",
        diet: str = "veg",
        allergens: list[str] | None = None,
        city: str = "Bengaluru",
    ) -> dict:
        response = self.client.post(
            "/api/auth/signup",
            json={
                "name": "Asha",
                "email": email,
                "password": password,
                "city": city,
                "diet": diet,
                "allergens": allergens or [],
                "delivery_address": "12 MG Road, Bengaluru",
                "default_budget": 500,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_signup_login_me_and_jwt_validation(self) -> None:
        data = self._signup()
        self.assertIn("access_token", data)
        self.assertNotIn("password_hash", data["user"])

        stored_user = self.db.users.find_one({"email": "asha@example.com"})
        self.assertIsNotNone(stored_user)
        self.assertNotEqual(stored_user["password_hash"], "StrongPass123!")
        self.assertTrue(stored_user["password_hash"].startswith("$argon2"))

        # Duplicate email rejected
        dup = self.client.post(
            "/api/auth/signup",
            json={
                "name": "Asha 2",
                "email": "ASHA@example.com",
                "password": "StrongPass123!",
                "city": "Bengaluru",
                "diet": "veg",
            },
        )
        self.assertEqual(dup.status_code, 409)

        # Login succeeds
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "asha@example.com", "password": "StrongPass123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        token = login_res.json()["access_token"]

        # Wrong password rejected
        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": "asha@example.com", "password": "WrongPassword"},
        )
        self.assertEqual(bad_login.status_code, 401)

        # /api/auth/me works
        me_res = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "asha@example.com")
        self.assertNotIn("password_hash", me_res.json())

        # Missing token -> 401
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        # Expired token -> 401
        expired_token = jwt.encode(
            {
                "sub": str(stored_user["_id"]),
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            get_jwt_secret(),
            algorithm="HS256",
        )
        self.assertEqual(
            self.client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {expired_token}"},
            ).status_code,
            401,
        )

        # Malformed sub claim -> 401
        bad_sub_token = jwt.encode(
            {
                "sub": "not-an-object-id",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
            },
            get_jwt_secret(),
            algorithm="HS256",
        )
        self.assertEqual(
            self.client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {bad_sub_token}"},
            ).status_code,
            401,
        )

    def test_profile_ownership_and_protected_fields(self) -> None:
        token = self._signup(email="profile@example.com")["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Protected fields like email or role must be rejected
        for forbidden_payload in (
            {"email": "hacked@example.com"},
            {"role": "admin"},
            {"password_hash": "fake"},
            {"id": "000000000000000000000000"},
        ):
            res = self.client.patch("/api/users/me", json=forbidden_payload, headers=headers)
            self.assertEqual(res.status_code, 422)

        # Allowed fields update cleanly
        patch_res = self.client.patch(
            "/api/users/me",
            json={"city": "Pune", "diet": "jain", "allergens": ["Peanut", "dairy"]},
            headers=headers,
        )
        self.assertEqual(patch_res.status_code, 200)
        body = patch_res.json()
        self.assertEqual(body["city"], "Pune")
        self.assertEqual(body["diet"], "jain")
        self.assertEqual(body["allergens"], ["peanut", "dairy"])
        self.assertEqual(body["email"], "profile@example.com")

    def test_restaurant_search_and_menu_filters(self) -> None:
        # veg_only should return TR001 and TR003 (if open not filtered), NOT TR002 (egg/nonveg only)
        res = self.client.get("/api/restaurants", params={"veg_only": True, "is_open": True})
        self.assertEqual(res.status_code, 200)
        ids = [r["id"] for r in res.json()["restaurants"]]
        self.assertEqual(ids, ["TR001"])

        # City + min_rating filter
        res_city = self.client.get(
            "/api/restaurants",
            params={"city": "bengaluru", "min_rating": 4.5},
        )
        self.assertEqual(res_city.status_code, 200)
        self.assertEqual([r["id"] for r in res_city.json()["restaurants"]], ["TR001"])

        # 404 on unknown restaurant
        self.assertEqual(self.client.get("/api/restaurants/R999").status_code, 404)

        # Menu filters: exclude_allergens (case-insensitive) + jain_friendly
        menu_res = self.client.get(
            "/api/restaurants/TR001/menu",
            params={"exclude_allergens": "PEANUT"},
        )
        self.assertEqual(menu_res.status_code, 200)
        self.assertEqual([d["id"] for d in menu_res.json()["dishes"]], ["TD0001"])

        jain_menu = self.client.get(
            "/api/restaurants/TR001/menu",
            params={"jain_friendly": True, "max_price": 250},
        )
        self.assertEqual(jain_menu.status_code, 200)
        self.assertEqual([d["id"] for d in jain_menu.json()["dishes"]], ["TD0001"])

    def test_cart_ownership_single_restaurant_and_totals(self) -> None:
        user_a = self._signup(email="a@example.com", diet="nonveg")
        user_b = self._signup(email="b@example.com", diet="nonveg")
        headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
        headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

        # Client cannot pass user_id or price
        bad_body = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0001", "quantity": 1, "user_id": user_b["user"]["id"]},
            headers=headers_a,
        )
        self.assertEqual(bad_body.status_code, 422)

        # Zero/negative quantities rejected
        self.assertEqual(
            self.client.post(
                "/api/cart/items",
                json={"dish_id": "TD0001", "quantity": 0},
                headers=headers_a,
            ).status_code,
            422,
        )

        # Add item from TR001
        add_res = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0001", "quantity": 2},
            headers=headers_a,
        )
        self.assertEqual(add_res.status_code, 200)
        cart_a = add_res.json()
        self.assertEqual(cart_a["restaurant_id"], "TR001")
        self.assertEqual(cart_a["subtotal"], 480)
        self.assertEqual(cart_a["item_count"], 2)

        # User B's cart is still empty (isolated)
        cart_b = self.client.get("/api/cart", headers=headers_b).json()
        self.assertEqual(cart_b["items"], [])
        self.assertEqual(cart_b["subtotal"], 0)

        # Adding from different restaurant TR002 fails with 409
        cross_res = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0003", "quantity": 1},
            headers=headers_a,
        )
        self.assertEqual(cross_res.status_code, 409)

        # Closed restaurant TR003 rejected
        closed_res = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0005", "quantity": 1},
            headers=headers_b,
        )
        self.assertEqual(closed_res.status_code, 409)

        # Update quantity and delete item
        patch_res = self.client.patch(
            "/api/cart/items/TD0001",
            json={"quantity": 3},
            headers=headers_a,
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["subtotal"], 720)

        del_res = self.client.delete("/api/cart/items/TD0001", headers=headers_a)
        self.assertEqual(del_res.status_code, 200)
        self.assertIsNone(del_res.json()["restaurant_id"])
        self.assertEqual(del_res.json()["subtotal"], 0)

    def test_allergen_and_diet_guardrails(self) -> None:
        # Veg user with peanut allergen
        veg_user = self._signup(
            email="veg@example.com",
            diet="veg",
            allergens=["Peanut"],
        )
        veg_headers = {"Authorization": f"Bearer {veg_user['access_token']}"}

        # Dish with peanut allergen rejected (case-insensitive)
        allergen_res = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0002", "quantity": 1},
            headers=veg_headers,
        )
        self.assertEqual(allergen_res.status_code, 400)

        # Egg dish rejected for veg user (egg is not veg)
        egg_res = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0003", "quantity": 1},
            headers=veg_headers,
        )
        self.assertEqual(egg_res.status_code, 400)

        # Jain user cannot order non-Jain veg dish TD0002
        jain_user = self._signup(email="jain@example.com", diet="jain")
        jain_headers = {"Authorization": f"Bearer {jain_user['access_token']}"}
        non_jain_res = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0002", "quantity": 1},
            headers=jain_headers,
        )
        self.assertEqual(non_jain_res.status_code, 400)

        # Jain user CAN order Jain-friendly veg dish TD0001
        ok_jain = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0001", "quantity": 1},
            headers=jain_headers,
        )
        self.assertEqual(ok_jain.status_code, 200)

        # If Jain user updates profile to add dairy allergen, PATCH cart item revalidates and rejects
        self.client.patch(
            "/api/users/me",
            json={"allergens": ["dairy"]},
            headers=jain_headers,
        )
        reval_res = self.client.patch(
            "/api/cart/items/TD0001",
            json={"quantity": 2},
            headers=jain_headers,
        )
        self.assertEqual(reval_res.status_code, 400)

        # Eggetarian user can order egg dish TD0003, but not nonveg dish TD0004
        egg_user = self._signup(email="egg@example.com", diet="eggetarian")
        egg_headers = {"Authorization": f"Bearer {egg_user['access_token']}"}
        self.assertEqual(
            self.client.post(
                "/api/cart/items",
                json={"dish_id": "TD0003", "quantity": 1},
                headers=egg_headers,
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                "/api/cart/items",
                json={"dish_id": "TD0004", "quantity": 1},
                headers=egg_headers,
            ).status_code,
            400,
        )

    def test_allergen_canonicalization_across_signup_profile_menu_and_cart(self) -> None:
        # User signs up with plural/synonym aliases: "peanuts" -> "peanut", "milk" -> "dairy"
        user = self._signup(
            email="aliases@example.com",
            diet="veg",
            allergens=["  PEANUTS ", "milk", "tree-nuts", "sesame"],
        )
        self.assertEqual(
            user["user"]["allergens"],
            ["peanut", "dairy", "tree_nut", "sesame"],
        )
        headers = {"Authorization": f"Bearer {user['access_token']}"}

        # Dish TD0002 has "peanut" -> rejected because "PEANUTS" canonicalized to "peanut"
        self.assertEqual(
            self.client.post(
                "/api/cart/items",
                json={"dish_id": "TD0002", "quantity": 1},
                headers=headers,
            ).status_code,
            400,
        )

        # Dish TD0001 has "Dairy" -> rejected because "milk" canonicalized to "dairy"
        self.assertEqual(
            self.client.post(
                "/api/cart/items",
                json={"dish_id": "TD0001", "quantity": 1},
                headers=headers,
            ).status_code,
            400,
        )

        # Menu filter exclude_allergens=peanuts excludes TD0002 ("peanut")
        menu_res = self.client.get(
            "/api/restaurants/TR001/menu",
            params={"exclude_allergens": "peanuts,milk"},
        )
        self.assertEqual(menu_res.status_code, 200)
        self.assertEqual(menu_res.json()["dishes"], [])

    def test_openapi_schema_includes_phase1_routes(self) -> None:
        res = self.client.get("/openapi.json")
        self.assertEqual(res.status_code, 200)
        paths = res.json()["paths"]
        for expected_path in (
            "/api/auth/signup",
            "/api/auth/login",
            "/api/auth/me",
            "/api/users/me",
            "/api/restaurants",
            "/api/restaurants/{restaurant_id}",
            "/api/restaurants/{restaurant_id}/menu",
            "/api/cart",
            "/api/cart/items",
            "/api/cart/items/{dish_id}",
            "/api/eval/token",
        ):
            self.assertIn(expected_path, paths)

    def test_eval_token_creates_fresh_user_and_authenticates(self) -> None:
        # Invalid diet must be rejected
        bad_diet = self.client.post(
            "/api/eval/token",
            json={
                "diet": "vegan",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
            },
        )
        self.assertEqual(bad_diet.status_code, 422)

        # Invalid budget must be rejected
        bad_budget = self.client.post(
            "/api/eval/token",
            json={
                "diet": "veg",
                "allergens": [],
                "city": "Bengaluru",
                "budget": 0,
            },
        )
        self.assertEqual(bad_budget.status_code, 422)

        # Valid request creates a fresh user and returns {"token": "..."}
        payload = {
            "diet": "veg",
            "allergens": ["peanut"],
            "city": "Bengaluru",
            "budget": 500,
        }
        res1 = self.client.post("/api/eval/token", json=payload)
        self.assertEqual(res1.status_code, 200, res1.text)
        body1 = res1.json()
        self.assertEqual(set(body1.keys()), {"token"})
        self.assertIsInstance(body1["token"], str)
        self.assertTrue(len(body1["token"]) > 20)

        # Second request with identical payload creates a second distinct user
        res2 = self.client.post("/api/eval/token", json=payload)
        self.assertEqual(res2.status_code, 200)
        body2 = res2.json()
        self.assertEqual(set(body2.keys()), {"token"})
        self.assertEqual(self.db.users.count_documents({}), 2)

        # Token works as Bearer token on /api/auth/me and reflects exact profile
        me1 = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {body1['token']}"},
        )
        self.assertEqual(me1.status_code, 200)
        profile1 = me1.json()
        self.assertEqual(profile1["diet"], "veg")
        self.assertEqual(profile1["allergens"], ["peanut"])
        self.assertEqual(profile1["city"], "Bengaluru")
        self.assertEqual(profile1["default_budget"], 500)
        self.assertNotIn("password_hash", profile1)

        me2 = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {body2['token']}"},
        )
        self.assertEqual(me2.status_code, 200)
        self.assertNotEqual(profile1["id"], me2.json()["id"])

        # Token enforces guardrails on /api/cart/items (peanut dish TD0002 rejected)
        cart_reject = self.client.post(
            "/api/cart/items",
            json={"dish_id": "TD0002", "quantity": 1},
            headers={"Authorization": f"Bearer {body1['token']}"},
        )
        self.assertEqual(cart_reject.status_code, 400)


if __name__ == "__main__":
    unittest.main()
