import type {
  BotConfig,
  BotState,
  CatalogPack,
  ChangelogEntry,
  FlairTemplateLike,
  SlideEntry,
} from './types.ts';

export const MAX_REDDIT_IMAGES = 20;
export const DEFAULT_WEBSITE_URL = 'https://hex-one-themer.com/';
export const DEFAULT_SITE_BASE_URL = 'https://hex-one-themer.com';
export const DEFAULT_THEME_FLAIR = 'Theme Share';
export const DEFAULT_ANNOUNCEMENT_FLAIR = 'Announcement';
export const DEFAULT_POST_INTERVAL_HOURS = 24;
export const DEFAULT_CHANGELOG_DELAY_HOURS = 24;

export function createInitialState(): BotState {
  return {
    postedInCycle: [],
    themeQueue: [],
    lastSeenSettingsQueue: '',
    lastThemePostAtMs: null,
    lastThemePackId: null,
    postedChangelogs: [],
    lastAnnouncedVectorModuleVersion: null,
    totalThemePosts: 0,
  };
}

export function normalizeModuleVersion(version?: unknown): string | undefined {
  if (version === null || version === undefined) {
    return undefined;
  }
  const str = String(version).trim();
  if (!str) {
    return undefined;
  }
  const cleaned = str.replace(/^v+/i, '');
  return cleaned || undefined;
}

export function isVectorModuleUpdated(
  currentVersion: string,
  previousVersion: string | null,
  explicitUpdated?: boolean | string
): boolean {
  const prev = normalizeModuleVersion(previousVersion);
  if (prev !== undefined) {
    return normalizeModuleVersion(currentVersion) !== prev;
  }
  if (typeof explicitUpdated === 'boolean') {
    return explicitUpdated;
  }
  if (typeof explicitUpdated === 'string') {
    const normalized = explicitUpdated.trim().toLowerCase();
    if (normalized === '' || normalized === 'false' || normalized === '0') {
      return false;
    }
    return true;
  }
  return true;
}

export function normalizeConfig(raw: Record<string, unknown>): BotConfig {
  const intervalRaw = Number(raw.postIntervalHours);
  const delayRaw = Number(raw.changelogDelayHours);
  const siteBaseRaw = String(raw.siteBaseUrl ?? DEFAULT_SITE_BASE_URL).trim().replace(/\/+$/, '');
  const websiteRaw = String(raw.websiteUrl ?? DEFAULT_WEBSITE_URL).trim();

  return {
    themeAutoPostEnabled: raw.themeAutoPostEnabled !== false,
    changelogAutoPostEnabled: raw.changelogAutoPostEnabled !== false,
    postIntervalHours:
      Number.isFinite(intervalRaw) && intervalRaw >= 1 ? intervalRaw : DEFAULT_POST_INTERVAL_HOURS,
    themeQueueRaw: String(raw.themeQueue ?? ''),
    changelogDelayHours:
      Number.isFinite(delayRaw) && delayRaw >= 0 ? delayRaw : DEFAULT_CHANGELOG_DELAY_HOURS,
    playStoreUrl: String(raw.playStoreUrl ?? '').trim(),
    websiteUrl: websiteRaw || DEFAULT_WEBSITE_URL,
    themeShareFlair: String(raw.themeShareFlair ?? DEFAULT_THEME_FLAIR).trim() || DEFAULT_THEME_FLAIR,
    announcementFlair:
      String(raw.announcementFlair ?? DEFAULT_ANNOUNCEMENT_FLAIR).trim() || DEFAULT_ANNOUNCEMENT_FLAIR,
    siteBaseUrl: siteBaseRaw || DEFAULT_SITE_BASE_URL,
  };
}

function normalizeToken(value: string): string {
  return value.trim().toLowerCase().replace(/[\s_-]+/g, ' ');
}

/**
 * Parses comma, semicolon, or newline separated pack IDs or display names into
 * ordered, deduplicated valid pack IDs.
 */
