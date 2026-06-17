import type { Conversation } from '../types/chat';

/**
 * Seed data shown on first load before the user creates real conversations.
 * These illustrate what live backend responses look like in the UI.
 * Once the user has interacted with the real RAG pipeline, the store will
 * contain their actual query history (persisted to localStorage).
 */
export const mockConversations: Conversation[] = [
  {
    id: 'conv-1',
    title: 'Auth Service Outage Root Cause',
    updatedAt: '2m ago',
    messages: [
      {
        id: 'm1',
        role: 'user',
        timestamp: 'Today, 10:24 AM',
        content:
          'What was the root cause of the Auth Service outage on May 14, 2024 and which customers were impacted?',
      },
      {
        id: 'm2',
        role: 'assistant',
        timestamp: 'Today, 10:24 AM',
        content:
          'The root cause was **connection pool exhaustion** in the Redis cluster used by the session store. A traffic spike during the APAC region deploy caused the pool to exceed maximum connections, leading to increased error rates and failed authentications.\n\n**Impacted customers (partial list):**\n- Acme Corp\n- Globex Corporation\n- Initech\n- Umbrella Inc.\n\n**Impact duration:** 32 minutes\n**Start time:** 2024-05-14 09:41 UTC\n**End time:** 2024-05-14 10:13 UTC',
        citations: [
          { sourceId: 'INC-2034', title: 'INC-2034 Auth Service Outage Postmortem', type: 'Incident Report', score: 0.92 },
          { sourceId: 'AUTH-OVERVIEW', title: 'Auth Service Architecture Overview', type: 'Documentation', score: 0.89 },
          { sourceId: 'REDIS-RUNBOOK', title: 'Redis Cluster Runbook', type: 'Runbook', score: 0.87 },
        ],
        confidence: 0.91,
        queryType: 'multi_hop',
        cacheType: 'miss',
        latencyMs: 1420,
        telemetry: ['cache:miss', 'retrieved:128', 'reranked:12', 'classify:multi_hop'],
      },
    ],
    sourceCards: [
      { id: 'INC-2034', title: 'INC-2034 Auth Service Outage Postmortem', type: 'Incident Report', score: 0.92, snippet: 'Redis pool exhaustion during APAC deploy spike.', department: 'Platform' },
      { id: 'AUTH-OVERVIEW', title: 'Auth Service Architecture Overview', type: 'Documentation', score: 0.89, snippet: 'Auth depends on Redis, Postgres, and KMS.', department: 'Engineering' },
      { id: 'REDIS-RUNBOOK', title: 'Redis Cluster Runbook', type: 'Runbook', score: 0.87, snippet: 'How to inspect pool exhaustion and latency.', department: 'SRE' },
      { id: 'IMPACT', title: 'Customer Impact Analysis - May 14, 2024', type: 'Report', score: 0.85, snippet: 'Acme, Globex, Initech, Umbrella impacted for 32 min.', department: 'Customer Success' },
    ],
    queryAnalysis: {
      queryType: 'multi-hop',
      routing: 'Hybrid (Vector + Graph)',
      entities: ['Auth Service', 'Redis', 'Customers'],
      intent: 'Root Cause Analysis',
      confidence: 'High (0.91)',
      cacheType: 'miss',
    },
    retrievalStats: { totalRetrieved: 128, reranked: 12, finalContextTokens: 2143, latency: '1.42s' },
  },
  {
    id: 'conv-2',
    title: 'APAC Rate Limit Impact',
    updatedAt: '15m ago',
    messages: [
      {
        id: 'm1',
        role: 'user',
        timestamp: 'Today, 10:09 AM',
        content: 'Which enterprise customers would be exposed if we lowered APAC API rate limits from 1000 req/min to 500 req/min?',
      },
      {
        id: 'm2',
        role: 'assistant',
        timestamp: 'Today, 10:09 AM',
        content: 'Based on the customer usage telemetry and contract data, **3 enterprise customers** currently exceed 500 req/min in APAC during peak windows.\n\n| Customer | Peak (req/min) | Contract Tier |\n|---|---|---|\n| Acme Corp | 780 | Platinum |\n| Globex Corporation | 620 | Gold |\n| Initech | 510 | Gold |\n\nAll three customers are on SLA tiers that include committed API throughput guarantees. **Recommendation:** Notify the Customer Success team before any rate limit changes.',
        citations: [
          { sourceId: 'RATE-POLICY', title: 'API Rate Limiting Policy v2.3', type: 'Documentation', score: 0.91 },
          { sourceId: 'USAGE-REPORT', title: 'APAC Usage Analytics - Q2 2024', type: 'Report', score: 0.86 },
        ],
        confidence: 0.87,
        queryType: 'graph_heavy',
        cacheType: 'miss',
        latencyMs: 1080,
        telemetry: ['cache:miss', 'retrieved:76', 'reranked:10', 'classify:graph_heavy'],
      },
    ],
    sourceCards: [
      { id: 'RATE-POLICY', title: 'API Rate Limiting Policy v2.3', type: 'Documentation', score: 0.91, snippet: 'Enterprise Platinum tier: 2000 req/min committed.', department: 'Legal' },
      { id: 'USAGE-REPORT', title: 'APAC Usage Analytics - Q2 2024', type: 'Report', score: 0.86, snippet: 'Peak APAC traffic 02:00–06:00 UTC. Top consumers: Acme (780).', department: 'Analytics' },
    ],
    queryAnalysis: { queryType: 'graph-heavy', routing: 'GraphRAG (Neo4j)', entities: ['Rate Limit', 'APAC', 'Customers'], intent: 'Impact Analysis', confidence: 'High (0.87)', cacheType: 'miss' },
    retrievalStats: { totalRetrieved: 76, reranked: 10, finalContextTokens: 1544, latency: '1.08s' },
  },
  {
    id: 'conv-3',
    title: 'SSO Failures in Last 30 Days',
    updatedAt: '2h ago',
    messages: [
      {
        id: 'm1',
        role: 'user',
        timestamp: 'Today, 8:10 AM',
        content: 'Summarize all SSO-related failures in the last 30 days and recommend the safest fix.',
      },
      {
        id: 'm2',
        role: 'assistant',
        timestamp: 'Today, 8:10 AM',
        content: '**3 SSO-related incidents** in the last 30 days:\n\n**INC-2022 — SAML Token Expiry (14 min):** NTP clock skew exceeded SAML tolerance window.\n**INC-2027 — OIDC Redirect Loop (6 min):** Staging config pushed to production.\n**INC-2033 — Session Invalidation Race (22 min):** Redis session evicted before JWT refresh.\n\n**Safest fix:** Audit NTP configuration, set clock skew tolerance ≤ 2s. Add config validation in CI pipeline. Increase Redis session TTL buffer to 5 min above JWT expiry.',
        citations: [
          { sourceId: 'SSO-RUNBOOK', title: 'SSO Authentication Runbook', type: 'Runbook', score: 0.94 },
          { sourceId: 'INC-2022', title: 'INC-2022 SAML Token Expiry Postmortem', type: 'Incident Report', score: 0.91 },
        ],
        confidence: 0.92,
        queryType: 'multi_hop',
        cacheType: 'miss',
        latencyMs: 1290,
        telemetry: ['cache:miss', 'retrieved:88', 'reranked:9', 'classify:multi_hop'],
      },
    ],
    sourceCards: [
      { id: 'SSO-RUNBOOK', title: 'SSO Authentication Runbook', type: 'Runbook', score: 0.94, snippet: 'Common SSO failures: token expiry, redirect misconfiguration, session races.', department: 'SRE' },
      { id: 'INC-2022', title: 'INC-2022 SAML Token Expiry Postmortem', type: 'Incident Report', score: 0.91, snippet: 'NTP misconfiguration caused 8s clock skew.', department: 'Platform' },
    ],
    queryAnalysis: { queryType: 'multi-hop', routing: 'Hybrid (Vector + Graph)', entities: ['SSO', 'SAML', 'Redis'], intent: 'Incident Summary + Recommendation', confidence: 'High (0.92)', cacheType: 'miss' },
    retrievalStats: { totalRetrieved: 88, reranked: 9, finalContextTokens: 2047, latency: '1.29s' },
  },
  {
    id: 'conv-4',
    title: 'Customer Impact Analysis',
    updatedAt: '3h ago',
    messages: [],
    sourceCards: [],
    queryAnalysis: { queryType: '—', routing: '—', entities: [], intent: '—', confidence: '—' },
    retrievalStats: { totalRetrieved: 0, reranked: 0, finalContextTokens: 0, latency: '—' },
  },
];

export const EXAMPLE_QUERIES = [
  'Which customers are exposed if we change API rate limiting in APAC?',
  'Summarize the last 3 SSO failure incidents and recommend the safest fix.',
  'What does the Auth Service depend on and who are the key customers?',
  'Show me the Redis Cluster Runbook for connection pool exhaustion.',
];
