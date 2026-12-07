import { render, screen } from '@testing-library/react';
import { MantineProvider } from '@mantine/core';

import { App } from './App';
import { theme } from './theme';

describe('App', () => {
  it('mostra o título do projeto', () => {
    render(
      <MantineProvider theme={theme}>
        <App />
      </MantineProvider>,
    );

    expect(
      screen.getByRole('heading', { level: 1, name: 'Scraper Searcher — Imóveis' }),
    ).toBeInTheDocument();
  });
});
