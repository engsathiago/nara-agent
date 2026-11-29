import { afterEach, expect, it } from 'vitest'

// Exercise the real plugin registry, rather than a handwritten route map.
// eslint-disable-next-line no-restricted-imports
import { ROUTES_AREA, SIDEBAR_NAV_AREA } from '@/app/routes'
// eslint-disable-next-line no-restricted-imports
import { createPluginContext } from '@/contrib/plugin'
// eslint-disable-next-line no-restricted-imports
import { registry } from '@/contrib/registry'

import plugin from './plugin'

const disposers: Array<() => void> = []

afterEach(() => {
  disposers.splice(0).forEach(dispose => dispose())
})

it('registers a native Office route and sidebar entry under the Mission Control namespace', () => {
  plugin.register(createPluginContext('mission-control', dispose => disposers.push(dispose)))
  const route = registry.getArea(ROUTES_AREA).find(contribution => contribution.id === 'mission-control:page')
  const nav = registry.getArea(SIDEBAR_NAV_AREA).find(contribution => contribution.id === 'mission-control:nav')

  expect(route?.data).toMatchObject({ path: '/nara-office' })
  expect(typeof route?.render).toBe('function')
  expect(nav?.data).toMatchObject({ path: '/nara-office', label: 'Nara Office' })
})
