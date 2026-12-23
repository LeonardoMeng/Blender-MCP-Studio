import { createHash, randomUUID } from 'node:crypto';
import { constants } from 'node:fs';
import { mkdir, open, readFile, readdir, writeFile } from 'node:fs/promises';
import { basename, join, resolve } from 'node:path';
import { z } from 'zod';

// Assets are never expected next to the code. The user names their folder.
function place(variable: string, name: string) {
  const own = process.env[variable];
  if (own) return resolve(own);
  const library = process.env.STUDIO_LIBRARY;
  if (!library) throw Error(`No asset library is set. Set STUDIO_LIBRARY or ${variable} to a folder`);
  return join(resolve(library), name);
}
export const filename = z
  .string()
  .min(5)
  .max(240)
  .regex(/^[^/\\:\x00-\x1f]+\.glb$/i);
const digest = z.string().regex(/^[a-f0-9]{64}$/);
const verdict = z.object({
  file: filename,
  sha256: digest,
  decision: z.enum(['approve', 'reject', 'revise']),
  reviewer: z.string().trim().min(1).max(100),
  reason: z.string().trim().min(1).max(2000),
  time: z.iso.datetime(),
});
const index = z.number().int().nonnegative();
const gltf = z.object({
  asset: z.object({ version: z.literal('2.0') }),
  meshes: z.array(z.object({ primitives: z.array(z.object({})).min(1) })).default([]),
  nodes: z.array(z.object({ name: z.string().optional() })).default([]),
  skins: z.array(z.object({ joints: z.array(index).min(1) })).default([]),
  materials: z.array(z.object({})).default([]),
  animations: z.array(z.object({ name: z.string().optional() })).default([]),
});

// Read a single local file descriptor. No external URI or extension is executed.
async function measure(input: string) {
  const file = filename.parse(input);
  if (basename(file) !== file) throw Error('Invalid asset name');
  const handle = await open(
    join(place('STUDIO_ASSETS', 'assets'), file),
    constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
  );
  try {
    const stat = await handle.stat();
    if (!stat.isFile() || stat.size < 20 || stat.size > 256 * 1024 * 1024)
      throw Error('Expected a GLB file up to 256 MiB');
    const hash = createHash('sha256');
    async function read(n: number) {
      const bytes = Buffer.alloc(n);
      for (let i = 0; i < n; ) {
        const { bytesRead } = await handle.read(bytes, i, n - i, null);
        if (!bytesRead) throw Error('Truncated GLB');
        i += bytesRead;
      }
      hash.update(bytes);
      return bytes;
    }
    const h = await read(20),
      n = h.readUInt32LE(12);
    if (
      h.readUInt32LE(0) !== 0x46546c67 ||
      h.readUInt32LE(4) !== 2 ||
      h.readUInt32LE(8) !== stat.size ||
      h.readUInt32LE(16) !== 0x4e4f534a ||
      n % 4 ||
      n > 8 * 1024 * 1024 ||
      n + 20 > stat.size
    )
      throw Error('Invalid GLB header or metadata too large');
    const parsed = gltf.safeParse(
      JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(await read(n))),
    );
    if (!parsed.success) throw Error('Invalid glTF 2.0 metadata');
    const model = parsed.data;
    let left = stat.size - 20 - n;
    while (left > 0) {
      if (left < 8) throw Error('Incomplete chunk header');
      const header = await read(8);
      const length = header.readUInt32LE(0);
      if (length % 4 || length > left - 8 || header.readUInt32LE(4) === 0x4e4f534a)
        throw Error('Invalid GLB chunk');
      for (let i = 0; i < length; i += 65536) await read(Math.min(65536, length - i));
      left -= 8 + length;
    }
    const after = await handle.stat();
    if (after.size !== stat.size || after.mtimeMs !== stat.mtimeMs)
      throw Error('Asset changed during inspection');
    const joints = new Set(model.skins.flatMap((s) => s.joints));
    for (const j of joints) if (j >= model.nodes.length) throw Error('Invalid joint index');
    return {
      file,
      sha256: hash.digest('hex'),
      bytes: stat.size,
      meshes: model.meshes.length,
      primitives: model.meshes.reduce((n, m) => n + m.primitives.length, 0),
      nodes: model.nodes.length,
      materials: model.materials.length,
      skins: model.skins.length,
      uniqueJoints: joints.size,
      animations: model.animations.length,
      animationNames: model.animations.slice(0, 50).map((a) => a.name?.slice(0, 128) ?? null),
    };
  } finally {
    await handle.close();
  }
}

function folder(file: string, sha256: string) {
  return join(place('STUDIO_REVIEWS', 'reviews'), createHash('sha256').update(file).digest('hex'), sha256);
}
export async function inspect(file: string) {
  const info = await measure(file),
    dir = folder(file, info.sha256);
  const names = await readdir(dir).catch((e) => {
    if (e.code === 'ENOENT') return [];
    throw e;
  });
  const entries = names.filter((n) => /^\d+-[a-f0-9-]+\.json$/.test(n)).sort();
  const latest = entries.at(-1);
  const review = latest ? verdict.parse(JSON.parse(await readFile(join(dir, latest), 'utf8'))) : null;
  if (review && (review.file !== file || review.sha256 !== info.sha256))
    throw Error('Mismatched review');
  return { ...info, reviewCount: entries.length, review };
}

// Only the separate local CLI imports this function. Never register it as an MCP tool.
export async function recordReview(args: string[]) {
  const [file, sha256, decision, reviewer, reason] = args;
  const item = verdict.parse({
    file,
    sha256,
    decision,
    reviewer,
    reason,
    time: new Date().toISOString(),
  });
  const current = await measure(item.file);
  if (current.sha256 !== item.sha256) throw Error('Asset changed. Inspect it again before reviewing.');
  const dir = folder(item.file, item.sha256);
  await mkdir(dir, { recursive: true });
  await writeFile(
    join(dir, Date.now() + '-' + randomUUID() + '.json'),
    JSON.stringify(item, null, 2) + '\n',
    { flag: 'wx', mode: 0o600 },
  );
  return item;
}
