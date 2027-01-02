"""Tests for the Aogs two-tier WebUI zoom controller, CSS rules, and drag-region sync."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
QUEUE_UI_JS = ROOT / 'deploy' / 'frontend_overlay' / 'queue_ui.js'
QUEUE_UI_CSS = ROOT / 'deploy' / 'frontend_overlay' / 'queue_ui.css'


def _run_zoom_harness(script_body: str, *, embedded: bool = False, initial_zoom: str | None = None, lang: str = 'zh-CN', inner_width: int = 1280) -> dict:
    """Execute real deploy/frontend_overlay/queue_ui.js in a Node VM harness with storage & events."""
    node_exe = shutil.which('node')
    if node_exe is None:
        pytest.skip('node not available')

    options_json = json.dumps({
        'embedded': embedded,
        'initialZoom': initial_zoom,
        'lang': lang,
        'innerWidth': inner_width,
    })

    harness = r"""
const fs = require('fs');
const vm = require('vm');
const OPTS = JSON.parse(process.env.AOGS_ZOOM_OPTS);

class FakeStyle {
  constructor() {
    this._props = {};
    this.fontSize = '';
    this.top = '';
    this.left = '';
  }
  setProperty(k, v) {
    this._props[k] = String(v);
    if (k === 'font-size') this.fontSize = String(v);
  }
  removeProperty(k) {
    delete this._props[k];
    if (k === 'font-size') this.fontSize = '';
  }
  getPropertyValue(k) {
    return this._props[k] || '';
  }
}

