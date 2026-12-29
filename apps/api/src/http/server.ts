import { createServer } from 'node:http';
import { Pool } from 'pg';
import { postTransactionRoute } from './ledgerRoutes.js';
import { PostgresLedgerRepository } from '../infra/postgresLedgerRepository.js';

const pool = new Pool({ connectionString: process.env.DATABASE_URL });
const repository = new PostgresLedgerRepository(pool);
const secret = process.env.LEDGER_AUTH_SECRET;
if (!secret) throw new Error('LEDGER_AUTH_SECRET is required');

export const server = createServer(async (request, response) => {
  if (request.method !== 'POST' || request.url !== '/v1/ledger/transactions') {
    response.writeHead(404, { 'content-type': 'application/json' });
    response.end(JSON.stringify({ error: 'NOT_FOUND' }));
    return;
  }
  const chunks: Buffer[] = [];
  for await (const chunk of request) chunks.push(Buffer.from(chunk));
  const rawBody = Buffer.concat(chunks).toString('utf8');
  let parsed: unknown;
  try { parsed = JSON.parse(rawBody); } catch { response.writeHead(400); response.end(JSON.stringify({ error: 'INVALID_JSON' })); return; }
  const actorId = typeof request.headers['x-actor-id'] === 'string' ? request.headers['x-actor-id'] : '';
  const result = await postTransactionRoute({ headers: request.headers, rawBody, parsed, actorId }, repository, secret);
  response.writeHead(result.status, { 'content-type': 'application/json' });
  response.end(JSON.stringify(result.body, (_, value) => typeof value === 'bigint' ? value.toString() : value));
});

if (import.meta.url === `file://${process.argv[1]}`) server.listen(Number(process.env.PORT ?? 8080));
