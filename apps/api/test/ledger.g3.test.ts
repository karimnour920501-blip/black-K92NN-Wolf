import { describe, expect, it } from 'vitest';
import { postTransaction } from '../src/domain/ledger.js';
import { ConcurrentMemoryRepository, command, proof } from './memoryRepository.js';

describe('G3 — replay and concurrency gates', () => {
  it('allows exactly one concurrent commit for one nonce and idempotency key', async () => {
    const repository = new ConcurrentMemoryRepository();
    const attempts = await Promise.allSettled([
      postTransaction(repository, command, proof('same-nonce')),
      postTransaction(repository, command, proof('same-nonce')),
    ]);
    const fulfilled = attempts.filter((attempt) => attempt.status === 'fulfilled');
    const rejected = attempts.filter((attempt) => attempt.status === 'rejected');
    expect(fulfilled).toHaveLength(1);
    expect(rejected).toHaveLength(1);
    expect((rejected[0] as PromiseRejectedResult).reason.message).toBe('REPLAY_DETECTED');
  });

  it('rejects same idempotency key with a different request body', async () => {
    const repository = new ConcurrentMemoryRepository();
    await postTransaction(repository, command, proof('first'));
    await expect(postTransaction(repository, { ...command, legs: [{ ...command.legs[0]!, amount: 101n }, { ...command.legs[1]!, amount: 101n }] }, proof('second'))).rejects.toThrow('IDEMPOTENCY_KEY_REUSED');
  });

  it('keeps idempotency durable after the old 60-second window', async () => {
    const repository = new ConcurrentMemoryRepository();
    const firstAt = new Date('2026-01-01T00:00:00.000Z');
    const first = await postTransaction(repository, command, proof('durable-first'), firstAt);
    const retry = await postTransaction(repository, command, proof('durable-retry'), new Date(firstAt.getTime() + 61_000));
    expect(retry.id).toBe(first.id);
  });
});
