import { defineStore } from 'pinia'
import { ref } from 'vue'

import { fetchBranding } from '../api/branding'
import { sanitiseBranding } from '../lib/sanitise'
import { applyBrandTokens } from '../lib/tokens'
import { NEUTRAL_BRANDING, type Branding } from './types'

export const useBrandingStore = defineStore('branding', () => {
  const branding = ref<Branding>(NEUTRAL_BRANDING)
  let loading: Promise<void> | null = null

  /** Read the deployment's branding once. If it cannot be read the neutral product shows. */
  function load(): Promise<void> {
    loading ??= fetchBranding()
      .then((raw) => {
        branding.value = sanitiseBranding(raw)
      })
      .catch(() => {
        branding.value = NEUTRAL_BRANDING
      })
      .finally(() => applyBrandTokens(branding.value))
    return loading
  }

  return { branding, load }
})
