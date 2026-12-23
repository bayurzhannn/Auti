-- Separate USD cents from the KZT ledger. Only local simulation and Paddle Sandbox.
CREATE TABLE IF NOT EXISTS paddle_orders (
    id TEXT PRIMARY KEY,
    family TEXT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    channel TEXT NOT NULL CHECK(channel IN ('paddle_demo','paddle_sandbox')),
    plan TEXT NOT NULL CHECK(plan IN ('month','year')),
    cents INTEGER NOT NULL CHECK(cents > 0),
    created INTEGER NOT NULL,
    checkout TEXT UNIQUE,
    subscription TEXT UNIQUE,
    state TEXT NOT NULL CHECK(state IN ('pending','renewing','stopped','void'))
);
CREATE UNIQUE INDEX IF NOT EXISTS single_paddle_order ON paddle_orders(family,channel)
    WHERE state IN ('pending','renewing');
CREATE TABLE IF NOT EXISTS paddle_periods (
    txn TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES paddle_orders(id) ON DELETE CASCADE,
    starts INTEGER NOT NULL,
    ends INTEGER NOT NULL CHECK(ends>starts),
    refunded INTEGER NOT NULL DEFAULT 0 CHECK(refunded>=0)
);
CREATE INDEX IF NOT EXISTS paddle_expiry ON paddle_periods(order_id,ends);
