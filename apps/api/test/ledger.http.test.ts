import { createHmac } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { postTransactionRoute } from '../src/http/ledgerRoutes.js';
import { ConcurrentMemoryRepository } from './memoryRepository.js';

describe('HTTP ledger route', () => {
  it('rejects malformed legs before posting', async () => {
    const body = JSON.stringify({ currency: 'USD', idempotencyKey: 'x', legs: [{ accountId: 'cash', amount: '10' }] });
    const timestamp = Math.floor(Date.now() / 1000);
    const signature = createHmac('sha256', 'secret').update(`${timestamp}.n1.${body}`).digest('hex');
    const response = await postTransactionRoute({ actorId: 'a', rawBody: body, parsed: JSON.parse(body), headers: { 'x-auth-key-id': 'k', 'x-auth-nonce': 'n1', 'x-auth-timestamp': String(timestamp), 'x-auth-signature': signature } }, new ConcurrentMemoryRepository(), 'secret');
    expect(response.status).toBe(400);
    expect(response.body).toEqual({ error: 'INVALID_LEG' });
  });
});
