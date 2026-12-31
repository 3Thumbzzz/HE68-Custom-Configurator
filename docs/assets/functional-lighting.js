// "Functional" lighting: keys stay dark, the number row (F1–F12 on the Fn
// layer) lights while Fn is held, and Caps lights while Caps Lock is on.
// The firmware has no Fn-aware effect, so this runs in the app: it puts the
// keyboard in custom per-key mode and rewrites the color map when Fn or Caps
// Lock changes. The UI uses mode 200 as a marker; it is never sent to the board.

export const FUNCTIONAL_MODE = 200;
export const CUSTOM_MODE = 128;
export const FN_KEY = 85;
export const CAPS_KEY = 48;
export const NUMBER_ROW = [17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28];
const NUMBER_ROW_CODES = ['Digit1', 'Digit2', 'Digit3', 'Digit4', 'Digit5', 'Digit6',
  'Digit7', 'Digit8', 'Digit9', 'Digit0', 'Minus', 'Equal'];
const STORE_KEY = 'he68-functional-lighting';
const INTERNAL = '__he68Functional';
const PAUSE_ROUTES = ['/performance', '/key-test', '/settings'];
const PRESS_AT = 25;   // 0.25 mm of travel counts as held
const RELEASE_AT = 10; // below 0.10 mm counts as released
const TICK_MS = 40;

const clamp = v => Math.max(0, Math.min(255, Math.round(Number(v) || 0)));

export function functionalKeys(keyList) {
  const flat = Array.isArray(keyList) ? keyList.flat() : [];
  const byCode = code => flat.find(k => k?.key === code)?.value;
  const row = NUMBER_ROW_CODES.map(byCode);
  return {
    fnKey: flat.find(k => k?.name === 'Fn')?.value ?? FN_KEY,
    capsKey: byCode('CapsLock') ?? CAPS_KEY,
    rowKeys: row.every(Number.isInteger) ? row : NUMBER_ROW,
  };
}

export function buildFunctionalFrame({fnHeld = false, capsOn = false, color, keys} = {}) {
  const {rowKeys = NUMBER_ROW, capsKey = CAPS_KEY} = keys || {};
  const lit = {red: clamp(color?.red ?? 255), green: clamp(color?.green ?? 255), blue: clamp(color?.blue ?? 255)};
  const frame = Array.from({length: 128}, (_, ledId) => ({ledId, red: 0, green: 0, blue: 0}));
  const light = id => { if (id >= 0 && id < 128) Object.assign(frame[id], lit); };
  if (fnHeld) rowKeys.forEach(light);
  if (capsOn) light(capsKey);
  return frame;
}

function loadSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) || '{}');
    return {enabled: !!saved.enabled, effect: saved.effect || null,
      detect: saved.detect === 'poll' ? 'poll' : 'stream',
      userMap: Array.isArray(saved.userMap) && saved.userMap.length === 128 ? saved.userMap : null};
  } catch { return {enabled: false, effect: null, detect: 'stream', userMap: null}; }
}

// ---- driver state (browser only) ----
const settings = typeof localStorage === 'undefined'
  ? {enabled: false, effect: null, detect: 'stream', userMap: null} : loadSettings();
let hidApi = null;          // () => ({sendReport, store, deviceStorage})
let timer = null;
let deviceId = null;        // device the driver has initialised
let connectedAt = 0;
let effectSent = false;
let streamOn = false;
let paused = false;
let busy = false;
let fnHeld = false;
let capsOn = false;
let shown = null;           // last state written to the board, e.g. "1:0"
let restoreTimer = null;    // puts the user's custom map back after leaving the mode
let capsSource = null;      // 'launcher' | 'browser'

const save = () => { try { localStorage.setItem(STORE_KEY, JSON.stringify(settings)); } catch {} };
const log = (...a) => console.info('[functional lighting]', ...a);

export const isFunctionalEnabled = () => settings.enabled;
export const functionalDetectMode = () => settings.detect;
export function setFunctionalDetectMode(mode) {
  settings.detect = mode === 'poll' ? 'poll' : 'stream';
  save();
  if (streamOn) stopStream();
}

