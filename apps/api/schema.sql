CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS ledger_transactions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  status TEXT NOT NULL DEFAULT 'posted' CHECK (status IN ('posted', 'rejected')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (actor_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS ledger_legs (
  id BIGSERIAL PRIMARY KEY,
  transaction_id UUID NOT NULL REFERENCES ledger_transactions(id) ON DELETE CASCADE,
  account_id TEXT NOT NULL,
  currency CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  amount BIGINT NOT NULL CHECK (amount > 0),
  direction TEXT NOT NULL CHECK (direction IN ('debit', 'credit'))
);

CREATE INDEX IF NOT EXISTS ledger_transactions_idempotency_idx
  ON ledger_transactions (actor_id, idempotency_key, created_at);

CREATE TABLE IF NOT EXISTS replay_guards (
  actor_id TEXT NOT NULL,
  auth_key_id TEXT NOT NULL,
  nonce TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (actor_id, auth_key_id, nonce)
);

CREATE INDEX IF NOT EXISTS replay_guards_expiry_idx ON replay_guards (expires_at);

CREATE OR REPLACE FUNCTION enforce_balanced_ledger_transaction()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
  tx_currency CHAR(3);
  leg_count INTEGER;
  currency_count INTEGER;
  debit_total NUMERIC;
  credit_total NUMERIC;
BEGIN
  SELECT currency INTO tx_currency FROM ledger_transactions WHERE id = NEW.transaction_id;
  SELECT COUNT(*), COUNT(DISTINCT currency),
         COALESCE(SUM(amount) FILTER (WHERE direction = 'debit'), 0),
         COALESCE(SUM(amount) FILTER (WHERE direction = 'credit'), 0)
    INTO leg_count, currency_count, debit_total, credit_total
    FROM ledger_legs WHERE transaction_id = NEW.transaction_id;

  IF tx_currency IS NULL OR leg_count < 2 OR currency_count <> 1
     OR debit_total <= 0 OR debit_total <> credit_total
     OR EXISTS (SELECT 1 FROM ledger_legs WHERE transaction_id = NEW.transaction_id AND currency <> tx_currency) THEN
    RAISE EXCEPTION 'LEDGER_TRANSACTION_UNBALANCED';
  END IF;
  RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS ledger_transaction_balanced ON ledger_legs;
CREATE CONSTRAINT TRIGGER ledger_transaction_balanced
AFTER INSERT OR UPDATE ON ledger_legs
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION enforce_balanced_ledger_transaction();
