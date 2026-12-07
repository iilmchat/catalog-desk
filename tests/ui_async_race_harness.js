'use strict';
const fs = require('fs');
const vm = require('vm');
const source = fs.readFileSync(process.argv[process.argv.length - 1], 'utf8');

function makeEl(id) {
  const el = {
    id, dataset: {}, style: {}, options: [], value: '', textContent: '', innerHTML: '',
    hidden: false, disabled: false, checked: false, files: [], title: '',
    _listeners: {},
    classList: {
      _set: new Set(),
      add(c) { this._set.add(c); },
      remove(c) { this._set.delete(c); },
      toggle(c, force) {
        if (force === undefined) { this._set.has(c) ? this._set.delete(c) : this._set.add(c); }
        else if (force) { this._set.add(c); } else { this._set.delete(c); }
      },
      contains(c) { return this._set.has(c); },
    },
    addEventListener(type, fn) { (this._listeners[type] ||= []).push(fn); },
    setAttribute() {}, removeAttribute() {},
    querySelector() { return makeEl('child'); },
    querySelectorAll() { return []; },
    closest() { return null; },
  };
  return el;
}
const elements = new Map();
function el(sel) {
  if (!elements.has(sel)) elements.set(sel, makeEl(sel));
  return elements.get(sel);
}
const document = {
  title: '',
  querySelector(sel) { return el(sel); },
  querySelectorAll() { return []; },
  addEventListener() {},
  body: { classList: { add() {}, remove() {}, toggle() {} } },
};

const controller = { manual: false, pending: [] };

function jsonResponse(data) {
  return {
    ok: true,
    headers: { get: () => 'application/json' },
    json: async () => data,
    text: async () => JSON.stringify(data),
  };
}
function autoFetch(url) {
  if (url.includes('/api/health')) {
    return Promise.resolve(jsonResponse({
      ok: true, profile: 'S24', database_file: 's24.sqlite3',
      read_only: false, supports_s24: true,
    }));
  }
  if (url.includes('/api/stores')) {
    return Promise.resolve(jsonResponse([
      { chain: 'dixy', title: 'Дикси', sap_codes: ['77XY'] },
      { chain: 'globus', title: 'Глобус', sap_codes: ['G0'] },
    ]));
  }
  return Promise.resolve(jsonResponse({}));
}
function fakeFetch(url) {
  if (!controller.manual) return autoFetch(url);
  return new Promise((resolve, reject) => {
    controller.pending.push({ url: String(url), resolve, reject, settled: false });
  });
}

const sandbox = {
  document,
  localStorage: { getItem() { return 'dixy'; }, setItem() {} },
  location: { origin: 'http://127.0.0.1:8767' },
  fetch: fakeFetch,
  __ctl: controller,
  setInterval() { return 0; },
  clearInterval() {},
  setTimeout() { return 0; },
  clearTimeout() {},
  setImmediate,
  console,
  URL, URLSearchParams, Intl, JSON, Object, String, Number, Array, Math, Date,
  RegExp, Promise, Error, Set, Map, Boolean, isNaN, parseInt, parseFloat,
  encodeURIComponent, decodeURIComponent,
};

