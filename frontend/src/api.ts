export type Side = 'a' | 'b'
export type Action = 'offer' | 'counteroffer' | 'accept' | 'ask' | 'inform' | 'end_talks'
export type Outcome = 'agreement' | 'no_agreement' | 'limit'
export type Variant = 'A' | 'B'
export type Operation = 'move' | 'forecast'

export const actions: Record<Action, string> = {
  offer: 'Oferta', counteroffer: 'Kontroferta', accept: 'Akceptacja',
  ask: 'Pytanie', inform: 'Informacja', end_talks: 'Wycofanie się',
}
export const outcomes: Record<Outcome, string> = {
  agreement: 'Porozumienie', no_agreement: 'Zakończenie bez ugody', limit: 'Osiągnięto limit',
}
export const sides: Side[] = ['a', 'b']
export const percent = new Intl.NumberFormat('pl-PL', { style: 'percent', maximumFractionDigits: 2 })
export const date = new Intl.DateTimeFormat('pl-PL', { dateStyle: 'medium', timeStyle: 'medium' })
export const formatDate = (value: string) => date.format(new Date(value))

export interface Profile {
  name: string
  role: string
  private_goals: string
  private_information: string
}
export interface Scenario {
  name: string
  description: string
  conditions: string
  a: Profile
  b: Profile
  starting_side: Side
  turn_limit: number
}
export interface ScenarioTemplate { id: string; scenario: Scenario; updated_at: string }
export interface Term { name: string; value: string; unit: string | null }
export interface Offer { id: string; side: Side; turn: number; terms: Term[] }
export interface Turn {
  number: number
  side: Side
  action: Action
  utterance: string
  offer: Offer | null
  accepted_offer_id: string | null
  created_at: string
}
export interface Prediction {
  speaker: Side
  action: Action
  probability: number
  description: string
  rationale: string
}
export interface Branch extends Prediction { children: Prediction[] }
export interface Forecast {
  turn: number
  next_side: Side
  variant: Variant
  horizon: 1 | 2
  created_at: string
  prompt_version?: string | null
  tree: { branches: Branch[] }
}
export interface Model {
  model: string
  temperature: number | null
  max_tokens: number
  timeout: number
  attempts: number
  prompt_version: string
}
export interface RunSummary {
  id: string
  template_id: string
  name: string
  created_at: string
  completed_turn: number
  turn_limit: number
  outcome: Outcome | null
  model: Model
}
export interface Run extends RunSummary {
  scenario: Scenario
  next_side: Side | null
  active_offer: Offer | null
  agreed_offer: Offer | null
  turns: Turn[]
  forecasts: Forecast[]
}
export interface OperationRequest {
  expected_turn: number
  operation_id: string
}
export interface Observation {
  run_id: string
  turn: number
  actual: Action
  a: Record<Action, number>
  b: Record<Action, number>
}
export interface Metrics { top1: number | null; actual_probability: number | null }
export interface ExperimentRequest {
  template_id: string
  runs: number
  turn_limit: number
  operation_id: string
}
export interface Experiment {
  id: string
  created_at: string
  scenario_name: string
  requested_runs: number
  turn_limit: number
  model: Model
  run_ids: string[]
  observations: Observation[]
  skipped: { run_id: string; turn: number; operation: string; code: string; message: string }[]
  a: Metrics
  b: Metrics
  difference: Metrics
  finished: boolean
  completed_runs: number | null
  error: string | null
  status: 'running' | 'finished' | 'failed' | 'interrupted'
}

export class ApiError extends Error {
  constructor(public code: string, message: string) { super(message) }
}

export async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('network', 'Brak połączenia z backendem. Spróbuj ponownie.')
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    if (response.status === 422) {
      throw new ApiError('validation', 'Sprawdź wymagane pola, ich długość i limit tur.')
    }
    throw new ApiError(error?.code ?? 'server', error?.message ?? 'Backend nie wykonał operacji.')
  }
  return response.json()
}

export function modelLabel(model: Model) {
  return model.model === 'demo:deterministic' ? 'Klient testowy · deterministyczny' : model.model
}
