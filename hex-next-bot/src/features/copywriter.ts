import type { RichTextBuilder } from '@devvit/web/server';
import { isVectorModuleUpdated, normalizeModuleVersion } from './logic.ts';
import type { BotConfig, CatalogPack, ChangelogEntry, UploadedImage } from './types.ts';

export interface ThemeCopyPlan {
  title: string;
  headline: string;
  intro: string;
  techSpecs: string[];
  paletteSummary: string;
  footerHashtag: string;
  websiteLabel: string;
  websiteUrl: string;
  playStoreUrl: string;
}

export interface ChangelogCopyPlan {
  title: string;
  headline: string;
  intro: string;
  vectorModuleLine?: string;
  changes: string[];
  footerHashtag: string;
  websiteLabel: string;
  websiteUrl: string;
  playStoreUrl: string;
}

function totalArtworkCount(pack: CatalogPack): number {
  return (pack.partCounts || []).reduce((acc, part) => acc + (Number(part?.count) || 0), 0);
}

/**
 * Generates factual, high-craft technical copy highlighting the pack name,
 * verified #Hex Next overlay architecture, multicolor icon inventory, and
 * exact footer links.
 */
export function composeThemeCopy(pack: CatalogPack, config: BotConfig): ThemeCopyPlan {
  const iconTotal = totalArtworkCount(pack);
  const partBreakdown = (pack.partCounts || [])
    .filter((p) => p && p.count > 0)
    .map((p) => `${p.count} ${p.label}`)
    .join(' · ');

  const surfacesList =
    Array.isArray(pack.surfaces) && pack.surfaces.length > 0
      ? pack.surfaces.join(', ')
      : 'Full-Bleed Wallpaper, Notification Cards, Settings Backgrounds & Headers, Samsung Keyboard, and Phone Dialer';

  const slideCount = Array.isArray(pack.slides) && pack.slides.length > 0 ? pack.slides.length : 14;
  const techSpecs: string[] = [
    `All 4 Multicolor Icon Styles Included Per Pack (${iconTotal}+ unique slots per pack): ${partBreakdown || 'Settings icons, My Files icons, Quick Panel glyphs, Power Menu, Navigation Bar, App Info buttons, and Lock Screen fingerprint art'} — shown in Frameless Icons (Unique), Frameless Icons (Universal / Generic), Framed Icons (Unique), and Framed Icons (Universal / Generic), including all 31 Settings dashboard icons plus cross-app samples.`,
    `Complete Dual-Mode Surface Coverage: ${surfacesList} engineered for both Dark and Light One UI modes.`,
    'Custom Pack Switches, SeekBar Scrubbers, One UI Pack-Art Switches, Checkboxes, Radios & Volume/Brightness Bars: includes Dark & Light custom switches, sculpted SeekBar scrubbers, One UI pill switches with pack art, custom checkboxes/radios, dialog box frames, and matching slider tracks.',
    'Native FRRO Overlay Compilation with Per-Role Material 3 Expressive Surface Separation: maps background container tokens independently from elevated card surfaces to preserve contrast across Samsung and Material apps.',
    'Multi-Version One UI Rule-Table Architecture: compiled with verified target maps spanning Samsung One UI 7, 8, 8.5, 9, and 9.5.',
  ];

  const paletteSummary =
    `Dark Palette: Background ${pack.colors.bg} · Card ${pack.colors.card} · Primary Accent ${pack.colors.accent} · Secondary Accent ${pack.colors.second} | ` +
    `Light Palette: Page ${pack.colors.page} · Card ${pack.colors.pageCard} · Accent ${pack.colors.pageAccent}`;

  return {
    title: `${pack.name} — Hex One Themer Multicolor Custom Art Theme Pack`,
    headline: `${pack.name} Theme Pack Showcase`,
    intro: `Spotlight on ${pack.name}, a complete multicolor custom artwork theme pack crafted for Samsung One UI with Hex One Themer. Browse all ${slideCount} clean, full-resolution artwork cards below — starting with the pack wallpaper cover, followed by all 4 multicolor icon styles (Frameless & Framed, Unique & Universal), Dark & Light stacked Settings Header + Notification + Samsung Keyboard art, Dark | Light split Settings backgrounds, 3D Quick Panel tiles, Lock Screen clock/icons/fingerprint animation, PIN & Pattern art, Dark & Light switches/checkboxes/scrubbers, multicolor Status Bar icons, and Phone Dialer + Volume/Brightness bars + Nav Bar + Popup Dialog boxes.`,
    techSpecs,
    paletteSummary,
    footerHashtag: '#HexOneThemer',
    websiteLabel: 'Hex One Themer Website',
    websiteUrl: config.websiteUrl,
    playStoreUrl: config.playStoreUrl,
  };
}

