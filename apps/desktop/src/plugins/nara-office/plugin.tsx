import {
  host,
  type NaraPlugin,
  PALETTE_AREA,
  type PaletteContribution,
  type RouteContribution,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  type SidebarNavContribution
} from '@nara/plugin-sdk'

import { OFFICE_LOCALES } from './i18n'
import { OfficePage } from './page'

const plugin: NaraPlugin = {
  id: 'mission-control',
  name: 'Nara Office',
  description: 'Live Mission Control state and versioned mission actions.',
  register(ctx) {
    ctx.i18n.register(OFFICE_LOCALES)

    const registerLabels = () => ctx.registerMany([
      {
        id: 'nav', area: SIDEBAR_NAV_AREA, order: 55,
        data: { codicon: 'organization', label: ctx.i18n.t('nav'), path: '/nara-office' } satisfies SidebarNavContribution
      },
      {
        id: 'open', area: PALETTE_AREA,
        data: { id: 'nara-office.open', label: ctx.i18n.t('nav'), keywords: ['mission', 'office', 'nara'],
          run: () => host.navigate('/nara-office') } satisfies PaletteContribution
      }
    ])

    ctx.register({
      id: 'page', area: ROUTES_AREA,
      data: { path: '/nara-office' } satisfies RouteContribution,
      render: () => <OfficePage rest={ctx.rest} />
    })
    let disposeLabels = registerLabels()
    ctx.i18n.onLocaleChange(() => {
      disposeLabels()
      disposeLabels = registerLabels()
    })
  }
}

export default plugin
