import { Hono } from 'hono';
import { serve } from '@hono/node-server';
import { createServer, getServerPort } from '@devvit/web/server';
import { forms } from './routes/forms.ts';
import { menu } from './routes/menu.ts';
import { scheduler } from './routes/scheduler.ts';
import { settingsRoutes } from './routes/settings.ts';
import { triggers } from './routes/triggers.ts';

const app = new Hono();

app.route('/internal/menu', menu);
app.route('/internal/form', forms);
app.route('/internal/scheduler', scheduler);
app.route('/internal/settings', settingsRoutes);
app.route('/internal/triggers', triggers);

serve({
  fetch: app.fetch,
  createServer,
  port: getServerPort(),
});
