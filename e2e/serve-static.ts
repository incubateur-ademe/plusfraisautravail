// Static file server for the built Storybooks (spa.config.ts): plain Node,
// no dependency, so it runs in the Playwright image (no Python since v1.66)
// and in Docker on macOS node_modules (`just e2e-spa-update-snapshots`).
// Usage: node serve-static.ts <dir> <port> (Node strips the types itself)
import { createReadStream } from 'node:fs'
import { stat } from 'node:fs/promises'
import { createServer } from 'node:http'
import { extname, join, resolve, sep } from 'node:path'

const [dir = '.', port = '8000'] = process.argv.slice(2)
const root = resolve(dir)

const types: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.txt': 'text/plain; charset=utf-8',
}

createServer(async (req, res) => {
  let path = resolve(root, '.' + decodeURIComponent(new URL(req.url ?? '/', 'http://x').pathname))
  if (path !== root && !path.startsWith(root + sep)) return res.writeHead(403).end()
  try {
    let info = await stat(path)
    if (info.isDirectory()) {
      path = join(path, 'index.html')
      info = await stat(path)
    }
    res.writeHead(200, {
      'content-type': types[extname(path).toLowerCase()] ?? 'application/octet-stream',
      'content-length': info.size,
    })
    if (req.method === 'HEAD') return res.end()
    createReadStream(path).pipe(res)
  } catch {
    res.writeHead(404).end()
  }
}).listen(Number(port), '127.0.0.1')
