import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, symlink, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const python = process.env.STUDIO_TEST_PYTHON === '1';
function entry(name) {
  if (!python) return { command: process.execPath, args: [resolve('dist', name + '.js')] };
  const win = process.platform === 'win32';
  const bin = name === 'server' ? 'blender-mcp-studio' : 'studio-review';
  return { command: resolve('.venv', win ? 'Scripts' : 'bin', bin + (win ? '.exe' : '')), args: [] };
}

const run = promisify(execFile);
function glb(extra = {}) {
  const raw = JSON.stringify({
    asset: { version: '2.0' },
    nodes: [{}],
    skins: [{ joints: [0] }],
    ...extra,
  });
  const json = Buffer.from(raw.padEnd(Math.ceil(raw.length / 4) * 4));
  const h = Buffer.alloc(20);
  [0x46546c67, 2, json.length + 20, json.length, 0x4e4f534a].forEach((n, i) =>
    h.writeUInt32LE(n, i * 4),
  );
  return Buffer.concat([h, json]);
}
async function setup(t, upstream = false) {
  const dir = await mkdtemp(join(tmpdir(), 'studio-'));
  const env = {
    STUDIO_ASSETS: dir,
    STUDIO_REVIEWS: join(dir, 'history'),
    STUDIO_UPSTREAM: upstream ? process.execPath : '',
    STUDIO_UPSTREAM_ARGS: JSON.stringify([resolve('tests/upstream.mjs')]),
  };
  const client = new Client({ name: 'studio-test', version: '1.0' });
  t.after(async () => {
    await client.close();
    await rm(dir, { recursive: true, force: true });
  });
  await client.connect(
    new StdioClientTransport({ ...entry('server'), env }),
  );
  const call = (name, file) => client.callTool({ name, arguments: file ? { file } : {} });
  const review = (...args) =>
    run(entry('review').command, [...entry('review').args, ...args], { env: { ...process.env, ...env } });
  return { dir, client, call, review };
}
test('MCP discovery and offline behavior', async (t) => {
  const { client, call } = await setup(t);
  const { tools } = await client.listTools();
  // Library tools exist only in the Python server.
  const library = python ? ['search_assets', 'view_component', 'list_character_plugins', 'list_motions', 'search_online_assets'] : [];
  const additive = python
    ? [
        'choose_body',
        'install_character_plugin',
        'apply_motion',
        'attach_parts',
        'check_character',
        'preview_motion',
        'request_save',
        'make_hair',
        'compare_hair',
        'export_character',
        'import_online_asset',
      ]
    : [];
  assert.deepEqual(
    tools.map((x) => x.name).sort(),
    ['inspect_glb', 'scene_summary', 'studio_status', ...library, ...additive].sort(),
  );
  assert.ok(tools.every((x) => x.annotations.readOnlyHint !== additive.includes(x.name)));
  assert.ok(tools.every((x) => !x.annotations.destructiveHint));
  assert.equal((await call('scene_summary')).isError, true);
  assert.equal((await call('studio_status')).structuredContent.bridgeConfigured, false);
});
test('optional external MCP adapter reads only scene info', async (t) => {
  const { call } = await setup(t, true);
  assert.equal((await call('scene_summary')).structuredContent.untrustedText, 'Scene: Cube');
});
test('file changes invalidate approval and stale hashes cannot approve', async (t) => {
  const { dir, call, review } = await setup(t);
  const file = '手.glb';
  await writeFile(join(dir, file), glb());
  const inspect = async () => (await call('inspect_glb', file)).structuredContent;
  const initial = await inspect();
  assert.equal(initial.uniqueJoints, 1);
  assert.equal(initial.review, null);
  await review(file, initial.sha256, 'revise', 'Ann', 'Check grip');
  await review(file, initial.sha256, 'approve', 'Ann', 'Grip verified');
  const current = await inspect();
  assert.equal(current.reviewCount, 2);
  assert.equal(current.review.decision, 'approve');
  await writeFile(join(dir, file), glb({ materials: [{}] }));
  assert.equal((await inspect()).review, null);
  await assert.rejects(review(file, initial.sha256, 'approve', 'Ann', 'stale'), /changed/);
});
test('denies traversal, links and malformed GLB data', async (t) => {
  const { dir, call } = await setup(t);
  await writeFile(join(dir, 'ok.glb'), glb());
  await symlink(join(dir, 'ok.glb'), join(dir, 'alias.glb'));
  await writeFile(join(dir, 'bad.glb'), glb({ skins: [{ joints: [15] }] }));
  await writeFile(join(dir, 'short.glb'), glb().subarray(0, 25));
  for (const file of ['../ok.glb', '/ok.glb', 'alias.glb', 'bad.glb', 'short.glb', 'missing.glb']) {
    assert.equal((await call('inspect_glb', file)).isError, true, file);
  }
});

test('Python reads P0 history and P0 reads new reviews', { skip: !python }, async (t) => {
  const { dir, call, review } = await setup(t);
  const file = 'legacy.glb';
  await writeFile(join(dir, file), glb({ animations: [{ name: 'Wave' }, {}] }));
  const legacy = async (...args) => JSON.parse((await run(process.execPath,
    ['dist/review.js', file, ...args], {
      env: { ...process.env, STUDIO_ASSETS: dir, STUDIO_REVIEWS: join(dir, 'history') },
    })).stdout);
  const initial = await legacy();
  await legacy(initial.sha256, 'revise', 'Tester', 'Synthetic fixture');
  assert.deepEqual((await call('inspect_glb', file)).structuredContent, await legacy());
  await review(file, initial.sha256, 'reject', 'Tester', 'Synthetic fixture');
  assert.deepEqual(await legacy(), JSON.parse((await review(file)).stdout));
});
