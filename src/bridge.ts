import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { z } from 'zod';

export async function status() {
  const bin =
    process.env.BLENDER_BIN ||
    (process.platform === 'darwin' ? '/Applications/Blender.app/Contents/MacOS/Blender' : 'blender');
  const version = await promisify(execFile)(bin, ['--version'], { timeout: 7000, maxBuffer: 65536 })
    .then((r) => r.stdout.split('\n')[0]?.trim() ?? null)
    .catch(() => null);
  return { version, bridgeConfigured: !!process.env.STUDIO_UPSTREAM, readOnly: true };
}

export async function scene() {
  const command = process.env.STUDIO_UPSTREAM;
  if (!command) throw Error('Live bridge disabled. Configure STUDIO_UPSTREAM or use inspect_glb.');
  const args = z.array(z.string()).parse(JSON.parse(process.env.STUDIO_UPSTREAM_ARGS || '[]'));
  const transport = new StdioClientTransport({ command, args, stderr: 'ignore' });
  const client = new Client({ name: 'studio-readonly', version: '0.1.0' });
  const timer = setTimeout(() => void client.close().catch(() => {}), 15000);
  try {
    await client.connect(transport, { timeout: 5000 });
    const { tools } = await client.listTools({}, { timeout: 3000 });
    if (!tools.some((t) => t.name === 'get_scene_info')) throw Error('Upstream has no get_scene_info');
    const result = await client.callTool(
      { name: 'get_scene_info', arguments: { limit: 20 } },
      undefined,
      { timeout: 6000 },
    );
    const parts = z
      .array(z.object({ type: z.string(), text: z.string().optional() }))
      .parse(result.content);
    const summary = parts
      .filter((p) => p.type === 'text')
      .map((p) => p.text)
      .join('\n');
    if (result.isError || !summary || /^Error\b/i.test(summary))
      throw Error('Scene unavailable. Check Blender and its existing MCP connection.');
    return {
      source: 'get_scene_info',
      untrustedText: summary.slice(0, 16384),
      truncated: summary.length > 16384,
    };
  } finally {
    clearTimeout(timer);
    await client.close().catch(() => {});
  }
}
