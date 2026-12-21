// Run: node tests/ota.test.js [path/to/index.html]
const fs=require('fs'),crypto=require('crypto'),assert=require('assert');
const file=process.argv[2]||'index.html';
const src=fs.readFileSync(file,'utf8');
const build=(src.match(/YUKI_BUILD='([0-9.]+)'/)||[])[1];
const code=src.slice(src.indexOf('function ota(nb,cb,fail){'),src.indexOf('function lockUI('));
assert(code.length>500,'ota code not found');
const mk=(bytes,extra)=>Buffer.concat([Buffer.from('<html>'),Buffer.alloc(bytes,'x'),Buffer.from(extra||("YUKI_BUILD='"+build+"'")+'</html>')]);
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
function stream(buf,{failAt,chunk=65536,counter}={}){let o=0;return new ReadableStream({pull(c){if(failAt!=null&&o>=failAt){c.error(new Error('net'));return}if(o>=buf.length){c.close();return}const e=Math.min(buf.length,o+chunk);c.enqueue(new Uint8Array(buf.subarray(o,e)));o=e;if(counter)counter.read=o}})}
async function run({page,cfg,cfgFails,failAt,headers,counter,noCrypto}){
  const store={};let out;
  const g={window:{YUKI_OTA:true,crypto:noCrypto?undefined:globalThis.crypto},crypto:noCrypto?undefined:globalThis.crypto,H:'h/',toast(){},
    ls:(k,v)=>{if(v===undefined)return store[k]??null;if(v===null)delete store[k];else store[k]=v},
    fetch:u=>{if(u.includes('yuki-config')){return cfgFails?Promise.reject(new Error('x')):Promise.resolve({ok:true,json:async()=>cfg})}
      return Promise.resolve(new Response(stream(page,{failAt,counter}),{status:200,headers}))}};
  const ota=new Function(...Object.keys(g),'Date','JSON','Promise','TextDecoder','Uint8Array','Array',code+';return ota;')(...Object.values(g),Date,JSON,Promise,TextDecoder,Uint8Array,Array);
  await new Promise(r=>ota(build,()=>{out='stored';r()},()=>{out='rejected';r()}));
  return {out,saved:!!store.yukiOta_v1};
}
const tests=[];const T=(n,f)=>tests.push([n,f]);
const page=mk(250000),H=hash(page),cfg={app:{build,sha256:H}};
T('good page + matching hash is stored',async()=>{const r=await run({page,cfg});assert.deepStrictEqual(r,{out:'stored',saved:true})});
T('checksum mismatch is rejected',async()=>{const r=await run({page,cfg:{app:{build,sha256:'0'.repeat(64)}}});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('hash missing in config is rejected',async()=>{const r=await run({page,cfg:{app:{build}}});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('hash for a different build is rejected',async()=>{const r=await run({page,cfg:{app:{build:'1.0',sha256:H}}});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('config unreachable is rejected',async()=>{const r=await run({page,cfgFails:true});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('no crypto.subtle is rejected',async()=>{const r=await run({page,cfg,noCrypto:true});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('oversize by Content-Length is rejected',async()=>{const r=await run({page,cfg,headers:{'content-length':'9000000'}});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('oversize stream (no Content-Length) stops early',async()=>{const big=mk(12_000_000),counter={read:0};const r=await run({page:big,cfg:{app:{build,sha256:hash(big)}},counter});assert.deepStrictEqual(r,{out:'rejected',saved:false});assert(counter.read<9_500_000,'read '+counter.read)});
T('interrupted download is rejected',async()=>{const r=await run({page,cfg,failAt:100000});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('too-small page is rejected',async()=>{const s=mk(1000);const r=await run({page:s,cfg:{app:{build,sha256:hash(s)}}});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
T('wrong build marker is rejected',async()=>{const s=mk(250000,"YUKI_BUILD='0.0'</html>".replace('</html>','')+'</html>');const r=await run({page:s,cfg:{app:{build,sha256:hash(s)}}});assert.deepStrictEqual(r,{out:'rejected',saved:false})});
(async()=>{let f=0;for(const [n,fn] of tests){try{await fn();console.log('PASS',n)}catch(e){f++;console.log('FAIL',n,'-',e.message)}}console.log(f?f+' FAILED':'all '+tests.length+' passed');process.exit(f?1:0)})();
