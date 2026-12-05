"""
Comprehensive unit tests for cart-order-service.
Covers health probes, cart retrieval, item addition, quantity aggregation,
validation errors, and tax/total calculation precision.
"""

from decimal import Decimal

from fastapi.testclient import TestClient
import pytest

from app.main import (
    SERVICE_NAME,
    SERVICE_VERSION,
    app,
    calculate_cart_summary,
    clear_cart_store,
    round_currency,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_store():
    """Ensure every test starts with a clean in-memory cart store."""
    clear_cart_store()
    yield
    clear_cart_store()


def test_healthz_endpoint():
    """GET /healthz should return HTTP 200 with service health metadata."""
    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()
    assert data == {
        "status": "healthy",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
    }


def test_get_empty_cart():
    """GET /api/v1/cart/{user_id} returns an empty cart for new users."""
    response = client.get("/api/v1/cart/user-101")
    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == "user-101"
    assert data["items"] == []
    assert data["item_count"] == 0
    assert data["subtotal"] == 0.0
    assert data["tax_amount"] == 0.0
    assert data["grand_total"] == 0.0


def test_get_cart_blank_user_id_rejected():
    """Whitespace-only user_id should return HTTP 400."""
    response = client.get("/api/v1/cart/%20%20")
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_add_single_item_and_tax_calculation():
    """POST /api/v1/cart/add calculates line total, 8% tax, and grand total."""
    payload = {
        "user_id": "user-202",
        "item_id": "sku-laptop-01",
        "name": "Mechanical Keyboard",
        "unit_price": 100.00,
        "quantity": 2,
    }
    response = client.post("/api/v1/cart/add", json=payload)
    assert response.status_code == 201

    data = response.json()
    assert data["user_id"] == "user-202"
    assert data["item_count"] == 2
    assert data["subtotal"] == 200.00
    assert data["tax_rate"] == 0.08
    assert data["tax_amount"] == 16.00
    assert data["grand_total"] == 216.00
    assert len(data["items"]) == 1
    assert data["items"][0]["line_total"] == 200.00


def test_add_multiple_items_and_increment_existing():
    """Adding the same item increments quantity; different items accumulate."""
    first = {
        "user_id": "user-303",
        "item_id": "sku-mouse",
        "name": "Wireless Mouse",
        "unit_price": 25.50,
        "quantity": 1,
    }
    second = {
        "user_id": "user-303",
        "item_id": "sku-mouse",
        "name": "Wireless Mouse",
        "unit_price": 25.50,
        "quantity": 2,
    }
    third = {
        "user_id": "user-303",
        "item_id": "sku-pad",
        "name": "Desk Mat",
        "unit_price": 19.99,
        "quantity": 1,
    }

    client.post("/api/v1/cart/add", json=first)
    client.post("/api/v1/cart/add", json=second)
    res = client.post("/api/v1/cart/add", json=third)

    assert res.status_code == 201
    data = res.json()
    # 3 * 25.50 = 76.50; 1 * 19.99 = 19.99 => subtotal = 96.49
    # 96.49 * 0.08 = 7.7192 => 7.72; grand_total = 104.21
    assert data["item_count"] == 4
    assert data["subtotal"] == 96.49
    assert data["tax_amount"] == 7.72
    assert data["grand_total"] == 104.21

    # Verify GET returns identical persisted state
    get_res = client.get("/api/v1/cart/user-303")
    assert get_res.status_code == 200
    assert get_res.json() == data


def test_add_item_validation_errors():
    """Invalid price, quantity, or whitespace IDs should fail validation."""
    invalid_price = {
        "user_id": "user-404",
        "item_id": "sku-01",
        "name": "USB Cable",
        "unit_price": -5.0,
        "quantity": 1,
    }
    assert client.post("/api/v1/cart/add", json=invalid_price).status_code == 422

    invalid_qty = {
        "user_id": "user-404",
        "item_id": "sku-01",
        "name": "USB Cable",
        "unit_price": 10.0,
        "quantity": 0,
    }
    assert client.post("/api/v1/cart/add", json=invalid_qty).status_code == 422

    blank_ids = {
        "user_id": "   ",
        "item_id": "sku-01",
        "name": "USB Cable",
        "unit_price": 10.0,
        "quantity": 1,
    }
    assert client.post("/api/v1/cart/add", json=blank_ids).status_code == 400


def test_round_currency_and_custom_tax_rate():
    """Direct unit test for HALF_UP currency rounding and custom tax rates."""
    assert round_currency(Decimal("10.005")) == 10.01
    assert round_currency(Decimal("10.004")) == 10.00

    client.post(
        "/api/v1/cart/add",
        json={
            "user_id": "user-505",
            "item_id": "sku-book",
            "name": "DevOps Handbook",
            "unit_price": 45.00,
            "quantity": 1,
        },
    )
    summary = calculate_cart_summary("user-505", tax_rate=Decimal("0.10"))
    assert summary.subtotal == 45.00
    assert summary.tax_amount == 4.50
    assert summary.grand_total == 49.50
