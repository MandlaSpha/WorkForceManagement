import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import { useBrandingStore } from '@/entities/deployment/branding'
import { initTelemetry } from '@/shared/telemetry'

import '@fontsource-variable/urbanist'
import './styles/index.css'
import App from './App.vue'
import { queryClientConfig } from './query'
import { createAppRouter } from './router'

// Start tracing before anything calls the API, so the very first request is part of a trace.
if (import.meta.env.VITE_OTEL_ENABLED === '1') {
  initTelemetry({ sampleRatio: Number(import.meta.env.VITE_OTEL_SAMPLE_RATIO ?? 1) })
}

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
app.use(VueQueryPlugin, { queryClientConfig: queryClientConfig() })
app.use(createAppRouter())

// Wait a moment for the deployment's logo and colours so the first paint is not the neutral look
// flashing into the customer's; a slow or failed answer must not hold up the app (BRAND-01).
const BRANDING_WAIT_MS = 800
void Promise.race([
  useBrandingStore(pinia).load(),
  new Promise((resolve) => setTimeout(resolve, BRANDING_WAIT_MS)),
]).then(() => app.mount('#app'))
