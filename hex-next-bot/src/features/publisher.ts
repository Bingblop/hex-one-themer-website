import { context, media, reddit, redis, RichTextBuilder, settings } from '@devvit/web/server';
import {
  buildChangelogRichText,
  buildThemeRichText,
  composeChangelogCopy,
  composeThemeCopy,
} from './copywriter.ts';
import {
  createInitialState,
  getDueChangelogs,
  isThemePostDue,
  matchFlairId,
  normalizeConfig,
  normalizeModuleVersion,
  selectNextThemePack,
  selectSlidesForPost,
  syncSettingsQueue,
} from './logic.ts';
import type {
  BotConfig,
  BotState,
  ChangelogQueueDocument,
  PreviewCatalog,
  PublishOutcome,
  UploadedImage,
} from './types.ts';

const STATE_KEY = 'hex_next_bot:state:v1';
const LOCK_KEY = 'hex_next_bot:lock:v1';
const LOCK_TTL_SECONDS = 300;
const GITHUB_CHANGELOG_API_URL =
  'https://api.github.com/repos/Bingblop/hexnext-site/contents/hex-next-bot/changelog_queue.json';
const GITHUB_MODULE_MANIFEST_API_URL =
  'https://api.github.com/repos/Bingblop/hexnext-site/contents/downloads/module.json';

export async function loadConfig(): Promise<BotConfig> {
  const all = await settings.getAll();
  return normalizeConfig(all as Record<string, unknown>);
}

export async function loadState(): Promise<BotState> {
  const raw = await redis.get(STATE_KEY);
  if (!raw) {
    return createInitialState();
  }
  try {
    const parsed = JSON.parse(raw) as Partial<BotState> | null;
    if (!parsed || typeof parsed !== 'object') {
      return createInitialState();
    }
    return {
      ...createInitialState(),
      ...parsed,
      postedInCycle: Array.isArray(parsed.postedInCycle) ? parsed.postedInCycle : [],
      themeQueue: Array.isArray(parsed.themeQueue) ? parsed.themeQueue : [],
      postedChangelogs: Array.isArray(parsed.postedChangelogs) ? parsed.postedChangelogs : [],
      lastAnnouncedVectorModuleVersion:
        typeof parsed.lastAnnouncedVectorModuleVersion === 'string'
          ? normalizeModuleVersion(parsed.lastAnnouncedVectorModuleVersion) ?? null
          : null,
    };
  } catch {
    return createInitialState();
  }
}

export async function saveState(state: BotState): Promise<void> {
  await redis.set(STATE_KEY, JSON.stringify(state));
}

/**
 * Atomically acquires a short-lived Redis lock using @devvit/redis SetOptions.nx.
 * `redis.set(..., { nx: true })` resolves to 'OK' when the lock is acquired and
 * '' (empty string) when another invocation already holds the key.
 */
export async function acquireLock(): Promise<boolean> {
  const result = await redis.set(LOCK_KEY, String(Date.now()), {
    nx: true,
    expiration: new Date(Date.now() + LOCK_TTL_SECONDS * 1000),
  });
  return result === 'OK';
}

export async function releaseLock(): Promise<void> {
  await redis.del(LOCK_KEY);
}

export async function fetchCatalog(config: BotConfig): Promise<PreviewCatalog> {
  const url = `${config.siteBaseUrl}/hex-next-bot/previews/catalog.json`;
  const resp = await fetch(url, {
    headers: { Accept: 'application/json', 'User-Agent': 'hex-next-bot/1.0' },
  });
  if (!resp.ok) {
    throw new Error(`Failed to fetch theme catalog (${resp.status}) from ${url}`);
  }
  const data = (await resp.json()) as PreviewCatalog | null;
  if (!data || !Array.isArray(data.packs) || data.packs.length === 0) {
    throw new Error('Theme catalog returned zero packs.');
  }
  return data;
}

