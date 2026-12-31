import { Team } from '../teams'

export interface FeaturedMatch {
  matchId: number
  title: string
  story: string
  winner: Team
  length: string
}

export const FEATURED_MATCHES: FeaturedMatch[] = [
  {
    matchId: 143507762,
    title: 'Back from 0.2%',
    story: 'Hidden King is all but beaten for 15 minutes, then turns the match around at the end.',
    winner: Team.HiddenKing,
    length: '49:39',
  },
  {
    matchId: 143449810,
    title: 'One fight decides it',
    story: 'Hidden King goes from 27% to 81% in a single minute, 49 minutes in.',
    winner: Team.HiddenKing,
    length: '51:11',
  },
  {
    matchId: 140885801,
    title: 'The long way back',
    story: 'Hidden King drops to 1.4%, holds on, and wins after 55 minutes.',
    winner: Team.HiddenKing,
    length: '55:18',
  },
  {
    matchId: 139895750,
    title: 'Archmother answers',
    story: 'Archmother climbs back from 5.7% and wins the longest match here.',
    winner: Team.Archmother,
    length: '56:36',
  },
  {
    matchId: 140242907,
    title: 'Back and forth',
    story: 'The favorite changes 28 times before Hidden King closes it out.',
    winner: Team.HiddenKing,
    length: '47:21',
  },
  {
    matchId: 143787450,
    title: 'Never in doubt',
    story: 'For contrast: Archmother takes the lead early and wins in 20 minutes.',
    winner: Team.Archmother,
    length: '20:04',
  },
]
