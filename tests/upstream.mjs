import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
const mock = new McpServer({ name: 'fake-blender', version: '1.0.0' });
mock.registerTool('get_scene_info', { inputSchema: { limit: z.literal(20) } }, () => ({
  content: [{ type: 'text', text: 'Scene: Cube' }],
}));
await mock.connect(new StdioServerTransport());
