import { context, media, reddit, redis, RichTextBuilder, settings } from '@devvit/web/server';
import {
  BUNDLED_CATALOG,
  BUNDLED_CHANGELOG_QUEUE,
  BUNDLED_MODULE_VERSION,
} from '../data/bundled.ts';
import {
  buildChangelogRichText,
  buildThemeRichText,
  composeChangelogCopy,
  composeThemeCopy,
} from './copywriter.ts';
import {
  buildFreshJsonRequest,
  buildSlideUploadItem,
  createInitialState,
  FORCE_POST_NEXT_VALUE,
  getDueChangelogs,
  isThemePostDue,
  matchFlairId,
  normalizeConfig,
  normalizeModuleVersion,
  selectNextThemePack,
  selectSlidesForPost,
  selectSpecificThemePack,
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
const RAW_GITHUB_BASE_URL = 'https://raw.githubusercontent.com/Bingblop/hex-one-themer-website/main';

export async function loadConfig(): Promise<BotConfig> {
  const all = (await settings.getAll()) as Record<string, unknown>;
  return normalizeConfig(all);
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
      lastThemePostAtMs:
        typeof parsed.lastThemePostAtMs === 'number' && Number.isFinite(parsed.lastThemePostAtMs)
          ? parsed.lastThemePostAtMs
          : null,
      totalThemePosts:
        typeof parsed.totalThemePosts === 'number' && Number.isFinite(parsed.totalThemePosts)
          ? parsed.totalThemePosts
          : 0,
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
 * Atomically acquires a short-lived Redis lock using a unique value with `nx: true`,
 * then verifies ownership via `redis.get` so lock acquisition works reliably across
 * Devvit Redis client versions regardless of `set` return value shape.
 */
export async function acquireLock(): Promise<string | null> {
  const lockValue = `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  await redis.set(LOCK_KEY, lockValue, {
    nx: true,
    expiration: new Date(Date.now() + LOCK_TTL_SECONDS * 1000),
  });
  const currentVal = await redis.get(LOCK_KEY);
  return currentVal === lockValue ? lockValue : null;
}

export async function releaseLock(lockValue: string): Promise<void> {
  const currentVal = await redis.get(LOCK_KEY);
  if (currentVal === lockValue) {
    await redis.del(LOCK_KEY);
  }
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number
): Promise<Response> {
  const controller = typeof AbortController === 'function' ? new AbortController() : undefined;
  let timeoutId: ReturnType<typeof setTimeout> | undefined;
  const timeoutPromise = new Promise<never>((_, reject) => {
    timeoutId = setTimeout(() => {
      controller?.abort();
      reject(new Error(`Request timed out after ${timeoutMs}ms`));
    }, timeoutMs);
  });
  const fetchInit: RequestInit = controller ? { ...init, signal: controller.signal } : init;
  try {
    return await Promise.race([fetch(url, fetchInit), timeoutPromise]);
  } catch (error) {
    if (error instanceof Error && error.name === 'AbortError') {
      throw new Error(`Request timed out after ${timeoutMs}ms`);
    }
    throw error;
  } finally {
    if (timeoutId !== undefined) {
      clearTimeout(timeoutId);
    }
  }
}

export async function fetchCatalog(config: BotConfig): Promise<PreviewCatalog> {
  const now = Date.now();
  const candidates = [
    `${config.siteBaseUrl}/hex-next-bot/previews/catalog.json`,
    `${RAW_GITHUB_BASE_URL}/hex-next-bot/src/data/catalog.snapshot.json`,
  ];
  for (const baseUrl of candidates) {
    const req = buildFreshJsonRequest(baseUrl, now);
    try {
      const resp = await fetchWithTimeout(req.url, req.init, 6000);
      if (resp.ok) {
        const data = (await resp.json()) as PreviewCatalog | null;
        if (data && Array.isArray(data.packs) && data.packs.length > 0) {
          return data;
        }
      }
    } catch (err) {
      console.warn(`Live catalog fetch unavailable (${req.url}):`, err);
    }
  }
  if (BUNDLED_CATALOG && Array.isArray(BUNDLED_CATALOG.packs) && BUNDLED_CATALOG.packs.length > 0) {
    return BUNDLED_CATALOG;
  }
  throw new Error('Theme catalog returned zero packs.');
}

export async function fetchChangelogQueue(config: BotConfig): Promise<ChangelogQueueDocument> {
  // Fetch from raw.githubusercontent.com first (no GitHub REST API rate limit and
  // reflects main immediately even after [skip ci] commits), falling back to Pages,
  // and finally to the bundled changelog_queue.json when HTTP domains are pending approval.
  const now = Date.now();
  const rawReq = buildFreshJsonRequest(`${RAW_GITHUB_BASE_URL}/hex-next-bot/changelog_queue.json`, now);
  try {
    const rawResp = await fetchWithTimeout(rawReq.url, rawReq.init, 4000);
    if (rawResp.ok) {
      const parsed = (await rawResp.json()) as ChangelogQueueDocument | null;
      if (parsed && Array.isArray(parsed.pending)) {
        return parsed;
      }
    }
  } catch (err) {
    console.warn('Raw GitHub changelog fetch unavailable, trying Pages fallback:', err);
  }

  const pagesReq = buildFreshJsonRequest(`${config.siteBaseUrl}/hex-next-bot/changelog_queue.json`, now);
  try {
    const resp = await fetchWithTimeout(pagesReq.url, pagesReq.init, 4000);
    if (resp.ok) {
      const data = (await resp.json()) as ChangelogQueueDocument | null;
      if (data && Array.isArray(data.pending)) {
        return data;
      }
    }
  } catch (err) {
    console.warn('Pages changelog fetch unavailable, using bundled changelog queue:', err);
  }

  return {
    pending: Array.isArray(BUNDLED_CHANGELOG_QUEUE?.pending)
      ? BUNDLED_CHANGELOG_QUEUE.pending
      : [],
  };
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

const SLIDE_CACHE_TTL_MS = 7 * 24 * 60 * 60 * 1000;

async function uploadImagesBatched(
  items: readonly { url: string; caption: string; cacheKeyToken?: string }[],
  cacheVersion = '',
  batchSize = 10
): Promise<{ uploaded: UploadedImage[]; firstError?: string }> {
  const uploaded: UploadedImage[] = [];
  let firstError: string | undefined;
  for (let i = 0; i < items.length; i += batchSize) {
    const slice = items.slice(i, i + batchSize);
    const settled = await Promise.all(
      slice.map(async (item) => {
        const cacheKey = item.cacheKeyToken
          ? item.cacheKeyToken
          : cacheVersion
            ? `hex_next_bot:slide_media:v2:${cacheVersion}:${item.url}`
            : '';
        try {
          if (cacheKey) {
            const cached = await redis.get(cacheKey);
            if (cached) {
              return { mediaUrl: cached, caption: item.caption };
            }
          }
          const asset = await media.upload({ url: item.url, type: 'image' });
          if (cacheKey) {
            await redis.set(cacheKey, asset.mediaUrl, {
              expiration: new Date(Date.now() + SLIDE_CACHE_TTL_MS),
            });
          }
          return { mediaUrl: asset.mediaUrl, caption: item.caption };
        } catch (err) {
          const msg = err instanceof Error ? err.message : String(err);
          if (!firstError) {
            firstError = msg;
          }
          console.error(`Failed to upload preview image ${item.url}:`, err);
          return null;
        }
      })
    );
    uploaded.push(...settled.filter((img): img is UploadedImage => img !== null));
  }
  return { uploaded, firstError };
}

const PLAY_BADGE_CACHE_TTL_MS = 7 * 24 * 60 * 60 * 1000;
const DEFAULT_PLAY_BADGE_PATH = 'hex-next-bot/assets/google-play-badge.png';

async function uploadPlayBadgeIfConfigured(
  config: BotConfig,
  playBadgePath: string | null | undefined = DEFAULT_PLAY_BADGE_PATH,
  cacheTag = 'v2'
): Promise<UploadedImage | undefined> {
  if (!config.playStoreUrl) {
    return undefined;
  }
  const pathString =
    typeof playBadgePath === 'string' && playBadgePath.trim()
      ? playBadgePath.trim()
      : DEFAULT_PLAY_BADGE_PATH;
  const normalizedPath = pathString.replace(/^\/+/, '');
  const badgeUrl = `${config.siteBaseUrl}/${normalizedPath}`;
  const cacheKey = `hex_next_bot:cached_badge:${cacheTag}:${badgeUrl}`;
  const caption = `Get Hex One Themer on Google Play — ${config.playStoreUrl}`;
  try {
    const cachedMediaUrl = await redis.get(cacheKey);
    if (cachedMediaUrl) {
      return { mediaUrl: cachedMediaUrl, caption };
    }
    const uploaded = await media.upload({ url: `${badgeUrl}?v=${encodeURIComponent(cacheTag)}`, type: 'image' });
    await redis.set(cacheKey, uploaded.mediaUrl, {
      expiration: new Date(Date.now() + PLAY_BADGE_CACHE_TTL_MS),
    });
    return { mediaUrl: uploaded.mediaUrl, caption };
  } catch (err) {
    console.error('Failed to upload Google Play badge:', err);
    return undefined;
  }
}

export async function publishNextThemePack(
  options: { force?: boolean; packId?: string } = {}
): Promise<PublishOutcome> {
  const config = await loadConfig();
  if (!options.force && !config.themeAutoPostEnabled) {
    return { posted: false, reason: 'theme_auto_post_disabled' };
  }

  const nowMs = Date.now();
  const stateBeforeSync = await loadState();
  if (!options.force && !isThemePostDue(stateBeforeSync.lastThemePostAtMs, config.postIntervalHours, nowMs)) {
    return { posted: false, reason: 'interval_not_elapsed' };
  }

  const lockValue = await acquireLock();
  if (!lockValue) {
    return { posted: false, reason: 'already_running' };
  }

  try {
    const currentState = await loadState();
    if (!options.force && !isThemePostDue(currentState.lastThemePostAtMs, config.postIntervalHours, nowMs)) {
      return { posted: false, reason: 'interval_not_elapsed' };
    }
    const catalog = await fetchCatalog(config);
    const syncedState = syncSettingsQueue(currentState, config.themeQueueRaw, catalog.packs);
    const requestedPackId =
      typeof options.packId === 'string' &&
      options.packId.trim() &&
      options.packId.trim() !== FORCE_POST_NEXT_VALUE
        ? options.packId.trim()
        : undefined;
    const selection = requestedPackId
      ? selectSpecificThemePack(syncedState, catalog.packs, requestedPackId, nowMs)
      : selectNextThemePack(syncedState, catalog.packs, nowMs);
    const pack = selection.pack;

    const includePlayBadge = Boolean(config.playStoreUrl);
    const chosenSlides = selectSlidesForPost(pack.slides, includePlayBadge);
    const slideInputs = chosenSlides.map((slide) =>
      buildSlideUploadItem(config.siteBaseUrl, pack.id, slide, pack.artVersion, catalog.generatedAt, pack.name)
    );

    const { uploaded: uploadedSlides, firstError } = await uploadImagesBatched(
      slideInputs,
      pack.artVersion || catalog.generatedAt
    );
    if (slideInputs.length > 0 && uploadedSlides.length !== slideInputs.length) {
      return {
        posted: false,
        reason: 'media_upload_failed',
        detail: firstError,
        packId: pack.id,
        packName: pack.name,
      };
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
      ...(flairId ? { flairId } : {}),
    });

    await saveState(selection.nextState);
    const shortId = post.id.replace(/^t3_/, '');
    const postUrl =
      typeof post.url === 'string' && post.url.startsWith('https://')
        ? post.url
        : `https://www.reddit.com/r/${encodeURIComponent(subredditName)}/comments/${encodeURIComponent(shortId)}/`;
    return {
      posted: true,
      postId: post.id,
      postUrl,
      packId: pack.id,
      packName: pack.name,
      cycleReset: selection.cycleReset,
    };
  } finally {
    await releaseLock(lockValue);
  }
}

export async function fetchLatestVectorModuleVersion(
  config: BotConfig
): Promise<string | undefined> {
  const now = Date.now();
  const candidates = [
    `${RAW_GITHUB_BASE_URL}/downloads/module.json`,
    `${config.siteBaseUrl}/downloads/module.json`,
  ];
  for (const baseUrl of candidates) {
    const req = buildFreshJsonRequest(baseUrl, now);
    try {
      const resp = await fetchWithTimeout(req.url, req.init, 4000);
      if (resp.ok) {
        const manifest = (await resp.json()) as { versionName?: unknown } | null;
        const normalized = normalizeModuleVersion(manifest?.versionName);
        if (normalized) {
          return normalized;
        }
      }
    } catch (err) {
      console.warn(`Module manifest fetch unavailable for ${req.url}:`, err);
    }
  }
  return normalizeModuleVersion(BUNDLED_MODULE_VERSION);
}

export async function publishDueChangelogs(options: { force?: boolean } = {}): Promise<PublishOutcome[]> {
  const config = await loadConfig();
  if (!options.force && !config.changelogAutoPostEnabled) {
    return [{ posted: false, reason: 'changelog_auto_post_disabled' }];
  }

  const lockValue = await acquireLock();
  if (!lockValue) {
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

    // Publish at most 1 due changelog per execution to avoid rate limits, spam,
    // and Devvit serverless execution timeouts.
    const toProcess = due.slice(0, 1);

    const subredditName = context.subredditName;
    const flairId = await resolveFlairId(subredditName, config.announcementFlair);
    const playBadge = await uploadPlayBadgeIfConfigured(config);
    const latestVectorModuleVersion = await fetchLatestVectorModuleVersion(config);
    const outcomes: PublishOutcome[] = [];
    let currentState = state;

    for (const entry of toProcess) {
      const announcedModuleVersion =
        normalizeModuleVersion(entry.vector_module_version) ??
        normalizeModuleVersion(latestVectorModuleVersion);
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
        ...(flairId ? { flairId } : {}),
      });

      currentState = {
        ...currentState,
        postedChangelogs: [...currentState.postedChangelogs, entry.version.trim()],
        lastAnnouncedVectorModuleVersion:
          announcedModuleVersion ?? currentState.lastAnnouncedVectorModuleVersion,
      };
      await saveState(currentState);

      const shortId = post.id.replace(/^t3_/, '');
      const postUrl =
        typeof post.url === 'string' && post.url.startsWith('https://')
          ? post.url
          : `https://www.reddit.com/r/${encodeURIComponent(subredditName)}/comments/${encodeURIComponent(shortId)}/`;

      outcomes.push({
        posted: true,
        postId: post.id,
        postUrl,
        version: entry.version.trim(),
      });
    }

    return outcomes;
  } finally {
    await releaseLock(lockValue);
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
