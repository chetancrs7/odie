import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { calibration, profile, reliability } from '@/api/endpoints'
import type { UserProfileIn, UserProfileOut } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { showError } from '@/lib/notify'

export function useProfile() {
  const { subject } = useAuth()
  return useQuery({
    queryKey: ['profile', subject],
    queryFn: ({ signal }) => profile.get(signal),
  })
}

export function useSaveProfile() {
  const { subject } = useAuth()
  const queryClient = useQueryClient()
  return useMutation({
    // Saving replaces the whole profile, so the other settings have to be sent along.
    mutationFn: ({ current, changes }: { current: UserProfileOut; changes: UserProfileIn }) =>
      profile.put({
        risk_appetite: current.risk_appetite,
        bankroll_band: current.bankroll_band,
        max_exposure_pct: current.max_exposure_pct,
        books: current.books,
        leagues: current.leagues,
        depth_default: current.depth_default,
        ...changes,
      }),
    onSuccess: (saved) => queryClient.setQueryData(['profile', subject], saved),
    onError: (error) => showError(error, 'Your risk profile was not saved'),
  })
}

export function useCalibration() {
  const { subject } = useAuth()
  return useQuery({
    queryKey: ['calibration', subject],
    queryFn: ({ signal }) => calibration.get(signal),
  })
}

export function useMarketReliability() {
  const { subject } = useAuth()
  return useQuery({
    queryKey: ['reliability', subject],
    queryFn: ({ signal }) => reliability.get('market', signal),
  })
}
