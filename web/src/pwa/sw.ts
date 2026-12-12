/// <reference lib="webworker" />
// Service worker da S9 (D115 item 2): só faz precache do shell (lista injetada pelo
// vite-plugin-pwa, estratégia injectManifest) e deixa o app instalável. Não guarda a API nem o
// `config.json`. `push` e `notificationclick` entram na S10.
import { cleanupOutdatedCaches, precacheAndRoute, type PrecacheEntry } from 'workbox-precaching';

declare const self: ServiceWorkerGlobalScope & {
  __WB_MANIFEST: (PrecacheEntry | string)[];
};

cleanupOutdatedCaches();
precacheAndRoute(self.__WB_MANIFEST);

// registerType 'autoUpdate': a versão nova assume sem esperar as abas fecharem.
self.addEventListener('install', () => {
  void self.skipWaiting();
});
self.addEventListener('activate', (evento) => {
  evento.waitUntil(self.clients.claim());
});
