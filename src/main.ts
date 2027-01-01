import { VillageScene } from './scene/VillageScene';
import type { components } from './types';

type BootstrapResponse = components['schemas']['BootstrapResponse'];

async function bootstrapApp(): Promise<void> {
  const container = document.getElementById('app');
  if (!container) return;

  try {
    const res = await fetch('/api/bootstrap');
    if (res.ok) {
      const data: BootstrapResponse = await res.json();
      new VillageScene(container, data, 'en');
    }
  } catch {
    // offline or static preview fallback
  }
}

void bootstrapApp();
