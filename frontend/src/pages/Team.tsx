import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { UserPlus } from 'lucide-react'
import { toast } from 'sonner'
import { api, can, opsToken } from '@/lib/api'
import { useSession } from '@/lib/session'
import { Button, Card, Empty, ErrorBox, Input, PageHeader, Select, Spinner } from '@/components/ui'
import { dateTime } from '@/lib/format'

type Account = { id: number; username: string; name: string; role: string; active: boolean; locked: boolean; must_change_password: boolean }
type AuditRow = { id: number; at: string; actor: string; role: string; action: string; target: string; result: string; detail: string }
const ROLES: Record<string, string> = {
  viewer: 'reads everything, customers masked',
  agent: 'customer details, chats, re-attempts and addresses',
  supervisor: 'also returns, sync, brands and this log',
  admin: 'also accounts and erasure of customer data',
}

export default function Team() {
  const me = useSession()
  const admin = can('admin')
  return (
    <>
      <PageHeader title="Team & Audit" subtitle="Who may use the desk, and who did what." />
      {!can('supervise') ? <Card><Empty title="For supervisors and administrators" hint="Sign in under Settings with an account that has this role." /></Card> : (
        <div className="space-y-4">
          {admin || (!me && opsToken.get()) ? <Accounts admin={admin} /> : null}
          <Audit />
        </div>
      )}
    </>
  )
}

function Accounts({ admin }: { admin: boolean }) {
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['staff'], queryFn: () => api.get<{ items: Account[]; shared_token_active: boolean }>('/api/staff'), retry: false })
  const [f, setF] = useState({ username: '', name: '', role: admin ? 'agent' : 'admin' })
  const [issued, setIssued] = useState<{ username: string; password: string } | null>(null)
  const done = () => void qc.invalidateQueries({ queryKey: ['staff'] })
  const fail = (e: Error) => { toast.error(e.message) }
  const add = useMutation({
    mutationFn: () => api.post<Account & { temporary_password: string }>('/api/staff', f),
    onSuccess: (a) => { setIssued({ username: a.username, password: a.temporary_password }); setF({ ...f, username: '', name: '' }); done() }, onError: fail,
  })
  const change = useMutation({ mutationFn: ({ id, ...body }: { id: number; role?: string; active?: boolean }) => api.put(`/api/staff/${id}`, body), onSuccess: done, onError: (e: Error) => { fail(e); done() } })
  const reset = useMutation({
    mutationFn: (a: Account) => api.post<{ username: string; temporary_password: string }>(`/api/staff/${a.id}/reset-password`),
    onSuccess: (r) => { setIssued({ username: r.username, password: r.temporary_password }); done() }, onError: fail,
  })
  // the shared token may only open the first administrator's account; afterwards the list belongs to administrators
  if (!admin && list.isError && !issued) return null
  return (
    <Card title="Accounts" subtitle={admin ? 'One account per person. A closed account and its sessions stop working at once.' : 'Open the first administrator’s account with the shared token, then sign in with it.'}>
      <form className="flex flex-wrap gap-2 border-b border-line p-4" onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
        <Input className="sm:w-44" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} placeholder="Username" aria-label="New username" autoComplete="off" required minLength={3} />
        <Input className="sm:w-52" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Name shown to colleagues" aria-label="Name" autoComplete="off" />
        <Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} aria-label="Role" className="w-full sm:w-auto">
          {Object.entries(ROLES).filter(([k]) => admin || k === 'admin').map(([k, v]) => <option key={k} value={k}>{k}: {v}</option>)}
        </Select>
        <Button variant="primary" type="submit" loading={add.isPending}><UserPlus className="size-3.5" />Add account</Button>
      </form>
      {issued && (
        <p role="status" className="flex flex-wrap items-center gap-2 border-b border-line bg-brand-50 px-4 py-3 text-sm">
          Temporary password for <b>{issued.username}</b>: <code className="rounded bg-white px-1.5 py-0.5 font-mono select-all">{issued.password}</code> It is shown only now and works for 3 days.
          <Button size="sm" className="ml-auto" onClick={() => setIssued(null)}>Hide</Button>
        </p>
      )}
      {list.isError ? admin && <ErrorBox error={list.error} /> : !list.data ? <Spinner /> : !list.data.items.length ? <Empty title="No accounts yet" /> : (
        <ul className="divide-y divide-line text-sm">
          {list.data.items.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5">
              <span className="mr-auto"><b>{a.name}</b> <span className="text-ink-2">{a.username}</span>{!a.active && ' · closed'}{a.locked && ' · locked for a while'}{a.active && a.must_change_password && ' · has a temporary password'}</span>
              {admin && <>
                <Select value={a.role} onChange={(e) => change.mutate({ id: a.id, role: e.target.value })} aria-label={`Role of ${a.username}`}>{Object.keys(ROLES).map((r) => <option key={r}>{r}</option>)}</Select>
                {a.active && a.locked && <Button size="sm" onClick={() => change.mutate({ id: a.id, active: true })}>Unlock</Button>}
                <Button size="sm" onClick={() => reset.mutate(a)}>Reset password</Button>
                <Button size="sm" variant={a.active ? 'danger' : 'secondary'} onClick={() => change.mutate({ id: a.id, active: !a.active })}>{a.active ? 'Close account' : 'Open again'}</Button>
              </>}
            </li>
          ))}
        </ul>
      )}
      {admin && list.data?.shared_token_active && <p className="border-t border-line px-4 py-3 text-xs text-ink-2">The shared desk token still works. Once everybody has an account, set LEGACY_DESK_TOKEN=false on the server.</p>}
    </Card>
  )
}

function Audit() {
  const [who, setWho] = useState('')
  const [page, setPage] = useState(1)
  const log = useQuery({ queryKey: ['audit', who, page], queryFn: () => api.get<{ items: AuditRow[]; more: boolean }>('/api/audit', { who: who.trim(), page }), refetchInterval: 30_000 })
  return (
    <Card title="Audit log" subtitle="Sign-ins, every action and every look at a customer’s details. Entries cannot be changed here."
      action={<Input className="w-40" value={who} onChange={(e) => { setWho(e.target.value); setPage(1) }} placeholder="Username" aria-label="Only this username" />}>
      {log.isError ? <ErrorBox error={log.error} /> : !log.data ? <Spinner /> : !log.data.items.length ? <Empty title="No entries" /> : (
        <div className="overflow-x-auto scroll-thin" tabIndex={0} role="region" aria-label="Audit log">
          <table className="w-full text-xs">
            <thead className="text-left text-ink-3"><tr>{['Time', 'Who', 'Action', 'Record', 'Result', 'Detail'].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {log.data.items.map((r) => (
                <tr key={r.id} className="border-t border-line">
                  <td className="px-4 py-1.5 whitespace-nowrap">{dateTime(r.at)}</td>
                  <td className="px-4 py-1.5 whitespace-nowrap">{r.actor}{r.role && r.role !== 'shared' && <span className="text-ink-2"> ({r.role})</span>}</td>
                  <td className="px-4 py-1.5">{r.action}</td><td className="px-4 py-1.5 font-mono">{r.target}</td>
                  <td className={r.result === 'allowed' || r.result === 'done' ? 'px-4 py-1.5' : 'px-4 py-1.5 font-medium text-[#9b1c1d]'}>{r.result}</td><td className="px-4 py-1.5">{r.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex justify-end gap-2 border-t border-line p-3">
        <Button size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>Newer</Button>
        <Button size="sm" disabled={!log.data?.more} onClick={() => setPage(page + 1)}>Older</Button>
      </div>
    </Card>
  )
}
