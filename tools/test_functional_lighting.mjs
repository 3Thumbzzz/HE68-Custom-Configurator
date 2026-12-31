import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {
  buildFunctionalFrame, functionalKeys, interceptEffect, readbackEffect, isFunctionalFrame,
  readbackCustomMap, FUNCTIONAL_MODE, CUSTOM_MODE, NUMBER_ROW, CAPS_KEY, FN_KEY,
} from '../docs/assets/functional-lighting.js';

const lit = frame => frame.filter(c => c.red || c.green || c.blue).map(c => c.ledId);

// Frames: 128 entries, ledId == index, only the expected keys lit.
const idle = buildFunctionalFrame({});
assert.equal(idle.length, 128);
assert.ok(idle.every((c, i) => c.ledId === i));
assert.deepEqual(lit(idle), []);
assert.deepEqual(lit(buildFunctionalFrame({fnHeld: true})), NUMBER_ROW);
assert.deepEqual(lit(buildFunctionalFrame({capsOn: true})), [CAPS_KEY]);
assert.deepEqual(lit(buildFunctionalFrame({fnHeld: true, capsOn: true})), [...NUMBER_ROW, CAPS_KEY].sort((a, b) => a - b));
const red = buildFunctionalFrame({capsOn: true, color: {red: 300, green: -4, blue: 12.6}});
assert.deepEqual(red[CAPS_KEY], {ledId: CAPS_KEY, red: 255, green: 0, blue: 13});

// Key lookup from the real HE68 layout in the bundle.
const bundle = await fs.readFile(new URL('../docs/assets/layout-classic-9X_NWcrt.js', import.meta.url), 'utf8');
const start = bundle.indexOf('Ai={vendorId:3141,productId:65278');
const listAt = bundle.indexOf('keyList:', start);
let depth = 0, end = listAt + 'keyList:'.length;
for (; end < bundle.length; end++) {
  if (bundle[end] === '[') depth++;
  if (bundle[end] === ']' && --depth === 0) break;
}
const keyList = Function(`return ${bundle.slice(listAt + 'keyList:'.length, end + 1)}`)();
const keys = functionalKeys(keyList);
assert.equal(keys.fnKey, FN_KEY);
assert.equal(keys.capsKey, CAPS_KEY);
assert.deepEqual(keys.rowKeys, NUMBER_ROW);
assert.deepEqual(functionalKeys(null), {fnKey: FN_KEY, capsKey: CAPS_KEY, rowKeys: NUMBER_ROW});

// Effect interception: marker mode never reaches the board.
const plain = {mode: 7, red: 1, green: 2, blue: 3, brightness: 4};
assert.deepEqual(interceptEffect(plain), {send: plain, store: plain});
assert.deepEqual(readbackEffect({mode: CUSTOM_MODE}), {mode: CUSTOM_MODE});
const fx = interceptEffect({...plain, mode: FUNCTIONAL_MODE});
assert.equal(fx.send.mode, CUSTOM_MODE);
assert.equal(fx.store.mode, FUNCTIONAL_MODE);
const internal = interceptEffect({...plain, mode: CUSTOM_MODE, __he68Functional: true});
assert.equal(internal.send.mode, CUSTOM_MODE);
assert.equal('__he68Functional' in internal.send, false);
assert.equal(internal.store.mode, FUNCTIONAL_MODE);

// Selecting Functional enabled the driver: the board's custom mode reads back as Functional.
assert.deepEqual(readbackEffect({mode: CUSTOM_MODE}), {mode: FUNCTIONAL_MODE});
assert.deepEqual(readbackEffect({mode: 3}), {mode: 3});
// Any other effect turns it off again.
interceptEffect({...plain, mode: 2});
assert.deepEqual(readbackEffect({mode: CUSTOM_MODE}), {mode: CUSTOM_MODE});
const map = [{ledId: 0}];
assert.equal(readbackCustomMap(map), map);
const frame = buildFunctionalFrame({});
frame.__he68Functional = true;
assert.equal(isFunctionalFrame(frame), true);
assert.equal(isFunctionalFrame(buildFunctionalFrame({})), false);

// Bundle wiring stays in place.
for (const hook of ['interceptEffect(a[0])', 'readbackEffect(l)', 'readbackCustomMap(l)',
  'isFunctionalFrame(s)||', 'registerHidApi(()=>'])
  assert.ok(bundle.includes(hook), 'missing bundle hook ' + hook);
const modes = await fs.readFile(new URL('../docs/assets/lighting-CXSOQ7P7.js', import.meta.url), 'utf8');
assert.ok(modes.includes('text:"Functional",value:200'));

console.log('Functional lighting tests passed.');
