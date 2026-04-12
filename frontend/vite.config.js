import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
    plugins: [react()],
    root: '.',
    server: {
        proxy: {
            '/briefs': {
                target: 'http://localhost:8000',
                changeOrigin: true,
                ws: true,
            },
            '/presignals': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
            '/analyze-image': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
            '/health': {
                target: 'http://localhost:8000',
                changeOrigin: true,
            },
        },
    },
})