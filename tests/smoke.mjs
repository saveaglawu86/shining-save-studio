import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const html = readFileSync('index.html', 'utf8');
const js = readFileSync('app.js', 'utf8');
const css = readFileSync('styles.css', 'utf8');
const manifest = JSON.parse(readFileSync('manifest.webmanifest', 'utf8'));

for (const id of ['projects', 'projectDialog', 'studio', 'sceneList', 'captionLines', 'downloadSrt', 'exportJson', 'importFile', 'sourceClaim', 'sourceName', 'sourceUrl', 'sourceStatus', 'addSource', 'sourceList']) {
  assert.match(html, new RegExp('id="' + id + '"'), 'Missing required interface element: ' + id);
}
for (const tab of ['develop', 'script', 'storyboard', 'production', 'captions', 'publish', 'export']) {
  assert.match(html, new RegExp('data-tab="' + tab + '"'), 'Missing production tab: ' + tab);
  assert.match(html, new RegExp('id="tab-' + tab + '"'), 'Missing production panel: ' + tab);
}
assert.match(js, /split\(\/\\r\?\\n\/\)/, 'Subtitle parser must split Windows and Unix line endings');
assert.match(js, /join\('\\n\\n'\)/, 'SRT blocks must be separated by blank lines');
assert.match(js, /renderSources/, 'Evidence register renderer missing');
assert.match(js, /serviceWorker\.register/, 'PWA service worker registration missing');
assert.match(css, /@media\(max-width:650px\)/, 'Mobile layout breakpoint missing');
assert.equal(manifest.display, 'standalone', 'PWA should launch in standalone mode');
console.log('Shining Save Studio smoke checks passed.');
