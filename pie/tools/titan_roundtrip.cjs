const { chromium } = require('playwright');
const fs = require('node:fs'), path = require('node:path');
const {execFileSync} = require('node:child_process');
const {createHash} = require('node:crypto');
const apex=process.argv[3]==='apex';
const olympus=apex||process.argv[3]==='olympus';
const architect=olympus||process.argv[3]==='architect';
const pin=apex?'686c526f12c13af8123de0dcdd4771548d603469':architect?'b1e98fe59432bd58dba5eeb45d33742c68f44d91':'8728113afb3d95c6273ef3c46a8380ba3f540e8a';
const read = name => execFileSync('git',['show',pin+':'+name],{maxBuffer:16000000});
const revised=process.argv[3]!=='control';
const allow=olympus?["9a4f249f1f9b8e898bb7f55e4f5d48463682df1dde5a865675eb0441b76478b6","9aaf0b7e07b216b4c01dbd25a954c4430ddf94663b6ed4e40ca5990a3e29bfe9"]:architect?["d5530e4be9cf7721ac117eb05a96531a7609574b0e473b3d1228f54156f419b0","df6c4dfe21f6b71922045e247a796a84da8df0d8bd26471bec0155fc9c00488f"]:revised?["98bab153b2d51da1042ccbbe38f6b14756bfdbdc156abbe56d03d2b8fe1b3ff3","2735e0eb115799019d0b81a94524b54cbf2356a46cf03daee1170e73ba8ecb0d"]:['3477dc69bc0705c9987e6b4e767908d2cef19913e6f7a9ffeb0f9bcb49b3e7c1','f24bb3a564e1d2429acf95ce7aabe38e1cf52fcf66bdff2bd12fe7c2d4afa264'];
const cdn='https://cdn.jsdelivr.net/npm/';
const origin='http://127.0.0.1:8797/';
const assets=new Map([[origin+'index.html',read('index.html')]]);
for (const lib of ['pdfjs-dist@3.11.174/build/pdf.min.js','pdfjs-dist@3.11.174/build/pdf.worker.min.js','katex@0.16.11/dist/katex.min.js','katex@0.16.11/dist/contrib/auto-render.min.js']){
 const [pkg,tail]=lib.split('@'), [version,...file]=tail.split('/');
 const dir=path.dirname(require.resolve(pkg+'/package.json'));
 if (require(path.join(dir,'package.json')).version!==version)throw Error(pkg);
 assets.set(cdn+lib,fs.readFileSync(path.join(dir,...file)));
}
(async()=>{
 const out=process.argv[2];
 fs.mkdirSync(out);
 const b=await chromium.launch({channel:'msedge',headless:true});
 try {
  for (const [j,sha] of allow.entries()){
   const data=fs.readFileSync((olympus?'output/pdf/olympus-press':architect?'output/pdf/architect-release/level':'output/pdf/virtuoso'+(revised?'-press':'-small'))+'/student/exam-'+(j+1)+'.pdf');
   if(createHash('sha256').update(data).digest('hex')!==sha)throw Error('unexpected document');
   const p=await b.newPage({serviceWorkers:'block'});
   const filename='Methods Exam '+(j+1)+'.pdf';
   await p.context().route('**/*',route=>{
    const url=route.request().url();
    if(decodeURIComponent(url)===origin+'tmp-fixtures/corpus/'+filename)return route.fulfill({body:data,contentType:'application/pdf'});
    if(!assets.has(url))return route.abort();
    return route.fulfill({body:assets.get(url),contentType:url.endsWith('.html')?'text/html;charset=utf-8':'application/javascript',headers:{'access-control-allow-origin':'*'}});
   });
   p.on('pageerror',e=>console.error(e.message));
   await p.goto(origin+'index.html');
   await p.addScriptTag({content:read('tools/corpus/corpus-try.js').toString()});
   const result=await p.evaluate(name=>window.__try(name),filename);
   console.log(result);
   if(result.err || !result.n)throw Error('no export');
   const bank=await p.evaluate(()=>({paper:{...state.paper,crop:undefined},questions:state.questions.map(q=>({...q,crop:{regions:q.crop_regions}}))}));
   fs.writeFileSync(path.join(out,sha.slice(0,12)+'.bank.json'),JSON.stringify(bank),{flag:'wx'});
   await p.context().close();
  }
  fs.writeFileSync(path.join(out,'_run.json'),JSON.stringify({served_commit:pin,inputs:allow,run_id:path.basename(out)}),{flag:'wx'});
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
