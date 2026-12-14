import js from '@eslint/js';
import globals from 'globals';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import tseslint from 'typescript-eslint';
import { defineConfig, globalIgnores } from 'eslint/config';

// ESLint em flat config: regras recomendadas de JS e TypeScript, hooks do React e Fast Refresh do Vite.
export default defineConfig([
  // types.gen.ts é gerado do openapi.json (`npm run gen:types`, D115 item 8): não se edita.
  globalIgnores(['dist', 'dev-dist', 'coverage', 'src/api/types.gen.ts']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
    },
  },
  {
    // O service worker roda no escopo do worker, sem DOM.
    files: ['src/pwa/sw.ts'],
    languageOptions: {
      globals: globals.serviceworker,
    },
  },
  {
    // Arquivos de configuração que rodam no Node.
    files: ['*.{js,cjs,ts}'],
    languageOptions: {
      globals: globals.node,
    },
  },
]);
