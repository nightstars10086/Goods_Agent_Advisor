import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({plugins:[vue()],server:{proxy:Object.fromEntries(['/chat','/sessions','/status','/health','/settings','/commerce','/sections','/watches','/watch-actions','/quotes','/notifications','/favorites'].map(p=>[p,'http://127.0.0.1:8000']))}})
