import { defineConfig } from 'vite'

const backend = process.env.API_TARGET || 'http://127.0.0.1:8001'
export default defineConfig({
  server: {
    proxy: {
      '/api': backend,
      '/docs': backend,
      '/redoc': backend,
      '/openapi.json': backend,
    },
  },
})
