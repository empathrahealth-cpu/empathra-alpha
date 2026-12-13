import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [tailwindcss()],
  esbuild: { jsx: 'automatic' },
  base: '/figma-caller/',
  build: { rollupOptions: { input: ['index.html', 'dashboard.html'] } },
});
