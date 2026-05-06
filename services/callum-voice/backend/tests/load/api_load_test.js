/**
 * API Load Test Script for Sales Agent API
 *
 * Tests:
 * - Health endpoint under load
 * - Authentication endpoints
 * - Leads API with filtering
 * - Concurrent user simulation
 *
 * Usage:
 *   k6 run tests/load/api_load_test.js
 *
 * Environment Variables:
 *   API_URL - Base URL for the API (default: http://localhost:8000)
 *   API_TOKEN - JWT token for authenticated requests
 */

import http from 'k6/http';
import { check, sleep, group } from 'k6';
import { Rate, Trend, Counter } from 'k6/metrics';
import { randomString, randomIntBetween } from 'https://jslib.k6.io/k6-utils/1.2.0/index.js';

// Custom metrics
const errorRate = new Rate('errors');
const apiLatency = new Trend('api_latency');
const successfulLogins = new Counter('successful_logins');
const successfulLeads = new Counter('successful_leads');

// Configuration
const BASE_URL = __ENV.API_URL || 'http://localhost:8000';
const AUTH_TOKEN = __ENV.API_TOKEN || '';

// Test configuration
export const options = {
  // Stages for load test
  stages: [
    { duration: '1m', target: 10 },    // Ramp up to 10 users
    { duration: '3m', target: 50 },    // Ramp up to 50 users
    { duration: '5m', target: 100 },     // Stay at 100 users
    { duration: '2m', target: 50 },      // Ramp down to 50 users
    { duration: '1m', target: 0 },       // Ramp down to 0 users
  ],

  // Thresholds
  thresholds: {
    http_req_duration: ['p(95)<500'],     // 95% of requests under 500ms
    http_req_failed: ['rate<0.05'],        // Error rate under 5%
    errors: ['rate<0.05'],                 // Custom error rate
    'api_latency': ['p(95)<500'],        // API latency p95 under 500ms
  },

  // Tags for results
  tags: {
    test: 'api_load_test',
    environment: __ENV.ENVIRONMENT || 'development',
  },
};

// Default headers
const headers = {
  'Content-Type': 'application/json',
  'Accept': 'application/json',
};

// Add auth token if available
if (AUTH_TOKEN) {
  headers['Authorization'] = `Bearer ${AUTH_TOKEN}`;
}

/**
 * Setup function - runs once before all iterations
 */
export function setup() {
  console.log(`Starting load test against: ${BASE_URL}`);

  // Verify API is reachable
  const healthCheck = http.get(`${BASE_URL}/health`);
  if (healthCheck.status !== 200) {
    throw new Error(`API is not reachable. Status: ${healthCheck.status}`);
  }

  console.log('Health check passed');
  return { baseUrl: BASE_URL, headers: headers };
}

/**
 * Main test function - runs for each virtual user
 */
export default function(data) {
  const baseUrl = data.baseUrl;

  group('Health Check', () => {
    const startTime = Date.now();
    const response = http.get(`${baseUrl}/health`, {
      headers: data.headers,
    });
    const duration = Date.now() - startTime;
    apiLatency.add(duration, { endpoint: 'health' });

    const success = check(response, {
      'health status is 200': (r) => r.status === 200,
      'health response is healthy': (r) => {
        const body = JSON.parse(r.body);
        return body.status === 'healthy';
      },
    });
    errorRate.add(!success);
  });

  sleep(randomIntBetween(1, 3));

  // Only run authenticated tests if we have a token
  if (AUTH_TOKEN) {
    group('Leads API', () => {
      // List leads
      const listStart = Date.now();
      const listResponse = http.get(`${baseUrl}/api/leads?limit=50`, {
        headers: data.headers,
      });
      apiLatency.add(Date.now() - listStart, { endpoint: 'leads_list' });

      const listSuccess = check(listResponse, {
        'leads list status is 200': (r) => r.status === 200,
        'leads list returns array': (r) => {
          const body = JSON.parse(r.body);
          return Array.isArray(body);
        },
      });
      errorRate.add(!listSuccess);

      if (listSuccess) {
        successfulLeads.add(1);
      }
    });

    sleep(randomIntBetween(2, 5));

    group('Leads with Filters', () => {
      // Test various filters
      const filters = [
        'status=new',
        'status=contacted',
        'temperature=hot',
        'source=outbound',
        'search=Test',
      ];

      const filter = filters[randomIntBetween(0, filters.length - 1)];
      const start = Date.now();
      const response = http.get(`${baseUrl}/api/leads?${filter}&limit=20`, {
        headers: data.headers,
      });
      apiLatency.add(Date.now() - start, { endpoint: 'leads_filter' });

      check(response, {
        'filter status is 200': (r) => r.status === 200,
      });
    });

    sleep(randomIntBetween(1, 3));

    group('Lead Stats', () => {
      const start = Date.now();
      const response = http.get(`${baseUrl}/api/leads/stats/overview`, {
        headers: data.headers,
      });
      apiLatency.add(Date.now() - start, { endpoint: 'leads_stats' });

      check(response, {
        'stats status is 200': (r) => r.status === 200,
        'stats has total_leads': (r) => {
          const body = JSON.parse(r.body);
          return body.total_leads !== undefined;
        },
      });
    });

    sleep(randomIntBetween(1, 2));

    group('User Profile', () => {
      const start = Date.now();
      const response = http.get(`${baseUrl}/api/auth/me`, {
        headers: data.headers,
      });
      apiLatency.add(Date.now() - start, { endpoint: 'user_me' });

      check(response, {
        'user me status is 200': (r) => r.status === 200,
        'user has email': (r) => {
          const body = JSON.parse(r.body);
          return body.user && body.user.email;
        },
      });
    });
  }

  sleep(randomIntBetween(1, 5));
}

/**
 * Teardown function - runs once after all iterations
 */
export function teardown(data) {
  console.log('Load test completed');
}
