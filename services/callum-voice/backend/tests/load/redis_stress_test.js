/**
 * Redis Performance Test Script
 *
 * Tests Redis cache operations under load.
 *
 * Usage:
 *   k6 run tests/load/redis_stress_test.js
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.2.0/index.js';

const errorRate = new Rate('errors');
const cacheLatency = new Trend('cache_operation_latency');

const BASE_URL = __ENV.API_URL || 'http://localhost:8000';
const AUTH_TOKEN = __ENV.API_TOKEN || '';

export const options = {
  stages: [
    { duration: '1m', target: 50 },      // Ramp up to 50 users
    { duration: '3m', target: 200 },     // Stress test with many users
    { duration: '1m', target: 0 },       // Ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<200'],    // Cache should be fast
    http_req_failed: ['rate<0.01'],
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
  group('Cache Operations', () => {
    // Repeated requests to same endpoint should hit cache
    const endpoint = `${BASE_URL}/api/leads?limit=20`;

    for (let i = 0; i < 10; i++) {
      const start = Date.now();
      const response = http.get(endpoint, { headers });
      cacheLatency.add(Date.now() - start, { operation: 'cached_read' });

      check(response, {
        'cache read status is 200': (r) => r.status === 200,
      });
    }
  });

  sleep(randomIntBetween(1, 2));
}
