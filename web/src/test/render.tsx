import type { ReactNode } from 'react';
import { render } from '@testing-library/react';
import { MantineProvider } from '@mantine/core';

import { theme } from '../theme';

/** Render com o MantineProvider em modo de teste (sem transições nem portais). */
export function renderizar(ui: ReactNode) {
  return render(
    <MantineProvider theme={theme} env="test">
      {ui}
    </MantineProvider>,
  );
}
