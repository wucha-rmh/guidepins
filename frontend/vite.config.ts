import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'GUIDEPINS_')
  const target = env.GUIDEPINS_BACKEND_URL || 'http://127.0.0.1:8080'
  // 不改写路径，保持 PMTiles Range 请求及后端 206 响应透传。
  const proxy = {
    '/api': { target, changeOrigin: true },
    '/maps': { target, changeOrigin: true },
  }
  return {
    plugins: [vue()],
    server: { port: 15173, strictPort: true, proxy },
    preview: { port: 14173, strictPort: true, proxy },
  }
})
