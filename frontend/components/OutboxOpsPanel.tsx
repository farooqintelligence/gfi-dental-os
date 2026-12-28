'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  RotateCcw,
  ServerCog,
} from 'lucide-react';
import {
  ApiError,
  getOutboxDeadLetters,
  getOutboxMetrics,
  replayAllOutboxDeadLetters,
  replayOutboxDeadLetter,
  type OutboxDeadLetterEvent,
  type OutboxMetrics,
} from '../lib/api';

function formatLag(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '—';
  return `${seconds.toFixed(1)}s`;
}

function formatTimestamp(iso: string | null): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString();
}

export default function OutboxOpsPanel() {
  const [metrics, setMetrics] = useState<OutboxMetrics | null>(null);
  const [deadLetters, setDeadLetters] = useState<OutboxDeadLetterEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [replayingEventId, setReplayingEventId] = useState<string | null>(null);
  const [replayingAll, setReplayingAll] = useState(false);
  const [eventTypeFilter, setEventTypeFilter] = useState('');
  const [bulkLimit, setBulkLimit] = useState('50');
  const [error, setError] = useState('');
  const [authRequired, setAuthRequired] = useState(false);
  const [successMessage, setSuccessMessage] = useState('');
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const loadOutboxData = useCallback(async () => {
    setRefreshing(true);
    try {
      const [nextMetrics, nextDeadLetters] = await Promise.all([
        getOutboxMetrics(),
        getOutboxDeadLetters(100, 0),
      ]);
      setMetrics(nextMetrics);
      setDeadLetters(nextDeadLetters);
      setError('');
      setAuthRequired(false);
      setLastUpdated(new Date());
    } catch (loadError) {
      const isUnauthorized = loadError instanceof ApiError && loadError.status === 401;
      setAuthRequired(isUnauthorized);
      setError(
        loadError instanceof Error ? loadError.message : 'Unable to load outbox metrics and dead letters.',
      );
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([getOutboxMetrics(), getOutboxDeadLetters(100, 0)])
      .then(([nextMetrics, nextDeadLetters]) => {
        if (!active) return;
        setMetrics(nextMetrics);
        setDeadLetters(nextDeadLetters);
        setError('');
        setAuthRequired(false);
        setLastUpdated(new Date());
      })
      .catch((loadError: unknown) => {
        if (!active) return;
        const isUnauthorized = loadError instanceof ApiError && loadError.status === 401;
        setAuthRequired(isUnauthorized);
        setError(
          loadError instanceof Error ? loadError.message : 'Unable to load outbox metrics and dead letters.',
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleReplaySingle(eventId: string) {
    if (replayingEventId || replayingAll) return;
    setReplayingEventId(eventId);
    setError('');
    setSuccessMessage('');
    try {
      const replayed = await replayOutboxDeadLetter(eventId);
      setSuccessMessage(`Re-queued dead-letter event ${replayed.event_id} for worker execution.`);
      await loadOutboxData();
    } catch (replayError) {
      const isUnauthorized = replayError instanceof ApiError && replayError.status === 401;
      setAuthRequired(isUnauthorized);
      setError(
        replayError instanceof Error ? replayError.message : `Unable to replay event ${eventId}.`,
      );
    } finally {
      setReplayingEventId(null);
    }
  }

  async function handleReplayAll() {
    if (replayingAll || replayingEventId) return;
    const parsedLimit = Number.parseInt(bulkLimit, 10);
    if (!Number.isInteger(parsedLimit) || parsedLimit < 1 || parsedLimit > 200) {
      setError('Replay limit must be an integer between 1 and 200.');
      return;
    }

    setReplayingAll(true);
    setError('');
    setSuccessMessage('');
    try {
      const filterValue = eventTypeFilter.trim();
      const result = await replayAllOutboxDeadLetters({
        event_type: filterValue || null,
        limit: parsedLimit,
      });
      if (result.replayed_count === 0) {
        setSuccessMessage(
          filterValue
            ? `No dead-letter events matched event type "${filterValue}".`
            : 'No dead-letter events were queued for replay.',
        );
      } else {
        setSuccessMessage(
          `Re-queued ${result.replayed_count} dead-letter event${result.replayed_count === 1 ? '' : 's'} for worker execution.`,
        );
      }
      await loadOutboxData();
    } catch (replayError) {
      const isUnauthorized = replayError instanceof ApiError && replayError.status === 401;
      setAuthRequired(isUnauthorized);
      setError(
        replayError instanceof Error ? replayError.message : 'Unable to replay dead-letter events.',
      );
    } finally {
      setReplayingAll(false);
    }
  }

  const metricCards = [
    {
      label: 'Pending',
      value: metrics ? String(metrics.pending_count) : '—',
      tone: 'text-white',
    },
    {
      label: 'Due Now',
      value: metrics ? String(metrics.due_pending_count) : '—',
      tone: metrics && metrics.due_pending_count > 0 ? 'text-amber-200' : 'text-white',
    },
    {
      label: 'Processing',
      value: metrics ? String(metrics.processing_count) : '—',
      tone: 'text-cyan-300',
    },
    {
      label: 'Dead Letters',
      value: metrics ? String(metrics.dead_letter_count) : '—',
      tone: metrics && metrics.dead_letter_count > 0 ? 'text-rose-300' : 'text-emerald-200',
    },
    {
      label: 'Published',
      value: metrics ? String(metrics.published_count) : '—',
      tone: 'text-emerald-200',
    },
    {
      label: 'Oldest Pending Lag (s)',
      value: metrics ? formatLag(metrics.oldest_pending_age_seconds) : '—',
      tone:
        metrics && metrics.oldest_pending_age_seconds !== null && metrics.oldest_pending_age_seconds > 60
          ? 'text-amber-200'
          : 'text-white',
    },
  ];

  const distinctEventTypes = Array.from(new Set(deadLetters.map((ev) => ev.event_type))).sort();

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-neutral-800 pb-4">
        <div>
          <div className="flex items-center gap-2 text-xs font-mono uppercase text-cyan-300">
            <ServerCog className="h-4 w-4" /> Governance Outbox Ops
          </div>
          <h2 className="mt-2 text-lg font-semibold text-white">Outbox Queue & Dead-Letter Recovery</h2>
          <p className="mt-1 text-xs text-neutral-400">
            Clinic-scoped queue depth, lag telemetry, and audited single or bulk dead-letter replay.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-[11px] font-mono text-neutral-500">
            {lastUpdated ? `Updated ${lastUpdated.toLocaleTimeString()}` : loading ? 'Loading...' : 'Not synced'}
          </span>
          <button
            type="button"
            onClick={() => void loadOutboxData()}
            disabled={loading || refreshing || replayingAll || replayingEventId !== null}
            className="inline-flex items-center gap-2 border border-neutral-700 bg-neutral-950 px-3 py-2 text-xs font-medium text-white hover:border-neutral-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </header>

      {successMessage && (
        <div
          role="status"
          className="flex items-start gap-2.5 border border-emerald-800 bg-emerald-950/30 p-3.5 text-xs text-emerald-200"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{successMessage}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 border border-rose-800 bg-rose-950/30 p-3.5 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <div className="space-y-1">
            <p>{error}</p>
            {authRequired && (
              <a href="/login" className="inline-block text-white underline underline-offset-4">
                Go to sign in
              </a>
            )}
          </div>
        </div>
      )}

      {/* Live Metrics Strip */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        {metricCards.map((card) => (
          <div key={card.label} className="border border-neutral-800 bg-neutral-950 p-4">
            <p className="text-[10px] font-mono uppercase tracking-wider text-neutral-500">{card.label}</p>
            <p className={`mt-2 text-2xl font-semibold tabular-nums ${card.tone}`}>
              {loading && !metrics ? (
                <Loader2 className="h-5 w-5 animate-spin text-neutral-500" />
              ) : (
                card.value
              )}
            </p>
          </div>
        ))}
      </div>

      {/* Recovery Controls */}
      <div className="flex flex-wrap items-end justify-between gap-4 border border-neutral-800 bg-neutral-950 p-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-neutral-300">
            Event type filter <span className="text-neutral-500">(optional)</span>
            <input
              type="text"
              list="outbox-event-types"
              value={eventTypeFilter}
              onChange={(event) => setEventTypeFilter(event.target.value)}
              placeholder="e.g. governance.workflow.execute"
              maxLength={120}
              className="mt-1.5 block w-64 border border-neutral-700 bg-black px-3 py-2 text-xs text-white placeholder-neutral-600 outline-none focus:border-neutral-400"
            />
            <datalist id="outbox-event-types">
              {distinctEventTypes.map((type) => (
                <option key={type} value={type} />
              ))}
            </datalist>
          </label>
          <label className="text-xs text-neutral-300">
            Batch limit
            <input
              type="number"
              min={1}
              max={200}
              value={bulkLimit}
              onChange={(event) => setBulkLimit(event.target.value)}
              className="mt-1.5 block w-24 border border-neutral-700 bg-black px-3 py-2 text-xs text-white outline-none focus:border-neutral-400"
            />
          </label>
        </div>

        <button
          type="button"
          onClick={() => void handleReplayAll()}
          disabled={loading || replayingAll || replayingEventId !== null || deadLetters.length === 0}
          className="inline-flex items-center gap-2 bg-white px-4 py-2 text-xs font-semibold text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {replayingAll ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RotateCcw className="h-3.5 w-3.5" />
          )}
          {replayingAll ? 'Replaying...' : 'Replay All Dead Letters'}
        </button>
      </div>

      {/* Dead-Letter Queue Table */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">Dead-Letter Queue</h3>
          <span className="text-[11px] font-mono text-neutral-500">
            {deadLetters.length} event{deadLetters.length === 1 ? '' : 's'} shown
          </span>
        </div>

        {loading && deadLetters.length === 0 ? (
          <div className="flex items-center gap-2 border border-neutral-800 bg-neutral-950 p-6 text-xs text-neutral-400">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading dead-letter queue...
          </div>
        ) : deadLetters.length === 0 ? (
          <div className="border border-neutral-800 bg-neutral-950 p-6 text-xs text-neutral-400">
            No dead-lettered outbox events for this clinic.
          </div>
        ) : (
          <div className="overflow-x-auto border border-neutral-800 bg-neutral-950">
            <table className="w-full min-w-[780px] text-left text-xs">
              <thead className="bg-black text-[10px] font-mono uppercase tracking-wider text-neutral-500">
                <tr>
                  <th className="px-4 py-3 font-medium">Event ID</th>
                  <th className="px-4 py-3 font-medium">Event Type</th>
                  <th className="px-4 py-3 font-medium">Aggregate ID</th>
                  <th className="px-4 py-3 text-right font-medium">Attempts</th>
                  <th className="px-4 py-3 font-medium">Last Error</th>
                  <th className="px-4 py-3 font-medium">Created At</th>
                  <th className="px-4 py-3 text-right font-medium">Action</th>
                </tr>
              </thead>
              <tbody>
                {deadLetters.map((ev) => {
                  const isRowReplaying = replayingEventId === ev.event_id;
                  return (
                    <tr key={ev.event_id} className="border-t border-neutral-800 text-neutral-300">
                      <td className="px-4 py-3 font-mono text-[11px] text-white">{ev.event_id}</td>
                      <td className="px-4 py-3 font-mono text-[11px]">{ev.event_type}</td>
                      <td className="px-4 py-3 font-mono text-[11px]">{ev.aggregate_id}</td>
                      <td className="px-4 py-3 text-right font-mono tabular-nums">{ev.attempts}</td>
                      <td className="max-w-xs truncate px-4 py-3 text-rose-200" title={ev.last_error ?? ''}>
                        {ev.last_error ?? '—'}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-neutral-400">
                        {formatTimestamp(ev.created_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => void handleReplaySingle(ev.event_id)}
                          disabled={replayingAll || replayingEventId !== null}
                          className="inline-flex items-center gap-1.5 border border-neutral-700 bg-black px-2.5 py-1.5 text-[11px] font-medium text-white hover:border-neutral-400 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {isRowReplaying ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <RotateCcw className="h-3 w-3" />
                          )}
                          {isRowReplaying ? 'Replaying' : 'Replay'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
