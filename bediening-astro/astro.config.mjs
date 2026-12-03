import { defineConfig } from 'astro/config';
import node from '@astrojs/node';

// Het paneel draait alleen op deze Mac (localhost:8765), niet op het netwerk.
export default defineConfig({
  output: 'server',
  adapter: node({ mode: 'standalone' }),
  server: { host: '127.0.0.1', port: 8765 },
});
