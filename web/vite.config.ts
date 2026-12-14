/// <reference types="vitest/config" />
import { readFileSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { fileURLToPath } from 'node:url';

import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';

const CONFIG_DEV = fileURLToPath(new URL('./config.dev.json', import.meta.url));

/**
 * Em `vite dev` e `vite preview`, `/config.json` vem do `config.dev.json` (API em
 * 127.0.0.1:8000, D115 item 3). O build leva o `public/config.json` (`apiUrl` vazio = mesma
 * origem), editável sem rebuild.
 */
function configJsonLocal(): Plugin {
  const servir = (_req: IncomingMessage, res: ServerResponse) => {
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(readFileSync(CONFIG_DEV));
  };
  return {
    name: 'config-json-local',
    configureServer(server) {
      server.middlewares.use('/config.json', servir);
    },
    configurePreviewServer(server) {
      server.middlewares.use('/config.json', servir);
    },
  };
}

// Configuração do Vite e do Vitest (mesmo arquivo, para não duplicar plugins e aliases).
export default defineConfig({
  plugins: [
    react(),
    configJsonLocal(),
    // D115 item 2 e `05` seção 3.2: manifesto gerado, service worker próprio (injectManifest)
    // com precache do shell; nada de cache da API nem do config.json.
    VitePWA({
      strategies: 'injectManifest',
      srcDir: 'src/pwa',
      filename: 'sw.ts',
      registerType: 'autoUpdate',
      injectRegister: 'auto',
      // Os ícones já entram pelo globPatterns; sem isto, entrariam duas vezes no precache.
      includeManifestIcons: false,
      injectManifest: {
        globPatterns: ['**/*.{js,css,html,svg,png,ico}'],
        globIgnores: ['config.json'],
      },
      manifest: {
        name: 'Scraper Searcher — Imóveis',
        short_name: 'Imóveis',
        description: 'Busca e monitoramento de imóveis para alugar e comprar.',
        lang: 'pt-BR',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        theme_color: '#228be6',
        background_color: '#ffffff',
        // Gerados por `npm run gen:icons` (pwa-assets.config.ts, D115 item 10).
        icons: [
          { src: 'pwa-64x64.png', sizes: '64x64', type: 'image/png' },
          { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          {
            src: 'maskable-icon-512x512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
    }),
  ],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    // O Mantine importa CSS; nos testes não precisamos processá-lo.
    css: false,
  },
});
