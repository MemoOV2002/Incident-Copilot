"""Fake shoppers for the demo app.

Each "session" looks at the catalog, adds 1 to 3 items to a cart, and checks out
most of the time. Sessions start at random moments, about RATE per second on
average, so the traffic looks like real users instead of a metronome.
"""

import os
import random
import time

import httpx

TARGET_URL = os.getenv("TARGET_URL", "http://localhost:8000")
RATE = float(os.getenv("RATE", "1"))  # sessions started per second, on average
CHECKOUT_CHANCE = 0.6
SKUS = ["sku-espresso", "sku-grinder", "sku-kettle", "sku-filters"]


def shop(client: httpx.Client, counts: dict[str, int]) -> None:
    """Play one shopper session and count each response by status class."""
    user = f"user-{random.randint(1, 500)}"
    responses = [client.get("/api/products")]
    for _ in range(random.randint(1, 3)):
        item = {"sku": random.choice(SKUS), "qty": random.randint(1, 2)}
        responses.append(client.post(f"/api/cart/{user}/items", json=item))
    if random.random() < CHECKOUT_CHANCE:
        responses.append(client.post(f"/api/checkout/{user}"))
    for r in responses:
        key = f"{r.status_code // 100}xx"
        counts[key] = counts.get(key, 0) + 1


def main() -> None:
    print(f"loadgen: {RATE} sessions/s against {TARGET_URL}", flush=True)
    counts: dict[str, int] = {}
    last_report = time.monotonic()
    with httpx.Client(base_url=TARGET_URL, timeout=15) as client:
        while True:
            try:
                shop(client, counts)
            except httpx.HTTPError as err:
                counts["conn_err"] = counts.get("conn_err", 0) + 1
                print(f"request failed: {type(err).__name__}: {err}", flush=True)
            time.sleep(random.expovariate(RATE))
            if time.monotonic() - last_report >= 30:
                print(f"last 30s: {counts}", flush=True)
                counts.clear()
                last_report = time.monotonic()


if __name__ == "__main__":
    main()
