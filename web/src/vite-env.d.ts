/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL da API no build (terceira na ordem da D115 item 3). */
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
