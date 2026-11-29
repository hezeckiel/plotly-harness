import { createReadStream, existsSync, readdirSync, statSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vite'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')

/** Serves ../graphs and ../data as /graphs/* and /data/* (no copying), plus /graphs/index.json. */
function harnessStatic(): Plugin {
  const types: Record<string, string> = { '.json': 'application/json', '.csv': 'text/csv; charset=utf-8' }
  return {
    name: 'harness-static',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = new URL(req.url ?? '/', 'http://x')
        const m = /^\/(graphs|data)\/([^/]+)$/.exec(url.pathname)
        if (!m) return next()
        const [, dir, file] = m
        res.setHeader('Cache-Control', 'no-store')
        if (dir === 'graphs' && file === 'index.json') {
          const d = resolve(root, 'graphs')
          const files = existsSync(d) ? readdirSync(d).filter((f) => f.endsWith('.json')).sort() : []
          res.setHeader('Content-Type', 'application/json')
          return res.end(JSON.stringify(files))
        }
        const path = resolve(root, dir, decodeURIComponent(file))
        const ext = file.slice(file.lastIndexOf('.'))
        // 404 for real (Vite would otherwise fall back to index.html with status 200)
        if (!path.startsWith(resolve(root, dir) + '/') || !types[ext] || !existsSync(path) || !statSync(path).isFile()) {
          res.statusCode = 404
          return res.end(`not found: /${dir}/${file}`)
        }
        res.setHeader('Content-Type', types[ext])
        createReadStream(path).pipe(res)
      })
    },
  }
}

export default defineConfig({
  plugins: [vue(), harnessStatic()],
  server: { port: 3000, strictPort: true },
})
