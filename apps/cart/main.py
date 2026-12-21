import os
from collections import defaultdict
import sys

from fastapi import FastAPI
from pydantic import BaseModel, Field

APP_VERSION = os.getenv("APP_VERSION", "dev")

app = FastAPI(title="cart")

# user_id -> {sku -> item}. Kept in memory, so it is wiped when the process restarts.
CARTS: dict[str, dict[str, dict]] = defaultdict(dict)


class Item(BaseModel):
    sku: str
    qty: int = Field(gt=0)
    price_cents: int = Field(ge=0)


def view(user_id: str) -> dict:
    items = list(CARTS[user_id].values())
    total = sum(i["qty"] * i["price_cents"] for i in items)
    return {"user_id": user_id, "items": items, "total_cents": total}


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/cart/{user_id}")
def get_cart(user_id: str):
    return view(user_id)


@app.post("/cart/{user_id}/items")
def add_item(user_id: str, item: Item):
    cart = CARTS[user_id]
    if item.sku in cart:
        cart[item.sku]["qty"] += item.qty
    else:
        cart[item.sku] = item.model_dump()
    return view(user_id)


@app.delete("/cart/{user_id}")
def clear_cart(user_id: str):
    CARTS.pop(user_id, None)
    return {"user_id": user_id, "cleared": True}


@app.post("/crash")
def crash():
    os._exit(1)
