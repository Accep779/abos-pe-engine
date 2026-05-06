/**
 * Database Stress Test Script
 *
 * Tests database connection pool under heavy load.
 * Simulates many concurrent operations that hit the database.
 *
 * Usage:
 *   k6 run tests/load/db_stress_test.js
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.2.0/index.js';

const errorRate = new Rate('errors');
const dbLatency = new Trend('db_operation_latency');

const BASE_URL = __ENV.API_URL || 'http://localhost:8000';
const AUTH_TOKEN = __ENV.API_TOKEN || '';

export const options = {
  stages: [
    { duration: '30s', target: 20 },     // Ramp up to 20 users
    { duration: '2m', target: 100 },     // Heavy load
    { duration: '30s', target: 0 },      // Ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<1000'],   // Allow higher latency for DB ops
    http_req_failed: ['rate<0.05'],
  },
};

const headers = {
  'Content-Type': 'application/json',
  'Accept': 'application/json',
};

if (AUTH_TOKEN) {
  headers['Authorization'] = `Bearer ${AUTH_TOKEN}`;
}

export default function() {
  group('Database Stress - Complex Queries', () => {
    // Multiple simultaneous requests
    const requests = [
      { url: `${BASE_URL}/api/leads?limit=100`, name: 'large_list' },
      { url: `${BASE_URL}/api/leads?search=Test&limit=50`, name: 'search' },
      { url: `${BASE_URL}/api/leads/stats/overview`, name: 'stats' },
      { url: `${BASE_URL}/api/leads?status=new&temperature=hot`, name: 'filtered' },
    ];

    // Fire all requests simultaneously
    const responses = http.batch(
      requests.map(req => ({
        method: 'GET',
        url: req.url,
        params: { headers, tags: { name: req.name } },
      }))
    );

    responses.forEach((response, idx) => {
      dbLatency.add(response.timings.duration, { operation: requests[idx].name });

      const success = check(response, {
        [`${requests[idx].name} status is 200`]: (r) => r.status === 200,
      });
      errorRate.add(!success);
    });
  });

  sleep(randomIntBetween(1, 3));
}