export function parseQueueInput(raw: string, packs: readonly CatalogPack[]): string[] {
  if (!raw.trim() || packs.length === 0) {
    return [];
  }

  const lookup = new Map<string, string>();
  for (const pack of packs) {
    lookup.set(normalizeToken(pack.id), pack.id);
    lookup.set(normalizeToken(pack.name), pack.id);
    lookup.set(pack.id.toLowerCase(), pack.id);
  }

  const ordered: string[] = [];
  const seen = new Set<string>();
  // A thousands separator in a title such as "10,000 feet" belongs to that pack.
  const tokens = raw.split(/[\n;]|(?<!\d),|,(?!\d{3}\b)/);
  for (const token of tokens) {
    const norm = normalizeToken(token);
    if (!norm) {
      continue;
    }
    const matchedId = lookup.get(norm) ?? lookup.get(token.trim().toLowerCase());
    if (matchedId && !seen.has(matchedId)) {
      seen.add(matchedId);
      ordered.push(matchedId);
    }
  }
  return ordered;
}

/**
 * Synchronizes moderator edits from the native Devvit settings `themeQueue`
 * paragraph into Redis state without re-inserting already popped items on
 * subsequent ticks.
 */
export function syncSettingsQueue(
  state: BotState,
  rawSettingsQueue: string,
  packs: readonly CatalogPack[]
): BotState {
  const normalizedRaw = rawSettingsQueue.trim();
  if (normalizedRaw === state.lastSeenSettingsQueue) {
    return state;
  }
  return {
    ...state,
    themeQueue: parseQueueInput(normalizedRaw, packs),
    lastSeenSettingsQueue: normalizedRaw,
  };
}

export const FORCE_POST_NEXT_VALUE = '__next__';

export interface SelectOption {
  label: string;
  value: string;
}

/**
 * Builds the dropdown options for the moderator force-post dialog:
 * the automatic Next in Queue / Randomizer option followed by every pack
 * in the catalog sorted alphabetically by display name.
 */
export function buildForcePostPackOptions(packs: readonly CatalogPack[]): SelectOption[] {
  const sorted = [...packs].sort((a, b) =>
    a.name.localeCompare(b.name, 'en', { sensitivity: 'base' })
  );
  return [
    { label: 'Next in Queue / Randomizer (Auto)', value: FORCE_POST_NEXT_VALUE },
    ...sorted.map((pack) => ({ label: pack.name, value: pack.id })),
  ];
}

/**
 * Extracts a single selected value from a Devvit `select` form field
 * (which arrives as `string[]` in Devvit, or a plain string in tests).
 */
export function resolveSelectedFormValue(raw: unknown): string | undefined {
  if (Array.isArray(raw)) {
    const first = raw[0];
    return typeof first === 'string' && first.trim() ? first.trim() : undefined;
  }
  if (typeof raw === 'string' && raw.trim()) {
    return raw.trim();
  }
  return undefined;
}

export interface SelectionResult {
  pack: CatalogPack;
  source: 'queue' | 'random' | 'manual';
  cycleReset: boolean;
  nextState: BotState;
}

/**
 * Selects a specific theme pack chosen manually by a moderator, updating the
 * cycle tracker and removing it from any pending queue without repeating it
 * randomly during the current cycle.
 */
export function selectSpecificThemePack(
  state: BotState,
  packs: readonly CatalogPack[],
  packId: string,
  nowMs: number
): SelectionResult {
  if (packs.length === 0) {
    throw new Error('Catalog contains no theme packs.');
  }

  const packById = new Map(packs.map((pack) => [pack.id, pack]));
  const chosen = packById.get(packId);
  if (!chosen) {
    throw new Error(`Unknown theme pack: ${packId}`);
  }

  const remainingQueue = state.themeQueue.filter((id) => id !== chosen.id);
  let postedInCycle = state.postedInCycle.filter((id) => packById.has(id));
  let cycleReset = false;

  if (postedInCycle.length >= packs.length) {
    postedInCycle = [];
    cycleReset = true;
  }
  if (!postedInCycle.includes(chosen.id)) {
    postedInCycle = [...postedInCycle, chosen.id];
  }

  return {
    pack: chosen,
    source: 'manual',
    cycleReset,
    nextState: {
      ...state,
      themeQueue: remainingQueue,
      postedInCycle,
      lastThemePostAtMs: nowMs,
      lastThemePackId: chosen.id,
      totalThemePosts: state.totalThemePosts + 1,
    },
  };
}

