import type { AppProps } from 'next/app'
import '@/app/globals.css'
import { Inter } from 'next/font/google'

// [MONITORING] Initialize Sentry for Error Tracking
import * as Sentry from '@sentry/nextjs';

if (process.env.NEXT_PUBLIC_SENTRY_DSN) {
  Sentry.init({
    dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,
    environment: process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT || 'development',
    release: process.env.NEXT_PUBLIC_SENTRY_RELEASE,

    // Performance monitoring
    tracesSampleRate: process.env.NODE_ENV === 'production' ? 0.1 : 1.0,

    // Session replay for error debugging (optional, adds bundle size)
    replaysSessionSampleRate: 0.1,
    replaysOnErrorSampleRate: 1.0,

    // Only enable in production
    enabled: process.env.NODE_ENV === 'production',

    // Debug mode in development
    debug: process.env.NODE_ENV === 'development',
  });
}

const inter = Inter({ subsets: ['latin'] })

import { ThemeProvider } from '@/lib/context/ThemeContext'
import { LayoutProvider } from '@/lib/context/LayoutContext'
import { MerchantProvider } from '@/lib/context/MerchantContext'

export default function App({ Component, pageProps }: AppProps) {
  return (
    <ThemeProvider>
      <MerchantProvider>
        <LayoutProvider>
          <div className={inter.className}>
            <Component {...pageProps} />
          </div>
        </LayoutProvider>
      </MerchantProvider>
    </ThemeProvider>
  )
}
