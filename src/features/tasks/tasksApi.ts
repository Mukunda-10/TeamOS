export type TaskStatus = 'todo' | 'in_progress' | 'blocked' | 'completed' | 'cancelled'
export type TaskPriority = 'low' | 'normal' | 'high' | 'urgent'

export type Task = {
  id: string
  organization_id: string
  title: string
  description: string | null
  status: TaskStatus
  priority: TaskPriority
  project_id: string | null
  team_id: string | null
  inherit_project_access: boolean
  inherit_team_access: boolean
  created_by_membership_id: string
  assignee_membership_id: string | null
  can_manage: boolean
  due_at: string | null
  created_at: string
  updated_at: string
}

export type TaskCreateInput = {
  title: string
  description?: string | null
  status?: TaskStatus
  priority?: TaskPriority
  project_id?: string | null
  team_id?: string | null
  assignee_membership_id?: string | null
  due_at?: string | null
  inherit_project_access?: boolean
  inherit_team_access?: boolean
}

export type TaskUpdateInput = Partial<TaskCreateInput>