/**
 * Picks the next theme pack to post:
 * 1. Pops the next valid pack in FIFO order from `state.themeQueue` when non-empty.
 * 2. Otherwise selects randomly from packs not yet in `state.postedInCycle`.
 * 3. Only resets `postedInCycle` once all packs in the catalog have been posted
 *    via queue, manual force-post, or random selection.
 */
export function selectNextThemePack(
  state: BotState,
  packs: readonly CatalogPack[],
  nowMs: number,
  randomIndexFn: (maxExclusive: number) => number = (max) => Math.floor(Math.random() * max)
): SelectionResult {
  if (packs.length === 0) {
    throw new Error('Catalog contains no theme packs.');
  }

  const packById = new Map(packs.map((pack) => [pack.id, pack]));
  const remainingQueue = [...state.themeQueue];
  let queuedPack: CatalogPack | undefined;

  while (remainingQueue.length > 0 && !queuedPack) {
    const candidateId = remainingQueue.shift();
    if (candidateId) {
      queuedPack = packById.get(candidateId);
    }
  }

  // Keep only cycle IDs still present in the live catalog.
  let postedInCycle = state.postedInCycle.filter((id) => packById.has(id));
  let cycleReset = false;

  if (queuedPack) {
    if (postedInCycle.length >= packs.length) {
      postedInCycle = [];
      cycleReset = true;
    }
    if (!postedInCycle.includes(queuedPack.id)) {
      postedInCycle = [...postedInCycle, queuedPack.id];
    }
    return {
      pack: queuedPack,
      source: 'queue',
      cycleReset,
      nextState: {
        ...state,
        themeQueue: remainingQueue,
        postedInCycle,
        lastThemePostAtMs: nowMs,
        lastThemePackId: queuedPack.id,
        totalThemePosts: state.totalThemePosts + 1,
      },
    };
  }

  const postedSet = new Set(postedInCycle);
  let unposted = packs.filter((pack) => !postedSet.has(pack.id));

  if (unposted.length === 0) {
    cycleReset = true;
    postedInCycle = [];
    unposted = [...packs];
  }

  const index = Math.max(0, Math.min(unposted.length - 1, randomIndexFn(unposted.length)));
  const chosen = unposted[index]!;

  return {
    pack: chosen,
    source: 'random',
    cycleReset,
    nextState: {
      ...state,
      themeQueue: [],
      postedInCycle: [...postedInCycle, chosen.id],
      lastThemePostAtMs: nowMs,
      lastThemePackId: chosen.id,
      totalThemePosts: state.totalThemePosts + 1,
    },
  };
}

export function isThemePostDue(
  lastThemePostAtMs: number | null,
  postIntervalHours: number,
  nowMs: number
): boolean {
  if (lastThemePostAtMs === null) {
    return true;
  }
  const intervalMs = Math.max(1, postIntervalHours) * 3_600_000;
  return nowMs - lastThemePostAtMs >= intervalMs;
}

export function getDueChangelogs(
  entries: readonly ChangelogEntry[],
  postedVersions: readonly string[],
  delayHours: number,
  nowMs: number
): ChangelogEntry[] {
  const posted = new Set(postedVersions.map((v) => v.trim()));
  const delayMs = Math.max(0, delayHours) * 3_600_000;

  return entries
    .filter((entry) => {
      const version = entry.version?.trim();
      if (!version || posted.has(version)) {
        return false;
      }
      const receivedMs = Date.parse(entry.received_at);
      if (!Number.isFinite(receivedMs)) {
        return false;
      }
      return nowMs - receivedMs >= delayMs;
    })
    .sort((a, b) => Date.parse(a.received_at) - Date.parse(b.received_at));
}

/**
 * Selects the maximum number of slides allowed within Reddit's 20-image post limit,
 * reserving 1 slot for the Google Play Store badge when `includePlayBadge` is true.
 */
export function selectSlidesForPost(
  slides: readonly SlideEntry[],
  includePlayBadge: boolean
): SlideEntry[] {
  const maxSlides = includePlayBadge ? MAX_REDDIT_IMAGES - 1 : MAX_REDDIT_IMAGES;
  return slides.slice(0, maxSlides);
}

