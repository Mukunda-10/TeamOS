export type Team = {
  id: string
  organization_id: string
  name: string
  description: string | null
  status: 'active' | 'archived'
  created_by_membership_id: string
  lead_membership_id: string | null
  created_at: string
  updated_at: string
}

export type TeamMember = {
  id: string
  organization_id: string
  team_id: string
  organization_membership_id: string
  status: string
  created_at: string
}

export type TeamCreateInput = { name: string; description?: string | null }
export type TeamUpdateInput = { name?: string; description?: string | null; status?: 'active' | 'archived' }

