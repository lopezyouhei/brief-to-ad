// Renders the Saltline demo footage: npm install && node render.mjs ../footage
// Pass scene names to render only those. The packshot goes to <outdir>/../packshot.png.
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
import { chromium } from 'playwright';

const FPS = 30, SECONDS = 4.5;
const root = import.meta.dirname, [out, ...only] = process.argv.slice(2);
const scenes = only.length ? only : ['packshot', 'hero', 'pour', 'fizz', 'row', 'citrus', 'road', 'drain', 'salt', 'ridge'];
const types = { '.js': 'text/javascript', '.html': 'text/html' };

const server = http.createServer(async (req, res) => {
  const file = path.join(root, path.normalize(new URL(req.url, 'http://x').pathname));
  try { res.setHeader('content-type', types[path.extname(file)] ?? 'application/octet-stream'); res.end(await readFile(file)); }
  catch { res.statusCode = 404; res.end(); }
}).listen(0, '127.0.0.1');
await once(server, 'listening');
await mkdir(out, { recursive: true });

const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
await Promise.all(Array.from({ length: 3 }, async () => {
  for (let name; (name = scenes.shift());) {
    const page = await browser.newPage();
    page.on('pageerror', e => console.error(name, e.message));
    await page.goto(`http://127.0.0.1:${server.address().port}/index.html?scene=${name}`);
    await page.waitForFunction(() => window.ready);
    const jpeg = async t => Buffer.from((await page.evaluate(t => window.frame(t), t)).split(',')[1], 'base64');
    if (name === 'packshot') {
      const png = await page.evaluate(() => window.frame(0, 'image/png'));
      await writeFile(path.join(out, '..', 'packshot.png'), Buffer.from(png.split(',')[1], 'base64'));
      await page.close();
      continue;
    }
    const ff = spawn('ffmpeg', ['-y', '-v', 'error', '-f', 'image2pipe', '-r', FPS, '-i', '-', '-c:v', 'libx264', '-crf', '19', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', `${out}/${name}.mp4`], { stdio: ['pipe', 'inherit', 'inherit'] });
    for (let i = 0; i < FPS * SECONDS; i++) if (!ff.stdin.write(await jpeg(i / FPS))) await once(ff.stdin, 'drain');
    ff.stdin.end();
    await once(ff, 'close');
    await page.close();
    console.log(name);
  }
}));
await browser.close();
server.close();