const harness = String.raw`
;globalThis.__done = (async () => {
  const results = {};
  const flush = () => new Promise(resolve => setImmediate(resolve));
  const settle = async () => { for (let i = 0; i < 10; i++) await flush(); };
  const response = data => ({ ok: true, headers: { get: () => 'application/json' }, json: async () => data, text: async () => JSON.stringify(data) });
  const take = part => {
    const call = __ctl.pending.find(c => !c.settled && c.url.includes(part));
    if (!call) throw new Error('No pending call for ' + part + '; pending=' + __ctl.pending.filter(c => !c.settled).map(c => c.url).join(' | '));
    call.settled = true;
    return call;
  };
  const respond = (call, data) => call.resolve(response(data));
  const failCall = (call, message) => call.reject(new Error(message));
  const switchChain = chain => {
    const sel = document.querySelector('#store-chain');
    sel.value = chain;
    const fn = (sel._listeners.change || [])[0];
    if (!fn) throw new Error('store change listener is missing');
    fn();
  };
  const countCalls = part => __ctl.pending.filter(c => c.url.includes(part)).length;
  const statusPayload = (marker) => ({
    main_photos_missing: marker, products_without_details: 0, products_with_empty_details: 0,
    total_products: marker, gallery_images_missing: 0,
  });
  const queuePayload = marker => ({
    total: 1,
    items: [{ name: 'PRODUCT-' + marker, plu: marker, categories: 'gotovaya-eda', current_price: 10, product_url: null, has_partial_details: false }],
  });
  const massPayload = marker => ({
    summary: { total: 1, processed: 1, pending: 0, processed_percent: 100 },
    category_progress: [], categories: ['gotovaya-eda'], total: 1,
    items: [{ sap_code: marker, plu: marker, name: 'MASS-' + marker, category_list: ['gotovaya-eda'], detail_blocks: ['x'], detail_percent: 50, task_status: 'pending', product_url: null, local_image: null, current_price: 10 }],
  });
  const productPayload = marker => ({
    product: {
      sap_code: 'SAP-' + marker, plu: marker, name: 'Product ' + marker, categories: 'gotovaya-eda',
      current_price: 10, regular_price: 12, discount_pct: null, promo_label: null,
      image_url: null, image_file: null, product_url: null, is_favorite: false,
      first_seen_at: null, last_seen_at: null, first_imported_at: null, last_imported_at: null,
    },
    history: [], details: null, quality: {}, images: [],
  });

  await settle();
  results.initialChain = state.chain;
  __ctl.manual = true;
  __ctl.pending.length = 0;

  // 1. Two rapid loadEnrichment calls: late first response must not win.
  state.chain = 'dixy';
  document.querySelector('#enrichment-stats').innerHTML = 'INITIAL-STATS';
  document.querySelector('#detail-queue-body').innerHTML = 'INITIAL-QUEUE';
  const e1 = loadEnrichment(true);
  const e2 = loadEnrichment(true);
  const eStatus1 = take('/api/enrichment/status');
  const eStatus2 = take('/api/enrichment/status');
  respond(eStatus2, statusPayload(2));
  await settle();
  const eQueue2 = take('/api/enrichment/queue');
  respond(eQueue2, queuePayload('B'));
  await settle();
  const enrichDomB = document.querySelector('#detail-queue-body').innerHTML;
  const enrichStatsB = document.querySelector('#enrichment-stats').innerHTML;
  respond(eStatus1, statusPayload(1));
  await settle();
  results.enrichmentRace = {
    hasB: enrichDomB.includes('PRODUCT-B'),
    keptB: document.querySelector('#detail-queue-body').innerHTML === enrichDomB,
    statsKeptB: document.querySelector('#enrichment-stats').innerHTML === enrichStatsB,
    queueCalls: countCalls('/api/enrichment/queue'),
    noStaleSecondRequest: countCalls('/api/enrichment/queue') === 1,
  };
  await Promise.allSettled([e1, e2]);

  // 2. Two rapid loadMassEnrichment calls: second wins, stale rejection is silent.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  document.querySelector('#mass-queue-body').innerHTML = 'INITIAL-MASS';
  document.querySelector('#toast').textContent = '';
  const m1 = loadMassEnrichment(true);
  const m2 = loadMassEnrichment(true);
  const mMass1 = take('/api/enrichment/queue');
  const mMass2 = take('/api/enrichment/queue');
  respond(mMass2, massPayload('B'));
  await settle();
  const massDomB = document.querySelector('#mass-queue-body').innerHTML;
  failCall(mMass1, 'stale mass failure');
  await settle();
  results.massRace = {
    hasB: massDomB.includes('MASS-B'),
    keptB: document.querySelector('#mass-queue-body').innerHTML === massDomB,
    noStaleToast: !document.querySelector('#toast').textContent.includes('stale mass failure'),
  };
  await Promise.allSettled([m1, m2]);

  // 3. Chain switch invalidates an in-flight mass response.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  document.querySelector('#mass-queue-body').innerHTML = 'BEFORE-SWITCH';
  const mOld = loadMassEnrichment(true);
  const mOldCall = take('/api/enrichment/queue');
  switchChain('globus');
  respond(mOldCall, massPayload('OLD'));
  await settle();
  results.chainSwitchMass = {
    chain: state.chain,
    unchanged: document.querySelector('#mass-queue-body').innerHTML === 'BEFORE-SWITCH',
  };
  await Promise.allSettled([mOld]);

  // 4. Two sequential openProduct calls: first response must not overwrite second.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  document.querySelector('#product-detail').innerHTML = 'INITIAL-CARD';
  const pA = openProduct('SAP-A', 'A');
  const productCallA = take('/api/product');
  const pB = openProduct('SAP-B', 'B');
  const productCallB = take('/api/product');
  respond(productCallB, productPayload('B'));
  await settle();
  const cardB = document.querySelector('#product-detail').innerHTML;
  respond(productCallA, productPayload('A'));
  await settle();
  results.productRace = {
    hasB: cardB.includes('Product B'),
    keptB: document.querySelector('#product-detail').innerHTML === cardB,
    notA: !document.querySelector('#product-detail').innerHTML.includes('Product A'),
  };
  await Promise.allSettled([pA, pB]);

  // 5. Closing the modal invalidates an unfinished product request.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  const pC = openProduct('SAP-C', 'C');
  const productCallC = take('/api/product');
  closeProductModal();
  const closedCard = document.querySelector('#product-detail').innerHTML;
  respond(productCallC, productPayload('C'));
  await settle();
  results.modalClose = {
    hidden: document.querySelector('#product-modal').hidden === true,
    unchanged: document.querySelector('#product-detail').innerHTML === closedCard,
    notC: !document.querySelector('#product-detail').innerHTML.includes('Product C'),
  };
  await Promise.allSettled([pC]);

  // 6. loadAutomation: late first response must not overwrite the second.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  document.querySelector('#schedule-info').textContent = 'INITIAL-SCHEDULE';
  const a1 = loadAutomation();
  const aSchedule1 = take('/api/schedule');
  const aErrors1 = take('/api/errors');
  const a2 = loadAutomation();
  const aSchedule2 = take('/api/schedule');
  const aErrors2 = take('/api/errors');
  respond(aSchedule2, { runs: [{ chain: 'B', run_date: '2026-12-07', status: 'ok' }], chains: [] });
  respond(aErrors2, []);
  await settle();
  const scheduleB = document.querySelector('#schedule-info').textContent;
  respond(aSchedule1, { runs: [{ chain: 'A', run_date: '2026-12-01', status: 'old' }], chains: [] });
  respond(aErrors1, []);
  await settle();
  results.automationRace = {
    hasB: scheduleB.includes('B'),
    keptB: document.querySelector('#schedule-info').textContent === scheduleB,
    notA: !document.querySelector('#schedule-info').textContent.includes('A'),
  };
  await Promise.allSettled([a1, a2]);

  // 7. refreshBatchStatus: late first response must not overwrite the second.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  document.querySelector('#batch-status-line').textContent = 'INITIAL-BATCH';
  const b1 = refreshBatchStatus();
  const batchCall1 = take('/api/batch/status');
  const b2 = refreshBatchStatus();
  const batchCall2 = take('/api/batch/status');
  respond(batchCall2, { active: false, processed_count: 2, max_items: 25, started_at: '2026-12-07', remaining_total: 0, total_products: 10 });
  await settle();
  const batchB = document.querySelector('#batch-progress-text').textContent;
  const batchLineB = document.querySelector('#batch-status-line').textContent;
  respond(batchCall1, { active: false, processed_count: 1, max_items: 25, started_at: '2026-12-01', remaining_total: 0, total_products: 10 });
  await settle();
  results.batchRace = {
    hasB: batchB.includes('2 / 25'),
    keptB: document.querySelector('#batch-progress-text').textContent === batchB
      && document.querySelector('#batch-status-line').textContent === batchLineB,
  };
  await Promise.allSettled([b1, b2]);

  // 8. loadCollection: nested enrichment response after switch must not render.
  __ctl.manual = true; __ctl.pending.length = 0;
  state.chain = 'dixy';
  document.querySelector('#enrichment-stats').innerHTML = 'COLLECTION-BASELINE';
  const collection = loadCollection();
  const cCats = take('/api/categories');
  const cExports = take('/api/exports');
  const cPending = take('/api/pending');
  respond(cCats, []);
  respond(cExports, []);
  respond(cPending, []);
  await settle();
  const nestedStatus = take('/api/enrichment/status');
  switchChain('globus');
  respond(nestedStatus, statusPayload(9));
  await settle();
  results.collectionNested = {
    chain: state.chain,
    enrichmentUnchanged: document.querySelector('#enrichment-stats').innerHTML === 'COLLECTION-BASELINE',
    noAutomationCall: countCalls('/api/schedule') === 0,
  };
  await Promise.allSettled([collection]);

  return results;
})();
`;

vm.createContext(sandbox);
const promise = vm.runInContext(source + '\n' + harness, sandbox, { filename: 'app-with-harness.js' });
promise.then(
  (results) => { process.stdout.write(JSON.stringify(results, null, 2)); },
  (error) => { console.error(error && error.stack || error); process.exit(1); },
);
