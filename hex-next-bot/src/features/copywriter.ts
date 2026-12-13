import type { RichTextBuilder } from '@devvit/web/server';
import { isVectorModuleUpdated, normalizeModuleVersion } from './logic.ts';
import type { BotConfig, CatalogPack, ChangelogEntry, UploadedImage } from './types.ts';

export interface ThemeCopyPlan {
  title: string;
  headline: string;
  intro: string;
  highlights: string[];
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

/**
 * Composes short, jargon-free showcase copy highlighting what the theme pack
 * looks like, its visual polish, and crisp icon quality across Dark & Light screens.
 */
export function composeThemeCopy(pack: CatalogPack, config: BotConfig): ThemeCopyPlan {
  const slideCount = Array.isArray(pack.slides) ? pack.slides.length : 0;
  const packLook =
    typeof pack.description === 'string' && pack.description.trim()
      ? pack.description.trim()
      : `${pack.name} brings bold colors, crisp high-detail multicolor icons, and a cohesive dark and light look across your phone.`;

  const highlights: string[] = [
    '4 multicolor icon styles — Frameless and Framed in both Unique and Universal looks, with sharp, vibrant icons across Settings, My Files, Power Menu, and more.',
    '3D & Flat Quick Panel icons — includes full sets of both vivid 3D tile icons and clean Flat Quick Panel icons.',
    '103 custom application icons — matching Samsung and Google app icons in this pack’s colors and style.',
    'Full Dark & Light coverage — matching wallpaper, keyboards, notification cards, Settings backgrounds and headers, multicolor status bar icons, switches, sliders, phone dialer, and lock screen art.',
  ];

  const intro =
    slideCount > 0
      ? `${packLook} Browse all ${slideCount} full-resolution previews below.`
      : packLook;

  return {
    title: `${pack.name} — Hex One Themer Theme Pack`,
    headline: `${pack.name} Theme Pack`,
    intro,
    highlights,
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

  rt.list({ ordered: false }, (list) => {
    for (const itemText of plan.highlights) {
      list.item((item) => {
        item.paragraph((p) => {
          p.text({ text: itemText });
        });
      });
    }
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
