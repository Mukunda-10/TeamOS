export type Meeting = {
  id: string; organization_id: string; title: string; description: string | null; status: string
  starts_at: string; ends_at: string; project_id: string | null; team_id: string | null
  created_by_membership_id: string; created_at: string
}
export type MeetingParticipant = {
  organization_membership_id: string; full_name: string; status: 'invited' | 'accepted' | 'declined'; participant_role: string; is_current_user: boolean
}
export type MeetingNote = {
  id: string; organization_id: string; meeting_id: string; body: string
  inherit_participant_access: boolean; acl_version: number; updated_by_membership_id: string; updated_at: string
}