class FakeNode {
  constructor(tag, text = '') {
    this.nodeType = tag === '#text' ? 3 : 1;
    this.tagName = String(tag).toUpperCase();
    this.className = '';
    this.dataset = {};
    this.attributes = {};
    this.style = new FakeStyle();
    this.children = [];
    this.parentElement = null;
    this.listeners = {};
    this.disabled = false;
    this.title = '';
    this.type = '';
    this.value = '';
    this.checked = false;
    this._text = String(text);
  }
  get classList() {
    const self = this;
    const list = () => self.className.split(/\s+/).filter(Boolean);
    return {
      add(...cls) {
        const s = new Set(list());
        cls.forEach((c) => s.add(c));
        self.className = Array.from(s).join(' ');
      },
      remove(...cls) {
        const s = new Set(list());
        cls.forEach((c) => s.delete(c));
        self.className = Array.from(s).join(' ');
      },
      contains(c) {
        return list().includes(c);
      },
      toggle(c, force) {
        const has = list().includes(c);
        const want = force === undefined ? !has : !!force;
        if (want) this.add(c);
        else this.remove(c);
      },
    };
  }
  get textContent() {
    if (this.nodeType === 3) return this._text;
    if (!this.children.length) return this._text;
    return this.children.map((c) => c.textContent).join('');
  }
  set textContent(v) {
    this.children = [];
    this._text = v === null || v === undefined ? '' : String(v);
  }
  set innerHTML(v) {
    this.children = [];
    this._text = v ? String(v) : '';
  }
  get firstChild() {
    return this.children[0] || null;
  }
  get nextSibling() {
    if (!this.parentElement) return null;
    const idx = this.parentElement.children.indexOf(this);
    return idx >= 0 ? (this.parentElement.children[idx + 1] || null) : null;
  }
  get nextElementSibling() {
    return this.nextSibling;
  }
  appendChild(child) {
    if (child.tagName === '#FRAGMENT') {
      const items = child.children.slice();
      child.children = [];
      items.forEach((c) => this.appendChild(c));
      return child;
    }
    if (child.parentElement) {
      const idx = child.parentElement.children.indexOf(child);
      if (idx >= 0) child.parentElement.children.splice(idx, 1);
    }
    child.parentElement = this;
    this.children.push(child);
    return child;
  }
  insertBefore(child, ref) {
    if (!ref) return this.appendChild(child);
    const idx = this.children.indexOf(ref);
    if (idx < 0) return this.appendChild(child);
    if (child.parentElement) {
      const oldIdx = child.parentElement.children.indexOf(child);
      if (oldIdx >= 0) child.parentElement.children.splice(oldIdx, 1);
    }
    child.parentElement = this;
    this.children.splice(idx, 0, child);
    return child;
  }
  remove() {
    if (!this.parentElement) return;
    const idx = this.parentElement.children.indexOf(this);
    if (idx >= 0) this.parentElement.children.splice(idx, 1);
    this.parentElement = null;
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      this.dataset[camel] = String(v);
    }
  }
  getAttribute(k) {
    if (k in this.attributes) return this.attributes[k];
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      if (camel in this.dataset) return this.dataset[camel];
    }
    return null;
  }
  addEventListener(type, fn) {
    if (!this.listeners[type]) this.listeners[type] = [];
    this.listeners[type].push(fn);
  }
  click() {
    if (this.disabled) return;
    const ev = { target: this, stopPropagation() {}, preventDefault() {} };
    (this.listeners.click || []).forEach((fn) => fn(ev));
  }
  _matchesSimple(sel) {
    const s = sel.trim();
    if (!s) return false;
    let rest = s;
    const tagMatch = rest.match(/^([a-zA-Z0-9_-]+)/);
    if (tagMatch) {
      if (this.tagName !== tagMatch[1].toUpperCase()) return false;
      rest = rest.slice(tagMatch[0].length);
    }
    const attrRe = /\[([^\]=]+)(?:="([^"]*)")?\]/g;
    let m;
    while ((m = attrRe.exec(rest)) !== null) {
      const val = this.getAttribute(m[1]);
      if (m[2] === undefined) {
        if (val === null) return false;
      } else if (val !== m[2]) {
        return false;
      }
    }
    rest = rest.replace(attrRe, '');
    const clsMatches = rest.match(/\.[a-zA-Z0-9_-]+/g) || [];
    for (const c of clsMatches) {
      if (!this.classList.contains(c.slice(1))) return false;
    }
    return true;
  }
  querySelectorAll(selector) {
    const selectors = selector.split(',').map((s) => s.trim()).filter(Boolean);
    const out = [];
    const seen = new Set();
    const walk = (node, directOnly, parts, idx) => {
      const list = directOnly ? node.children : [];
      if (!directOnly) {
        const stack = node.children.slice();
        while (stack.length) {
          const cur = stack.shift();
          list.push(cur);
          stack.push(...cur.children);
        }
      }
      for (const child of list) {
        if (child.nodeType !== 1) continue;
        if (child._matchesSimple(parts[idx].sel)) {
          if (idx === parts.length - 1) {
            if (!seen.has(child)) {
              seen.add(child);
              out.push(child);
            }
          } else {
            walk(child, parts[idx + 1].direct, parts, idx + 1);
          }
        }
      }
    };
    for (const sel of selectors) {
      const raw = sel.replace(/^:scope\s*>\s*/, '> ').trim();
      const tokens = [];
      let direct = false;
      const parts = raw.match(/(?:[^\s"\[]+|\[[^\]]*\]|"[^"]*")+/g) || [];
      for (const part of parts) {
        if (part === '>') {
          direct = true;
        } else {
          tokens.push({ sel: part, direct });
          direct = false;
        }
      }
      if (tokens.length) walk(this, tokens[0].direct, tokens, 0);
    }
    return out;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  closest(selector) {
    let cur = this;
    while (cur) {
      if (selector.split(',').some((s) => cur._matchesSimple(s.trim()))) return cur;
      cur = cur.parentElement;
    }
    return null;
  }
}

const storageMap = {};
if (OPTS.initialZoom !== null && OPTS.initialZoom !== undefined) {
  storageMap['aogs-ui-zoom'] = String(OPTS.initialZoom);
}
const localStorageObj = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(storageMap, k) ? storageMap[k] : null; },
  setItem(k, v) { storageMap[k] = String(v); },
  removeItem(k) { delete storageMap[k]; },
  clear() { Object.keys(storageMap).forEach((k) => delete storageMap[k]); },
};

const root = new FakeNode('html');
root.lang = OPTS.lang;
const body = new FakeNode('body');
root.appendChild(body);

const headerEl = new FakeNode('header');
headerEl.className = 'app-header';
headerEl.getBoundingClientRect = () => ({ left: 0, right: OPTS.innerWidth, width: OPTS.innerWidth, height: 48, top: 0, bottom: 48 });
body.appendChild(headerEl);

