import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const publicDir = path.join(root, 'public');
const dataDir = path.join(root, 'data');
const port = Number(process.env.PORT || 3000);
const mime = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.svg': 'image/svg+xml', '.ico': 'image/x-icon' };

async function json(file) { return JSON.parse(await readFile(path.join(dataDir, file), 'utf8')); }
function send(res, status, body, type = 'text/plain; charset=utf-8') { res.writeHead(status, { 'Content-Type': type, 'Cache-Control': 'no-store' }); res.end(body); }
async function handler(req, res) {
  const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
  if (url.pathname === '/api/health') return send(res, 200, JSON.stringify({ ok: true, service: 'blackwolf', version: '3.8.3' }), mime['.json']);
  if (url.pathname === '/api/courses') {
    const [programming, cybersecurity] = await Promise.all([json('programming.json'), json('cybersecurity.json')]);
    const summary = [programming, cybersecurity].map(course => ({ track_id: course.track_id, title: course.title, modules: course.modules.length, lessons: course.modules.reduce((n, m) => n + m.lessons.length, 0), pass_percent: course.pass_percent, certificate: course.certificate }));
    return send(res, 200, JSON.stringify({ courses: summary }), mime['.json']);
  }
  const match = url.pathname.match(/^\/api\/courses\/([^/]+)$/);
  if (match) {
    const names = { software_engineering: 'programming.json', cybersecurity: 'cybersecurity.json' };
    if (!names[match[1]]) return send(res, 404, JSON.stringify({ error: 'course_not_found' }), mime['.json']);
    return send(res, 200, JSON.stringify(await json(names[match[1]])), mime['.json']);
  }
  let requested = decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname);
  if (requested.includes('..')) return send(res, 400, 'Bad request');
  let file = path.join(publicDir, requested);
  if (!existsSync(file)) file = path.join(publicDir, 'index.html');
  try { return send(res, 200, await readFile(file), mime[path.extname(file)] || 'application/octet-stream'); }
  catch { return send(res, 404, 'Not found'); }
}
http.createServer((req, res) => handler(req, res).catch(err => { console.error(err); send(res, 500, 'Internal server error'); })).listen(port, '0.0.0.0', () => console.log(`BLACKWOLF listening on ${port}`));
