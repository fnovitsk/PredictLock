import { objectiveAssetUrl } from '../api'
import type { ObjectiveIcons } from '../hooks/useObjectiveIcons'
import type { ChartMarker } from '../markers'
import { opponent } from '../teams'

const TOWER = 'path://M3 3H7V6H10V3H14V6H17V3H21V10L19 12V22H5V12L3 10Z'
const OBELISK = 'path://M12 1L16 7L14.5 19H18V22H6V19H9.5L8 7Z'
const FALLBACK = 'diamond'

const ICON_SIZE = 16
const PORTRAIT_SIZE = 24

export interface MarkerSymbol {
  symbol: string
  size: number
}

export function markerSymbol(
  marker: ChartMarker,
  color: string,
  icons: ObjectiveIcons | null,
): MarkerSymbol {
  switch (marker.kind) {
    case 'guardians':
    case 'walkers':
    case 'mid_boss': {
      const tinted = icons?.[marker.kind][color]
      return icon(tinted === undefined ? FALLBACK : `image://${tinted}`)
    }
    case 'patron':
    case 'patron_phase_1':
      return marker.team === null
        ? icon(FALLBACK)
        : {
            symbol: `image://${objectiveAssetUrl(`patron_${opponent(marker.team)}`)}`,
            size: PORTRAIT_SIZE,
          }
    case 'base_guardians':
      return icon(TOWER)
    case 'shrines':
      return icon(OBELISK)
    case 'other':
      return icon(FALLBACK)
  }
}

function icon(symbol: string): MarkerSymbol {
  return { symbol, size: ICON_SIZE }
}
