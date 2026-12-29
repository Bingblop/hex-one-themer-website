import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { parseSavedLogin, resolveLogin, savedLoginFile } from './reddit_login.mjs';

const NOW = Date.UTC(2026, 11, 29, 12);
const HOUR = 60 * 60 * 1000;
const login = (over = {}) => ({
  accessToken: 'access-SECRET',
  refreshToken: 'refresh-SECRET',
  expiresAt: NOW + 20 * HOUR,
  scope: '*',
  tokenType: 'bearer',
  ...over,
});
const accept = async () => {};
const never = async () => assert.fail('must not be called');
const noSecret = (notes) => assert.doesNotMatch(notes.join('\n'), /SECRET/);

describe('parseSavedLogin', () => {
  const file = savedLoginFile(login(), true);

  it('reads the file as it is, wrapped, quoted, and copied along with its command', () => {
    const wrapped = file.replace(/(.{40})/g, '$1\r\n');
    for (const raw of [file, wrapped, `\ufeff${file}\n`, `'${file}'`, `$ cat token\n${file}\n$ `]) {
      assert.deepEqual(parseSavedLogin(raw), { token: login(), copyPaste: true });
    }
  });

  it('reads the older form without JSON around it', () => {
    const old = Buffer.from(JSON.stringify(login())).toString('base64');
    assert.deepEqual(parseSavedLogin(old), { token: login(), copyPaste: false });
  });

  it('names what is wrong without quoting the login', () => {
    const cases = [
      ['', /empty/],
      [file.slice(0, -30), /incomplete/],
      ['access-SECRET', /not the content/],
      ['{"access":"SECRET"}', /no "token" field/],
      [savedLoginFile(login({ refreshToken: undefined }), false), /missing: refreshToken/],
      [savedLoginFile(login({ scope: 'identity' }), false), /full access/],
    ];
    for (const [raw, expected] of cases) {
      const { problem } = parseSavedLogin(raw);
      assert.match(problem, expected);
      noSecret([problem]);
    }
  });
});

describe('resolveLogin', () => {
  it('uses a login that still runs without renewing it', async () => {
    const raw = savedLoginFile(login(), false);
    const result = await resolveLogin({ raw, refresh: never, check: accept, now: NOW });
    assert.deepEqual(result.token, login());
    noSecret(result.notes);
  });

  it('renews a copy-paste login that the CLI saved without its mark, and keeps the mark', async () => {
    const raw = savedLoginFile(login({ expiresAt: NOW - HOUR }), false);
    const tried = [];
    const refresh = async (copyPaste) => {
      tried.push(copyPaste);
      if (!copyPaste) throw new Error('HTTP error 400: Bad Request refresh-SECRET');
      return login({ accessToken: 'new-SECRET' });
    };
    const result = await resolveLogin({ raw, refresh, check: accept, now: NOW });
    assert.deepEqual(tried, [false, true]);
    assert.equal(result.copyPaste, true);
    assert.equal(result.token.accessToken, 'new-SECRET');
    assert.match(result.notes.join('\n'), /HTTP 400/);
    noSecret(result.notes);
  });

  it('gives only status codes when Reddit refuses everything', async () => {
    const refuse = async () => {
      throw new Error('Failed: 401 access-SECRET');
    };
    const raw = savedLoginFile(login(), false);
    const result = await resolveLogin({ raw, refresh: refuse, check: refuse, now: NOW });
    assert.equal(result.token, undefined);
    assert.equal(result.notes.length, 3);
    noSecret(result.notes);
  });
});
