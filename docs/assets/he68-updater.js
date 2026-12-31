// Update button for the desktop exe. Talks to the launcher's local endpoints;
// on the hosted site those don't exist, so nothing is shown.
const API = '/__he68__/';
let info = null;
let button = null;
let dot = null;
let busy = false;

async function getJson(path, options) {
  const r = await fetch(API + path, {cache: 'no-store', ...options});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(data.error || `Request failed (${r.status})`);
  return data;
}

const toast = (type, text) => window.$message?.[type]?.(text) ?? alert(text);

function render() {
  if (!button) return;
  dot.style.display = info?.newer ? 'block' : 'none';
  button.title = info?.newer ? `Version ${info.latest} is available` : 'Check for updates';
}

async function check(quiet) {
  try {
    info = await getJson('update/check');
    render();
    return info;
  } catch (error) {
    if (!quiet) toast('error', error.message);
    return null;
  }
}

function confirmDialog(title, content, positiveText) {
  return new Promise(resolve => {
    if (!window.$dialog) return resolve(confirm(`${title}\n\n${content}`));
    window.$dialog.info({title, content, positiveText, negativeText: 'Cancel',
      onPositiveClick: () => resolve(true), onNegativeClick: () => resolve(false),
      onClose: () => resolve(false), onMaskClick: () => resolve(false)});
  });
}

async function onClick() {
  if (busy) return;
  busy = true;
  button.textContent = 'Checking…';
  button.append(dot);
  try {
    const latest = await check(false);
    if (!latest) return;
    if (!latest.newer) {
      toast('success', `You're up to date (version ${latest.current}).`);
      return;
    }
    const notes = latest.notes ? `\n\nWhat's new:\n${latest.notes.slice(0, 600)}` : '';
    const ok = await confirmDialog(`Update to ${latest.latest}?`,
      `You have version ${latest.current}. The app will download the update, close, and reopen.${notes}`,
      'Update & restart');
    if (!ok) return;
    button.textContent = 'Downloading…';
    await getJson('update/apply', {method: 'POST'});
    toast('info', 'Update downloaded. Restarting…');
    button.textContent = 'Restarting…';
  } catch (error) {
    toast('error', error.message);
  } finally {
    busy = false;
    if (button.textContent !== 'Restarting…') { button.textContent = 'Update'; button.append(dot); }
  }
}

function mount(version) {
  button = document.createElement('button');
  button.type = 'button';
  button.textContent = 'Update';
  button.setAttribute('aria-label', `Update (current version ${version})`);
  Object.assign(button.style, {
    position: 'fixed', right: '14px', bottom: '14px', zIndex: '3000', padding: '6px 14px',
    borderRadius: '999px', border: '1px solid #7778', background: 'rgba(30,30,30,.85)',
    color: '#fff', font: '500 13px system-ui, sans-serif', cursor: 'pointer',
  });
  dot = document.createElement('span');
  Object.assign(dot.style, {
    display: 'none', position: 'absolute', top: '-3px', right: '-3px', width: '10px',
    height: '10px', borderRadius: '50%', background: '#f44',
  });
  button.append(dot);
  button.addEventListener('click', onClick);
  document.body.append(button);
  render();
}

(async () => {
  try {
    const r = await fetch(API + 'version', {cache: 'no-store'});
    if (!r.ok) return;
    const {version} = await r.json();
    if (!version) return;
    mount(version);
    check(true);
  } catch {}
})();
