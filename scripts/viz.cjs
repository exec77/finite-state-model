const path=require('node:path'),fs=require('node:fs')
const roots=[__dirname,path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node')]
const viz=require(require.resolve('@viz-js/viz',{paths:roots}))
viz.instance().then(v=>process.stdout.write(v.renderString(fs.readFileSync(0,'utf8'),{format:'svg'})))
