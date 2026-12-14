/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Configuração do Vite e do Vitest (mesmo arquivo, para não duplicar plugins e aliases).
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    // O Mantine importa CSS; nos testes não precisamos processá-lo.
    css: false,
  },
});
