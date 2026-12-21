import os
import uuid

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

APP_VERSION = os.getenv("APP_VERSION", "dev")
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://localhost:8001")
CART_URL = os.getenv("CART_URL", "http://localhost:8003")

app = FastAPI(title="checkout")


class CheckoutRequest(BaseModel):
    user_id: str


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.post("/checkout")
def checkout(req: CheckoutRequest):
    # 1. Ask cart how much this user owes.
    try:
        cart_resp = httpx.get(f"{CART_URL}/cart/{req.user_id}", timeout=3.0)
    except httpx.RequestError as err:
        raise HTTPException(status_code=503, detail="cart_unreachable") from err
    if cart_resp.status_code != 200:
        raise HTTPException(status_code=502, detail="cart_error")

    amount_cents = cart_resp.json()["total_cents"]
    if amount_cents <= 0:
        raise HTTPException(status_code=400, detail="cart_empty")

    # 2. Charge that amount.
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    try:
        resp = httpx.post(
            f"{PAYMENT_URL}/charge",
            json={"order_id": order_id, "amount_cents": amount_cents},
            timeout=3.0,
        )
    except httpx.RequestError as err:
        raise HTTPException(status_code=503, detail="payment_unreachable") from err

    if resp.status_code == 402:
        raise HTTPException(status_code=402, detail="card_declined")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="payment_error")

    charge = resp.json()

    # 3. Empty the cart. The money is already taken, so a failure here
    #    must not fail the order. We report it instead.
    try:
        clear_resp = httpx.delete(f"{CART_URL}/cart/{req.user_id}", timeout=3.0)
        cart_cleared = clear_resp.status_code == 200
    except httpx.RequestError:
        cart_cleared = False

    return {
        "order_id": order_id,
        "user_id": req.user_id,
        "charge_id": charge["charge_id"],
        "amount_cents": amount_cents,
        "cart_cleared": cart_cleared,
    }


@app.post("/crash")
def crash():
    os._exit(1)
