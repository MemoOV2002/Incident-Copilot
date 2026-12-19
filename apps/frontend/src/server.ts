import Fastify from "fastify";

const APP_VERSION = process.env.APP_VERSION ?? "dev";
const PORT = Number(process.env.PORT ?? 8000);
const CART_URL = process.env.CART_URL ?? "http://localhost:8003";
const CHECKOUT_URL = process.env.CHECKOUT_URL ?? "http://localhost:8002";
const TIMEOUT_MS = 3000;
// Checkout calls cart, payment, then cart again (3s timeout each),
// so frontend must wait longer than that before giving up.
const CHECKOUT_TIMEOUT_MS = 10000;

type Product = {
  name: string;
  price_cents: number;
};

// The catalog lives here, so frontend decides prices, not the shopper.
const PRODUCTS: Record<string, Product> = {
  "sku-espresso": { name: "Espresso beans 1kg", price_cents: 2400 },
  "sku-grinder": { name: "Burr grinder", price_cents: 12900 },
  "sku-kettle": { name: "Gooseneck kettle", price_cents: 6900 },
  "sku-filters": { name: "Paper filters x100", price_cents: 900 },
};

const app = Fastify({ logger: true });

app.get("/health", async () => {
  return { status: "ok", version: APP_VERSION };
});

app.get("/api/products", async () => {
  return Object.entries(PRODUCTS).map(([sku, p]) => ({ sku, ...p }));
});

app.get<{ Params: { sku: string } }>("/api/products/:sku", async (req, reply) => {
  const product = PRODUCTS[req.params.sku];
  if (!product) {
    return reply.code(404).send({ detail: "unknown_sku" });
  }
  return { sku: req.params.sku, ...product };
});

app.get<{ Params: { userId: string } }>("/api/cart/:userId", async (req, reply) => {
  let resp: Response;
  try {
    resp = await fetch(`${CART_URL}/cart/${req.params.userId}`, {
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    req.log.error({ err, user_id: req.params.userId }, "cart unreachable");
    return reply.code(503).send({ detail: "cart_unreachable" });
  }
  if (!resp.ok) {
    req.log.warn({ status: resp.status }, "cart returned an error");
    return reply.code(502).send({ detail: "cart_error" });
  }
  return resp.json();
});

type AddItemBody = {
  sku: string;
  qty: number;
};

const addItemSchema = {
  body: {
    type: "object",
    required: ["sku", "qty"],
    properties: {
      sku: { type: "string" },
      qty: { type: "integer", minimum: 1 },
    },
  },
};

app.post<{ Params: { userId: string }; Body: AddItemBody }>(
  "/api/cart/:userId/items",
  { schema: addItemSchema },
  async (req, reply) => {
    const product = PRODUCTS[req.body.sku];
    if (!product) {
      return reply.code(404).send({ detail: "unknown_sku" });
    }

    let resp: Response;
    try {
      resp = await fetch(`${CART_URL}/cart/${req.params.userId}/items`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          sku: req.body.sku,
          qty: req.body.qty,
          price_cents: product.price_cents,
        }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    } catch (err) {
      req.log.error({ err, user_id: req.params.userId }, "cart unreachable");
      return reply.code(503).send({ detail: "cart_unreachable" });
    }
    if (!resp.ok) {
      req.log.warn({ status: resp.status }, "cart returned an error");
      return reply.code(502).send({ detail: "cart_error" });
    }
    return resp.json();
  },
);

app.post<{ Params: { userId: string } }>("/api/checkout/:userId", async (req, reply) => {
  let resp: Response;
  try {
    resp = await fetch(`${CHECKOUT_URL}/checkout`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ user_id: req.params.userId }),
      signal: AbortSignal.timeout(CHECKOUT_TIMEOUT_MS),
    });
  } catch (err) {
    req.log.error({ err, user_id: req.params.userId }, "checkout unreachable");
    return reply.code(503).send({ detail: "checkout_unreachable" });
  }

  // Empty cart (400) and declined card (402) are the shopper's problem:
  // pass them through so the shopper sees why.
  if (resp.status === 400 || resp.status === 402) {
    return reply.code(resp.status).send(await resp.json());
  }
  // Anything else is our problem: log the details, show a generic error.
  if (!resp.ok) {
    req.log.warn({ status: resp.status, body: await resp.text() }, "checkout failed");
    return reply.code(502).send({ detail: "checkout_error" });
  }

  const order = await resp.json();
  req.log.info({ order_id: order.order_id, user_id: req.params.userId }, "order placed");
  return order;
});

app.post("/crash", async () => {
  process.exit(1);
});

await app.listen({ host: "0.0.0.0", port: PORT });
