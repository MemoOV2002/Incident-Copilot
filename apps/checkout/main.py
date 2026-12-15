import os
import uuid

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

APP_VERSION = os.getenv("APP_VERSION", "dev")
PAYMENT_URL = os.getenv("PAYMENT_URL", "http://localhost:8001")

app = FastAPI(title="checkout")


class CheckoutRequest(BaseModel):
    user_id: str
    amount_cents: int


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.post("/checkout")
def checkout(req: CheckoutRequest):
    order_id = f"ord_{uuid.uuid4().hex[:12]}"
    try:
        resp = httpx.post(
            f"{PAYMENT_URL}/charge",
            json={"order_id": order_id, "amount_cents": req.amount_cents},
            timeout=3.0,
        )
    except httpx.RequestError:
        raise HTTPException(status_code=503, detail="payment_unreachable")

    if resp.status_code == 402:
        raise HTTPException(status_code=402, detail="card_declined")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="payment_error")

    charge = resp.json()
    return {
        "order_id": order_id,
        "user_id": req.user_id,
        "charge_id": charge["charge_id"],
        "amount_cents": req.amount_cents,
    }


@app.post("/crash")
def crash():
    os._exit(1)
