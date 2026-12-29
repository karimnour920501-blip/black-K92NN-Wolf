import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { Pool } from 'pg';
import { describe, expect, it, beforeAll, afterAll } from 'vitest';
import { postTransaction } from '../src/domain/postTransaction.js';
import { PostgresLedgerRepository } from '../src/infra/postgresLedgerRepository.js';
import type { ReplayProof, TransactionCommand } from '../src/domain/ledger.js';

const enabled = Boolean(process.env.DATABASE_URL);
describe.skipIf(!enabled)('PostgreSQL G3 integration', () => {
  const pool = new Pool({ connectionString: process.env.DATABASE_URL });
  const repository = new PostgresLedgerRepository(pool);
  const actorId = `integration-${randomUUID()}`;
  const command: TransactionCommand = { actorId, idempotencyKey: randomUUID(), currency: 'USD', legs: [
    { accountId: 'cash', currency: 'USD', amount: 100n, direction: 'debit' },
    { accountId: 'revenue', currency: 'USD', amount: 100n, direction: 'credit' },
  ] };
  const proof: ReplayProof = { authKeyId: 'integration-key', nonce: randomUUID(), timestamp: Math.floor(Date.now() / 1000), signature: '' };

  beforeAll(async () => {
    await pool.query(await readFile(new URL('../schema.sql', import.meta.url), 'utf8'));
  });
  afterAll(async () => { await pool.end(); });

  it('commits exactly one transaction under concurrent identical submissions', async () => {
    const results = await Promise.allSettled([
      postTransaction(repository, command, proof),
      postTransaction(repository, command, proof),
    ]);
    expect(results.filter((result) => result.status === 'fulfilled')).toHaveLength(1);
    expect(results.filter((result) => result.status === 'rejected')).toHaveLength(1);
    expect((results.find((result) => result.status === 'rejected') as PromiseRejectedResult).reason.message).toBe('REPLAY_DETECTED');
  });

  it('keeps one row when concurrent requests use different nonces', async () => {
    const concurrentCommand = { ...command, idempotencyKey: randomUUID() };
    const results = await Promise.all([
      postTransaction(repository, concurrentCommand, { ...proof, nonce: randomUUID() }),
      postTransaction(repository, concurrentCommand, { ...proof, nonce: randomUUID() }),
    ]);
    expect(results[0]?.id).toBe(results[1]?.id);
    const count = await pool.query('SELECT COUNT(*)::int AS count FROM ledger_transactions WHERE actor_id = $1 AND idempotency_key = $2', [actorId, concurrentCommand.idempotencyKey]);
    expect(count.rows[0]?.count).toBe(1);
  });

  it('rejects a different body under the same idempotency key', async () => {
    const mismatchCommand = { ...command, idempotencyKey: randomUUID() };
    await postTransaction(repository, mismatchCommand, { ...proof, nonce: randomUUID() });
    await expect(postTransaction(repository, { ...mismatchCommand, legs: [{ ...mismatchCommand.legs[0]!, amount: 101n }, { ...mismatchCommand.legs[1]!, amount: 101n }] }, { ...proof, nonce: randomUUID() })).rejects.toThrow('IDEMPOTENCY_KEY_REUSED');
  });

  it('rejects an unbalanced commit through the deferred database trigger', async () => {
    const client = await pool.connect();
    const transactionId = randomUUID();
    try {
      await client.query('BEGIN');
      await client.query('INSERT INTO ledger_transactions (id, idempotency_key, request_hash, actor_id, currency) VALUES ($1, $2, $3, $4, $5)', [transactionId, randomUUID(), 'trigger-test', actorId, 'USD']);
      await client.query("INSERT INTO ledger_legs (transaction_id, account_id, currency, amount, direction) VALUES ($1, 'cash', 'USD', 100, 'debit')", [transactionId]);
      await expect(client.query('COMMIT')).rejects.toThrow('LEDGER_TRANSACTION_UNBALANCED');
    } finally {
      await client.query('ROLLBACK').catch(() => undefined);
      client.release();
    }
  });
});
