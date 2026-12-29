// Prepares the saved Reddit login for the Devvit CLI on a CI runner and says why it is refused.
//
// Two things the CLI (0.15.9) does make this necessary:
//  - `devvit login --copy-paste` saves the login without its `copyPaste` mark. The login then works
//    until its first access token runs out, and every later refresh goes to the wrong Reddit client.
//  - `devvit whoami` answers "Not currently logged in" for every cause.
//
// The log of a public repository is public. Nothing here may print a login, a part of it, or text
// that came from one: only the fixed sentences below, field names, HTTP status codes and times.
import { mkdir, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const TEXT_FIELDS = ['accessToken', 'refreshToken', 'scope'];
const FRESH_FOR_MS = 15 * 60 * 1000;

function parseJson(text) {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/** Reads a pasted `~/.devvit/token`, also when the paste wrapped its lines or brought text along. */
export function parseSavedLogin(raw) {
  const text = (raw ?? '').replace(/[\s\u200b\ufeff]+/g, '');
  if (!text) return { problem: 'it is empty' };

  const start = text.indexOf('{');
  const end = text.lastIndexOf('}');
  let encoded = text.replace(/^['"]|['"]$/g, '');
  let copyPaste = false;
  if (start !== -1) {
    const outer = end > start ? parseJson(text.slice(start, end + 1)) : undefined;
    if (!outer) return { problem: 'its JSON is incomplete, so part of the file is missing' };
    if (typeof outer.token !== 'string') return { problem: 'its JSON has no "token" field' };
    encoded = outer.token;
    copyPaste = outer.copyPaste === true;
  }

  const token = parseJson(Buffer.from(encoded, 'base64').toString('utf8'));
  if (!token || typeof token !== 'object') {
    return { problem: 'it is not the content of a ~/.devvit/token file, or part of it is missing' };
  }
  const missing = TEXT_FIELDS.filter((field) => typeof token[field] !== 'string' || !token[field]);
  if (typeof token.expiresAt !== 'number') missing.push('expiresAt');
  if (token.tokenType !== 'bearer') missing.push('tokenType');
  if (missing.length) return { problem: `these fields are missing: ${missing.join(', ')}` };
  if (!token.scope.split(':').includes('*')) {
    return { problem: 'it does not carry the full access that "devvit login" asks for' };
  }
  return { token, copyPaste };
}

/** Only a status code leaves an error, never its message. */
function reason(error) {
  const status = /\b([1-5]\d\d)\b/.exec(String(error?.message ?? error))?.[1];
  return status ? `HTTP ${status}` : 'no usable answer';
}

function timeOf(ms) {
  const date = new Date(ms);
  return Number.isNaN(date.getTime()) ? 'an unreadable time' : date.toISOString();
}

/**
 * Finds a login Reddit accepts. `refresh(copyPaste, refreshToken)` returns a new token and
 * `check(token)` throws when Reddit does not accept it.
 */
export async function resolveLogin({ raw, refresh, check, now = Date.now() }) {
  const saved = parseSavedLogin(raw);
  if (saved.problem) return { notes: [`It can't be read: ${saved.problem}.`] };

  const notes = [];
  const { token } = saved;
  if (token.expiresAt > now + FRESH_FOR_MS) {
    try {
      await check(token);
      notes.push(`Reddit accepts it. Its access token runs until ${timeOf(token.expiresAt)}.`);
      return { token, copyPaste: saved.copyPaste, notes };
    } catch (error) {
      notes.push(`Reddit refused its access token (${reason(error)}).`);
    }
  } else {
    notes.push(`Its access token ran out at ${timeOf(token.expiresAt)}.`);
  }

  for (const copyPaste of [saved.copyPaste, !saved.copyPaste]) {
    const kind = copyPaste ? 'copy-paste login' : 'browser login';
    try {
      const renewed = await refresh(copyPaste, token.refreshToken);
      await check(renewed);
      notes.push(`Reddit renewed it as a ${kind}.`);
      if (renewed.refreshToken !== token.refreshToken) {
        notes.push('Reddit also replaced its refresh token, so the saved secret may not work again.');
      }
      return { token: renewed, copyPaste, notes };
    } catch (error) {
      notes.push(`Reddit refused to renew it as a ${kind} (${reason(error)}).`);
    }
  }
  return { notes };
}

/** The file the CLI reads. It keeps the `copyPaste` mark, so the CLI can renew the login itself. */
export function savedLoginFile(token, copyPaste) {
  return JSON.stringify({
    token: Buffer.from(JSON.stringify(token)).toString('base64'),
    copyPaste,
  });
}

async function main() {
  // The CLI prefers this variable over the file, and must not see the unrepaired login.
  const secrets = ['DEVVIT_AUTH_TOKEN', 'DEVVIT_TOKEN'].map((name) => [name, process.env[name]]);
  delete process.env.DEVVIT_AUTH_TOKEN;

  const [{ AUTH_CONFIG }, { fetchR2OAuthRefresh }, { StoredToken }, { fetchUserInfo }, config] =
    await Promise.all([
      import('@devvit/cli/util/auth.js'),
      import('@devvit/cli/lib/http/oauth.js'),
      import('@devvit/cli/lib/auth/StoredToken.js'),
      import('@devvit/cli/util/r2Api/user.js'),
      import('@devvit/cli/lib/config.js'),
    ]);
  const refresh = async (copyPaste, refreshToken) =>
    StoredToken.fromGrant(await fetchR2OAuthRefresh(AUTH_CONFIG, copyPaste, refreshToken)).toJSON();
  const check = async (token) => {
    const user = await fetchUserInfo(token);
    if (!user.ok) throw new Error(user.error);
  };

  for (const [name, raw] of secrets) {
    if (!raw) {
      console.log(`${name}: not set in this repository.`);
      continue;
    }
    const login = await resolveLogin({ raw, refresh, check });
    for (const note of login.notes) console.log(`${name}: ${note}`);
    if (login.token) {
      const dir = config.DOT_DEVVIT_DIR_FILENAME;
      await mkdir(dir, { recursive: true, mode: 0o700 });
      await writeFile(path.join(dir, 'token'), savedLoginFile(login.token, login.copyPaste), {
        mode: 0o600,
      });
      console.log(`Using the login from ${name}.`);
      return;
    }
  }
  console.log(
    "::error::Reddit accepts no saved login. The lines above say why. Run 'npx devvit login' again and replace the DEVVIT_AUTH_TOKEN secret with the complete content of ~/.devvit/token.",
  );
  process.exitCode = 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    console.log(`::error::The Reddit login check stopped (${reason(error)}).`);
    process.exitCode = 1;
  });
}
