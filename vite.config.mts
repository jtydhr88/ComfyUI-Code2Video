import { resolve } from 'path'
import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production'), __VUE_OPTIONS_API__: 'false', __VUE_PROD_DEVTOOLS__: 'false', __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: 'false', __VUE_I18N_FULL_INSTALL__: 'false', __VUE_I18N_LEGACY_API__: 'false', __INTLIFY_PROD_DEVTOOLS__: 'false' },
  build: {
    lib: { entry: resolve(__dirname, 'src/comfy/main.ts'), formats: ['es'], fileName: () => 'main.js' },
    outDir: 'web/js',
    emptyOutDir: true,
    minify: false,
    target: 'es2022',
    rollupOptions: {
      external: ['../../scripts/app.js', '../../scripts/api.js'],
      output: { inlineDynamicImports: true },
    },
  },
  test: { environment: 'node', environmentMatchGlobs: [['tests/frontend/**/*.vue.test.ts', 'happy-dom']], include: ['tests/frontend/**/*.test.ts'] },
})
