import { Container, Text, Title } from '@mantine/core';

// Tela inicial mínima da fatia S1: só confirma que o esqueleto (Vite + React + Mantine) está de pé.
export function App() {
  return (
    <Container size="md" py="xl">
      <Title order={1}>Scraper Searcher — Imóveis</Title>
      <Text mt="md" c="dimmed">
        Este é o esqueleto do front. Busca, filtros e resultados chegam nas próximas fatias.
      </Text>
    </Container>
  );
}
