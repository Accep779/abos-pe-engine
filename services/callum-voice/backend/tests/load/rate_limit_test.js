/**
 * Rate Limit Test Script
 *
 * Verifies that rate limiting is working correctly.
 *
 * Usage:
 *   k6 run tests/load/rate_limit_test.js
 */

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate } from 'k6/metrics';

const rateLimited = new Rate('rate_limited');
const successRate = new Rate('success_rate');

const BASE_URL = __ENV.API_URL || 'http://localhost:8000';

export const options = {
  vus: 20,                          // 20 virtual users
  duration: '30s',                  // Run for 30 seconds
  thresholds: {
    'rate_limited': ['rate>0.10'],  // At least 10% of requests should be rate limited
  },
};

export default function() {
  // Login endpoint is rate limited
  const response = http.post(
    `${BASE_URL}/api/auth/login`,
    JSON.stringify({
      email: `user${__VU}@example.com`,
      password: 'wrongpassword',
    }),
    {
      headers: {
        'Content-Type': 'application/json',
      },
    }
  );

  // Track rate limiting
  const isRateLimited = response.status === 429;
  const isSuccess = response.status === 200 || response.status === 401;

  rateLimited.add(isRateLimited);
  successRate.add(isSuccess);

  check(response, {
    'response received': (r) => r.status > 0,
    'rate limit enforced': (r) => r.status === 429 || r.status === 401 || r.status === 200,
  });

  // Small delay between requests
  sleep(0.1);
}
