import { useQuery } from '@tanstack/react-query'
import { api } from '@/lib/api'
import type { DataSummary, WorkflowSummary } from '@/types'

/** What the console holds. Fails quietly on an API older than this console: the card is then not shown. */
export const useDataSummary = () =>
  useQuery({ queryKey: ['data-summary'], queryFn: () => api.get<DataSummary>('/api/data/summary'), refetchInterval: 30_000 })

export const useWorkflowSummary = () =>
  useQuery({ queryKey: ['workflow-summary'], queryFn: () => api.get<WorkflowSummary>('/api/workflow/summary'), refetchInterval: 30_000 })