export function registerHidApi(getter) {
  hidApi = getter;
  if (settings.enabled) startLoop();
}

function api() {
  try { return hidApi?.() || null; } catch { return null; }
}

function baseEffect() {
  const e = settings.effect || {};
  return {mode: CUSTOM_MODE, red: e.red ?? 255, green: e.green ?? 255, blue: e.blue ?? 255,
    driverSetting: 255, secondaryRed: e.secondaryRed ?? 0, secondaryGreen: e.secondaryGreen ?? 0,
    secondaryBlue: e.secondaryBlue ?? 0, colorMode: 0, brightness: e.brightness ?? 5,
    speed: e.speed ?? 3, direction: 0, effectModeType: 0, checkCodeL: 170, checkCodeH: 85};
}

// Called by the protocol's setLEDEffect for every effect write.
// Returns {send, store}: what to send to the board and what the app remembers.
export function interceptEffect(effect) {
  if (!effect) return {send: effect, store: effect};
  if (effect[INTERNAL]) {
    const {[INTERNAL]: _, ...rest} = effect;
    return {send: {...rest, mode: CUSTOM_MODE}, store: {...rest, mode: FUNCTIONAL_MODE}};
  }
  if (effect.mode === FUNCTIONAL_MODE) {
    enable(effect);
    effectSent = true; // this write switches the board to custom mode
    return {send: {...effect, mode: CUSTOM_MODE}, store: {...effect}};
  }
  if (settings.enabled) disable();
  return {send: effect, store: effect};
}

// Called by the protocol's getLEDEffect: show "Functional" instead of "Custom".
export function readbackEffect(effect) {
  return settings.enabled && effect?.mode === CUSTOM_MODE ? {...effect, mode: FUNCTIONAL_MODE} : effect;
}

// Called by setCustomLEDData: our frames must not replace the user's saved custom map.
// Any other custom-map write (preset, editor, profile) wins over a pending restore.
export function isFunctionalFrame(frame) {
  if (frame?.[INTERNAL]) return true;
  if (restoreTimer) { clearTimeout(restoreTimer); restoreTimer = null; }
  return false;
}

// Called by getCustomLEDData: while active the board holds our frame, so report
// the user's own map to the custom-colour editor and profile saves.
export function readbackCustomMap(map) {
  return settings.enabled && settings.userMap ? structuredClone(settings.userMap) : map;
}

function enable(effect) {
  const changed = !settings.enabled;
  settings.enabled = true;
  settings.effect = {red: effect.red, green: effect.green, blue: effect.blue,
    brightness: effect.brightness, speed: effect.speed,
    secondaryRed: effect.secondaryRed, secondaryGreen: effect.secondaryGreen, secondaryBlue: effect.secondaryBlue};
  save();
  shown = null; // colour may have changed: rewrite the map
  if (changed) {
    const a = api();
    const map = a?.deviceStorage?.()?.customLedData;
    if (Array.isArray(map) && map.length === 128) settings.userMap = structuredClone(map);
    // The board is already connected and initialised: no start-up delay needed.
    deviceId = a?.store?.currentDeviceId || null;
    log('enabled');
  }
  save();
  startLoop();
}

function disable() {
  settings.enabled = false;
  save();
  stopLoop();
  const a = api();
  const id = deviceId;
  if (streamOn && a && id) a.sendReport('stopSimulationTest', id).catch(() => {});
  streamOn = false;
  const map = settings.userMap;
  deviceId = null;
  if (restoreTimer) clearTimeout(restoreTimer);
  restoreTimer = null;
  if (a && id && Array.isArray(map) && map.length === 128)
    restoreTimer = setTimeout(() => {
      restoreTimer = null;
      a.sendReport('setCustomLEDData', id, structuredClone(map)).catch(() => {});
    }, 700);
  log('disabled');
}

function startLoop() {
  if (timer || typeof window === 'undefined') return;
  installCapsFallback();
  timer = window.setInterval(tick, TICK_MS);
}