function decodeBase64Utf8(base64: string): string {
  const binString = atob(base64.replace(/\s+/g, ''));
  const bytes = Uint8Array.from(binString, (ch) => ch.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

export async function fetchChangelogQueue(config: BotConfig): Promise<ChangelogQueueDocument> {
  // Prefer GitHub Contents API first so newly pushed Play Store .aab changelogs
  // are visible immediately without waiting on GitHub Pages CDN propagation.
  try {
    const ghResp = await fetch(GITHUB_CHANGELOG_API_URL, {
      headers: {
        Accept: 'application/vnd.github+json',
        'User-Agent': 'hex-next-bot/1.0',
      },
    });
    if (ghResp.ok) {
      const payload = (await ghResp.json()) as { content?: string; encoding?: string };
      if (payload.content && payload.encoding === 'base64') {
        const decoded = decodeBase64Utf8(payload.content);
        const parsed = JSON.parse(decoded) as ChangelogQueueDocument | null;
        if (parsed && Array.isArray(parsed.pending)) {
          return parsed;
        }
      }
    }
  } catch (err) {
    console.warn('GitHub API changelog fetch failed, falling back to Pages URL:', err);
  }

  const pagesUrl = `${config.siteBaseUrl}/hex-next-bot/changelog_queue.json`;
  const resp = await fetch(pagesUrl, {
    headers: { Accept: 'application/json', 'User-Agent': 'hex-next-bot/1.0' },
  });
  if (!resp.ok) {
    throw new Error(`Failed to fetch changelog queue (${resp.status}) from ${pagesUrl}`);
  }
  const data = (await resp.json()) as ChangelogQueueDocument | null;
  return { pending: data && Array.isArray(data.pending) ? data.pending : [] };
}

async function resolveFlairId(subredditName: string, desiredFlair: string): Promise<string | undefined> {
  try {
    const templates = await reddit.getPostFlairTemplates(subredditName);
    return matchFlairId(templates, desiredFlair);
  } catch (err) {
    console.warn(`Unable to load post flair templates for r/${subredditName}:`, err);
    return undefined;
  }
}

async function uploadImagesBatched(
  items: readonly { url: string; caption: string }[],
  batchSize = 4
): Promise<UploadedImage[]> {
  const uploaded: UploadedImage[] = [];
  for (let i = 0; i < items.length; i += batchSize) {
    const slice = items.slice(i, i + batchSize);
    const settled = await Promise.all(
      slice.map(async (item) => {
        try {
          const asset = await media.upload({ url: item.url, type: 'image' });
          return { mediaUrl: asset.mediaUrl, caption: item.caption };
        } catch (err) {
          console.error(`Failed to upload preview image ${item.url}:`, err);
          return null;
        }
      })
    );
    uploaded.push(...settled.filter((img): img is UploadedImage => img !== null));
  }
  return uploaded;
}

async function uploadPlayBadgeIfConfigured(
  config: BotConfig,
  playBadgePath = 'hex-next-bot/assets/google-play-badge.png'
): Promise<UploadedImage | undefined> {
  if (!config.playStoreUrl) {
    return undefined;
  }
  const normalizedPath = playBadgePath.replace(/^\/+/, '');
  const badgeUrl = `${config.siteBaseUrl}/${normalizedPath}`;
  const cacheKey = `hex_next_bot:cached_badge:v1:${badgeUrl}`;
  const caption = `Get #Hex Next on Google Play — ${config.playStoreUrl}`;
  try {
    const cachedMediaUrl = await redis.get(cacheKey);
    if (cachedMediaUrl) {
      return { mediaUrl: cachedMediaUrl, caption };
    }
    const uploaded = await media.upload({ url: badgeUrl, type: 'image' });
    await redis.set(cacheKey, uploaded.mediaUrl);
    return { mediaUrl: uploaded.mediaUrl, caption };
  } catch (err) {
    console.error('Failed to upload Google Play badge:', err);
    return undefined;
  }
}

export async function publishNextThemePack(options: { force?: boolean } = {}): Promise<PublishOutcome> {
  const config = await loadConfig();
  if (!options.force && !config.themeAutoPostEnabled) {
    return { posted: false, reason: 'theme_auto_post_disabled' };
  }

  const nowMs = Date.now();
  const stateBeforeSync = await loadState();
  if (!options.force && !isThemePostDue(stateBeforeSync.lastThemePostAtMs, config.postIntervalHours, nowMs)) {
    return { posted: false, reason: 'interval_not_elapsed' };
  }

  const locked = await acquireLock();
  if (!locked) {
    return { posted: false, reason: 'already_running' };
  }

  try {
    const catalog = await fetchCatalog(config);
    const syncedState = syncSettingsQueue(stateBeforeSync, config.themeQueueRaw, catalog.packs);
    const selection = selectNextThemePack(syncedState, catalog.packs, nowMs);
    const pack = selection.pack;

    const includePlayBadge = Boolean(config.playStoreUrl);
    const chosenSlides = selectSlidesForPost(pack.slides, includePlayBadge);
    const slideInputs = chosenSlides.map((slide) => ({
      url: `${config.siteBaseUrl}/hex-next-bot/previews/${encodeURIComponent(pack.id)}/${encodeURIComponent(slide.file)}`,
      caption: slide.caption,
    }));

    const uploadedSlides = await uploadImagesBatched(slideInputs);
    if (slideInputs.length > 0 && uploadedSlides.length !== slideInputs.length) {
      return { posted: false, reason: 'media_upload_failed', packId: pack.id, packName: pack.name };
    }
    const playBadge = await uploadPlayBadgeIfConfigured(config, catalog.playBadgePath);

    const copyPlan = composeThemeCopy(pack, config);
    const rt = buildThemeRichText(new RichTextBuilder(), copyPlan, uploadedSlides, playBadge);

    const subredditName = context.subredditName;
    const flairId = await resolveFlairId(subredditName, config.themeShareFlair);

    const post = await reddit.submitPost({
      subredditName,
      title: copyPlan.title,
      richtext: rt,
      ...(flairId ? { flairId, flairText: config.themeShareFlair } : {}),
      runAs: 'APP',
    });

    await saveState(selection.nextState);
    return {
      posted: true,
      postId: post.id,
      packId: pack.id,
      packName: pack.name,
      cycleReset: selection.cycleReset,
    };
  } finally {
    await releaseLock();
  }
}

export async function fetchLatestVectorModuleVersion(
  config: BotConfig
): Promise<string | undefined> {
  // Prefer GitHub Contents API first so newly published Vector Module versions
  // appear immediately without waiting for GitHub Pages cache propagation.
  try {
    const ghResp = await fetch(GITHUB_MODULE_MANIFEST_API_URL, {
      headers: {
        Accept: 'application/vnd.github+json',
        'User-Agent': 'hex-next-bot/1.0',
      },
    });
    if (ghResp.ok) {
      const payload = (await ghResp.json()) as { content?: string; encoding?: string } | null;
      if (payload?.content && payload.encoding === 'base64') {
        const decoded = decodeBase64Utf8(payload.content);
        const manifest = JSON.parse(decoded) as { versionName?: unknown } | null;
        if (manifest && typeof manifest.versionName === 'string' && manifest.versionName.trim()) {
          return manifest.versionName.trim();
        }
      }
    }
  } catch (err) {
    console.warn('GitHub API module manifest fetch failed, falling back to Pages URL:', err);
  }

  try {
    const pagesUrl = `${config.siteBaseUrl}/downloads/module.json`;
    const resp = await fetch(pagesUrl, {
      headers: { Accept: 'application/json', 'User-Agent': 'hex-next-bot/1.0' },
    });
    if (resp.ok) {
      const manifest = (await resp.json()) as { versionName?: unknown } | null;
      if (manifest && typeof manifest.versionName === 'string' && manifest.versionName.trim()) {
        return manifest.versionName.trim();
      }
    }
  } catch (err) {
    console.warn('Pages module manifest fetch failed:', err);
  }

  return undefined;
}

export async function publishDueChangelogs(options: { force?: boolean } = {}): Promise<PublishOutcome[]> {
  const config = await loadConfig();
  if (!options.force && !config.changelogAutoPostEnabled) {
    return [{ posted: false, reason: 'changelog_auto_post_disabled' }];
  }

  const locked = await acquireLock();
  if (!locked) {
    return [{ posted: false, reason: 'already_running' }];
  }

  try {
    const state = await loadState();
    const queueDoc = await fetchChangelogQueue(config);
    const due = getDueChangelogs(
      queueDoc.pending,
      state.postedChangelogs,
      config.changelogDelayHours,
      Date.now()
    );

    if (due.length === 0) {
      return [{ posted: false, reason: 'no_due_changelogs' }];
    }

    const subredditName = context.subredditName;
    const flairId = await resolveFlairId(subredditName, config.announcementFlair);
    const playBadge = await uploadPlayBadgeIfConfigured(config);
    const latestVectorModuleVersion = await fetchLatestVectorModuleVersion(config);
    const outcomes: PublishOutcome[] = [];
    let currentState = state;

    for (const entry of due) {
      const announcedModuleVersion =
        normalizeModuleVersion(latestVectorModuleVersion) ??
        normalizeModuleVersion(entry.vector_module_version);
      const plan = composeChangelogCopy(
        entry,
        config,
        latestVectorModuleVersion,
        currentState.lastAnnouncedVectorModuleVersion
      );
      const rt = buildChangelogRichText(new RichTextBuilder(), plan, playBadge);

      const post = await reddit.submitPost({
        subredditName,
        title: plan.title,
        richtext: rt,
        ...(flairId ? { flairId, flairText: config.announcementFlair } : {}),
        runAs: 'APP',
      });

      currentState = {
        ...currentState,
        postedChangelogs: [...currentState.postedChangelogs, entry.version.trim()],
        lastAnnouncedVectorModuleVersion:
          announcedModuleVersion ?? currentState.lastAnnouncedVectorModuleVersion,
      };
      await saveState(currentState);

      outcomes.push({
        posted: true,
        postId: post.id,
        version: entry.version.trim(),
      });
    }

    return outcomes;
  } finally {
    await releaseLock();
  }
}

export async function runHourlyCheck(): Promise<{
  theme: PublishOutcome;
  changelogs: PublishOutcome[];
}> {
  // Run changelogs and theme showcases independently so a transient failure
  // in one workflow never blocks the other.
  let changelogs: PublishOutcome[];
  try {
    changelogs = await publishDueChangelogs({ force: false });
  } catch (err) {
    console.error('Failed to publish due changelogs during hourly check:', err);
    changelogs = [{ posted: false, reason: 'changelog_error' }];
  }

  let theme: PublishOutcome;
  try {
    theme = await publishNextThemePack({ force: false });
  } catch (err) {
    console.error('Failed to publish next theme pack during hourly check:', err);
    theme = { posted: false, reason: 'theme_error' };
  }

  return { theme, changelogs };
}
