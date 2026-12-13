import type { Item, ItemEvent } from './api'
import type { ItemsById } from './hooks/useItems'

export const ITEM_SLOTS = ['weapon', 'vitality', 'spirit'] as const

export const ITEM_SLOT_COLORS: Record<string, string> = {
  weapon: '#c8782a',
  vitality: '#5f9e2f',
  spirit: '#9a5fd0',
}

export const MAX_ABILITY_LEVEL = 3

export interface OwnedItem {
  item: Item
  boughtS: number
}

export interface AbilityState {
  id: number
  item: Item | undefined
  unlocked: boolean
  level: number
}

export function ownedItems(
  events: ItemEvent[],
  items: ItemsById,
  slot: number,
  time_s: number,
): OwnedItem[] {
  const owned = events.flatMap((event) => {
    const item = items.get(event.item_id)
    const held =
      event.slot === slot &&
      event.time_s <= time_s &&
      (event.sold_s === null || event.sold_s > time_s)
    return held && item?.kind === 'upgrade' ? [{ item, boughtS: event.time_s }] : []
  })
  return owned.sort(
    (a, b) =>
      slotOrder(a.item) - slotOrder(b.item) ||
      (a.item.tier ?? 0) - (b.item.tier ?? 0) ||
      a.boughtS - b.boughtS,
  )
}

export function abilityStates(
  events: ItemEvent[],
  items: ItemsById,
  abilityIds: number[],
  slot: number,
  time_s: number,
): AbilityState[] {
  return abilityIds.map((id) => {
    const rows = events.filter(
      (event) => event.slot === slot && event.item_id === id && event.time_s <= time_s,
    )
    return {
      id,
      item: items.get(id),
      unlocked: rows.length > 0,
      level: Math.max(0, ...rows.map((event) => event.level)),
    }
  })
}

function slotOrder(item: Item): number {
  const index = ITEM_SLOTS.findIndex((slot) => slot === item.slot)
  return index === -1 ? ITEM_SLOTS.length : index
}
