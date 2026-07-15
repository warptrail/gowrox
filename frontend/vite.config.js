import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const lanHost = process.env.GOWROX_LAN_HOST || 'quantumzephyr.local';

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 7713,
    strictPort: true,
    host: true,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:7712',
        changeOrigin: true,
      },
    },
    // Quick Tunnel hostnames are random; opt in only when using cloudflared.
    allowedHosts: process.env.VITE_ALLOW_TUNNEL_HOSTS === 'true' ? true : [lanHost],
  },
});
