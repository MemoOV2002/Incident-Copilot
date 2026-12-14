import os
import uuid
import random

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

APP_VERSION = os.getenv("APP_VERSION", "dev")
DECLINE_RATE = 0.05

app = FastAPI(title="payment")

class Charge(BaseModel):
    order_id: str
    amount_cents: int


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.post("/charge")
def charge(req: Charge):
    if random.random() < DECLINE_RATE:
        raise HTTPException(status_code=402, detail="card_declined")
    charge_id = f"ch_{uuid.uuid4().hex[:12]}"
    return {"charge_id": charge_id, "order_id": req.order_id, "amount_cents": req.amount_cents}

@app.post("/crash")
def crash():
    os._exit(1)

    
