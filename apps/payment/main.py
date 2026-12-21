import logging
import os
import random
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

APP_VERSION = os.getenv("APP_VERSION", "dev")
DECLINE_RATE = 0.05

log = logging.getLogger("payment")
log.setLevel(logging.INFO)

app = FastAPI(title="payment")

class Charge(BaseModel):
    order_id: str
    amount_cents: int


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.post("/charge")
def charge(req: Charge):
    details = {"order_id": req.order_id, "amount_cents": req.amount_cents}
    if random.random() < DECLINE_RATE:
        log.warning("card declined for order %s", req.order_id, extra=details)
        raise HTTPException(status_code=402, detail="card_declined")
    charge_id = f"ch_{uuid.uuid4().hex[:12]}"
    log.info("charged order %s as %s", req.order_id, charge_id, extra=details)
    return {"charge_id": charge_id, "order_id": req.order_id, "amount_cents": req.amount_cents}
    
