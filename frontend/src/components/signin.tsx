import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { LogOut, UserRound } from 'lucide-react'
import { toast } from 'sonner'
import { api, opsToken, session, type StaffSession } from '@/lib/api'
import { useSession } from '@/lib/session'
import { Button, Input } from '@/components/ui'

/** Sign in, choose a password, sign out: whichever comes next. */
export function SignIn() {
  const me = useSession()
  const [changing, setChanging] = useState(false)
  if (!me) return <Login />
  if (me.staff.must_change_password || changing) return <ChangePassword first={me.staff.must_change_password} onDone={() => setChanging(false)} />
  return <Me me={me} onChange={() => setChanging(true)} />
}

function Login() {
  const qc = useQueryClient()
  const [f, setF] = useState({ username: '', password: '' })
  const login = useMutation({
    mutationFn: () => api.post<Omit<StaffSession, 'since'>>('/api/auth/login', { username: f.username.trim(), password: f.password }),
    onSuccess: (s) => {
      opsToken.set('')  // or the shared token would quietly take over when this session ends
      session.set(s)
      void qc.invalidateQueries()
      if (!s.staff.must_change_password) toast.success(`Signed in as ${s.staff.name}`)
    },
    onError: (e) => { setF((v) => ({ ...v, password: '' })); toast.error(e.message) },
  })
  return (
    <form className="grid gap-2 p-4 sm:grid-cols-[1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); login.mutate() }}>
      <Input value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} placeholder="Username" aria-label="Username" autoComplete="username" autoCapitalize="none" required />
      <Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} placeholder="Password" aria-label="Password" autoComplete="current-password" required />
      <Button variant="primary" type="submit" loading={login.isPending}>Sign in</Button>
    </form>
  )
}

function ChangePassword({ first, onDone }: { first: boolean; onDone: () => void }) {
  const [f, setF] = useState({ current: '', next: '', again: '' })
  const save = useMutation({
    mutationFn: () => api.post('/api/auth/password', { current: f.current, new: f.next }),
    onSuccess: () => {
      const s = session.get()
      if (s) session.set({ ...s, staff: { ...s.staff, must_change_password: false } })
      toast.success('Password changed. Other sessions of this account were signed out.')
      onDone()
    },
    onError: (e) => toast.error(e.message),
  })
  const differ = !!f.again && f.next !== f.again
  return (
    <form className="space-y-2 p-4" onSubmit={(e) => { e.preventDefault(); if (f.next === f.again) save.mutate() }}>
      <p className="text-sm text-ink-2">{first ? 'Replace the temporary password with your own.' : 'Change your password.'} At least 12 characters.</p>
      <Input type="password" value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} placeholder={first ? 'Temporary password' : 'Current password'} aria-label="Current password" autoComplete="current-password" required />
      <Input type="password" value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} placeholder="New password" aria-label="New password" autoComplete="new-password" minLength={12} required />
      <Input type="password" value={f.again} onChange={(e) => setF({ ...f, again: e.target.value })} placeholder="New password again" aria-label="New password again" autoComplete="new-password" required />
      {differ && <p role="alert" className="text-xs text-[#9b1c1d]">The two passwords differ.</p>}
      <div className="flex gap-2">
        <Button variant="primary" type="submit" loading={save.isPending} disabled={differ}>Save password</Button>
        {!first && <Button type="button" onClick={onDone}>Cancel</Button>}
      </div>
    </form>
  )
}

function Me({ me, onChange }: { me: StaffSession; onChange: () => void }) {
  const out = async (everywhere: boolean) => {
    try {
      await api.post('/api/auth/logout', {}, { everywhere: everywhere || undefined })
    } catch (e) {
      if (session.get()) { toast.error(`Not signed out on the server: ${(e as Error).message}`); return }
    }
    session.set(null)
  }
  return (
    <div className="flex flex-wrap items-center gap-2 p-4 text-sm">
      <UserRound className="size-4 text-ink-3" aria-hidden />
      <span className="mr-auto">Signed in as <b>{me.staff.name}</b> ({me.staff.role})</span>
      <Button size="sm" onClick={onChange}>Change password</Button>
      <Button size="sm" onClick={() => void out(true)}>Sign out everywhere</Button>
      <Button size="sm" variant="primary" onClick={() => void out(false)}><LogOut className="size-3.5" />Sign out</Button>
    </div>
  )
}
