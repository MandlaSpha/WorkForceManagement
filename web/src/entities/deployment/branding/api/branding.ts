import { api, unwrap } from '@/shared/api'

import type { Branding } from '../model/types'

/** Public: the login page needs it before anyone signs in. */
export async function fetchBranding(): Promise<Branding> {
  const data = unwrap(await api.GET('/api/v1/system/branding'))
  return {
    productName: data.productName,
    customerName: data.customerName,
    logoUrl: data.logoUrl ?? null,
    logoBadge: data.logoBadge ?? null,
    tagline: data.tagline ?? null,
    footer: data.footer ?? null,
    light: data.light ?? null,
    dark: data.dark ?? null,
  }
}