export function resolveSlideVersionToken(
  slide: Pick<SlideEntry, 'hash'>,
  packArtVersion?: string,
  catalogGeneratedAt?: string
): string {
  const parts = [
    typeof packArtVersion === 'string' ? packArtVersion.trim() : '',
    typeof slide.hash === 'string' ? slide.hash.trim() : '',
  ].filter(Boolean);
  if (parts.length > 0) {
    return parts.join('-');
  }
  return (catalogGeneratedAt || '').trim() || 'latest';
}

export function buildSlideUploadItem(
  siteBaseUrl: string,
  packId: string,
  slide: SlideEntry,
  packArtVersion?: string,
  catalogGeneratedAt?: string,
  packName?: string
): { url: string; caption: string; cacheKeyToken: string } {
  // The image renderer prints the pack name. A rename can precede the next
  // artwork sync, while the bundled fallback still has the last render's hash.
  const revision = resolveSlideVersionToken(slide, packArtVersion, catalogGeneratedAt);
  const versionToken = packName ? revision + '-' + packName : revision;
  const baseUrl = `${siteBaseUrl}/hex-next-bot/previews/${encodeURIComponent(packId)}/${encodeURIComponent(slide.file)}`;
  return {
    url: `${baseUrl}?v=${encodeURIComponent(versionToken)}`,
    caption: slide.caption,
    cacheKeyToken: `hex_next_bot:slide_media:v2:${versionToken}:${baseUrl}`,
  };
}

export function matchFlairId(
  templates: readonly FlairTemplateLike[],
  desiredName: string
): string | undefined {
  const target = desiredName.trim().toLowerCase();
  if (!target) {
    return undefined;
  }
  const exact = templates.find((tpl) => tpl.text.trim().toLowerCase() === target);
  if (exact) {
    return exact.id;
  }
  const partial = templates.find((tpl) => tpl.text.trim().toLowerCase().includes(target));
  return partial?.id;
}

export function validateHoursRange(
  value: unknown,
  min: number,
  max: number,
  label: string
): string | undefined {
  if (
    value === null ||
    value === undefined ||
    typeof value === 'boolean' ||
    String(value).trim() === ''
  ) {
    return `${label} must be a number between ${min} and ${max}.`;
  }
  const num = Number(value);
  if (!Number.isFinite(num) || num < min || num > max) {
    return `${label} must be a number between ${min} and ${max}.`;
  }
  return undefined;
}

export const ALLOWED_SITE_HOSTS = ['hex-one-themer.com', 'www.hex-one-themer.com'] as const;

export function validateHttpsUrl(value: unknown, allowEmpty: boolean): string | undefined {
  const text = String(value ?? '').trim();
  if (!text) {
    return allowEmpty ? undefined : 'Please enter a valid https:// URL.';
  }
  try {
    const parsed = new URL(text);
    if (parsed.protocol !== 'https:') {
      return 'URL must start with https://.';
    }
    return undefined;
  } catch {
    return 'Please enter a valid https:// URL.';
  }
}

export function validateSiteBaseUrl(value: unknown): string | undefined {
  const baseErr = validateHttpsUrl(value, false);
  if (baseErr) {
    return baseErr;
  }
  const parsed = new URL(String(value).trim());
  const host = parsed.hostname.toLowerCase();
  if (!(ALLOWED_SITE_HOSTS as readonly string[]).includes(host)) {
    return `Host must be one of the allowed domains (${ALLOWED_SITE_HOSTS.join(', ')}).`;
  }
  return undefined;
}

export interface FreshJsonRequest {
  url: string;
  init: {
    headers: Record<string, string>;
  };
}

/**
 * Builds a cache-busted JSON GET request using a `?t=<ms>` query parameter and
 * `Cache-Control: no-cache` header without `RequestInit.cache` (avoiding edge-proxy
 * `TypeError: Unsupported cache mode` in restricted fetch shims).
 */
export function buildFreshJsonRequest(baseUrl: string, nowMs: number = Date.now()): FreshJsonRequest {
  const sep = baseUrl.includes('?') ? '&' : '?';
  return {
    url: `${baseUrl}${sep}t=${Math.floor(nowMs)}`,
    init: {
      headers: {
        Accept: 'application/json',
        'Cache-Control': 'no-cache',
        'User-Agent': 'hex-next-bot/1.0',
      },
    },
  };
}
