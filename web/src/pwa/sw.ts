/// <reference lib="webworker" />
// Service worker: precache do shell (lista injetada pelo vite-plugin-pwa, estratégia
// injectManifest) para o app ser instalável, sem guardar a API nem o `config.json` (D115 item 2);
// e, desde a S10, `push` e `notificationclick` (D124). A lógica dos dois fica em
// `notificacoes.ts`, testada fora do worker.
import { cleanupOutdatedCaches, precacheAndRoute, type PrecacheEntry } from 'workbox-precaching';

import { abrirOuFocar, lerConteudo, lerDados, opcoesDaNotificacao, urlDestino } from './notificacoes';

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

// Ícone do manifesto (D115 item 10), relativo ao escopo do service worker.
const ICONE = new URL('pwa-192x192.png', self.registration.scope).href;

self.addEventListener('push', (evento) => {
  const conteudo = lerConteudo(lerDados(evento.data));
  evento.waitUntil(
    self.registration.showNotification(conteudo.title, opcoesDaNotificacao(conteudo, ICONE)),
  );
});

self.addEventListener('notificationclick', (evento) => {
  evento.notification.close();
  const origem = self.location.origin;
  const url = urlDestino(evento.notification.data, origem);
  evento.waitUntil(abrirOuFocar(self.clients, url, origem));
});
