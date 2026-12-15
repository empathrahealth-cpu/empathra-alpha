import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';
import { copyFileSync, mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';

const require = createRequire(import.meta.url);
const ocrFiles = {
  'worker.min.js': 'tesseract.js/dist/worker.min.js',
  'worker.min.js.LICENSE.txt': 'tesseract.js/dist/worker.min.js.LICENSE.txt',
  'tesseract-core-lstm.wasm.js': 'tesseract.js-core/tesseract-core-lstm.wasm.js',
  'tesseract-core-LICENSE.txt': 'tesseract.js-core/LICENSE',
  'eng.traineddata.gz': '@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz',
};

export default defineConfig({
  plugins: [tailwindcss(), {
    name: 'bundle-card-scanner',
    writeBundle({ dir }) {
      const output = resolve(dir ?? 'dist', 'ocr');
      mkdirSync(output, { recursive: true });
      for (const [name, source] of Object.entries(ocrFiles)) {
        const [scope, pkg, ...rest] = source.split('/');
        const packageName = scope.startsWith('@') ? scope + '/' + pkg : scope;
        const file = scope.startsWith('@') ? rest.join('/') : [pkg, ...rest].join('/');
        copyFileSync(resolve(dirname(require.resolve(packageName + '/package.json')), file), resolve(output, name));
      }
    },
  }],
  esbuild: { jsx: 'automatic' },
  base: '/figma-caller/',
  build: { rollupOptions: { input: ['index.html', 'dashboard.html'] } },
});
