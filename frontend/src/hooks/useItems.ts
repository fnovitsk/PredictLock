import { useEffect, useState } from 'react'
import { fetchItems, type Item } from '../api'

export type ItemsById = ReadonlyMap<number, Item>

const NO_ITEMS: ItemsById = new Map()

export function useItems(): ItemsById {
  const [items, setItems] = useState<ItemsById>(NO_ITEMS)
  useEffect(() => {
    const controller = new AbortController()
    fetchItems(controller.signal)
      .then((list) => {
        setItems(new Map(list.map((item) => [item.id, item])))
      })
      .catch(() => undefined)
    return () => {
      controller.abort()
    }
  }, [])
  return items
}
