/* Yuki checks. Run: node tests/check.js   (no packages needed) */
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const read = f => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');
const html = read('index.html');
let failed = 0;
async function test(name, fn) {
  try { await fn(); console.log('ok   ' + name); }
  catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + e.message); }
}
function scripts(text) {
  return [...text.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)]
    .filter(m => !/src=|json|template|module/.test(m[1])).map(m => m[2]);
}
function cut(text, from, to) {
  const a = text.indexOf(from), b = text.indexOf(to, a);
  assert(a >= 0 && b > a, 'code not found: ' + from);
  return text.slice(a, b);
}

(async () => {
  for (const f of ['index.html', 'status.html']) {
    await test(f + ': every script parses', () => scripts(read(f)).forEach(s => new vm.Script(s)));
    await test(f + ': no eval()', () => scripts(read(f)).forEach(s => assert(!/\beval\s*\(|\(0,eval\)/.test(s), 'eval found')));
  }
  for (const f of ['sw.js', 'bridge.js']) await test(f + ' parses', () => new vm.Script(read(f)));
  await test('index.html has a build number', () => assert(/YUKI_BUILD='\d+\.\d+'/.test(html.slice(0, 20000))));
  await test('yuki-config.json is valid JSON', () => JSON.parse(read('yuki-config.json')));

  await test('service worker keeps each page in its own cache entry', async () => {
    const store = new Map(), on = {}; let online = true;
    const key = k => new URL(k, 'https://x.io/a/').href;
    const cache = { match: async k => store.get(key(k))?.clone(), put: async (k, v) => { store.set(key(k), v); }, addAll: async () => {} };
    const ctx = { URL, Response, location: { origin: 'https://x.io' }, caches: { open: async () => cache },
      self: { addEventListener: (n, f) => { on[n] = f; } },
      fetch: async u => { if (!online) throw new Error('offline'); return new Response(new URL(u).pathname); } };
    vm.runInNewContext(read('sw.js'), ctx);
    const open = async p => {
      let out; const wait = [];
      on.fetch({ request: { method: 'GET', mode: 'navigate', url: 'https://x.io' + p }, respondWith: x => { out = x; }, waitUntil: x => wait.push(x) });
      const r = await out; await Promise.all(wait); return r.type === 'error' ? 'error' : r.text();
    };
    await open('/a/'); await open('/a/status.html');
    online = false;
    assert.strictEqual(await open('/a/status.html'), '/a/status.html');
    assert.strictEqual(await open('/a/index.html'), '/a/');
    assert.strictEqual(await open('/a/other.html'), 'error');
  });

  await test('Jikan fallback: exact titles only, every item has an id', async () => {
    const shows = { Exact: 'Exact', Saved: 'Saved', Naruto: 'Naruto Shippuden' };
    const ctx = { window: {}, navigator: { onLine: true }, airing: null, localStorage: { setItem() {} }, syncTotals() {},
      nrm: t => String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim(),
      J: async u => {
        const q = u.match(/\?q=([^&]+)/);
        if (q) return { data: [{ mal_id: 5, title: shows[decodeURIComponent(q[1])], broadcast: { time: '23:00' } }] };
        return { data: [{ mal_id: 3, aired: new Date(Date.now() - 15 * 864e5).toISOString() }] };
      } };
    vm.runInNewContext(cut(html, 'window.yAirFB=async', 'return true};') + 'return true};', ctx);
    await ctx.window.yAirFB([{ name: 'Exact' }, { name: 'Saved', siteUrl: 'https://anilist.co/anime/99' }, { name: 'Naruto' }]);
    const ids = Object.fromEntries(ctx.airing.map(x => [x.name, x.mid]));
    assert.strictEqual(ids.Exact, -5);
    assert.strictEqual(ids.Saved, 99);
    assert(!('Naruto' in ids), 'a different show was matched');
  });

  await test('backup: chat and memory merge without wiping or injecting', () => {
    const ctx = { window: {} };
    vm.createContext(ctx);
    vm.runInContext("let hist=[{r:'u',t:'old',ts:5}],mem=[{t:'m1',ts:1}],openIdx=0;const saveH=()=>{},saveMem=()=>{},draw=()=>{};"
      + cut(html, 'const bkChat=', '/* --- AI status --- */') + ';globalThis.get=()=>({hist,mem})', ctx);
    ctx.window.yChatApply({}, true);
    assert.strictEqual(ctx.get().hist.length, 1);
    ctx.window.yChatApply({ chat: [{ r: 'y', t: 'new', ts: 2, html: '<img>' }, { r: 'bad', t: 'x' }], mem: [{ t: 'm1' }, { t: 'm2' }] }, false);
    assert.strictEqual(ctx.get().hist.map(x => x.t).join(), 'new,old');
    assert(!ctx.get().hist[0].html);
    assert.strictEqual(ctx.get().mem.length, 2);
  });

  await test('forced update downloads the hosted build, not a stale config build', async () => {
    const run = async hosted => {
      const got = { ota: null, text: '' };
      const ctx = { B: '48.07', ls: () => null, restart() {}, window: {},
        cmp: (a, b) => Math.sign(parseFloat(a) - parseFloat(b)),
        lockUI: (i, t, text) => { got.text = text; }, peek: async () => hosted, ota: nb => { got.ota = nb; } };
      vm.runInNewContext(cut(html, 'function force(a){', 'function logoCss(l){') + "force({build:'48.03',min:'48.08'})", ctx);
      await new Promise(r => setImmediate(r));
      return got;
    };
    assert.strictEqual((await run('48.10')).ota, '48.10');
    const low = await run('48.07');
    assert.strictEqual(low.ota, null);
    assert(/Could not download/.test(low.text));
  });

  await test('service worker only deletes old Yuki caches', async () => {
    const on = {}, gone = [];
    const ctx = { self: { addEventListener: (n, f) => { on[n] = f; }, clients: { claim() {} } },
      caches: { keys: async () => ['yuki-sw-v1', 'yuki-sw-v3', 'yuki-img-v1', 'other-project', 'yuki-other-app', 'yuki-sw-v1-backup'], delete: async n => gone.push(n) } };
    vm.runInNewContext(read('sw.js'), ctx);
    let wait; on.activate({ waitUntil: p => { wait = p; } }); await wait;
    assert.strictEqual(gone.join(), 'yuki-sw-v1');
  });

  await test('status page writes the sha256 of the hosted build into the config', async () => {
    const page = read('status.html'), body = Buffer.from("<script>window.YUKI_BUILD='9.1'</script>");
    const note = {};
    const ctx = { fetch: async () => ({ ok: true, arrayBuffer: async () => new Uint8Array(body).buffer }),
      hostUrl: () => '', $: () => note, crypto: require('crypto').webcrypto, TextDecoder, Uint8Array, Error, Array, Date };
    vm.runInNewContext(cut(page, 'function seal(c,cb){', 'function oldCfg(cb){'), ctx);
    const c = await new Promise(r => ctx.seal({ app: { build: '9.1' } }, r));
    assert.strictEqual(c.app.sha256, require('crypto').createHash('sha256').update(body).digest('hex'));
    ctx.seal({ app: { build: '9.2' } }, () => assert.fail('wrong build was published'));
    await new Promise(r => setTimeout(r, 20));
    assert(/Not published/.test(note.textContent));
  });

  await test('home screen has an Anime News row that respects the news flag', async () => {
    const h = read('index.html');
    assert(/\$\{nextUpWidget\(\)\}\s*\n\$\{window\.hNews\?window\.hNews\(\):''\}\s*\n\$\{hAir\(\)\}\s*\n\$\{hSeason\(\)\}/.test(h), 'vHome0 must render hNews');
    assert(/window\.hNews=function\(\)\{if\(window\.__yOff&&window\.__yOff\.news\)return''/.test(h), 'news flag must hide the row');
    assert(/id="yHomeNewsRow"/.test(h) && /\.hn-card\[data-ix/.test(h), 'row and image fill must exist');
  });

  process.exit(failed ? 1 : 0);
})();
