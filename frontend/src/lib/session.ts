import { useMemo, useSyncExternalStore } from 'react'
import { session, type StaffSession } from '@/lib/api'

const subscribe = (changed: () => void) => {
  window.addEventListener('ndr-session', changed)
  window.addEventListener('storage', changed)  // another tab
  return () => { window.removeEventListener('ndr-session', changed); window.removeEventListener('storage', changed) }
}

/** Who is signed in; renders again when that changes in this or another tab. */
export function useSession(): StaffSession | null {
  const token = useSyncExternalStore(subscribe, () => { const s = session.get(); return s ? `${s.token}|${s.staff.role}|${s.staff.must_change_password}` : '' })
  return useMemo(() => (token ? session.get() : null), [token])
}
