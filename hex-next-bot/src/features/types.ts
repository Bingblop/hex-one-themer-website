export interface PackColors {
  bg: string;
  card: string;
  ink: string;
  accent: string;
  second: string;
  qsTile?: string;
  "qs-light-on"?: string;
  "qs-light-off"?: string;
  "qs-dark-on"?: string;
  "qs-dark-off"?: string;
  page: string;
  pageCard: string;
  pageInk: string;
  pageAccent: string;
}

export interface SlideEntry {
  file: string;
  caption: string;
  hash?: string;
}

export interface PartCount {
  key: string;
  label: string;
  count: number;
}

export interface CatalogPack {
  id: string;
  name: string;
  description?: string;
  artVersion?: string;
  colors: PackColors;
  slides: SlideEntry[];
  surfaces: string[];
  partCounts: PartCount[];
}

export interface PreviewCatalog {
  generatedAt: string;
  totalPacks: number;
  playBadgePath: string;
  packs: CatalogPack[];
}

export interface ChangelogEntry {
  version: string;
  version_code?: number;
  vector_module_version?: string;
  vector_module_updated?: boolean | string;
  received_at: string;
  summary?: string;
  changes: string[];
  source_commit?: string;
}

export interface ChangelogQueueDocument {
  pending: ChangelogEntry[];
}

export interface BotConfig {
  themeAutoPostEnabled: boolean;
  changelogAutoPostEnabled: boolean;
  postIntervalHours: number;
  themeQueueRaw: string;
  changelogDelayHours: number;
  playStoreUrl: string;
  websiteUrl: string;
  themeShareFlair: string;
  announcementFlair: string;
  siteBaseUrl: string;
}

export interface BotState {
  postedInCycle: string[];
  themeQueue: string[];
  lastSeenSettingsQueue: string;
  lastThemePostAtMs: number | null;
  lastThemePackId: string | null;
  postedChangelogs: string[];
  lastAnnouncedVectorModuleVersion: string | null;
  totalThemePosts: number;
}

export interface UploadedImage {
  mediaUrl: string;
  caption: string;
}

export interface FlairTemplateLike {
  id: string;
  text: string;
}

export interface PublishOutcome {
  posted: boolean;
  reason?: string;
  detail?: string;
  postId?: string;
  postUrl?: string;
  packId?: string;
  packName?: string;
  cycleReset?: boolean;
  version?: string;
}
