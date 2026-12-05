import { Hono } from 'hono';
import { runHourlyCheck } from '../features/publisher.ts';

export const scheduler = new Hono();

scheduler.post('/hourly-check', async (c) => {
  try {
    const result = await runHourlyCheck();
    return c.json({ status: 'ok', ...result }, 200);
  } catch (error) {
    console.error('Hourly scheduler check failed:', error);
    return c.json(
      {
        status: 'error',
        message: error instanceof Error ? error.message : 'Unknown scheduler error',
      },
      500
    );
  }
});
