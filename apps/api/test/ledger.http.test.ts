import { createHmac } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { postTransactionRoute } from '../src/http/ledgerRoutes.js';
import { verifyHmac } from '../src/domain/ledger.js';
import { ConcurrentMemoryRepository } from './memoryRepository.js';

describe('HTTP ledger route', () => {
  it('rejects malformed legs before posting', async () => {
    const body = JSON.stringify({ currency: 'USD', idempotencyKey: 'x', legs: [{ accountId: 'cash', amount: '10' }] });
    const timestamp = Math.floor(Date.now() / 1000);
    const nonce = 'nonce-1234567890';
    const signature = createHmac('sha256', 'secret').update(`${timestamp}.${nonce}.${body}`).digest('hex');
    const response = await postTransactionRoute({ actorId: 'a', rawBody: body, parsed: JSON.parse(body), headers: { 'x-auth-key-id': 'k', 'x-auth-nonce': nonce, 'x-auth-timestamp': String(timestamp), 'x-auth-signature': signature } }, new ConcurrentMemoryRepository(), 'secret');
    expect(response.status).toBe(400);
    expect(response.body).toEqual({ error: 'INVALID_LEG' });
  });

  it('rejects non-hex signature suffixes and invalid timestamps', () => {
    const proof = { authKeyId: 'k', nonce: 'nonce-1234567890', timestamp: Math.floor(Date.now() / 1000), signature: `${'a'.repeat(64)}zzz` };
    expect(() => verifyHmac(proof, '{}', 'secret')).toThrow('AUTH_SIGNATURE_INVALID');
    expect(() => verifyHmac({ ...proof, signature: 'a'.repeat(64), timestamp: Number.NaN }, '{}', 'secret')).toThrow('AUTH_TIMESTAMP_INVALID');
    expect(() => verifyHmac({ ...proof, signature: 'a'.repeat(64), nonce: 'bad.nonce' }, '{}', 'secret')).toThrow('AUTH_NONCE_INVALID');
  });
});
