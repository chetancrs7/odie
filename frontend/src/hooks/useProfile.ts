import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { calibration, profile, reliability } from '@/api/endpoints'
import type { RiskAppetite, UserProfileOut } from '@/api/types'
import { useAuth } from '@/auth/useAuth'
import { showError } from '@/lib/notify'

export function useProfile() {
  const { subject } = useAuth()
  return useQuery({
    queryKey: ['profile', subject],
    queryFn: ({ signal }) => profile.get(signal),
  })
}

export function useSaveRisk() {
  const { subject } = useAuth()
  const queryClient = useQueryClient()
  return useMutation({
    // Saving replaces the whole profile, so the other settings have to be sent along.
    mutationFn: ({ current, risk }: { current: UserProfileOut; risk: RiskAppetite }) =>
      profile.put({
        risk_appetite: risk,
        bankroll_band: current.bankroll_band,
        max_exposure_pct: current.max_exposure_pct,
        books: current.books,
        leagues: current.leagues,
        depth_default: current.depth_default,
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
