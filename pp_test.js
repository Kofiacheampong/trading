const p=require('puppeteer');
(async()=>{ const b=await p.launch({args:['--no-sandbox']}); console.log(await b.version()); const pg=await b.newPage(); await pg.setViewport({width:390,height:800}); await pg.goto('about:blank'); console.log(await pg.evaluate(()=>navigator.userAgent)); await b.close(); })().catch(e=>{console.error('ERR',e.message);process.exit(1)});
