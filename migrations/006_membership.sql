-- KZT in whole tenge. Test and demo are separate ledgers, neither records real revenue.
CREATE TABLE IF NOT EXISTS membership_orders (
    id TEXT PRIMARY KEY,
    family TEXT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    channel TEXT NOT NULL CHECK(channel IN ('demo','tiptop_test')),
    invoice TEXT NOT NULL UNIQUE,
    amount INTEGER NOT NULL CHECK(amount > 0),
    created INTEGER NOT NULL,
    renew INTEGER NOT NULL CHECK(renew IN (0,1)),
    status TEXT NOT NULL CHECK(status IN ('pending','paid','cancelled')),
    checkout TEXT,
    recurring TEXT UNIQUE,
    stopped INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_membership
    ON membership_orders(family,channel) WHERE status='pending';
CREATE INDEX IF NOT EXISTS membership_history ON membership_orders(family,channel,created DESC);
CREATE TABLE IF NOT EXISTS membership_receipts (
    reference TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES membership_orders(id) ON DELETE CASCADE,
    paid_at INTEGER NOT NULL,
    valid_until INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS membership_period ON membership_receipts(order_id, valid_until);
CREATE TABLE IF NOT EXISTS membership_refunds (
    id TEXT PRIMARY KEY,
    reference TEXT NOT NULL REFERENCES membership_receipts(reference) ON DELETE CASCADE,
    tiyn INTEGER NOT NULL CHECK(tiyn>0)
);
CREATE VIEW IF NOT EXISTS membership_periods AS
SELECT o.family, o.channel, o.amount, r.paid_at, r.valid_until,
       coalesce((SELECT sum(tiyn) FROM membership_refunds f WHERE f.reference=r.reference),0) AS returned
FROM membership_orders o JOIN membership_receipts r ON r.order_id=o.id;

CREATE TABLE IF NOT EXISTS day_templates (
    family TEXT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    slot TEXT NOT NULL,
    items TEXT NOT NULL,
    PRIMARY KEY(family,slot)
);
