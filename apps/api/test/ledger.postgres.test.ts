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
  });
});
