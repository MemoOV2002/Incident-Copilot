import logging
import os
import random
import time
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

APP_VERSION = os.getenv("APP_VERSION", "dev")
DECLINE_RATE = 0.05

log = logging.getLogger("payment")
log.setLevel(logging.INFO)

app = FastAPI(title="payment")


class Charge(BaseModel):
    order_id: str
    amount_cents: int


class Chaos(BaseModel):
    """Fake trouble with the card provider. All zeros means healthy."""

    latency_ms: int = Field(0, ge=0, le=30000)
    error_rate: float = Field(0.0, ge=0, le=1)


chaos = Chaos()


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/chaos")
def get_chaos():
    return chaos


@app.post("/chaos")
def set_chaos(new: Chaos):
    global chaos
    chaos = new
    # print, not log: this goes to `docker compose logs` only, never to Postgres,
    # so the copilot can't read the answer to the incident.
    print(f"chaos set: {chaos.model_dump()}", flush=True)
    return chaos


@app.delete("/chaos")
def clear_chaos():
    global chaos
    chaos = Chaos()
    print("chaos cleared", flush=True)
    return chaos


@app.post("/charge")
def charge(req: Charge):
    details = {"order_id": req.order_id, "amount_cents": req.amount_cents}
    if chaos.latency_ms:
        time.sleep(chaos.latency_ms / 1000)
    if random.random() < chaos.error_rate:
        log.error("card provider unavailable for order %s", req.order_id, extra=details)
        raise HTTPException(status_code=503, detail="provider_unavailable")
    if random.random() < DECLINE_RATE:
        log.warning("card declined for order %s", req.order_id, extra=details)
        raise HTTPException(status_code=402, detail="card_declined")
    charge_id = f"ch_{uuid.uuid4().hex[:12]}"
    log.info("charged order %s as %s", req.order_id, charge_id, extra=details)
    return {"charge_id": charge_id, "order_id": req.order_id, "amount_cents": req.amount_cents}
