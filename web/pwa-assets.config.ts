import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config';

// Ícones do PWA gerados a partir do SVG provisório (D115 item 10): `npm run gen:icons`.
// Gera em public/ os PNG 64, 192 e 512, o maskable 512, o apple-touch 180 e o favicon.ico;
// os arquivos ficam versionados, e o build só os copia.

/** Mesmo azul do fundo do SVG, para o maskable e o apple-touch não ganharem borda branca. */
const FUNDO = '#228be6';

export default defineConfig({
  headLinkOptions: { preset: '2023' },
  preset: {
    ...minimal2023Preset,
    maskable: { ...minimal2023Preset.maskable, resizeOptions: { background: FUNDO } },
    apple: { ...minimal2023Preset.apple, resizeOptions: { background: FUNDO } },
  },
  images: ['public/favicon.svg'],
});
