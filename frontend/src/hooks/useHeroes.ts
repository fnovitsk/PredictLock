import { useEffect, useState } from 'react'
import { fetchHeroes, type Hero } from '../api'

export type HeroesById = ReadonlyMap<number, Hero>

const NO_HEROES: HeroesById = new Map()

export function useHeroes(): HeroesById {
  const [heroes, setHeroes] = useState<HeroesById>(NO_HEROES)
  useEffect(() => {
    const controller = new AbortController()
    fetchHeroes(controller.signal)
      .then((list) => {
        setHeroes(new Map(list.map((hero) => [hero.id, hero])))
      })
      .catch(() => undefined)
    return () => {
      controller.abort()
    }
  }, [])
  return heroes
}
