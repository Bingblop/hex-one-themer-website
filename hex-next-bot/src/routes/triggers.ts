import { Hono } from 'hono';
import { context } from '@devvit/web/server';
import type { OnAppInstallRequest, OnAppUpgradeRequest, OnCommentSubmitRequest } from '@devvit/web/shared';

export const triggers = new Hono();

triggers.post('/on-app-install', async (c) => {
  const input = (await c.req.json()) as OnAppInstallRequest;
  console.log(`Hex Next Bot installed on r/${context.subredditName}`, input.subreddit?.id ?? '');
  return c.json({ status: 'ok' }, 200);
});

triggers.post('/on-app-upgrade', async (c) => {
  const input = (await c.req.json()) as OnAppUpgradeRequest;
  console.log(`Hex Next Bot upgraded on r/${context.subredditName}`, input.subreddit?.id ?? '');
  return c.json({ status: 'ok' }, 200);
});

triggers.post('/on-comment-submit', async (c) => {
  const input = (await c.req.json()) as OnCommentSubmitRequest;
  if (input.author?.name === context.appName) {
    return c.json({ status: 'ignored_self' }, 200);
  }
  return c.json({ status: 'ok' }, 200);
});
