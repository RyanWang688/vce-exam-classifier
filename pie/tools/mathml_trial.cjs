const {chromium}=require("playwright");
(async()=>{
 const b=await chromium.launch({channel:"msedge",headless:true});
 try{
 const p=await b.newPage();
 await p.setContent('<math display="block" style="font-size:18pt;font-family:Cambria Math"><msubsup><mo>∫</mo><mn>0</mn><mi>π</mi></msubsup><mfrac><msqrt><mrow><mn>1</mn><mo>+</mo><msup><mi>x</mi><mn>2</mn></msup></mrow></msqrt><mrow><mn>1</mn><mo>+</mo><mfrac><mn>1</mn><mi>x</mi></mfrac></mrow></mfrac><mspace width="4pt"/><mi>d</mi><mi>x</mi></math>');
 const t=Date.now();
 const data=await p.pdf({format:"A4",tagged:true,margin:{top:"20mm"}});
 console.log(b.version(),data.length,Date.now()-t);
 require("fs").writeFileSync(process.argv[2],data,{flag:"wx"});
 } finally {await b.close()}
})();
