import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// In development the dashboard talks to the API started with `specpilot serve`.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
