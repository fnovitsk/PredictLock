export const Team = {
  HiddenKing: 'hidden_king',
  Archmother: 'archmother',
} as const

export type Team = (typeof Team)[keyof typeof Team]

export const TEAM_NAMES: Record<Team, string> = {
  hidden_king: 'Hidden King',
  archmother: 'Archmother',
}

export const TEAM_COLORS: Record<Team, string> = {
  hidden_king: '#D4860B',
  archmother: '#4D75C3',
}

export function opponent(team: Team): Team {
  return team === Team.HiddenKing ? Team.Archmother : Team.HiddenKing
}