function stopLoop() {
  if (timer) clearInterval(timer);
  timer = null;
  effectSent = false;
  shown = null;
  fnHeld = false;
}

function routePaused() {
  const where = (location.hash || '') + ' ' + location.pathname;
  return PAUSE_ROUTES.some(r => where.includes(r));
}

function onStreamReport(report) {
  if (report?.keyValue !== currentKeys().fnKey) return;
  const stroke = report.keyStroke ?? 0;
  fnHeld = fnHeld ? stroke > RELEASE_AT : stroke >= PRESS_AT;
}

function currentKeys() {
  return functionalKeys(api()?.store?.currentDevice?.keyboardConfig?.keyList);
}

async function stopStream() {
  const a = api();
  if (streamOn && a && deviceId) await a.sendReport('stopSimulationTest', deviceId).catch(() => {});
  streamOn = false;
}

async function readCaps() {
  if (capsSource !== 'browser') {
    try {
      const r = await fetch('/__he68__/caps', {cache: 'no-store'});
      if (r.ok) { capsOn = !!(await r.json()).caps; capsSource = 'launcher'; return; }
    } catch {}
    capsSource = 'browser';
  }
}

let capsFallbackInstalled = false;
function installCapsFallback() {
  if (capsFallbackInstalled || typeof document === 'undefined') return;
  capsFallbackInstalled = true;
  const read = e => { if (capsSource === 'browser' && e.getModifierState) capsOn = e.getModifierState('CapsLock'); };
  document.addEventListener('keydown', read, true);
  document.addEventListener('keyup', read, true);
}

async function pollFn(a, id) {
  const keys = currentKeys();
  const result = await a.sendReport('getMagneticAxisStatus', id, [keys.fnKey], 0, true);
  const status = Array.isArray(result) ? result.find(r => r.keyValue === keys.fnKey) : null;
  if (!status) return;
  const scale = a.deviceStorage?.()?.deviceInfo?.rtPrecision === 2 ? 10 : 1;
  const stroke = (status.currentStroke ?? 0) / scale;
  fnHeld = fnHeld ? stroke > RELEASE_AT : stroke >= PRESS_AT;
}

async function tick() {
  if (!settings.enabled || busy) return;
  const a = api();
  const id = a?.store?.currentDeviceId || null;
  if (!a || !id || !a.store?.devices?.get?.(id)) { deviceId = null; streamOn = false; return; }
  if (id !== deviceId) {
    // Wait for the app to finish reading the newly connected board first.
    if (connectedAt === 0) { connectedAt = Date.now(); return; }
    if (Date.now() - connectedAt < 1500) return;
    deviceId = id; connectedAt = 0; streamOn = false; shown = null;
  }
  const nowPaused = routePaused();
  if (nowPaused !== paused) {
    paused = nowPaused;
    if (paused) { busy = true; try { await stopStream(); } finally { busy = false; } return; }
    effectSent = false; shown = null; streamOn = false; // other pages may have changed things
  }
  if (paused) return;

  busy = true;
  try {
    if (!effectSent) {
      if (await a.sendReport('setLEDEffect', id, {...baseEffect(), [INTERNAL]: true}) !== true) return;
      effectSent = true;
    }
    if (settings.detect === 'stream' && !streamOn) {
      streamOn = await a.sendReport('startSimulationTest', id, onStreamReport) === true;
      if (!streamOn) log('key travel stream unavailable');
    }
    if (settings.detect === 'poll') await pollFn(a, id);
    await readCaps();
    const state = `${fnHeld ? 1 : 0}:${capsOn ? 1 : 0}`;
    if (state !== shown) {
      const frame = buildFunctionalFrame({fnHeld, capsOn, color: settings.effect, keys: currentKeys()});
      frame[INTERNAL] = true;
      if (await a.sendReport('setCustomLEDData', id, frame) === true) shown = state;
    }
  } catch (error) {
    console.warn('[functional lighting]', error);
  } finally {
    busy = false;
  }
}
