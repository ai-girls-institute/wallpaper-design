'use strict';
// Run only the settings and data bridge. No display, images or audio are opened.
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const site = path.join(__dirname, '../wallpaper');
const code = file => fs.readFileSync(path.join(site, file), 'utf8');
const listeners = {};
const calls = [];
const ctx = vm.createContext({
  window: {WALLPAPER_TELEMETRY:{base:'http://127.0.0.1:55555',key:'fixture-only'}},
  document:{addEventListener(name, cb) {listeners[name] = cb}},
  URL, Headers, fetch:(url,opts)=>{calls.push({url,opts});return Promise.resolve({ok:true})}
});
for (const name of ['wallpaper-settings.js','wallpaper-bridge.js']) {
  vm.runInContext(code(name),ctx,{filename:name});
}
const api = ctx.window.wallpaperFetch;
const settings = ctx.window.wallpaperPropertyListener;
(async () => {
  for (const [mode, interval] of [['quiet',1000],['balanced',500],['fast',250]]) {
    settings.applyUserProperties({refreshmode:{value:mode}});
    await api('/api/v1/snapshot',{cache:'no-store'});
    const {url,opts} = calls.at(-1);
    assert.equal(url,'http://127.0.0.1:55555/api/v1/snapshot?intervalMs='+interval);
    assert.equal(opts.headers.get('X-Wallpaper-Read-Key'),'fixture-only');
    assert.equal(opts.credentials,'omit');
    assert.equal(opts.cache,'no-store');
  }
  await api('/api/v1/info');
  assert.equal(calls.at(-1).url,'http://127.0.0.1:55555/api/v1/info');
  await assert.rejects(api('/api/v1/snapshot?intervalMs=1'));
  await assert.rejects(api('/api/v1/config',{method:'POST'}));
  assert.equal(calls.length,4);
  settings.setPaused(true);
  assert.equal(ctx.window.MORNYE_SETTINGS.paused,true);
  settings.setPaused(false);
  assert.equal(ctx.window.MORNYE_SETTINGS.paused,false);
  // Exercise the real hardware poll function, without any presentation code.
  const poll = code('live-data.js').match(/  async function poll\(\)[\s\S]*?\n  }/)[0];
  Object.assign(ctx,{busy:false,connected:false,snapshot:null,connectionMessage:false,lastReply:0,
    setText(node,text){throw Error('Unexpected poll status '+text)},timer:0, clearTimeout(){},setTimeout(){},
    document:{hidden:false},performance:{now:()=>1},AbortSignal,render(){},$:()=>({})});
  vm.runInContext(poll,ctx);
  ctx.window.wallpaperFetch = async (...args) => {
    await api(...args);return {ok:true,json: async()=>({schemaVersion:1})};
  };
  settings.setPaused(true);
  await ctx.poll();
  assert.equal(calls.length,4);
  ctx.document.hidden=true;
  settings.setPaused(false);
  await ctx.poll();
  assert.equal(calls.length,4);
  ctx.document.hidden=false;
  await ctx.poll();
  assert.equal(calls.length,5);
  assert.equal(ctx.connected,true);
  ctx.window.WALLPAPER_TELEMETRY.base='https://example.org/';
  await assert.rejects(api('/api/v1/snapshot'));
  console.log('PASS 250/500/1000 ms, visible/hidden/paused/resume, loopback and read-only route guards');
})().catch(e=>{console.error(e); process.exitCode=1;});
