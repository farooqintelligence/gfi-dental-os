import { randomBytes, timingSafeEqual } from 'node:crypto';
import { NextRequest, NextResponse } from 'next/server';

export const runtime = 'nodejs';

const SESSION_COOKIE = 'gfi_session';
const CSRF_COOKIE = 'gfi_csrf';
const SESSION_COOKIE_PATH = '/api/backend';
const SESSION_TTL_SECONDS = 60 * 60 * 24;
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const FORWARDED_RESPONSE_HEADERS = [
  'cache-control',
  'content-disposition',
  'content-type',
  'etag',
  'last-modified',
  'retry-after',
  'www-authenticate',
  'x-request-id',
];

type RouteContext = { params: Promise<{ path: string[] }> };

function csrfCookieOptions(httpOnly: boolean) {
  return {
    httpOnly,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax' as const,
    path: httpOnly ? SESSION_COOKIE_PATH : '/',
    maxAge: SESSION_TTL_SECONDS,
  };
}

function trustedOrigin(request: NextRequest): boolean {
  const origin = request.headers.get('origin');
  const configuredOrigin = process.env.APP_ORIGIN;
  if (!origin || (process.env.NODE_ENV === 'production' && !configuredOrigin)) return false;

  try {
    const expected = new URL(configuredOrigin ?? request.nextUrl.origin).origin;
    if (process.env.NODE_ENV === 'production' && !expected.startsWith('https://')) return false;
    return new URL(origin).origin === expected;
  } catch {
    return false;
  }
}

function validCsrfToken(request: NextRequest): boolean {
  if (!trustedOrigin(request)) return false;
  const cookie = request.cookies.get(CSRF_COOKIE)?.value;
  const header = request.headers.get('x-csrf-token');
  if (!cookie || !header) return false;

  const cookieBytes = Buffer.from(cookie);
  const headerBytes = Buffer.from(header);
  return cookieBytes.length === headerBytes.length && timingSafeEqual(cookieBytes, headerBytes);
}

function apiOrigin(): URL | null {
  const configuredOrigin = process.env.API_INTERNAL_URL
    ?? (process.env.NODE_ENV === 'development' ? 'http://127.0.0.1:8000' : undefined);
  if (!configuredOrigin) return null;

  try {
    const origin = new URL(configuredOrigin);
    if (
      !['http:', 'https:'].includes(origin.protocol)
      || (process.env.NODE_ENV === 'production' && origin.protocol !== 'https:')
      || origin.username
      || origin.password
      || origin.search
      || origin.hash
    ) return null;
    return origin;
  } catch {
    return null;
  }
}

function clearSessionCookies(response: NextResponse): void {
  response.cookies.set(SESSION_COOKIE, '', {
    ...csrfCookieOptions(true),
    maxAge: 0,
    expires: new Date(0),
  });
  response.cookies.set(CSRF_COOKIE, '', {
    ...csrfCookieOptions(false),
    maxAge: 0,
    expires: new Date(0),
  });
}

async function handle(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { path } = await context.params;
  const routePath = path.join('/');
  const method = request.method.toUpperCase();

  if (routePath === 'csrf' && method === 'GET') {
    const token = randomBytes(32).toString('hex');
    const response = NextResponse.json({ token });
    response.cookies.set(CSRF_COOKIE, token, csrfCookieOptions(false));
    return response;
  }

  if (UNSAFE_METHODS.has(method) && !validCsrfToken(request)) {
    return NextResponse.json({ detail: 'CSRF validation failed.' }, { status: 403 });
  }

  if (routePath === 'api/v1/auth/logout' && method === 'POST') {
    const response = new NextResponse(null, { status: 204 });
    clearSessionCookies(response);
    return response;
  }

  if (
    !['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'].includes(method)
    || !path.every((segment) => /^[A-Za-z0-9_-]+$/.test(segment))
    || path[0] !== 'api'
    || path[1] !== 'v1'
  ) {
    return NextResponse.json({ detail: 'Unsupported API route.' }, { status: 404 });
  }

  const origin = apiOrigin();
  if (!origin) {
    return NextResponse.json({ detail: 'Backend API origin is not configured.' }, { status: 503 });
  }

  const target = new URL(origin);
  target.pathname = `${origin.pathname.replace(/\/+$/, '')}/${routePath}`;
  target.search = request.nextUrl.search;

  const headers = new Headers();
  for (const headerName of ['accept', 'content-type', 'idempotency-key', 'if-none-match', 'range']) {
    const value = request.headers.get(headerName);
    if (value) headers.set(headerName, value);
  }
  const sessionToken = request.cookies.get(SESSION_COOKIE)?.value;
  const isLogin = routePath === 'api/v1/auth/login' && method === 'POST';
  if (sessionToken && !isLogin) headers.set('authorization', `Bearer ${sessionToken}`);

  let upstream: Response;
  try {
    const body = method === 'GET' || method === 'HEAD'
      ? undefined
      : new Uint8Array(await request.arrayBuffer());
    upstream = await fetch(target, {
      method,
      headers,
      body,
      cache: 'no-store',
      redirect: 'manual',
    });
  } catch (error) {
    console.error(
      'Backend proxy request failed.',
      error instanceof Error ? error.name : 'UnknownError',
    );
    return NextResponse.json({ detail: 'Backend API is unavailable.' }, { status: 502 });
  }

  if (isLogin && upstream.ok) {
    const payload: unknown = await upstream.clone().json().catch(() => null);
    if (
      !payload
      || typeof payload !== 'object'
      || !('access_token' in payload)
      || typeof payload.access_token !== 'string'
      || !payload.access_token
    ) {
      return NextResponse.json({ detail: 'Backend returned an invalid login response.' }, { status: 502 });
    }

    const response = NextResponse.json(
      { authenticated: true, token_type: 'bearer' },
      { status: upstream.status },
    );
    response.cookies.set(SESSION_COOKIE, payload.access_token, csrfCookieOptions(true));
    return response;
  }

  const responseHeaders = new Headers();
  for (const headerName of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.headers.get(headerName);
    if (value) responseHeaders.set(headerName, value);
  }
  const responseBody = method === 'HEAD' || upstream.status === 204 || upstream.status === 304
    ? null
    : new Uint8Array(await upstream.arrayBuffer());
  const response = new NextResponse(responseBody, {
    status: upstream.status,
    headers: responseHeaders,
  });

  if (upstream.status === 401 && !isLogin) {
    response.cookies.set(SESSION_COOKIE, '', {
      ...csrfCookieOptions(true),
      maxAge: 0,
      expires: new Date(0),
    });
  }

  return response;
}

export const GET = handle;
export const HEAD = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
