import { errorFromResponse } from './errors';

export type QueryValue = string | number | boolean | null | undefined;

export interface HttpClientOptions {
  /** Base URL that already includes the version prefix, e.g. `/api/proxy`. */
  baseUrl: string;
  /** Static bearer token, or a resolver for server-side rendering. */
  token?: string | (() => string | Promise<string | undefined> | undefined);
  fetchImpl?: typeof fetch;
  defaultHeaders?: Record<string, string>;
}

export interface RequestOptions {
  query?: Record<string, QueryValue>;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Skip JSON parsing and hand back the raw response (blobs, streams). */
  raw?: boolean;
  cache?: RequestCache;
}

export function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) return '';
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue;
    params.set(key, String(value));
  }
  const encoded = params.toString();
  return encoded ? `?${encoded}` : '';
}

export class HttpClient {
  private readonly baseUrl: string;
  private readonly tokenSource: HttpClientOptions['token'];
  private readonly fetchImpl: typeof fetch;
  private readonly defaultHeaders: Record<string, string>;

  constructor(options: HttpClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/$/, '');
    this.tokenSource = options.token;
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
    this.defaultHeaders = options.defaultHeaders ?? {};
  }

  url(path: string, query?: Record<string, QueryValue>): string {
    const suffix = path.startsWith('/') ? path : `/${path}`;
    return `${this.baseUrl}${suffix}${buildQuery(query)}`;
  }

  private async authHeader(): Promise<Record<string, string>> {
    const token =
      typeof this.tokenSource === 'function' ? await this.tokenSource() : this.tokenSource;
    return token ? { authorization: `Bearer ${token}` } : {};
  }

  async request(method: string, path: string, options: RequestOptions = {}): Promise<Response> {
    const headers: Record<string, string> = {
      accept: 'application/json',
      ...this.defaultHeaders,
      ...(await this.authHeader()),
      ...options.headers,
    };

    let body: BodyInit | undefined;
    if (options.body !== undefined) {
      if (options.body instanceof FormData || options.body instanceof Blob) {
        body = options.body;
      } else {
        headers['content-type'] = 'application/json';
        body = JSON.stringify(options.body);
      }
    }

    const init: RequestInit = { method, headers, body };
    if (options.signal) init.signal = options.signal;
    if (options.cache) init.cache = options.cache;

    const response = await this.fetchImpl(this.url(path, options.query), init);
    if (!response.ok) {
      throw await errorFromResponse(response);
    }
    return response;
  }

  async json<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const response = await this.request(method, path, options);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  get<T>(path: string, options?: RequestOptions): Promise<T> {
    return this.json<T>('GET', path, options);
  }

  post<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.json<T>('POST', path, { ...options, body });
  }

  patch<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.json<T>('PATCH', path, { ...options, body });
  }

  delete<T>(path: string, options?: RequestOptions): Promise<T> {
    return this.json<T>('DELETE', path, options);
  }
}
