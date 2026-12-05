"""
Cart & Order Microservice (cart-order-service)
----------------------------------------------
Lightweight production-ready FastAPI microservice providing:
  - Health checks for Kubernetes liveness & readiness probes (/healthz)
  - Cart retrieval per user (/api/v1/cart/{user_id})
  - Cart item addition with subtotal, tax, and grand total calculation
    (/api/v1/cart/add)
"""

from decimal import Decimal, ROUND_HALF_UP
import logging
import os
from typing import Dict, List

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Logging & Configuration
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("cart-order-service")

SERVICE_NAME = "cart-order-service"
SERVICE_VERSION = "1.0.0"
DEFAULT_TAX_RATE = Decimal(os.getenv("TAX_RATE", "0.08"))


def round_currency(value: Decimal) -> float:
    """Round a Decimal monetary value to 2 decimal places (HALF_UP)."""
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(quantized)


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    """Response model for Kubernetes health check probes."""

    status: str
    service: str
    version: str


class CartItemRequest(BaseModel):
    """Request payload for adding an item to a user's shopping cart."""

    user_id: str = Field(..., min_length=1, description="Unique user ID")
    item_id: str = Field(..., min_length=1, description="Product SKU / ID")
    name: str = Field(..., min_length=1, description="Product display name")
    unit_price: float = Field(..., gt=0, description="Price per unit in USD")
    quantity: int = Field(..., gt=0, le=1000, description="Quantity to add")


class CartItemResponse(BaseModel):
    """Serialized representation of a single line item in the cart."""

    item_id: str
    name: str
    unit_price: float
    quantity: int
    line_total: float


class CartSummaryResponse(BaseModel):
    """Aggregated cart summary including subtotal, tax, and grand total."""

    user_id: str
    items: List[CartItemResponse]
    item_count: int
    subtotal: float
    tax_rate: float
    tax_amount: float
    grand_total: float


# ---------------------------------------------------------------------------
# In-Memory Store (Simulated Persistence Layer)
# ---------------------------------------------------------------------------
# Maps user_id -> {item_id -> raw item dict}
_CART_STORE: Dict[str, Dict[str, dict]] = {}


def clear_cart_store() -> None:
    """Clear all carts from memory (used primarily for unit testing)."""
    _CART_STORE.clear()


def calculate_cart_summary(
    user_id: str,
    tax_rate: Decimal = DEFAULT_TAX_RATE,
) -> CartSummaryResponse:
    """Build a CartSummaryResponse with exact tax and total calculations."""
    user_items = _CART_STORE.get(user_id, {})
    items_out: List[CartItemResponse] = []
    subtotal_dec = Decimal("0.00")
    total_count = 0

    for item in user_items.values():
        price_dec = Decimal(str(item["unit_price"]))
        qty = int(item["quantity"])
        line_dec = price_dec * qty
        subtotal_dec += line_dec
        total_count += qty

        items_out.append(
            CartItemResponse(
                item_id=item["item_id"],
                name=item["name"],
                unit_price=round_currency(price_dec),
                quantity=qty,
                line_total=round_currency(line_dec),
            )
        )

    tax_dec = subtotal_dec * tax_rate
    grand_total_dec = subtotal_dec + tax_dec

    return CartSummaryResponse(
        user_id=user_id,
        items=items_out,
        item_count=total_count,
        subtotal=round_currency(subtotal_dec),
        tax_rate=float(tax_rate),
        tax_amount=round_currency(tax_dec),
        grand_total=round_currency(grand_total_dec),
    )


# ---------------------------------------------------------------------------
# FastAPI Application & Endpoints
# ---------------------------------------------------------------------------
app = FastAPI(
    title="E-Commerce Cart & Order Microservice",
    description="Production-grade cart service with Kubernetes probe support.",
    version=SERVICE_VERSION,
)


@app.get(
    "/healthz",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    tags=["Health"],
)
async def health_check() -> HealthResponse:
    """Kubernetes liveness and readiness probe endpoint."""
    return HealthResponse(
        status="healthy",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
    )


@app.get(
    "/api/v1/cart/{user_id}",
    response_model=CartSummaryResponse,
    status_code=status.HTTP_200_OK,
    tags=["Cart"],
)
async def get_cart(user_id: str) -> CartSummaryResponse:
    """Retrieve the current shopping cart and totals for a given user."""
    cleaned_user_id = user_id.strip()
    if not cleaned_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="user_id must not be empty.",
        )

    logger.info("Fetching cart for user_id=%s", cleaned_user_id)
    return calculate_cart_summary(cleaned_user_id)


@app.post(
    "/api/v1/cart/add",
    response_model=CartSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Cart"],
)
async def add_to_cart(payload: CartItemRequest) -> CartSummaryResponse:
    """Add an item (or increment quantity) in the user's cart."""
    user_id = payload.user_id.strip()
    item_id = payload.item_id.strip()
    if not user_id or not item_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="user_id and item_id must not be blank.",
        )

    user_cart = _CART_STORE.setdefault(user_id, {})
    if item_id in user_cart:
        user_cart[item_id]["quantity"] += payload.quantity
        user_cart[item_id]["unit_price"] = payload.unit_price
        user_cart[item_id]["name"] = payload.name
    else:
        user_cart[item_id] = {
            "item_id": item_id,
            "name": payload.name,
            "unit_price": payload.unit_price,
            "quantity": payload.quantity,
        }

    logger.info(
        "Added item_id=%s (qty=%d) to cart for user_id=%s",
        item_id,
        payload.quantity,
        user_id,
    )
    return calculate_cart_summary(user_id)
