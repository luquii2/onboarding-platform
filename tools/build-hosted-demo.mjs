import { mkdir, readFile, writeFile, copyFile } from 'node:fs/promises'
import { resolve, dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'
import { widgetScriptTag } from '../src/widgetInstallation.js'

export function hostedConfig(value) {
  if (!value) throw new Error('Укажите VITE_DEMO_SITE_URL для опубликованного демосайта.')
  const url = new URL(value)
  if (url.username || url.password || url.search || url.hash || !url.pathname.endsWith('/demo/')) {
    throw new Error('Адрес демосайта должен оканчиваться на /demo/ без параметров.')
  }
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname))) {
    throw new Error('Для публикации нужен HTTPS.')
  }
  const appBase = new URL('../', url)
  return { demoUrl: url.href, editorOrigin: appBase.origin, widgetUrl: new URL('widget.js', appBase).href }
}

export function injectWidget(html, config, widget = {}) {
  const manual = widget.snippet?.replace(/<!--[\s\S]*?-->/g, '').trim()
  if (/<script\b[^>]*data-site-id=/i.test(html)) return html
  if (manual) return html.replace('</head>', () => '  ' + manual + '\n</head>')
  if (!widget.siteId && !widget.configUrl) return html
  if (!/<\/body\s*>/i.test(cleaned)) throw new Error('В странице не найдена закрывающая часть body.')
  if (!!widget.siteId !== !!widget.configUrl) throw new Error('Для демосайта задайте вместе VITE_WIDGET_SITE_ID и VITE_WIDGET_CONFIG_URL.')
  const script = '\n<!-- onboarding-hosted-widget -->\n' + widgetScriptTag({ src: config.widgetUrl, editorOrigin: config.editorOrigin, siteId: widget.siteId, configUrl: widget.configUrl }) + '\n'
  return html.replace(/<\/body\s*>/i, script + '</body>')
}

export async function buildHostedDemo(root, value, widget = {}) {
  const config = hostedConfig(value)
  const source = join(root, 'demo-source'), output = join(root, 'dist/demo')
  const snippet = await readFile(join(source, 'widget.html'), 'utf8')
  const widgetSource = await readFile(join(root, 'dist/widget.js'))
  const widgetUrl = new URL(config.widgetUrl)
  widgetUrl.searchParams.set('v', createHash('sha256').update(widgetSource).digest('hex').slice(0, 12))
  config.widgetUrl = widgetUrl.href
  await mkdir(output, { recursive: true })
  for (const name of ['index.html', 'courses.html', 'course.html', 'signup.html']) {
    const html = await readFile(join(source, name), 'utf8')
    await writeFile(join(output, name), injectWidget(html, config, { ...widget, snippet }))
  }
  await copyFile(join(source, 'style.css'), join(output, 'style.css'))
  console.log('Демосайт добавлен в dist/demo. Origin редактора: ' + config.editorOrigin)
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
  await buildHostedDemo(root, process.env.VITE_DEMO_SITE_URL, { siteId: process.env.VITE_WIDGET_SITE_ID, configUrl: process.env.VITE_WIDGET_CONFIG_URL })
}
