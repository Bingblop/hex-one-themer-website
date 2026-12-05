import { Hono } from 'hono';
import type { SettingsValidationRequest, SettingsValidationResponse } from '@devvit/web/shared';
import {
  validateHoursRange,
  validateHttpsUrl,
  validateSiteBaseUrl,
} from '../features/logic.ts';

export const settingsRoutes = new Hono();

settingsRoutes.post('/validate-interval', async (c) => {
  const body = (await c.req.json()) as SettingsValidationRequest<number>;
  const error = validateHoursRange(body.value, 1, 720, 'Theme Post Frequency (Hours)');
  const response: SettingsValidationResponse = error
    ? { success: false, error }
    : { success: true };
  return c.json(response, 200);
});

settingsRoutes.post('/validate-delay', async (c) => {
  const body = (await c.req.json()) as SettingsValidationRequest<number>;
  const error = validateHoursRange(body.value, 0, 720, 'Changelog Post Delay (Hours)');
  const response: SettingsValidationResponse = error
    ? { success: false, error }
    : { success: true };
  return c.json(response, 200);
});

settingsRoutes.post('/validate-url', async (c) => {
  const body = (await c.req.json()) as SettingsValidationRequest<string>;
  const error = validateHttpsUrl(body.value, true);
  const response: SettingsValidationResponse = error
    ? { success: false, error }
    : { success: true };
  return c.json(response, 200);
});

settingsRoutes.post('/validate-site-url', async (c) => {
  const body = (await c.req.json()) as SettingsValidationRequest<string>;
  const error = validateSiteBaseUrl(body.value);
  const response: SettingsValidationResponse = error
    ? { success: false, error }
    : { success: true };
  return c.json(response, 200);
});
