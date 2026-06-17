/**
 * API client for Atlas Forge.
 *
 * Security rules:
 *  - All paths are relative to the app origin (/api/v1/...).
 *  - In development, Vite proxies /api → http://localhost:8080.
 *  - In production, serve frontend and API from the same origin via a
 *    reverse proxy (nginx/Caddy). Never hardcode the backend URL here.
 *  - credentials: 'include' ensures httpOnly cookies are forwarded once
 *    auth is added. CSRF protection should be added server-side at that point.
 *  - API keys stay server-side only — never include them here.
 */

import type { BackendQueryResponse, BackendFeedbackRequest, BackendFeedbackResponse } from '../types/chat';

const API_BASE = '/api/v1';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const apiKey = import.meta.env.VITE_API_KEY ?? '';
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(apiKey ? { 'X-API-Key': apiKey } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error((body as { detail?: string }).detail ?? `HTTP ${res.status}: ${res.statusText}`);
  }

  return res.json() as Promise<T>;
}

export const api = {
  /**
   * POST /api/v1/query
   * Runs the full Atlas Forge agent pipeline.
   * Pass conversation_id for multi-turn context (LangGraph checkpoint state).
   */
  sendMessage: (payload: { query: string; conversation_id: string }) =>
    request<BackendQueryResponse>('/query', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  /**
   * POST /api/v1/feedback
   * Records thumbs-up/down feedback in Langfuse + Prometheus.
   */
  submitFeedback: (payload: BackendFeedbackRequest) =>
    request<BackendFeedbackResponse>('/feedback', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  /**
   * GET /api/v1/health
   * Liveness probe. Use this to detect whether the backend is reachable.
   */
  health: () =>
    request<{ status: string; version: string }>('/health'),

  /**
   * GET /api/v1/ingest/status
   * Check background ingestion pipeline status.
   */
  ingestStatus: () =>
    request<{ running: boolean; last_result: unknown }>('/ingest/status'),

  /**
   * POST /api/v1/ingest
   * Trigger corpus ingestion (background task).
   */
  triggerIngest: (payload?: { source_dir?: string; chunk_strategy?: string }) =>
    request<{ status: string; message: string }>('/ingest', {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),

  /**
   * POST /api/v1/eval/run
   * Trigger an evaluation run in the background.
   */
  triggerEval: (limit = 50) =>
    request<{ status: string; results: unknown }>('/eval/run', {
      method: 'POST',
      body: JSON.stringify({ limit }),
    }),

  /**
   * GET /api/v1/eval/results
   * Poll evaluation run results.
   */
  evalResults: () =>
    request<{ status: string; results: Record<string, number> | { error: string } | null }>('/eval/results'),

  /**
   * GET /api/v1/settings
   * Read system configuration (non-sensitive values only).
   */
  getSettings: () =>
    request<Record<string, unknown>>('/settings'),
};
