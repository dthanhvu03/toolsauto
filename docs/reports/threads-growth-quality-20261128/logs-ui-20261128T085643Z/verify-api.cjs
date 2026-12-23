const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const root = process.cwd();
const esbuild = require(path.join(root, 'frontend/node_modules/esbuild'));
const bundle = esbuild.buildSync({
  entryPoints: [path.join(root, 'frontend/src/features/logs/api/logsApi.ts')],
  bundle: true, platform: 'node', format: 'cjs', write: false,
  tsconfig: path.join(root, 'frontend/tsconfig.json'),
});
const loaded = new Module(path.join(__dirname, 'compiled-api.cjs'), module);
loaded.filename = path.join(__dirname, 'compiled-api.cjs');
loaded._compile(bundle.outputFiles[0].text, loaded.filename);
const { parseProcessLog, fetchProcessLogs } = loaded.exports;
let passed = 0;
let realNetwork = 0;
global.fetch = async () => { realNetwork++; throw Error('Unmocked network prohibited'); };
const test = async (name, fn) => { await fn(); passed++; console.log('PASS ' + name); };
const response = (body, options = {}) => new Response(body, { headers: { 'content-type': 'text/plain' }, ...options });

(async () => {
  await test('bracketed severity and neutral keyword text', () => {
    const rows = parseProcessLog('Threads_Growth', 'out', '[INFO] threads_growth: No errors today\n[WARNING] app.module: timeout detail\n[ERROR] app.module: launch_persistent failed\n[DEBUG] app.module: details');
    assert.deepEqual(rows.map(r => r.level), ['INFO', 'WARNING', 'ERROR', 'DEBUG']);
    assert.equal(rows[1].technical, false);
    assert.equal(rows[2].technical, false);
    assert.equal(rows[3].technical, true);
  });
  await test('bare Uvicorn levels remain separate and visible in stderr', () => {
    const rows = parseProcessLog('Web_Dashboard', 'error', 'INFO: startup\nERROR: bind failed\nWARNING: configuration issue');
    assert.deepEqual(rows.map(r => r.level), ['INFO', 'ERROR', 'WARNING']);
    assert.ok(rows.every(r => !r.technical));
  });
  await test('quoted severity is not an actual severity', () => {
    const rows = parseProcessLog('Threads_Growth', 'out', '[INFO] app.module: text includes [ERROR]\ntext includes [ERROR]');
    assert.deepEqual(rows.map(r => r.level), ['INFO', 'UNKNOWN']);
  });
  await test('typed exceptions without a level remain visible', () => {
    const rows = parseProcessLog('Web_Dashboard', 'error', 'HTTPException: denied\nReadTimeout: provider\nValueError: bad input');
    assert.deepEqual(rows.map(r => r.level), ['ERROR', 'ERROR', 'ERROR']);
  });
  await test('source identity and no fabricated timestamp', () => {
    const row = parseProcessLog('Threads_Growth', 'out', '[INFO] threads_growth: Threads — @us28qt: đang tìm bài.')[0];
    assert.equal(row.process, 'Threads_Growth');
    assert.equal(row.timeLabel, undefined);
    assert.equal(row.timeSort, undefined);
    assert.ok(row.message.includes('@us28qt'));
  });
  await test('time-only source is not assigned today or a timezone', () => {
    const row = parseProcessLog('9Router_Gateway', 'out', '[08:30:24] ready')[0];
    assert.equal(row.timeLabel, '08:30:24');
    assert.equal(row.timeSort, undefined);
  });
  await test('explicit UTC timestamp may be sorted', () => {
    const row = parseProcessLog('Threads_Growth', 'out', '2026-11-28 08:30:24Z [INFO] threads_growth: done')[0];
    assert.equal(row.timeSort, Date.parse('2026-11-28T08:30:24Z'));
  });
  await test('naive timestamp retains only source text', () => {
    const row = parseProcessLog('Threads_Growth', 'out', '2026-11-28 08:30:24 [INFO] threads_growth: done')[0];
    assert.equal(row.timeLabel, '2026-11-28 08:30:24');
    assert.equal(row.timeSort, undefined);
  });
  await test('continuation remains attached to the error', () => {
    const row = parseProcessLog('Threads_Growth', 'error', '[ERROR] app.module: failed\n  at example\n    more context')[0];
    assert.equal(row.level, 'ERROR');
    assert.ok(row.raw.includes('\n  at example'));
    assert.ok(row.message.includes('more context'));
  });
  await test('unknown stderr is technical rather than an invented error', () => {
    const row = parseProcessLog('Threads_Growth', 'error', 'KeyboardInterrupt')[0];
    assert.equal(row.level, 'UNKNOWN');
    assert.equal(row.technical, true);
  });
  await test('old browser details are quiet but not discarded', () => {
    const row = parseProcessLog('Threads_Growth', 'out', '[INFO] app.adapter: Opening persistent context')[0];
    assert.equal(row.technical, true);
  });
  await test('ANSI stripped and URL / HTML payload retained as plain text', () => {
    const row = parseProcessLog('Threads_Growth', 'out', '\u001b[32m[INFO]\u001b[0m app.module: <script>test</script> https://example.test/@user/post/1')[0];
    assert.equal(row.level, 'INFO');
    assert.ok(row.message.includes('<script>test</script> https://example.test/@user/post/1'));
  });
  await test('only selected process GETs with category=all and same-origin cookies', async () => {
    const calls = [];
    global.fetch = async (url, options) => {
      const parsed = new URL(url, 'http://logs-fixture.test');
      calls.push(parsed);
      assert.equal(parsed.pathname, '/app/logs/tail');
      assert.equal(parsed.searchParams.get('proc'), 'Threads_Growth');
      assert.equal(parsed.searchParams.get('category'), 'all');
      assert.equal(options.credentials, 'same-origin');
      assert.equal(options.headers.Accept, 'text/plain');
      assert.equal(options.method, undefined);
      return response(parsed.searchParams.get('kind') === 'out' ? '[INFO] threads_growth: fixture' : '');
    };
    const data = await fetchProcessLogs(['Threads_Growth']);
    assert.equal(calls.length, 2);
    assert.equal(data.entries.length, 1);
  });
  await test('partial source failure preserves successful sources', async () => {
    global.fetch = async (url) => {
      const parsed = new URL(url, 'http://logs-fixture.test');
      if (parsed.searchParams.get('proc') === 'Studio_Light') throw Error('fixture offline');
      return response('[INFO] app.video: HEAVY_ONLY');
    };
    const data = await fetchProcessLogs(['Studio_Heavy', 'Studio_Light']);
    assert.ok(data.entries.some(r => r.message === 'HEAVY_ONLY'));
    assert.equal(data.sources.filter(s => s.status === 'error').length, 2);
  });
  await test('missing and empty sources are not worker events', async () => {
    global.fetch = async (url) => response(new URL(url, 'http://logs-fixture.test').searchParams.get('kind') === 'out' ? 'Không tìm thấy file PM2 log trên máy này.\n[missing] /fake' : 'Không có dòng log nào.');
    const data = await fetchProcessLogs(['Threads_Growth']);
    assert.deepEqual(data.sources.map(s => s.status), ['missing', 'empty']);
    assert.equal(data.entries.length, 0);
  });
  await test('read errors are source errors rather than worker incidents', async () => {
    global.fetch = async (url) => response(new URL(url, 'http://logs-fixture.test').searchParams.get('kind') === 'out' ? '[error reading log] fixture denied' : '');
    const data = await fetchProcessLogs(['Threads_Growth']);
    assert.equal(data.sources[0].status, 'error');
    assert.equal(data.entries.length, 0);
  });
  await test('all HTTP failures are surfaced', async () => {
    global.fetch = async () => response('unavailable', { status: 503 });
    await assert.rejects(fetchProcessLogs(['Threads_Growth']), /Chưa tải được nhật ký/);
  });
  await test('HTML login page cannot become a log row', async () => {
    global.fetch = async () => response('<html>login</html>', { headers: { 'content-type': 'text/html' } });
    await assert.rejects(fetchProcessLogs(['Threads_Growth']), /Chưa tải được nhật ký/);
  });
  await test('401 follows the shared login redirect contract', async () => {
    const redirects = [];
    global.window = { location: { assign: value => redirects.push(value) } };
    global.fetch = async () => response('{}', { status: 401, headers: { 'content-type': 'application/json' } });
    await assert.rejects(fetchProcessLogs(['Threads_Growth']));
    assert.ok(redirects.length && redirects.every(value => value === '/login'));
    delete global.window;
  });
  await test('aborted old query cannot be returned as a successful group', async () => {
    const controller = new AbortController();
    controller.abort();
    global.fetch = async () => response('[INFO] app.fixture: old result');
    await assert.rejects(fetchProcessLogs(['Threads_Growth'], controller.signal), error => error.name === 'AbortError');
  });
  assert.equal(realNetwork, 0);
  console.log(`API_TESTS_PASSED=${passed}; UNMOCKED_FETCH_ATTEMPTS=${realNetwork}`);
})().catch(error => { console.error(error); process.exitCode = 1; });
