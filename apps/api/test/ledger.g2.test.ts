import { describe, expect, it } from 'vitest';
import { postTransaction } from '../src/domain/ledger.js';
import { ConcurrentMemoryRepository, command, proof } from './memoryRepository.js';

describe('G2 — atomic ledger invariants', () => {
  it('posts one balanced transaction and rejects an unbalanced one', async () => {
    const repository = new ConcurrentMemoryRepository();
    await expect(postTransaction(repository, command, proof('nonce-g2'))).resolves.toMatchObject({ currency: 'USD' });
    await expect(postTransaction(repository, { ...command, idempotencyKey: 'bad', legs: [{ ...command.legs[0]!, amount: 99n }, command.legs[1]!] }, proof('nonce-bad'))).rejects.toThrow('UNBALANCED_TRANSACTION');
  });
});

export { ConcurrentMemoryRepository, command, proof };
