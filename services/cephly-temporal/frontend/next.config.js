/** @type {import('next').NextConfig} */
const path = require('path');

// Import Sentry configuration if SENTRY_DSN is set
const { withSentryConfig } = require('@sentry/nextjs');

const nextConfig = {
  reactStrictMode: true,
  swcMinify: true,
  output: 'standalone',
  webpack: (config) => {
    config.resolve.alias['@'] = path.resolve(__dirname);
    return config;
  },
  // Environment variables available on the client
  env: {
    NEXT_PUBLIC_SENTRY_DSN: process.env.SENTRY_DSN,
    NEXT_PUBLIC_SENTRY_ENVIRONMENT: process.env.SENTRY_ENVIRONMENT || 'development',
    NEXT_PUBLIC_SENTRY_RELEASE: process.env.SENTRY_RELEASE,
  },
};

// Sentry webpack plugin options
const sentryWebpackPluginOptions = {
  // Source maps
  org: process.env.SENTRY_ORG,
  project: process.env.SENTRY_PROJECT,

  // Auth token for source map upload (only needed in CI/build)
  authToken: process.env.SENTRY_AUTH_TOKEN,

  // Upload only in production builds
  silent: process.env.NODE_ENV !== 'production',

  // For all environments
  widenClientFileUpload: true,
  transpileClientSDK: true,

  // Source maps
  sourcemaps: {
    deleteSourcemapsAfterUpload: true,
  },
};

// Only wrap with Sentry if DSN is configured
module.exports = process.env.SENTRY_DSN
  ? withSentryConfig(nextConfig, sentryWebpackPluginOptions)
  : nextConfig;
