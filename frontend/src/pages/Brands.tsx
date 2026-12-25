import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Save } from 'lucide-react'
import { toast } from 'sonner'
import { api, can, session } from '@/lib/api'
import type { AppConfig, Brand } from '@/types'
import { Button, Card, Empty, ErrorBox, Input, PageHeader, Spinner } from '@/components/ui'
import { cn, label, LANG_LABEL, OUTCOME_LABEL } from '@/lib/format'

export default function Brands() {
  const brands = useQuery({ queryKey: ['brands'], queryFn: () => api.get<Brand[]>('/api/brands') })
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const [picked, setSel] = useState<number | null>(null)
  const sel = picked ?? brands.data?.[0]?.id ?? null
  const brand = brands.data?.find((b) => b.id === sel)

  return (
    <>
      <PageHeader title="Brand Settings" subtitle="Tone, languages and which actions may be taken, per brand. Changes apply to the next message." />
      {brands.isError ? <ErrorBox error={brands.error} /> : !brands.data || !cfg.data ? <Spinner /> : !brands.data.length ? (
        <Empty title="No brands yet" hint="Brands are loaded from the NDR feed on first start." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
          <Card>
            <ul className="p-1.5">
              {brands.data.map((b) => (
                <li key={b.id}>
                  <button onClick={() => setSel(b.id)} className={cn('w-full rounded-lg px-3 py-2 text-left text-sm', b.id === sel ? 'bg-brand-50 font-medium text-brand-700' : 'hover:bg-canvas')}>
                    {b.name}
                    <div className="text-[11px] font-normal text-ink-3">{b.tone} · {b.supported_languages.length} languages · {b.allowed_actions.length} actions</div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          {brand && <Editor key={brand.id} brand={brand} cfg={cfg.data} />}
        </div>
      )}
    </>
  )
}

function Editor({ brand, cfg }: { brand: Brand; cfg: AppConfig }) {
  const qc = useQueryClient()
  const [f, setF] = useState(brand)
  const canEdit = can('supervise')
  const save = useMutation({
    mutationFn: () => api.put<Brand>(`/api/brands/${brand.id}`, { tone: f.tone, supported_languages: f.supported_languages, allowed_actions: f.allowed_actions, greeting: f.greeting, signoff: f.signoff, voice_calls_enabled: f.voice_calls_enabled ?? true }),
    onSuccess: () => { toast.success(`${brand.name} saved`); qc.invalidateQueries({ queryKey: ['brands'] }) },
    onError: (e) => toast.error(e.message),
  })
  const toggle = (key: 'supported_languages' | 'allowed_actions', v: string) =>
    setF({ ...f, [key]: f[key].includes(v) ? f[key].filter((x) => x !== v) : [...f[key], v] })

  return (
    <Card title={brand.name} subtitle={canEdit ? undefined : session.get() || cfg.shared_token === false ? 'Read-only: a supervisor can edit this' : 'Read-only: enter the ops token in Settings to edit'}
      action={<Button variant="primary" onClick={() => save.mutate()} loading={save.isPending} disabled={!canEdit || !f.supported_languages.length}><Save className="size-3.5" />Save</Button>}>
      <form className="space-y-5 p-4 text-sm" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <fieldset>
          <legend className="mb-1.5 font-medium">Tone</legend>
          <p className="mb-2 text-xs text-ink-3">Formal: "Dear …", no short forms. The facts and questions stay the same.</p>
          <div className="flex gap-2">
            {(['friendly', 'formal'] as const).map((t) => (
              <label key={t} className={cn('cursor-pointer rounded-lg border px-3 py-2 capitalize', f.tone === t ? 'border-brand-500 bg-brand-50 text-brand-700' : 'border-line')}>
                <input type="radio" className="sr-only" checked={f.tone === t} onChange={() => setF({ ...f, tone: t })} />{t}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-1.5 font-medium">Languages</legend>
          <p className="mb-2 text-xs text-ink-3">If the customer writes in a language the brand does not support, the agent replies in English, or in the brand's first language if English is off.</p>
          <div className="flex flex-wrap gap-2">
            {cfg.languages.map((l) => (
              <label key={l} className="flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-2">
                <input type="checkbox" checked={f.supported_languages.includes(l)} onChange={() => toggle('supported_languages', l)} />{label(LANG_LABEL, l)}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-1.5 font-medium">Allowed actions</legend>
          <p className="mb-2 text-xs text-ink-3">An action that is off is not offered and not carried out, by the agent or by the desk. A customer who asks for it is passed to the desk.</p>
          <div className="flex flex-wrap gap-2">
            {cfg.supported_actions.map((a) => (
              <label key={a} className="flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-2">
                <input type="checkbox" checked={f.allowed_actions.includes(a)} onChange={() => toggle('allowed_actions', a)} />{label(OUTCOME_LABEL, a)}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-1.5 font-medium">Voice calls</legend>
          <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-line px-3 py-2">
            <input type="checkbox" className="mt-0.5" checked={f.voice_calls_enabled ?? true} onChange={(e) => setF({ ...f, voice_calls_enabled: e.target.checked })} />
            <span>Call customers who stay silent after the reminder
              <span className="block text-xs text-ink-3">Only between 09:00 and 20:00 IST, at most twice per NDR, never after STOP or "don't call". Whether a real call is placed depends on the server's voice provider.</span>
            </span>
          </label>
        </fieldset>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="block">
            <span className="mb-1 block font-medium">Greeting line (optional)</span>
            <Input value={f.greeting} maxLength={200} onChange={(e) => setF({ ...f, greeting: e.target.value })} placeholder="Hi from the team!" />
          </label>
          <label className="block">
            <span className="mb-1 block font-medium">Sign-off (optional)</span>
            <Input value={f.signoff} maxLength={200} onChange={(e) => setF({ ...f, signoff: e.target.value })} placeholder="Team" />
          </label>
        </div>
        <p className="text-xs text-ink-3">The greeting opens the first message; the sign-off ends the first and the last one. Both are checked: text promising refunds, discounts or free delivery is rejected.</p>
      </form>
    </Card>
  )
}
