import type { Pool, PoolClient } from 'pg';
import type { LedgerRepository, LedgerTransactionStore, PostedTransaction, ReplayProof, TransactionCommand } from '../domain/ledger.js';

function mapTransaction(row: { id: string; actor_id: string; currency: string; created_at: Date }, legs: Array<{ account_id: string; currency: string; amount: string; direction: 'debit' | 'credit' }>): PostedTransaction {
  return {
    id: row.id,
    actorId: row.actor_id,
    currency: row.currency,
    createdAt: row.created_at.toISOString(),
    legs: legs.map((leg) => ({ accountId: leg.account_id, currency: leg.currency, amount: BigInt(leg.amount), direction: leg.direction })),
  };
}

class PostgresTransactionStore implements LedgerTransactionStore {
  public constructor(private readonly client: PoolClient) {}

  async claimReplay(proof: ReplayProof, actorId: string, now: Date, ttlSeconds: number): Promise<boolean> {
    await this.client.query('DELETE FROM replay_guards WHERE expires_at <= $1', [now]);
    const result = await this.client.query(
      `INSERT INTO replay_guards (actor_id, auth_key_id, nonce, expires_at)
       VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING`,
      [actorId, proof.authKeyId, proof.nonce, new Date(now.getTime() + ttlSeconds * 1000)],
    );
    return result.rowCount === 1;
  }

  async findIdempotent(actorId: string, key: string, hash: string, _now: Date): Promise<PostedTransaction | 'mismatch' | null> {
    const result = await this.client.query(
      `SELECT id, actor_id, currency, created_at, request_hash
         FROM ledger_transactions
        WHERE actor_id = $1 AND idempotency_key = $2
        FOR UPDATE`,
      [actorId, key],
    );
    const row = result.rows[0] as { id: string; actor_id: string; currency: string; created_at: Date; request_hash: string } | undefined;
    if (!row) return null;
    if (row.request_hash !== hash) return 'mismatch';
    const legs = await this.client.query('SELECT account_id, currency, amount::text, direction FROM ledger_legs WHERE transaction_id = $1 ORDER BY id', [row.id]);
    return mapTransaction(row, legs.rows);
  }

  async insertTransaction(command: TransactionCommand, hash: string, _now: Date): Promise<PostedTransaction> {
    const inserted = await this.client.query(
      `INSERT INTO ledger_transactions (idempotency_key, request_hash, actor_id, currency)
       VALUES ($1, $2, $3, $4)
       RETURNING id, actor_id, currency, created_at`,
      [command.idempotencyKey, hash, command.actorId, command.currency],
    );
    const row = inserted.rows[0] as { id: string; actor_id: string; currency: string; created_at: Date };
    for (const leg of command.legs) {
      await this.client.query(
        `INSERT INTO ledger_legs (transaction_id, account_id, currency, amount, direction)
         VALUES ($1, $2, $3, $4, $5)`,
        [row.id, leg.accountId, leg.currency, leg.amount.toString(), leg.direction],
      );
    }
    return mapTransaction(row, command.legs.map((leg) => ({ account_id: leg.accountId, currency: leg.currency, amount: leg.amount.toString(), direction: leg.direction })));
  }
}

export class PostgresLedgerRepository implements LedgerRepository {
  public constructor(private readonly pool: Pool) {}

  async withTransaction<T>(fn: (tx: LedgerTransactionStore) => Promise<T>): Promise<T> {
    for (let attempt = 1; attempt <= 3; attempt += 1) {
      const client = await this.pool.connect();
      try {
        await client.query('BEGIN ISOLATION LEVEL SERIALIZABLE');
        const result = await fn(new PostgresTransactionStore(client));
        await client.query('COMMIT');
        return result;
      } catch (error) {
        await client.query('ROLLBACK');
        const code = (error as { code?: string }).code;
        if (!['40001', '40P01'].includes(code ?? '') || attempt === 3) throw error;
        await new Promise((resolve) => setTimeout(resolve, attempt * 25));
      } finally {
        client.release();
      }
    }
    throw new Error('TRANSACTION_RETRY_EXHAUSTED');
  }
}
