import { randomBytes, timingSafeEqual } from 'node:crypto';
import { NextRequest, NextResponse } from 'next/server';

export const runtime = 'nodejs';

const SESSION_COOKIE = 'gfi_session';
const REFRESH_COOKIE = 'gfi_refresh';
const CSRF_COOKIE = 'gfi_csrf';
const SESSION_COOKIE_PATH = '/api/backend';
const SESSION_TTL_SECONDS = 60 * 60 * 24;
const REFRESH_TTL_SECONDS = 60 * 60 * 24 * 7;
const MAX_BODY_BYTES = 6 * 1024 * 1024;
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

function cookieOptions(httpOnly: boolean, maxAge = SESSION_TTL_SECONDS) {
  return {
    httpOnly,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax' as const,
    path: httpOnly ? SESSION_COOKIE_PATH : '/',
    maxAge,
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
    ...cookieOptions(true, 0),
    expires: new Date(0),
  });
  response.cookies.set(REFRESH_COOKIE, '', {
    ...cookieOptions(true, 0),
    expires: new Date(0),
  });
  response.cookies.set(CSRF_COOKIE, '', {
    ...cookieOptions(false, 0),
    expires: new Date(0),
  });
}

function setAuthCookies(response: NextResponse, accessToken: string, refreshToken?: string): void {
  response.cookies.set(SESSION_COOKIE, accessToken, cookieOptions(true, SESSION_TTL_SECONDS));
  if (refreshToken) {
    response.cookies.set(REFRESH_COOKIE, refreshToken, cookieOptions(true, REFRESH_TTL_SECONDS));
  }
  response.cookies.set(CSRF_COOKIE, randomBytes(32).toString('hex'), cookieOptions(false, SESSION_TTL_SECONDS));
}

async function handle(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { path } = await context.params;
  const routePath = path.join('/');
  const method = request.method.toUpperCase();

  if (routePath === 'csrf' && method === 'GET') {
    const token = randomBytes(32).toString('hex');
    const response = NextResponse.json({ token });
    response.cookies.set(CSRF_COOKIE, token, cookieOptions(false));
    return response;
  }

  if (UNSAFE_METHODS.has(method) && !validCsrfToken(request)) {
    return NextResponse.json({ detail: 'CSRF validation failed.' }, { status: 403 });
  }

  if (
    !['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'].includes(method)
    || !path.every((segment) => /^[A-Za-z0-9_-]+$/.test(segment))
    || path[0] !== 'api'
    || path[1] !== 'v1'
  ) {
    return NextResponse.json({ detail: 'Unsupported API route.' }, { status: 404 });
  }

  const contentLength = Number(request.headers.get('content-length') ?? '0');
  if (Number.isFinite(contentLength) && contentLength > MAX_BODY_BYTES) {
    return NextResponse.json({ detail: 'Request payload too large.' }, { status: 413 });
  }

  const origin = apiOrigin();
  const isLogout = routePath === 'api/v1/auth/logout' && method === 'POST';
  const isLogin = routePath === 'api/v1/auth/login' && method === 'POST';
  const isRefresh = routePath === 'api/v1/auth/refresh' && method === 'POST';

  if (isLogout && !origin) {
    const response = new NextResponse(null, { status: 204 });
    clearSessionCookies(response);
    return response;
  }
  if (!origin) {
    return NextResponse.json({ detail: 'Backend API origin is not configured.' }, { status: 503 });
  }

  const target = new URL(origin);
  target.pathname = `${origin.pathname.replace(/\/+$/, '')}/${routePath}`;
  target.search = request.nextUrl.search;

  const headers = new Headers();
  for (const headerName of ['accept', 'content-type', 'idempotency-key', 'if-none-match', 'range', 'x-request-id']) {
    const value = request.headers.get(headerName);
    if (value) headers.set(headerName, value);
  }
  const sessionToken = request.cookies.get(SESSION_COOKIE)?.value;
  const refreshCookie = request.cookies.get(REFRESH_COOKIE)?.value;
  if (sessionToken && !isLogin && !isRefresh) {
    headers.set('authorization', `Bearer ${sessionToken}`);
  }

  let body: Uint8Array | undefined;
  if (isLogout) {
    headers.set('content-type', 'application/json');
    body = Buffer.from(JSON.stringify({ refresh_token: refreshCookie ?? null }));
  } else if (isRefresh && refreshCookie) {
    headers.set('content-type', 'application/json');
    body = Buffer.from(JSON.stringify({ refresh_token: refreshCookie }));
  } else if (method !== 'GET' && method !== 'HEAD') {
    const raw = new Uint8Array(await request.arrayBuffer());
    if (raw.byteLength > MAX_BODY_BYTES) {
      return NextResponse.json({ detail: 'Request payload too large.' }, { status: 413 });
    }
    body = raw;
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body: body as BodyInit | undefined,
      cache: 'no-store',
      redirect: 'manual',
    });
  } catch (error) {
    console.error(
      'Backend proxy request failed.',
      error instanceof Error ? error.name : 'UnknownError',
    );
    if (isLogout) {
      const response = new NextResponse(null, { status: 204 });
      clearSessionCookies(response);
      return response;
    }
    return NextResponse.json({ detail: 'Backend API is unavailable.' }, { status: 502 });
  }

  if (isLogout) {
    const response = new NextResponse(null, { status: 204 });
    clearSessionCookies(response);
    return response;
  }

  if ((isLogin || isRefresh) && upstream.ok) {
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
    const nextRefresh =
      'refresh_token' in payload && typeof payload.refresh_token === 'string' && payload.refresh_token
        ? payload.refresh_token
        : undefined;

    const response = NextResponse.json(
      { authenticated: true, token_type: 'bearer' },
      { status: upstream.status },
    );
    setAuthCookies(response, payload.access_token, nextRefresh);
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
    clearSessionCookies(response);
  }

  return response;
}

export const GET = handle;
export const HEAD = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
