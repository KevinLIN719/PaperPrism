const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('web/reader.html', 'utf8');
const controls = new Map();
function $(selector) {
  if (!controls.has(selector)) {
    assert(html.includes('id="' + selector.slice(1) + '"'), selector);
    controls.set(selector, {value:'', classList:{add(){},remove(){}}, focus(){this.focused=true;}});
  }
  return controls.get(selector);
}
const requests = [];
const settings = {base:'local', model:'example', vision_model:'vision', zhihu_secret_source:'none'};
const ctx = { $, state:{}, renderPresets(){}, escapeHtml:String,
  async fetch(url, options) {
    assert.equal(url, '/api/settings');
    if (options) {
      const data = JSON.parse(options.body);
      requests.push(data);
      if ('zhihu_access_secret' in data) settings.zhihu_secret_source = data.zhihu_access_secret ? 'settings' : 'none';
    }
    return {ok:true, json:async()=>settings};
  }
};
vm.runInNewContext(html.slice(html.indexOf('function updateZhihuSettings('),html.indexOf('async function testSettings(')),ctx);
(async()=>{
  await ctx.openSettings(true);
  assert($('#zhihu-settings').open && $('#zhihu-secret').focused);
  assert($('#zhihu-remove-row').hidden);
  $('#zhihu-secret').value = ' mock-value ';
  await ctx.saveSettings();
  assert.deepEqual(requests.pop(), {zhihu_access_secret:'mock-value'});
  assert.equal($('#zhihu-secret').value, '');
  assert.equal($('#zhihu-remove-row').hidden, false);
  $('#setmodel').value = 'changed';
  await ctx.saveSettings();
  assert.deepEqual(requests.pop(), {model:'changed'});
  $('#zhihu-remove').checked = true;
  $('#zhihu-remove').onchange();
  assert($('#zhihu-secret').disabled);
  await ctx.saveSettings();
  assert.deepEqual(requests.pop(), {zhihu_access_secret:''});
  $('#provider').value = 'app';
  await ctx.saveSettings();
  assert.deepEqual(requests.pop(), {provider:'app'});
  $('#zhihu-secret').value = 'discard';
  ctx.closeSettings();
  assert.equal($('#zhihu-secret').value, '');
  console.log('PASS Zhihu settings, independent model fields and explicit removal');
})().catch(error=>{console.error(error);process.exitCode=1;});
