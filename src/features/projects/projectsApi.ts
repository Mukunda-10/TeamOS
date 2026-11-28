export type Project = {
  id: string
  organization_id: string
  name: string
  description: string | null
  status: 'active' | 'archived'
  team_id: string | null
  created_by_membership_id: string
  created_at: string
  updated_at: string
}

export type ProjectCreateInput = { name: string; description?: string | null; team_id?: string | null }
export type ProjectUpdateInput = { name?: string; description?: string | null; status?: 'active' | 'archived' }

