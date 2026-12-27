import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { injectWidget } from './tools/build-hosted-demo.mjs'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000'
  if (!!env.VITE_WIDGET_SITE_ID !== !!env.VITE_WIDGET_CONFIG_URL) throw new Error('Для виджета задайте вместе VITE_WIDGET_SITE_ID и VITE_WIDGET_CONFIG_URL.')
  async function demoPage(html) {
    const snippet = await readFile(resolve(process.cwd(), 'demo-source/widget.html'), 'utf8')
    return injectWidget(html, { widgetUrl: 'http://localhost:5173/widget.js', editorOrigin: 'http://localhost:5173' }, {
      snippet, siteId: env.VITE_WIDGET_SITE_ID, configUrl: env.VITE_WIDGET_CONFIG_URL,
    })
  }
  return {
    plugins: [vue(), {
      name: 'demo-widget-config',
      configureServer(server) {
        server.middlewares.use(async (req, res, next) => {
          const path = (req.url || '').split('?')[0]
          if (!path.startsWith('/demo/')) return next()
          const name = path.slice('/demo/'.length) || 'index.html'
          if (!['index.html', 'courses.html', 'course.html', 'signup.html', 'style.css'].includes(name)) return next()
          try {
            let body = await readFile(resolve(process.cwd(), 'demo-source', name), 'utf8')
            if (name.endsWith('.html')) body = await demoPage(body)
            res.setHeader('Content-Type', name.endsWith('.html') ? 'text/html; charset=utf-8' : name.endsWith('.css') ? 'text/css; charset=utf-8' : 'application/json; charset=utf-8')
            res.end(body)
          } catch (error) { next(error) }
        })
      },
      transformIndexHtml(html, ctx) {
        if (ctx.filename.includes('/demo-source/')) return demoPage(html)
      },
    }],
    base: env.VITE_BASE_PATH || '/',
    server: {
      proxy: {
        '/api/v1': { target, changeOrigin: true },
        '/testconnect/': { target, changeOrigin: true },
      },
    },
  }
})
