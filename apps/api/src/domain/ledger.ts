import { createHash, createHmac, timingSafeEqual } from 'node:crypto';

export type Currency = string;
export type Direction = 'debit' | 'credit';

export interface LedgerLeg {
  accountId: string;
  currency: Currency;
  amount: bigint;
  direction: Direction;
}

export interface TransactionCommand {
  actorId: string;
  idempotencyKey: string;
  currency: Currency;
  legs: LedgerLeg[];
}

export interface PostedTransaction {
  id: string;
  actorId: string;
  currency: Currency;
  legs: LedgerLeg[];
  createdAt: string;
}

export interface ReplayProof {
  authKeyId: string;
  nonce: string;
  timestamp: number;
  signature: string;
}

export interface LedgerRepository {
  withTransaction<T>(fn: (tx: LedgerTransactionStore) => Promise<T>): Promise<T>;
}

export interface LedgerTransactionStore {
  claimReplay(proof: ReplayProof, actorId: string, now: Date, ttlSeconds: number): Promise<boolean>;
  findIdempotent(actorId: string, key: string, requestHash: string, now: Date): Promise<PostedTransaction | 'mismatch' | null>;
  insertTransaction(command: TransactionCommand, requestHash: string, now: Date): Promise<PostedTransaction>;
}

const CURRENCY = /^[A-Z]{3}$/;
const MAX_SKEW_SECONDS = 300;
export const REPLAY_GUARD_TTL_SECONDS = MAX_SKEW_SECONDS * 2 + 60;

export function canonicalCommand(command: TransactionCommand): string {
  return JSON.stringify({
    actorId: command.actorId,
    idempotencyKey: command.idempotencyKey,
    currency: command.currency,
    legs: command.legs.map((leg) => ({ ...leg, amount: leg.amount.toString() })),
  });
}

export function requestHash(command: TransactionCommand): string {
  return createHash('sha256').update(canonicalCommand(command)).digest('hex');
}

export function validateCommand(command: TransactionCommand): void {
  if (!command.actorId || !command.idempotencyKey || command.idempotencyKey.length > 128) throw new Error('INVALID_IDENTITY');
  if (!CURRENCY.test(command.currency)) throw new Error('INVALID_CURRENCY');
  if (command.legs.length < 2 || command.legs.length > 100) throw new Error('INVALID_LEGS');
  let debit = 0n;
  let credit = 0n;
  for (const leg of command.legs) {
    if (!leg.accountId || leg.currency !== command.currency || leg.amount <= 0n) throw new Error('INVALID_LEG');
    if (leg.direction === 'debit') debit += leg.amount;
    else if (leg.direction === 'credit') credit += leg.amount;
    else throw new Error('INVALID_DIRECTION');
  }
  if (debit !== credit || debit === 0n) throw new Error('UNBALANCED_TRANSACTION');
}

export function verifyHmac(proof: ReplayProof, rawBody: string, secret: string, now = Date.now()): void {
  if (!Number.isSafeInteger(proof.timestamp)) throw new Error('AUTH_TIMESTAMP_INVALID');
  if (!/^[A-Za-z0-9_-]{16,256}$/.test(proof.nonce)) throw new Error('AUTH_NONCE_INVALID');
  if (!/^[0-9a-f]{64}$/i.test(proof.signature)) throw new Error('AUTH_SIGNATURE_INVALID');
  const age = Math.abs(Math.floor(now / 1000) - proof.timestamp);
  if (age > MAX_SKEW_SECONDS) throw new Error('AUTH_TIMESTAMP_OUT_OF_RANGE');
  const message = `${proof.timestamp}.${proof.nonce}.${rawBody}`;
  const expected = createHmac('sha256', secret).update(message).digest('hex');
  const actual = Buffer.from(proof.signature, 'hex');
  const wanted = Buffer.from(expected, 'hex');
  if (actual.length !== wanted.length || !timingSafeEqual(actual, wanted)) throw new Error('AUTH_SIGNATURE_INVALID');
}

export async function postTransaction(
  repository: LedgerRepository,
  command: TransactionCommand,
  proof: ReplayProof,
  now = new Date(),
): Promise<PostedTransaction> {
  validateCommand(command);
  const hash = requestHash(command);
  return repository.withTransaction(async (tx) => {
    const replayClaimed = await tx.claimReplay(proof, command.actorId, now, REPLAY_GUARD_TTL_SECONDS);
    if (!replayClaimed) throw new Error('REPLAY_DETECTED');
    const existing = await tx.findIdempotent(command.actorId, command.idempotencyKey, hash, now);
    if (existing === 'mismatch') throw new Error('IDEMPOTENCY_KEY_REUSED');
    if (existing) return existing;
    return tx.insertTransaction(command, hash, now);
  });
}