const headerActions = new FakeNode('div');
headerActions.setAttribute('data-slot', 'header-actions');
const headerInner = new FakeNode('div');
headerActions.appendChild(headerInner);
body.appendChild(headerActions);

const docListeners = {};
const winListeners = {};
const postedMessages = [];

const documentObj = {
  documentElement: root,
  body,
  hidden: false,
  createElement: (tag) => new FakeNode(tag),
  createTextNode: (t) => new FakeNode('#text', t),
  createDocumentFragment: () => new FakeNode('#FRAGMENT'),
  querySelector: (s) => root.querySelector(s),
  querySelectorAll: (s) => root.querySelectorAll(s),
  addEventListener(type, fn, opts) {
    if (!docListeners[type]) docListeners[type] = [];
    docListeners[type].push({ fn, opts });
  },
  dispatch(type, ev) {
    (docListeners[type] || []).forEach(({ fn }) => fn(ev));
  },
};

let hookedApi = null;
const windowObj = {
  location: { pathname: '/', search: OPTS.embedded ? '?embedded=electron&controlsWidth=168' : '' },
  innerWidth: OPTS.innerWidth,
  innerHeight: 660,
  addEventListener(type, fn, opts) {
    if (!winListeners[type]) winListeners[type] = [];
    winListeners[type].push({ fn, opts });
  },
  dispatch(type, ev) {
    (winListeners[type] || []).forEach(({ fn }) => fn(ev));
  },
  open() {},
  __AOGS_UI_TEST_HOOK__(api) {
    hookedApi = api;
  },
};
if (OPTS.embedded) {
  windowObj.parent = {
    postMessage(msg, target) {
      postedMessages.push({ msg, target });
    },
  };
} else {
  windowObj.parent = windowObj;
}

const sandbox = {
  window: windowObj,
  document: documentObj,
  localStorage: localStorageObj,
  URLSearchParams,
  navigator: { language: OPTS.lang, clipboard: null },
  MutationObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame: (fn) => fn(),
  setTimeout: () => 0,
  clearTimeout() {},
  setInterval: () => 0,
  clearInterval() {},
  fetch: async () => ({ ok: true, status: 200, json: async () => ({ ok: true }) }),
  Date,
  Math,
  JSON,
  Number,
  String,
  Array,
  Object,
  Set,
  Map,
  Boolean,
  Promise,
  Error,
  encodeURIComponent,
  decodeURIComponent,
  parseInt,
  console,
};
vm.createContext(sandbox);
const code = fs.readFileSync(process.env.AOGS_QUEUE_UI_JS, 'utf8');
vm.runInContext(code, sandbox);

