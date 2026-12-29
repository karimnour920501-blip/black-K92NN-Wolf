import type { LedgerRepository, LedgerTransactionStore, PostedTransaction, ReplayProof, TransactionCommand } from '../src/domain/ledger.js';

export class ConcurrentMemoryRepository implements LedgerRepository {
  private readonly replay = new Set<string>();
  private readonly transactions = new Map<string, PostedTransaction & { hash: string; createdMs: number }>();
  private locked = false;

  async withTransaction<T>(fn: (tx: LedgerTransactionStore) => Promise<T>): Promise<T> {
    while (this.locked) await new Promise((resolve) => setTimeout(resolve, 1));
    this.locked = true;
    try { return await fn(this); } finally { this.locked = false; }
  }

  async claimReplay(proof: ReplayProof, actorId: string): Promise<boolean> {
    const key = `${actorId}:${proof.authKeyId}:${proof.nonce}`;
    if (this.replay.has(key)) return false;
    this.replay.add(key);
    return true;
  }

  async findIdempotent(actorId: string, key: string, hash: string, now: Date): Promise<PostedTransaction | 'mismatch' | null> {
    const found = this.transactions.get(`${actorId}:${key}`);
    if (!found) return null;
    return found.hash === hash ? found : 'mismatch';
  }

  async insertTransaction(command: TransactionCommand, hash: string, now: Date): Promise<PostedTransaction> {
    const key = `${command.actorId}:${command.idempotencyKey}`;
    const result: PostedTransaction = { id: `tx-${this.transactions.size + 1}`, actorId: command.actorId, currency: command.currency, legs: command.legs, createdAt: now.toISOString() };
    this.transactions.set(key, { ...result, hash, createdMs: now.getTime() });
    return result;
  }
}

export const command: TransactionCommand = { actorId: 'actor-1', idempotencyKey: 'idem-1', currency: 'USD', legs: [
  { accountId: 'cash', currency: 'USD', amount: 100n, direction: 'debit' },
  { accountId: 'revenue', currency: 'USD', amount: 100n, direction: 'credit' },
] };
export const proof = (nonce: string): ReplayProof => ({ authKeyId: 'key-1', nonce, timestamp: Math.floor(Date.now() / 1000), signature: '' });
