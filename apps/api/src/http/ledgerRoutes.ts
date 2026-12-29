import type { IncomingHttpHeaders } from 'node:http';
import { postTransaction, verifyHmac, type LedgerRepository, type ReplayProof, type TransactionCommand } from '../domain/ledger.js';

export interface LedgerRequest {
  headers: IncomingHttpHeaders;
  rawBody: string;
  actorId: string;
  parsed: unknown;
}

export interface LedgerResponse {
  status: number;
  body: unknown;
}

function requiredHeader(headers: IncomingHttpHeaders, name: string): string {
  const value = headers[name.toLowerCase()];
  if (typeof value !== 'string' || value.length === 0) throw new Error(`MISSING_HEADER_${name.toUpperCase()}`);
  return value;
}

function parseCommand(actorId: string, parsed: unknown): TransactionCommand {
  if (typeof parsed !== 'object' || parsed === null) throw new Error('INVALID_BODY');
  const body = parsed as Record<string, unknown>;
  const currency = body.currency;
  const idempotencyKey = body.idempotencyKey;
  const rawLegs = body.legs;
  if (typeof currency !== 'string' || typeof idempotencyKey !== 'string' || !Array.isArray(rawLegs)) throw new Error('INVALID_BODY');
  const legs = rawLegs.map((rawLeg) => {
    if (typeof rawLeg !== 'object' || rawLeg === null) throw new Error('INVALID_LEG');
    const leg = rawLeg as Record<string, unknown>;
    if (typeof leg.accountId !== 'string' || typeof leg.currency !== 'string' || typeof leg.direction !== 'string') throw new Error('INVALID_LEG');
    if (typeof leg.amount !== 'string' && typeof leg.amount !== 'number') throw new Error('INVALID_LEG');
    if (!/^\d+$/.test(String(leg.amount))) throw new Error('INVALID_LEG');
    if (leg.direction !== 'debit' && leg.direction !== 'credit') throw new Error('INVALID_LEG');
    return { accountId: leg.accountId, currency: leg.currency, amount: BigInt(String(leg.amount)), direction: leg.direction } as const;
  });
  return { actorId, idempotencyKey, currency, legs };
}

export async function postTransactionRoute(request: LedgerRequest, repository: LedgerRepository, secret: string): Promise<LedgerResponse> {
  try {
    const proof: ReplayProof = {
      authKeyId: requiredHeader(request.headers, 'x-auth-key-id'),
      nonce: requiredHeader(request.headers, 'x-auth-nonce'),
      timestamp: Number(requiredHeader(request.headers, 'x-auth-timestamp')),
      signature: requiredHeader(request.headers, 'x-auth-signature'),
    };
    if (!Number.isSafeInteger(proof.timestamp)) throw new Error('INVALID_AUTH_TIMESTAMP');
    verifyHmac(proof, request.rawBody, secret);
    const result = await postTransaction(repository, parseCommand(request.actorId, request.parsed), proof);
    return { status: 201, body: result };
  } catch (error) {
    const code = error instanceof Error ? error.message : 'INTERNAL_ERROR';
    const status = code === 'REPLAY_DETECTED' ? 409 : code.startsWith('AUTH_') || code.startsWith('MISSING_') ? 401 : code.startsWith('INVALID_') || code === 'UNBALANCED_TRANSACTION' ? 400 : code === 'IDEMPOTENCY_KEY_REUSED' ? 409 : 500;
    return { status, body: { error: code } };
  }
}
