import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Backend (FastAPI, uvicorn na :8000) nie ma CORS, więc dashboard woła go przez /api na tym samym porcie.
  server: {
    proxy: {
      // BHL_API_URL: inny adres backendu (np. drugi backend testowy na innym porcie)
      '/api': { target: process.env.BHL_API_URL ?? 'http://localhost:8000', rewrite: (p) => p.replace(/^\/api/, ''), ws: true },
      // Whisper na żywo (whisper/live_server.py): fragmenty audio z mikrofonu
      '/whisper': { target: 'http://localhost:8001', rewrite: (p) => p.replace(/^\/whisper/, '') },
    },
  },
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
})