export function composeChangelogCopy(
  entry: ChangelogEntry,
  config: BotConfig,
  latestVectorModuleVersion?: string,
  previousVectorModuleVersion: string | null = null
): ChangelogCopyPlan {
  const version = String(entry.version ?? '').trim();
  const changes = (Array.isArray(entry.changes) ? entry.changes : [])
    .map((line) => String(line ?? '').trim())
    .filter(Boolean);
  const intro =
    entry.summary?.trim() ||
    `Hex One Themer v${version} is rolling out on Google Play! Here is everything new in this release:`;
  const normalizedModuleVersion =
    normalizeModuleVersion(entry.vector_module_version) ??
    normalizeModuleVersion(latestVectorModuleVersion);
  const vectorModuleLine = normalizedModuleVersion
    ? `Latest Vector Module Version: v${normalizedModuleVersion} (${
        isVectorModuleUpdated(
          normalizedModuleVersion,
          previousVectorModuleVersion,
          entry.vector_module_updated
        )
          ? 'Updated'
          : 'Unchanged'
      })`
    : undefined;

  return {
    title: `Hex One Themer v${version} Update — What's New!`,
    headline: `Hex One Themer v${version} Release Notes`,
    intro,
    ...(vectorModuleLine ? { vectorModuleLine } : {}),
    changes:
      changes.length > 0
        ? changes
        : ['Fresh improvements, polish, and compatibility updates across One UI 7, 8, 8.5, 9, and 9.5.'],
    footerHashtag: '#HexOneThemer',
    websiteLabel: 'Hex One Themer Website',
    websiteUrl: config.websiteUrl,
    playStoreUrl: config.playStoreUrl,
  };
}

function appendFooter(
  rt: RichTextBuilder,
  footerHashtag: string,
  websiteLabel: string,
  websiteUrl: string,
  playStoreUrl: string,
  playBadgeImage?: UploadedImage
): void {
  rt.horizontalRule();

  // Separate blank-line paragraph at the bottom containing #HexOneThemer, clickable
  // "Hex One Themer Website" link, and clickable Google Play Store link.
  rt.paragraph((p) => {
    p.text({ text: `${footerHashtag} · ` });
    p.link({ text: websiteLabel, url: websiteUrl });
    if (playStoreUrl) {
      p.text({ text: ' · ' });
      p.link({ text: 'Get it on Google Play', url: playStoreUrl });
    }
  });

  if (playStoreUrl && playBadgeImage) {
    rt.image({
      mediaUrl: playBadgeImage.mediaUrl,
      caption: `Get Hex One Themer on Google Play — ${playStoreUrl}`,
    });
  }
}

export function buildThemeRichText(
  rt: RichTextBuilder,
  plan: ThemeCopyPlan,
  uploadedSlides: readonly UploadedImage[],
  playBadgeImage?: UploadedImage
): RichTextBuilder {
  rt.heading({ level: 2 }, (h) => {
    h.rawText(plan.headline);
  });

  rt.paragraph((p) => {
    p.text({ text: plan.intro });
  });

  rt.heading({ level: 3 }, (h) => {
    h.rawText('Technical Specifications & Artwork Inventory');
  });

  rt.list({ ordered: false }, (list) => {
    for (const spec of plan.techSpecs) {
      list.item((item) => {
        item.paragraph((p) => {
          p.text({ text: spec });
        });
      });
    }
    list.item((item) => {
      item.paragraph((p) => {
        p.text({ text: plan.paletteSummary });
      });
    });
  });

  for (const slide of uploadedSlides) {
    rt.image({
      mediaUrl: slide.mediaUrl,
      caption: slide.caption,
    });
  }

  appendFooter(
    rt,
    plan.footerHashtag,
    plan.websiteLabel,
    plan.websiteUrl,
    plan.playStoreUrl,
    playBadgeImage
  );

  return rt;
}

export function buildChangelogRichText(
  rt: RichTextBuilder,
  plan: ChangelogCopyPlan,
  playBadgeImage?: UploadedImage
): RichTextBuilder {
  rt.heading({ level: 2 }, (h) => {
    h.rawText(plan.headline);
  });

  rt.paragraph((p) => {
    p.text({ text: plan.intro });
  });

  if (plan.vectorModuleLine) {
    rt.paragraph((p) => {
      p.text({ text: plan.vectorModuleLine! });
    });
  }

  rt.list({ ordered: false }, (list) => {
    for (const itemText of plan.changes) {
      list.item((item) => {
        item.paragraph((p) => {
          p.text({ text: itemText });
        });
      });
    }
  });

  appendFooter(
    rt,
    plan.footerHashtag,
    plan.websiteLabel,
    plan.websiteUrl,
    plan.playStoreUrl,
    playBadgeImage
  );

  return rt;
}
