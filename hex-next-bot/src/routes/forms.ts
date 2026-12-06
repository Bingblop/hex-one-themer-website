import { Hono } from 'hono';
import type { UiResponse } from '@devvit/web/shared';
import {
  acquireLock,
  fetchCatalog,
  loadConfig,
  loadState,
  releaseLock,
  saveState,
} from '../features/publisher.ts';
import { parseQueueInput } from '../features/logic.ts';

export const forms = new Hono();

function extractValues(body: unknown): Record<string, unknown> {
  if (!body || typeof body !== 'object') {
    return {};
  }
  const obj = body as Record<string, unknown>;
  if (obj.values && typeof obj.values === 'object') {
    return obj.values as Record<string, unknown>;
  }
  return obj;
}

forms.post('/queue-themes-submit', async (c) => {
  let lockValue: string | null = null;
  try {
    lockValue = await acquireLock();
    if (!lockValue) {
      return c.json<UiResponse>(
        {
          showToast: {
            text: 'Bot is currently publishing; please retry saving the queue in a moment.',
          },
        },
        200
      );
    }
    const values = extractValues(await c.req.json());
    const rawInput = String(values.queueInput ?? '');
    const config = await loadConfig();
    const state = await loadState();
    const catalog = await fetchCatalog(config);
    const parsedQueue = parseQueueInput(rawInput, catalog.packs);

    await saveState({
      ...state,
      themeQueue: parsedQueue,
      lastSeenSettingsQueue: config.themeQueueRaw.trim(),
    });

    if (parsedQueue.length === 0) {
      return c.json<UiResponse>(
        {
          showToast: {
            text: 'Theme queue cleared — bot will use the 50-pack randomizer.',
            appearance: 'success',
          },
        },
        200
      );
    }

    return c.json<UiResponse>(
      {
        showToast: {
          text: `Queued ${parsedQueue.length} theme pack(s): ${parsedQueue.slice(0, 4).join(', ')}${parsedQueue.length > 4 ? '…' : ''}`,
          appearance: 'success',
        },
      },
      200
    );
  } catch (error) {
    console.error('Failed to save theme queue:', error);
    return c.json<UiResponse>(
      {
        showToast: {
          text: `Failed to update queue: ${error instanceof Error ? error.message : 'error'}`,
        },
      },
      200
    );
  } finally {
    if (lockValue) {
      await releaseLock(lockValue);
    }
  }
});
