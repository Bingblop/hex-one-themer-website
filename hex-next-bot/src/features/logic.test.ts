import assert from 'node:assert/strict';
import { accessSync, constants, readFileSync } from 'node:fs';
import { describe, it } from 'node:test';
import { composeChangelogCopy, composeThemeCopy } from './copywriter.ts';
import {
  buildForcePostPackOptions,
  buildFreshJsonRequest,
  buildSlideUploadItem,
  createInitialState,
  FORCE_POST_NEXT_VALUE,
  getDueChangelogs,
  isThemePostDue,
  matchFlairId,
  MAX_REDDIT_IMAGES,
  normalizeConfig,
  parseQueueInput,
  resolveSelectedFormValue,
  resolveSlideVersionToken,
  selectNextThemePack,
  selectSlidesForPost,
  selectSpecificThemePack,
  syncSettingsQueue,
  validateHoursRange,
  validateHttpsUrl,
  validateSiteBaseUrl,
} from './logic.ts';
import type { CatalogPack, ChangelogEntry } from './types.ts';

function makePacks(count: number): CatalogPack[] {
  return Array.from({ length: count }, (_, i) => {
    const id = `pack-${String(i + 1).padStart(2, '0')}`;
    const name = `Pack ${i + 1}`;
    return {
      id,
      name,
      description: `Bold midnight tones and vivid color pops for ${name}. Crisp, sharp icons stand out on every screen.`,
      colors: {
        bg: '#05070D',
        card: '#141A24',
        ink: '#FFFFFF',
        accent: '#FFE81F',
        second: '#3FA9FF',
        qsTile: '#0E3A6B',
        page: '#EEF1F5',
        pageCard: '#D5DBE4',
        pageInk: '#0B0F17',
        pageAccent: '#1E6FD9',
      },
      slides: Array.from({ length: 16 }, (_, s) => ({
        file: `${String(s + 1).padStart(2, '0')}-slide.png`,
        caption: `${name} — Slide ${s + 1}`,
      })),
      surfaces: [
        'Full-Bleed Wallpaper',
        '110 Flat Quick Panel Icons',
        '103 Custom Application Icons (Samsung & Google)',
        'Notification Cards',
        'Samsung Keyboard',
      ],
      partCounts: [
        { key: 'settingsicon', label: 'Settings icons', count: 54 },
        { key: 'myfilesicon', label: 'My Files icons', count: 42 },
        { key: 'qsglyph', label: 'Quick panel glyphs', count: 129 },
        { key: 'flatqs', label: 'Flat Quick panel icons', count: 110 },
        { key: 'appicons', label: 'Application icons', count: 103 },
      ],
    };
  });
}

it('installs the local Devvit executable needed for upload and install', () => {
  // The deprecated devvit 1.0.0 package can pass a Vite build without shipping a CLI.
  const command = process.platform === 'win32' ? 'devvit.cmd' : 'devvit';
  accessSync(new URL(`../../node_modules/.bin/${command}`, import.meta.url), constants.X_OK);
});