(async () => {
  const result = {};
  const api = hookedApi;
""" + script_body + r"""
  process.stdout.write(JSON.stringify(result));
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
"""
    env = dict(os.environ, AOGS_QUEUE_UI_JS=str(QUEUE_UI_JS), AOGS_ZOOM_OPTS=options_json)
    proc = subprocess.run(
        [node_exe, '-'],
        input=harness,
        capture_output=True,
        text=True,
        encoding='utf-8',
        env=env,
        check=False,
    )
    assert proc.returncode == 0, f'Node zoom harness failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}'
    return json.loads(proc.stdout)


def test_queue_ui_js_syntax_and_css_contracts():
    node_exe = shutil.which('node')
    if node_exe is None:
        pytest.skip('node not available')

    chk = subprocess.run([node_exe, '--check', str(QUEUE_UI_JS)], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stderr

    css = QUEUE_UI_CSS.read_text(encoding='utf-8')
    zoom_section = css[css.index('.aogs-header-zoom-btn'):]
    # Chromium 108 compatibility: new zoom rules must not rely on color-mix()
    assert 'color-mix(' not in zoom_section
    for marker in (
        '.aogs-header-zoom-btn',
        '.aogs-zoom-popover',
        'html[data-aogs-zoom-mode="css"][data-aogs-embedded="1"] header.app-header',
        'html[data-aogs-zoom-mode="css"] .app-content .text-3xl',
        'html[data-aogs-zoom-mode="css"] [data-group-key] [data-slot="card-title"]',
        'html[data-aogs-zoom-mode="css"] [data-group-key] [data-slot="card-description"]',
        'html[data-aogs-zoom-mode="css"] .aogs-tiles button',
        'html[data-aogs-zoom-mode="css"] .aogs-stats dt',
        'html[data-aogs-zoom-mode="css"] .aogs-stats dd',
        'html[data-aogs-zoom-mode="css"] .aogs-panel-title',
        'html[data-aogs-zoom-mode="css"] .aogs-log-empty',
    ):
        assert marker in css, f'Missing CSS rule: {marker}'


def test_zoom_default_clamp_round_persistence_and_tier2_css():
    res = _run_zoom_harness(r"""
  const root = documentObj.documentElement;
  result.initialZoom = api.getUiZoom();
  result.initialMode = root.getAttribute('data-aogs-zoom-mode');
  result.initialFontSize = root.style.fontSize;
  result.initialBtn = documentObj.querySelector('.aogs-header-zoom-btn').textContent;
  result.initialScaled = documentObj.querySelector('.aogs-header-zoom-btn').dataset.scaled;

  // Clamp & 0.05 rounding
  result.lowClamp = api.setUiZoom(0.5);
  result.lowStorage = storageMap['aogs-ui-zoom'];
  result.lowFontSize = root.style.fontSize;
  result.lowScaleVar = root.style.getPropertyValue('--aogs-ui-scale');
  result.lowMode = root.getAttribute('data-aogs-zoom-mode');

  result.highClamp = api.setUiZoom(2.0);
  result.highFontSize = root.style.fontSize;

  result.roundedUp = api.setUiZoom(1.13);
  result.roundedDown = api.setUiZoom(1.12);
  result.invalidFallback = api.setUiZoom(NaN);
  result.resetFontSize = root.style.fontSize;
  result.resetMode = root.getAttribute('data-aogs-zoom-mode');
  result.resetStorageHasKey = Object.prototype.hasOwnProperty.call(storageMap, 'aogs-ui-zoom');

  result.stepUp = api.stepUiZoom(0.05);
  result.stepBtn = documentObj.querySelector('.aogs-header-zoom-btn').textContent;
  result.stepScaled = documentObj.querySelector('.aogs-header-zoom-btn').dataset.scaled;
""")
    assert res['initialZoom'] == 1.0
    assert res['initialMode'] == 'none'
    assert res['initialFontSize'] == ''
    assert res['initialBtn'] == '100%'
    assert res['initialScaled'] == '0'

    assert res['lowClamp'] == 0.75
    assert res['lowStorage'] == '0.75'
    assert res['lowFontSize'] == '12px'
    assert res['lowScaleVar'] == '0.75'
    assert res['lowMode'] == 'css'

    assert res['highClamp'] == 1.5
    assert res['highFontSize'] == '24px'

    assert res['roundedUp'] == 1.15
    assert res['roundedDown'] == 1.1
    assert res['invalidFallback'] == 1.0
    assert res['resetFontSize'] == ''
    assert res['resetMode'] == 'none'
    assert res['resetStorageHasKey'] is False

    assert res['stepUp'] == 1.05
    assert res['stepBtn'] == '105%'
    assert res['stepScaled'] == '1'


def test_tier1_native_handshake_restores_saved_zoom_without_double_scaling():
    res = _run_zoom_harness(r"""
  const root = documentObj.documentElement;
  result.preHandshake = {
    zoom: api.getUiZoom(),
    native: api.isNativeZoomSupported(),
    mode: root.getAttribute('data-aogs-zoom-mode'),
    embeddedAttr: root.getAttribute('data-aogs-embedded'),
    fontSize: root.style.fontSize,
    probed: postedMessages.some((m) => m.msg && m.msg.type === 'alasio:zoom-probe'),
  };

  // Frame message before native handshake should re-probe
  const probeCountBeforeFrame = postedMessages.filter((m) => m.msg && m.msg.type === 'alasio:zoom-probe').length;
  windowObj.dispatch('message', { data: { type: 'alasio:frame', controls: { width: 168 } } });
  const probeCountAfterFrame = postedMessages.filter((m) => m.msg && m.msg.type === 'alasio:zoom-probe').length;
  result.reprobedOnFrame = probeCountAfterFrame > probeCountBeforeFrame;

  // Handshake from Electron at 1.0 -> must clear CSS fontSize and push saved 1.25 back
  api.openZoomPopover();
  windowObj.dispatch('message', { data: { type: 'alasio:zoom-state', supported: true, factor: 1.0 } });
  result.afterHandshake = {
    native: api.isNativeZoomSupported(),
    mode: root.getAttribute('data-aogs-zoom-mode'),
    fontSize: root.style.fontSize,
    scaleVar: root.style.getPropertyValue('--aogs-ui-scale'),
    zoom: api.getUiZoom(),
    zoomPosts: postedMessages.filter((m) => m.msg && m.msg.type === 'alasio:zoom').map((m) => m.msg.factor),
    hintText: documentObj.querySelector('.aogs-zoom-hint').textContent,
  };

  // Subsequent Electron zoom-state update (e.g. Ctrl+Minus) updates pill, popover, and storage
  windowObj.dispatch('message', { data: { type: 'alasio:zoom-state', supported: true, factor: 1.15 } });
  result.afterExternalUpdate = {
    zoom: api.getUiZoom(),
    storage: storageMap['aogs-ui-zoom'],
    btnText: documentObj.querySelector('.aogs-header-zoom-btn').textContent,
    popVal: documentObj.querySelector('.aogs-zoom-value').textContent,
    fontSize: root.style.fontSize,
    mode: root.getAttribute('data-aogs-zoom-mode'),
  };

  // Calling setUiZoom in native mode posts alasio:zoom and never re-applies CSS fontSize
  api.setUiZoom(0.9);
  result.afterSetUiZoom = {
    zoom: api.getUiZoom(),
    storage: storageMap['aogs-ui-zoom'],
    fontSize: root.style.fontSize,
    mode: root.getAttribute('data-aogs-zoom-mode'),
    lastZoomPost: postedMessages.filter((m) => m.msg && m.msg.type === 'alasio:zoom').slice(-1)[0].msg,
  };
""", embedded=True, initial_zoom='1.25', lang='zh-CN')

    assert res['preHandshake'] == {
        'zoom': 1.25,
        'native': False,
        'mode': 'css',
        'embeddedAttr': '1',
        'fontSize': '20px',
        'probed': True,
    }
    assert res['reprobedOnFrame'] is True

    assert res['afterHandshake']['native'] is True
    assert res['afterHandshake']['mode'] == 'native'
    assert res['afterHandshake']['fontSize'] == ''
    assert res['afterHandshake']['scaleVar'] == ''
    assert res['afterHandshake']['zoom'] == 1.25
    assert res['afterHandshake']['zoomPosts'] == [1.25]
    assert 'Ctrl + + - 0' in res['afterHandshake']['hintText']

    assert res['afterExternalUpdate'] == {
        'zoom': 1.15,
        'storage': '1.15',
        'btnText': '115%',
        'popVal': '115%',
        'fontSize': '',
        'mode': 'native',
    }

    assert res['afterSetUiZoom'] == {
        'zoom': 0.9,
        'storage': '0.9',
        'fontSize': '',
        'mode': 'native',
        'lastZoomPost': {'type': 'alasio:zoom', 'factor': 0.9},
    }


def test_popover_interactions_escape_and_drag_region_integration():
    res = _run_zoom_harness(r"""
  // Add a scaled md sidebar (768 <= vw < 1280)
  const sidebar = documentObj.createElement('aside');
  sidebar.setAttribute('aria-label', 'Configuration sidebar');
  sidebar.getBoundingClientRect = () => ({ left: 0, right: 99.4, width: 99.4, height: 660, top: 0, bottom: 660 });
  documentObj.body.appendChild(sidebar);

  // Check drag region includes zoom button and uses sidebar right in md viewport
  result.regionBeforeOpen = api.computeDesktopDragRegion();

  // Open popover via header zoom button click (simulate button centered in 48px header: bottom=38)
  const zoomBtn = documentObj.querySelector('.aogs-header-zoom-btn');
  zoomBtn.getBoundingClientRect = () => ({ left: 660, right: 716, width: 56, height: 28, top: 10, bottom: 38 });
  zoomBtn.click();
  const pop = documentObj.querySelector('.aogs-zoom-popover');
  result.popoverMounted = !!pop;
  result.popoverTop = pop.style.top;
  result.regionWhileOpen = api.computeDesktopDragRegion();
  result.resetDisabledAt100 = pop.querySelector('.aogs-zoom-reset-btn').disabled;
  result.presetTexts = pop.querySelectorAll('.aogs-zoom-preset-btn').map((b) => b.textContent);
  result.activePresetAt100 = pop.querySelector('.aogs-zoom-preset-btn.active').textContent;

  // Click 125% preset
  const preset125 = pop.querySelectorAll('.aogs-zoom-preset-btn').find((b) => b.textContent === '125%');
  preset125.click();
  result.afterPresetZoom = api.getUiZoom();
  result.afterPresetResetDisabled = documentObj.querySelector('.aogs-zoom-reset-btn').disabled;

  // At min/max bounds, minus/plus buttons disable properly
  api.setUiZoom(0.75);
  result.outDisabledAtMin = documentObj.querySelector('.aogs-zoom-step-btn[data-action="out"]').disabled;
  api.setUiZoom(1.5);
  result.inDisabledAtMax = documentObj.querySelector('.aogs-zoom-step-btn[data-action="in"]').disabled;

  // Escape closes popover and keeps drag region intact
  documentObj.dispatch('keydown', { key: 'Escape' });
  result.popoverAfterEsc = !!documentObj.querySelector('.aogs-zoom-popover');
  result.regionAfterEsc = api.computeDesktopDragRegion();

  // Outside click also closes popover
  api.toggleZoomPopover(true);
  result.popoverReopened = !!documentObj.querySelector('.aogs-zoom-popover');
  documentObj.dispatch('click', { target: documentObj.body });
  result.popoverAfterOutsideClick = !!documentObj.querySelector('.aogs-zoom-popover');
""", embedded=True, inner_width=960)

    assert res['regionBeforeOpen']['left'] == 100
    assert res['regionBeforeOpen']['height'] == 48
    # Fallback width includes serial (100) + remote (100) + zoom (60) + 76 + 168 + 8 = 512
    assert res['regionBeforeOpen']['right'] == 512

    assert res['popoverMounted'] is True
    assert int(res['popoverTop'].rstrip('px')) >= 52
    assert res['regionWhileOpen'] is not None
    assert res['regionWhileOpen']['left'] == 100
    assert res['regionWhileOpen']['height'] == 48
    assert res['resetDisabledAt100'] is True
    assert res['presetTexts'] == ['80%', '90%', '100%', '110%', '125%', '150%']
    assert res['activePresetAt100'] == '100%'

    assert res['afterPresetZoom'] == 1.25
    assert res['afterPresetResetDisabled'] is False
    assert res['outDisabledAtMin'] is True
    assert res['inDisabledAtMax'] is True

    assert res['popoverAfterEsc'] is False
    assert res['regionAfterEsc'] is not None
    assert res['popoverReopened'] is True
    assert res['popoverAfterOutsideClick'] is False


def test_ctrl_wheel_embedded_only():
    embedded_res = _run_zoom_harness(r"""
  result.hasWheelListener = (winListeners.wheel || []).length > 0;
  result.wheelPassive = winListeners.wheel && winListeners.wheel[0].opts && winListeners.wheel[0].opts.passive;

  // Plain wheel (no ctrlKey) does not zoom
  let preventedPlain = false;
  windowObj.dispatch('wheel', { ctrlKey: false, metaKey: false, altKey: false, deltaY: -100, preventDefault() { preventedPlain = true; } });
  result.afterPlainWheel = { zoom: api.getUiZoom(), prevented: preventedPlain };

  // Ctrl + Wheel up zooms in by +0.05
  let preventedUp = false;
  windowObj.dispatch('wheel', { ctrlKey: true, metaKey: false, altKey: false, deltaY: -100, preventDefault() { preventedUp = true; } });
  result.afterCtrlWheelUp = { zoom: api.getUiZoom(), prevented: preventedUp };

  // Ctrl + Wheel down zooms out by -0.05
  let preventedDown = false;
  windowObj.dispatch('wheel', { ctrlKey: true, metaKey: false, altKey: false, deltaY: 100, preventDefault() { preventedDown = true; } });
  result.afterCtrlWheelDown = { zoom: api.getUiZoom(), prevented: preventedDown };

  // Ctrl + Alt + Wheel is ignored
  let preventedAlt = false;
  windowObj.dispatch('wheel', { ctrlKey: true, metaKey: false, altKey: true, deltaY: -100, preventDefault() { preventedAlt = true; } });
  result.afterCtrlAltWheel = { zoom: api.getUiZoom(), prevented: preventedAlt };
""", embedded=True)

    assert embedded_res['hasWheelListener'] is True
    assert embedded_res['wheelPassive'] is False
    assert embedded_res['afterPlainWheel'] == {'zoom': 1.0, 'prevented': False}
    assert embedded_res['afterCtrlWheelUp'] == {'zoom': 1.05, 'prevented': True}
    assert embedded_res['afterCtrlWheelDown'] == {'zoom': 1.0, 'prevented': True}
    assert embedded_res['afterCtrlAltWheel'] == {'zoom': 1.0, 'prevented': False}

    browser_res = _run_zoom_harness(r"""
  result.hasWheelListener = (winListeners.wheel || []).length > 0;
  let prevented = false;
  windowObj.dispatch('wheel', { ctrlKey: true, metaKey: false, altKey: false, deltaY: -100, preventDefault() { prevented = true; } });
  result.afterWheel = { zoom: api.getUiZoom(), prevented };
""", embedded=False)

    assert browser_res['hasWheelListener'] is False
    assert browser_res['afterWheel'] == {'zoom': 1.0, 'prevented': False}


def test_zoom_i18n_zh_and_en_labels():
    zh_browser = _run_zoom_harness(r"""
  api.openZoomPopover();
  result.tooltip = documentObj.querySelector('.aogs-header-zoom-btn').title;
  result.title = documentObj.querySelector('.aogs-zoom-pop-title').textContent;
  result.reset = documentObj.querySelector('.aogs-zoom-reset-btn').textContent;
  result.hint = documentObj.querySelector('.aogs-zoom-hint').textContent;
""", embedded=False, lang='zh-CN')

    assert zh_browser == {
        'tooltip': '界面缩放（点击调整）',
        'title': '界面缩放',
        'reset': '重置',
        'hint': '点击加减或预设调整',
    }

    zh_embedded = _run_zoom_harness(r"""
  api.openZoomPopover();
  result.hintCss = documentObj.querySelector('.aogs-zoom-hint').textContent;
  windowObj.dispatch('message', { data: { type: 'alasio:zoom-state', supported: true, factor: 1.0 } });
  result.hintNative = documentObj.querySelector('.aogs-zoom-hint').textContent;
""", embedded=True, lang='zh-CN')

    assert zh_embedded['hintCss'] == '支持 Ctrl + 滚轮'
    assert zh_embedded['hintNative'] == '支持 Ctrl + 滚轮 / Ctrl + + - 0'

    en_embedded = _run_zoom_harness(r"""
  api.openZoomPopover();
  result.tooltip = documentObj.querySelector('.aogs-header-zoom-btn').title;
  result.title = documentObj.querySelector('.aogs-zoom-pop-title').textContent;
  result.reset = documentObj.querySelector('.aogs-zoom-reset-btn').textContent;
  result.hintCss = documentObj.querySelector('.aogs-zoom-hint').textContent;
  windowObj.dispatch('message', { data: { type: 'alasio:zoom-state', supported: true, factor: 1.0 } });
  result.hintNative = documentObj.querySelector('.aogs-zoom-hint').textContent;
""", embedded=True, lang='en-US')

    assert en_embedded == {
        'tooltip': 'UI Zoom (click to adjust)',
        'title': 'UI Zoom',
        'reset': 'Reset',
        'hintCss': 'Supports Ctrl + Wheel',
        'hintNative': 'Supports Ctrl + Wheel / Ctrl + + - 0',
    }
