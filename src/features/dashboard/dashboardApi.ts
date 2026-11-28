import type { Organization } from '@/context/OrganizationContext'

export type DashboardProject = {
  id: string
  name: string
  description: string | null
  status: 'active' | 'archived'
  due_at?: string | null
}

export type DashboardTask = {
  id: string
  title: string
  status: 'todo' | 'in_progress' | 'blocked' | 'completed' | 'cancelled'
  project_id: string | null
  due_at: string | null
  updated_at: string
}

export type DashboardActivity = {
  id: string
  actor_membership_id: string | null
  action: string
  target_type: string
  target_id: string | null
  created_at: string
}

export type DashboardMeeting = {
  id: string
  title: string
  status: string
  starts_at: string
  ends_at: string
}

export type DashboardData = {
  organization: Organization
  projects: DashboardProject[]
  tasks: DashboardTask[]
  activity: DashboardActivity[]
  meetings: DashboardMeeting[]
}

type GetJson = <T>(path: string) => Promise<T>

async function getAllPages<T>(get: GetJson, path: string): Promise<T[]> {
  const pageSize = 100
  const items: T[] = []
  for (let offset = 0; ; offset += pageSize) {
    const page = await get<T[]>(`${path}?limit=${pageSize}&offset=${offset}`)
    items.push(...page)
    if (page.length < pageSize) return items
  }
}

export async function loadDashboardData(get: GetJson, organization: Organization): Promise<DashboardData> {
  const base = `/api/v1/organizations/${encodeURIComponent(organization.id)}`
  const [projects, tasks, activity, meetings] = await Promise.all([
    getAllPages<DashboardProject>(get, `${base}/projects`),
    getAllPages<DashboardTask>(get, `${base}/tasks`),
    get<DashboardActivity[]>(`${base}/activity?limit=8&offset=0`),
    get<DashboardMeeting[]>(`${base}/meetings?limit=100&offset=0`),
  ])
  return {
    organization,
    projects,
    tasks,
    activity,
    meetings: meetings.filter((meeting) => meeting.status === 'scheduled'),
  }
}

export function parseApiUtc(value: string): Date {
  // TeamOS DATETIME values are stored as UTC; the API may serialize them without Z.
  return new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`)
}

export function dueThisLocalWeek(tasks: DashboardTask[], now = new Date()): number {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const daysSinceMonday = (start.getDay() + 6) % 7
  start.setDate(start.getDate() - daysSinceMonday)
  const end = new Date(start)
  end.setDate(end.getDate() + 7)
  return tasks.filter((task) => {
    if (!task.due_at || task.status === 'completed' || task.status === 'cancelled') return false
    const due = parseApiUtc(task.due_at)
    return due >= start && due < end
  }).length
}
