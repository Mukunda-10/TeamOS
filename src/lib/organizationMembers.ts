export type AssignableOrganizationMember = {
  organization_id: string
  membership_id: string
  user_name: string
  role: string
  membership_status: 'active'
  is_current_user: boolean
}

export async function loadAssignableMembers(
  organizationId: string,
  getPage: (path: string) => Promise<AssignableOrganizationMember[]>,
): Promise<AssignableOrganizationMember[]> {
  const rows: AssignableOrganizationMember[] = []
  const pageSize = 100
  for (let offset = 0; ; offset += pageSize) {
    const page = await getPage(`/api/v1/organizations/${encodeURIComponent(organizationId)}/members/directory?limit=${pageSize}&offset=${offset}`)
    rows.push(...page.filter((row) => row.organization_id === organizationId && row.membership_status === 'active'))
    if (page.length < pageSize) return rows
  }
}

export function assigneeOptionLabel(member: AssignableOrganizationMember): string {
  return `${member.user_name} — ${member.role}`
}
