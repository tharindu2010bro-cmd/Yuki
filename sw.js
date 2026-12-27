/* Yuki's Anime Tracker · offline support (v46.29)
   - app page: opens instantly from the saved copy, updates itself in the background (new version shows on the next launch)
   - images / fonts / scripts: saved on first view, served instantly after */
const V='yuki-sw-v3',IMG='yuki-img-v1',MAXIMG=200;
self.addEventListener('install',e=>{e.waitUntil(caches.open(V).then(c=>c.addAll(['./','./index.html'])).then(()=>self.skipWaiting()).catch(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(n=>/^yuki-(sw|img)-v\d+$/.test(n)&&n!==V&&n!==IMG)/* github.io is shared: never touch other projects' caches */.map(n=>caches.delete(n)))).then(()=>self.clients.claim()))});
let trimming=Promise.resolve();
const trim=()=>trimming=trimming.then(async()=>{try{const c=await caches.open(IMG),k=await c.keys();if(k.length>MAXIMG)await Promise.all(k.slice(0,k.length-MAXIMG).map(x=>c.delete(x)))}catch(e){}});
self.addEventListener('fetch',e=>{
  const r=e.request;if(r.method!=='GET')return;
  const u=new URL(r.url);
  if(r.mode==='navigate'||(u.origin===location.origin&&(u.pathname.endsWith('/')||u.pathname.endsWith('.html')))){
    e.respondWith((async()=>{
      /* instant start: show the saved copy now, fetch the newest one in the background for next launch */
      /* each page has its own cache entry; the app root and index.html share one */
      const key=u.origin+u.pathname.replace(/\/$/,'/index.html');
      const c=await caches.open(V),hit=await c.match(key);
      const upd=fetch(u.origin+u.pathname,{cache:'no-cache'}).then(async n=>{if(n&&n.ok&&!n.redirected)await c.put(key,n.clone()).catch(()=>{});return n}).catch(()=>null);
      if(hit){e.waitUntil(upd);return hit}
      return (await upd)||Response.error();
    })());
    return;
  }
  if(r.destination==='image'||r.destination==='font'||r.destination==='style'||(r.destination==='script'&&u.origin!==location.origin)){
    e.respondWith((async()=>{
      const c=await caches.open(IMG),hit=await c.match(r);
      const net=fetch(r).then(x=>{if(x&&(x.ok||x.type==='opaque'))return{x,saved:c.put(r,x.clone()).catch(()=>{}).then(trim)};return{x}}).catch(()=>({x:null}));
      try{e.waitUntil(net.then(n=>n.saved))}catch(_){}
      return hit||(await net).x||Response.error();
    })());
  }
});
