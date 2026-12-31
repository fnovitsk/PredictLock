import type { Team } from './teams'

export type ObjectiveAsset = 'guardian' | 'walker' | 'mid_boss' | `patron_${Team}`

interface Endpoints {
  model: string
  heroes: string
  items: string
  timeline: (matchId: number) => string
  heroPortrait: (heroId: number) => string
  itemImage: (itemId: number) => string
  objective: (asset: ObjectiveAsset) => string
}

const ITEM_ART_VERSION = 'shop'

export const IS_DEMO = import.meta.env.MODE === 'demo'

const SERVER_ENDPOINTS: Endpoints = {
  model: '/api/model',
  heroes: '/api/heroes',
  items: '/api/items',
  timeline: (matchId) => `/api/matches/${String(matchId)}/timeline`,
  heroPortrait: (heroId) => `/api/assets/heroes/${String(heroId)}/portrait`,
  itemImage: (itemId) => `/api/assets/items/${String(itemId)}?art=${ITEM_ART_VERSION}`,
  objective: (asset) => `/api/assets/objectives/${asset}`,
}

const DEMO_ROOT = import.meta.env.BASE_URL

const DEMO_ENDPOINTS: Endpoints = {
  model: `${DEMO_ROOT}model.json`,
  heroes: `${DEMO_ROOT}heroes.json`,
  items: `${DEMO_ROOT}items.json`,
  timeline: (matchId) => `${DEMO_ROOT}matches/${String(matchId)}.json`,
  heroPortrait: (heroId) => `${DEMO_ROOT}heroes/${String(heroId)}.webp`,
  itemImage: (itemId) => `${DEMO_ROOT}items/${String(itemId)}.webp`,
  objective: (asset) =>
    `${DEMO_ROOT}objectives/${asset}.${asset.startsWith('patron_') ? 'webp' : 'svg'}`,
}

export const ENDPOINTS = IS_DEMO ? DEMO_ENDPOINTS : SERVER_ENDPOINTS