describe('hex-next-bot scheduling, force-post picker & 55-pack randomizer gate', () => {
  it('posts all 55 packs without repeating randomly before resetting the gate', () => {
    const packs = makePacks(55);
    let state = createInitialState();
    const seen = new Set<string>();

    for (let step = 0; step < packs.length; step += 1) {
      const res = selectNextThemePack(state, packs, step * 3_600_000, () => 0);
      assert.equal(res.source, 'random');
      assert.equal(res.cycleReset, false);
      assert.equal(seen.has(res.pack.id), false, `Duplicate pack ${res.pack.id} before 55 completed`);
      seen.add(res.pack.id);
      state = res.nextState;
    }

    assert.equal(seen.size, packs.length);
    assert.equal(state.postedInCycle.length, packs.length);

    // 56th selection must reset the randomizer gate cleanly.
    const nextCycle = selectNextThemePack(state, packs, packs.length * 3_600_000, () => 0);
    assert.equal(nextCycle.cycleReset, true);
    assert.equal(nextCycle.nextState.postedInCycle.length, 1);
    assert.equal(nextCycle.nextState.postedInCycle[0], nextCycle.pack.id);
  });

  it('posts queued theme packs in exact FIFO order and counts them toward the 55-pack gate', () => {
    const packs = makePacks(55);
    let state = createInitialState();
    state = syncSettingsQueue(state, 'pack-10, Pack 3\npack-42', packs);
    assert.deepEqual(state.themeQueue, ['pack-10', 'pack-03', 'pack-42']);

    const first = selectNextThemePack(state, packs, 1_000);
    assert.equal(first.source, 'queue');
    assert.equal(first.pack.id, 'pack-10');
    assert.deepEqual(first.nextState.themeQueue, ['pack-03', 'pack-42']);

    const second = selectNextThemePack(first.nextState, packs, 2_000);
    assert.equal(second.source, 'queue');
    assert.equal(second.pack.id, 'pack-03');

    const third = selectNextThemePack(second.nextState, packs, 3_000);
    assert.equal(third.source, 'queue');
    assert.equal(third.pack.id, 'pack-42');
    assert.deepEqual(third.nextState.themeQueue, []);

    // Re-syncing the unchanged Mod Tools string must NOT re-queue already popped packs.
    const resynced = syncSettingsQueue(third.nextState, 'pack-10, Pack 3\npack-42', packs);
    assert.deepEqual(resynced.themeQueue, []);

    // Next 52 random posts must never pick pack-10, pack-03, or pack-42 until all 55 are done.
    let current = resynced;
    const randomIds = new Set<string>();
    for (let i = 0; i < packs.length - 3; i += 1) {
      const pick = selectNextThemePack(current, packs, (i + 4) * 1_000, () => 0);
      assert.equal(pick.source, 'random');
      assert.equal(pick.cycleReset, false);
      assert.equal(['pack-10', 'pack-03', 'pack-42'].includes(pick.pack.id), false);
      randomIds.add(pick.pack.id);
      current = pick.nextState;
    }
    assert.equal(randomIds.size, packs.length - 3);
    assert.equal(current.postedInCycle.length, packs.length);

    // 56th post resets the gate.
    const resetPick = selectNextThemePack(current, packs, 999_000, () => 0);
    assert.equal(resetPick.cycleReset, true);
  });

  it('lists every catalog pack alphabetically in the force-post picker and supports manual selection', () => {
    const samplePacks: CatalogPack[] = [
      { ...makePacks(1)[0]!, id: 'titanium', name: 'Titanium' },
      { ...makePacks(1)[0]!, id: 'aosp', name: 'AOSP' },
      { ...makePacks(1)[0]!, id: 'parasite', name: 'Parasite' },
      { ...makePacks(1)[0]!, id: 'picasso', name: 'Gangum Style' },
    ];
    const options = buildForcePostPackOptions(samplePacks);
    assert.equal(options.length, 5);
    assert.deepEqual(options[0], {
      label: 'Next in Queue / Randomizer (Auto)',
      value: FORCE_POST_NEXT_VALUE,
    });
    assert.deepEqual(
      options.slice(1).map((opt) => opt.label),
      ['AOSP', 'Gangum Style', 'Parasite', 'Titanium']
    );

    assert.equal(resolveSelectedFormValue(['parasite']), 'parasite');
    assert.equal(resolveSelectedFormValue('picasso'), 'picasso');
    assert.equal(resolveSelectedFormValue([]), undefined);
    assert.equal(resolveSelectedFormValue(undefined), undefined);

    let state = createInitialState();
    state = { ...state, themeQueue: ['titanium', 'parasite'] };
    const picked = selectSpecificThemePack(state, samplePacks, 'parasite', 12_345);
    assert.equal(picked.source, 'manual');
    assert.equal(picked.pack.id, 'parasite');
    assert.deepEqual(picked.nextState.themeQueue, ['titanium']);
    assert.deepEqual(picked.nextState.postedInCycle, ['parasite']);
    assert.equal(picked.nextState.lastThemePackId, 'parasite');
    assert.equal(picked.nextState.totalThemePosts, 1);

    assert.throws(() => selectSpecificThemePack(state, samplePacks, 'unknown-pack', 99_999));
  });

  it('parses queue input case-insensitively and ignores unknown entries', () => {
    const packs = makePacks(5);
    assert.deepEqual(parseQueueInput('PACK-05, nonexistent, Pack 2; pack-05', packs), [
      'pack-05',
      'pack-02',
    ]);
  });

  it('honors separate ON/OFF switches and default settings', () => {
    const defaults = normalizeConfig({});
    assert.equal(defaults.themeAutoPostEnabled, true);
    assert.equal(defaults.changelogAutoPostEnabled, true);
    assert.equal(defaults.postIntervalHours, 24);
    assert.equal(defaults.changelogDelayHours, 24);
    assert.equal(defaults.themeShareFlair, 'Theme Share');
    assert.equal(defaults.announcementFlair, 'Announcement');

    const themeOffOnly = normalizeConfig({
      themeAutoPostEnabled: false,
      changelogAutoPostEnabled: true,
    });
    assert.equal(themeOffOnly.themeAutoPostEnabled, false);
    assert.equal(themeOffOnly.changelogAutoPostEnabled, true);

    const changelogOffOnly = normalizeConfig({
      themeAutoPostEnabled: true,
      changelogAutoPostEnabled: false,
    });
    assert.equal(changelogOffOnly.themeAutoPostEnabled, true);
    assert.equal(changelogOffOnly.changelogAutoPostEnabled, false);
  });

  it('enforces theme post interval hours', () => {
    const start = Date.UTC(2026, 11, 5, 12, 0, 0);
    assert.equal(isThemePostDue(null, 24, start), true);
    assert.equal(isThemePostDue(start, 24, start + 23 * 3_600_000), false);
    assert.equal(isThemePostDue(start, 24, start + 24 * 3_600_000), true);
    assert.equal(isThemePostDue(start, 12, start + 12 * 3_600_000), true);
  });

  it('waits configured changelog delay hours (default 24h) and skips already-posted versions', () => {
    const t0 = Date.UTC(2026, 11, 5, 0, 0, 0);
    const entries: ChangelogEntry[] = [
      {
        version: '3.0.1',
        received_at: new Date(t0).toISOString(),
        changes: ['Faster theme switching'],
      },
      {
        version: '3.0.0',
        received_at: new Date(t0 - 48 * 3_600_000).toISOString(),
        changes: ['Already announced'],
      },
    ];

    // After 23 hours: not yet due at default 24h delay
    assert.equal(getDueChangelogs(entries, ['3.0.0'], 24, t0 + 23 * 3_600_000).length, 0);
    // After 24 hours: due
    const due = getDueChangelogs(entries, ['3.0.0'], 24, t0 + 24 * 3_600_000);
    assert.equal(due.length, 1);
    assert.equal(due[0]?.version, '3.0.1');
    // Lowering delay to 6h in settings makes it due after 6h
    assert.equal(getDueChangelogs(entries, ['3.0.0'], 6, t0 + 6 * 3_600_000).length, 1);
  });

  it('respects Reddit 20-image cap with 16 slides + Play badge', () => {
    const slides = makePacks(1)[0]!.slides;
    assert.equal(selectSlidesForPost(slides, true).length, 16);
    assert.ok(selectSlidesForPost(slides, true).length + 1 <= MAX_REDDIT_IMAGES);
    const twentySlides = Array.from({ length: 22 }, (_, i) => ({
      file: `${i}.png`,
      caption: `Slide ${i}`,
    }));
    assert.equal(selectSlidesForPost(twentySlides, true).length, 19);
    assert.equal(selectSlidesForPost(twentySlides, true).length + 1, MAX_REDDIT_IMAGES);
    assert.equal(selectSlidesForPost(twentySlides, false).length, 20);
  });

  it('matches flair templates case-insensitively', () => {
    const templates = [
      { id: 'flair-1', text: 'Theme Share' },
      { id: 'flair-2', text: 'Announcement' },
    ];
    assert.equal(matchFlairId(templates, 'theme share'), 'flair-1');
    assert.equal(matchFlairId(templates, 'Announcement'), 'flair-2');
    assert.equal(matchFlairId(templates, 'Missing'), undefined);
  });

  it('composes short jargon-free theme copy (no AI or design jargon) and factual changelog copy', () => {
    const pack = makePacks(1)[0]!;
    const config = normalizeConfig({
      playStoreUrl: 'https://play.google.com/store/apps/details?id=com.hexnext.themer',
    });

    const themeCopy = composeThemeCopy(pack, config);
    assert.match(themeCopy.title, /Pack 1/);
    assert.match(themeCopy.intro, /Pack 1/);
    assert.match(themeCopy.intro, /16 full-resolution previews/);
    assert.equal(themeCopy.footerHashtag, '#HexOneThemer');
    assert.equal(themeCopy.websiteLabel, 'Hex One Themer Website');
    assert.equal(themeCopy.websiteUrl, 'https://hex-one-themer.com/');
    assert.equal(
      themeCopy.playStoreUrl,
      'https://play.google.com/store/apps/details?id=com.hexnext.themer'
    );
    assert.ok(themeCopy.highlights.some((h) => h.includes('Flat Quick Panel icons')));
    assert.ok(themeCopy.highlights.some((h) => h.includes('103 custom application icons')));
    const noSlidesCopy = composeThemeCopy({ ...pack, slides: [] }, config);
    assert.doesNotMatch(noSlidesCopy.intro, /full-resolution previews/);

    const combinedText = [themeCopy.title, themeCopy.headline, themeCopy.intro, ...themeCopy.highlights]
      .join(' ')
      .toLowerCase();
    for (const forbidden of [
      'frro',
      'material 3',
      'rule-table',
      'seekbar',
      'token',
      'overlay',
      'engineered',
      'gemini',
      'ai-generated',
      'artificial intelligence',
    ]) {
      assert.equal(combinedText.includes(forbidden), false, `Copy should not contain ${forbidden}`);
    }
    assert.equal(/\bai\b/.test(combinedText), false, 'Theme copy must not mention AI');

    const changelogCopy = composeChangelogCopy(
      {
        version: '3.0.2',
        vector_module_version: '3.8',
        received_at: '2026-12-05T00:00:00Z',
        changes: ['Crisp new multicolor icons'],
      },
      config,
      '3.9',
      '3.7'
    );
    assert.match(changelogCopy.title, /3\.0\.2/);
    assert.equal(changelogCopy.vectorModuleLine, 'Latest Vector Module Version: v3.8 (Updated)');
    assert.equal(changelogCopy.footerHashtag, '#HexOneThemer');
    assert.equal(changelogCopy.websiteLabel, 'Hex One Themer Website');
    assert.deepEqual(changelogCopy.changes, ['Crisp new multicolor icons']);

    const changelogUnchanged = composeChangelogCopy(
      {
        version: '3.0.3',
        received_at: '2026-12-06T00:00:00Z',
        changes: ['Bug fixes'],
      },
      config,
      'v3.8',
      '3.8'
    );
    assert.equal(
      changelogUnchanged.vectorModuleLine,
      'Latest Vector Module Version: v3.8 (Unchanged)'
    );

    const changelogExplicitUnchanged = composeChangelogCopy(
      {
        version: '3.0.4',
        vector_module_version: 'v3.9',
        vector_module_updated: false,
        received_at: '2026-12-07T00:00:00Z',
        changes: ['Polish'],
      },
      config,
      undefined,
      null
    );
    assert.equal(
      changelogExplicitUnchanged.vectorModuleLine,
      'Latest Vector Module Version: v3.9 (Unchanged)'
    );

    const changelogDateUpdated = composeChangelogCopy(
      {
        version: '3.1.2',
        vector_module_version: '3.20',
        vector_module_updated: '2026-12-14',
        received_at: '2026-12-14T14:11:54Z',
        changes: ['Polish'],
      },
      config,
      undefined,
      null
    );
    assert.equal(
      changelogDateUpdated.vectorModuleLine,
      'Latest Vector Module Version: v3.20 (Updated)'
    );
  });

  it('validates settings inputs, devvit.json contract, and 55-pack catalog snapshot', () => {
    assert.equal(validateHoursRange(24, 1, 720, 'Interval'), undefined);
    assert.ok(validateHoursRange(0, 1, 720, 'Interval'));
    assert.equal(validateHttpsUrl('', true), undefined);
    assert.equal(validateHttpsUrl('https://play.google.com/store', true), undefined);
    assert.ok(validateHttpsUrl('http://insecure.example.com', true));
    assert.equal(validateSiteBaseUrl('https://hex-one-themer.com'), undefined);
    assert.equal(validateSiteBaseUrl('https://www.hex-one-themer.com'), undefined);
    assert.ok(validateSiteBaseUrl('https://example.com/hex-one-themer'));
    assert.ok(validateSiteBaseUrl(''));

    const devvitConfig = JSON.parse(
      readFileSync(new URL('../../devvit.json', import.meta.url), 'utf8')
    ) as {
      name: string;
      permissions: { http: { domains: string[] }; redis: boolean; media: boolean };
      settings: { subreddit: Record<string, { defaultValue: unknown }> };
      menu: { items: Array<{ label: string; endpoint: string }> };
      forms: Record<string, string>;
      dev: { subreddit: string };
    };

    assert.equal(devvitConfig.name, 'hex-next-bot');
    assert.equal(devvitConfig.dev.subreddit, 'hex_next_bot_dev');
    assert.equal(devvitConfig.permissions.redis, true);
    assert.equal(devvitConfig.permissions.media, true);
    assert.ok(devvitConfig.permissions.http.domains.includes('hex-one-themer.com'));
    assert.ok(devvitConfig.permissions.http.domains.includes('raw.githubusercontent.com'));
    assert.deepEqual(
      devvitConfig.menu.items.map((item) => item.endpoint),
      [
        '/internal/menu/open-queue-form',
        '/internal/menu/post-theme-now',
        '/internal/menu/check-changelogs-now',
        '/internal/menu/status',
        '/internal/menu/open-settings',
      ]
    );
    assert.equal(devvitConfig.forms.queueThemes, '/internal/form/queue-themes-submit');
    assert.equal(devvitConfig.forms.forcePostTheme, '/internal/form/force-post-theme-submit');
    assert.equal(devvitConfig.settings.subreddit.themeAutoPostEnabled?.defaultValue, true);
    assert.equal(devvitConfig.settings.subreddit.changelogAutoPostEnabled?.defaultValue, true);
    assert.equal(devvitConfig.settings.subreddit.changelogDelayHours?.defaultValue, 24);
    assert.equal(devvitConfig.settings.subreddit.themeShareFlair?.defaultValue, 'Theme Share');
    assert.equal(devvitConfig.settings.subreddit.announcementFlair?.defaultValue, 'Announcement');
    assert.equal(
      devvitConfig.settings.subreddit.playStoreUrl?.defaultValue,
      'https://play.google.com/store/apps/details?id=com.hexnext.themer'
    );

    const bundledSnapshot = JSON.parse(
      readFileSync(new URL('../data/catalog.snapshot.json', import.meta.url), 'utf8')
    ) as {
      packs: CatalogPack[];
    };
    assert.equal(bundledSnapshot.packs.length, 55);
    const hogwart = bundledSnapshot.packs.at(-1)!;
    assert.equal(hogwart.id, 'hogwart');
    assert.equal(hogwart.name, 'Harry Potter');
    assert.equal(hogwart.slides.length, 16);
    assert.equal(hogwart.slides[15]!.file, '16-app-icons.png');
    const ids = new Set(bundledSnapshot.packs.map((p) => p.id));
    assert.equal(ids.size, bundledSnapshot.packs.length);
    for (const expectedId of ['galaxy', 'parasite', 'aosp', 'picasso', 'dc']) {
      assert.ok(ids.has(expectedId), `Catalog snapshot missing ${expectedId}`);
    }

    // Verify force-post picker includes all 55 pack display names + Auto option.
    const pickerOptions = buildForcePostPackOptions(bundledSnapshot.packs);
    assert.equal(pickerOptions.length, bundledSnapshot.packs.length + 1);
    assert.equal(pickerOptions[0]?.value, FORCE_POST_NEXT_VALUE);
    assert.ok(pickerOptions.some((p) => p.value === 'hogwart' && p.label === 'Harry Potter'));

    const config = normalizeConfig({});
    for (const pack of bundledSnapshot.packs) {
      assert.ok(pack.description && pack.description.trim().length > 0, `Missing description for ${pack.id}`);
      const copy = composeThemeCopy(pack, config);
      const body = [copy.title, copy.headline, copy.intro, ...copy.highlights].join(' ').toLowerCase();
      assert.equal(/\b(frro|seekbar|gemini|ai)\b/.test(body), false, `Forbidden term in ${pack.id}`);
    }

    const allNames = bundledSnapshot.packs.map((pack) => pack.name).join(', ');
    assert.deepEqual(parseQueueInput(allNames, bundledSnapshot.packs), [...ids]);
    const firstPack = bundledSnapshot.packs[0]!;
    assert.ok(firstPack.artVersion && firstPack.artVersion.length >= 6);
    assert.equal(firstPack.slides.length, 16);
    assert.equal(firstPack.slides[0]!.file, '01-wallpaper.jpg');
    assert.equal(firstPack.slides[1]!.file, '02-icons-frameless-unique.png');
    assert.equal(firstPack.slides[2]!.file, '03-icons-frameless-universal.png');
    assert.equal(firstPack.slides[3]!.file, '04-icons-framed-unique.png');
    assert.equal(firstPack.slides[4]!.file, '05-icons-framed-universal.png');
    assert.equal(firstPack.slides[7]!.file, '08-settings-background-split.jpg');
    assert.equal(firstPack.slides[8]!.file, '09-qs-tiles-3d.png');
    assert.equal(firstPack.slides[9]!.file, '10-qs-tiles-flat.png');
    assert.equal(firstPack.slides[14]!.file, '15-more-custom-art.png');
    assert.equal(firstPack.slides[15]!.file, '16-app-icons.png');
    assert.match(firstPack.slides[0]!.hash ?? '', /^[0-9a-f]{8}$/);
  });

  it('cache-busts slide URLs and Redis keys when pack art version or slide hash changes', () => {
    const base = 'https://hex-one-themer.com';
    const v1 = buildSlideUploadItem(
      base,
      'galaxy',
      { file: '01-wallpaper.jpg', caption: 'Star Wars — Pack Wallpaper (Cover)', hash: 'aaa11111' },
      'v1pack00',
      '2026-12-12T00:00:00Z'
    );
    const v2 = buildSlideUploadItem(
      base,
      'galaxy',
      { file: '01-wallpaper.jpg', caption: 'Star Wars — Pack Wallpaper (Cover)', hash: 'bbb22222' },
      'v2pack00',
      '2026-12-12T00:00:00Z'
    );
    assert.equal(
      v1.url,
      'https://hex-one-themer.com/hex-next-bot/previews/galaxy/01-wallpaper.jpg?v=v1pack00-aaa11111'
    );
    const renamed = buildSlideUploadItem(
      base,
      'galaxy',
      { file: '01-wallpaper.jpg', caption: 'Star Wars — Pack Wallpaper (Cover)', hash: 'aaa11111' },
      'v1pack00',
      '2026-12-12T00:00:00Z',
      'Star Wars'
    );
    assert.notEqual(renamed.url, v1.url);
    assert.notEqual(renamed.cacheKeyToken, v1.cacheKeyToken);
    assert.notEqual(v1.url, v2.url);
    assert.notEqual(v1.cacheKeyToken, v2.cacheKeyToken);
    assert.ok(v1.cacheKeyToken.startsWith('hex_next_bot:slide_media:v2:'));
    assert.equal(
      resolveSlideVersionToken({}, undefined, '2026-12-12T00:00:00Z'),
      '2026-12-12T00:00:00Z'
    );
  });

  it('builds cache-busted JSON requests without RequestInit.cache across all publisher fetchers', () => {
    const plain = buildFreshJsonRequest('https://hex-one-themer.com/downloads/module.json', 1734000000123.9);
    assert.equal(plain.url, 'https://hex-one-themer.com/downloads/module.json?t=1734000000123');
    assert.equal(plain.init.headers['Cache-Control'], 'no-cache');
    assert.equal(plain.init.headers.Accept, 'application/json');
    assert.equal('cache' in plain.init, false);

    const withQuery = buildFreshJsonRequest('https://hex-one-themer.com/catalog.json?foo=1', 42);
    assert.equal(withQuery.url, 'https://hex-one-themer.com/catalog.json?foo=1&t=42');

    const publisherSrc = readFileSync(new URL('./publisher.ts', import.meta.url), 'utf8');
    assert.equal(publisherSrc.includes("cache: 'no-store'"), false);
    const uses = publisherSrc.match(/buildFreshJsonRequest\(/g) ?? [];
    assert.ok(uses.length >= 4, `Expected >=4 buildFreshJsonRequest calls in publisher.ts, got ${uses.length}`);
  });
});
