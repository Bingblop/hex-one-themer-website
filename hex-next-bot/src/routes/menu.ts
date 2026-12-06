import { Hono } from 'hono';
import { context } from '@devvit/web/server';
import type { UiResponse } from '@devvit/web/shared';
import {
  fetchCatalog,
  fetchChangelogQueue,
  loadConfig,
  loadState,
  publishDueChangelogs,
  publishNextThemePack,
} from '../features/publisher.ts';
import { getDueChangelogs, syncSettingsQueue } from '../features/logic.ts';

export const menu = new Hono();

menu.post('/open-settings', (c) => {
  const subredditName = context.subredditName || 'HexNext';
  return c.json<UiResponse>(
    {
      navigateTo: `https://developers.reddit.com/r/${encodeURIComponent(subredditName)}/apps/hex-next-bot`,
    },
    200
  );
});

menu.post('/open-queue-form', async (c) => {
  try {
    const config = await loadConfig();
    const state = await loadState();
    const catalog = await fetchCatalog(config);
    const synced = syncSettingsQueue(state, config.themeQueueRaw, catalog.packs);

    return c.json<UiResponse>(
      {
        showForm: {
          name: 'queueThemes',
          form: {
            title: 'Queue Upcoming Theme Packs',
            description:
              'Enter comma- or newline-separated theme pack IDs or names in the exact order they should post next. Leave blank to clear the queue and resume the 50-pack non-repeating randomizer.',
            fields: [
              {
                type: 'paragraph',
                name: 'queueInput',
                label: 'Theme Pack Queue (In Order)',
                defaultValue: synced.themeQueue.join(', '),
                helpText: `Currently queued: ${synced.themeQueue.length} pack(s). Cycle progress: ${synced.postedInCycle.length}/${catalog.packs.length}.`,
              },
            ],
            acceptLabel: 'Save Queue',
            cancelLabel: 'Cancel',
          },
        },
      },
      200
    );
  } catch (error) {
    console.error('Failed to open queue form:', error);
    return c.json<UiResponse>(
      {
        showToast: {
          text: `Unable to load theme catalog: ${error instanceof Error ? error.message : 'error'}`,
        },
      },
      200
    );
  }
});

menu.post('/post-theme-now', async (c) => {
  try {
    const outcome = await publishNextThemePack({ force: true });
    if (outcome.posted) {
      const resetNote = outcome.cycleReset ? ' (50-pack cycle reset!)' : '';
      return c.json<UiResponse>(
        {
          showToast: {
            text: `Posted ${outcome.packName ?? outcome.packId}${resetNote}`,
            appearance: 'success',
          },
          ...(outcome.postUrl ? { navigateTo: outcome.postUrl } : {}),
        },
        200
      );
    }
    const detail = outcome.detail ? ` (${outcome.detail.slice(0, 120)})` : '';
    return c.json<UiResponse>(
      {
        showToast: {
          text: `Theme post skipped: ${outcome.reason ?? 'unknown'}${detail}`,
        },
      },
      200
    );
  } catch (error) {
    console.error('Manual theme post failed:', error);
    return c.json<UiResponse>(
      {
        showToast: {
          text: `Theme post failed: ${error instanceof Error ? error.message : 'error'}`,
        },
      },
      200
    );
  }
});

menu.post('/check-changelogs-now', async (c) => {
  try {
    const outcomes = await publishDueChangelogs({ force: true });
    const posted = outcomes.filter((o) => o.posted);
    if (posted.length > 0) {
      const versions = posted.map((o) => `v${o.version}`).join(', ');
      const firstUrl = posted[0]?.postUrl;
      return c.json<UiResponse>(
        {
          showToast: {
            text: `Published changelog(s): ${versions}`,
            appearance: 'success',
          },
          ...(firstUrl ? { navigateTo: firstUrl } : {}),
        },
        200
      );
    }
    return c.json<UiResponse>(
      {
        showToast: {
          text: `No due changelogs ready to post (${outcomes[0]?.reason ?? 'none'}).`,
        },
      },
      200
    );
  } catch (error) {
    console.error('Manual changelog check failed:', error);
    return c.json<UiResponse>(
      {
        showToast: {
          text: `Changelog check failed: ${error instanceof Error ? error.message : 'error'}`,
        },
      },
      200
    );
  }
});

menu.post('/status', async (c) => {
  try {
    const config = await loadConfig();
    const state = await loadState();
    const catalog = await fetchCatalog(config);
    const synced = syncSettingsQueue(state, config.themeQueueRaw, catalog.packs);
    const queueDoc = await fetchChangelogQueue(config).catch(() => ({ pending: [] }));
    const dueChangelogs = getDueChangelogs(
      queueDoc.pending,
      synced.postedChangelogs,
      config.changelogDelayHours,
      Date.now()
    );

    const themesState = config.themeAutoPostEnabled ? 'ON' : 'OFF';
    const changelogState = config.changelogAutoPostEnabled ? 'ON' : 'OFF';
    const nextQueued = synced.themeQueue[0] ?? 'Random';

    return c.json<UiResponse>(
      {
        showToast: {
          text: `Themes:${themesState} (${config.postIntervalHours}h) | Changelogs:${changelogState} (${config.changelogDelayHours}h, ${dueChangelogs.length} due) | Cycle:${synced.postedInCycle.length}/${catalog.packs.length} | Next:${nextQueued}`,
        },
      },
      200
    );
  } catch (error) {
    console.error('Status check failed:', error);
    return c.json<UiResponse>(
      {
        showToast: {
          text: `Status error: ${error instanceof Error ? error.message : 'error'}`,
        },
      },
      200
    );
  }
});
