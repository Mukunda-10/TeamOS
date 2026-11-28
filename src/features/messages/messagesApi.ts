export type Conversation = {
  id: string; organization_id: string; kind: 'direct' | 'channel'; name: string | null
  is_private: boolean; created_by_membership_id: string; created_at: string; updated_at: string
}
export type ConversationMember = { organization_membership_id: string; full_name: string; is_current_user: boolean }
export type Message = {
  id: string; organization_id: string; conversation_id: string; author_membership_id: string
  body: string; created_at: string; updated_at: string; edited_at: string | null
}
export type MessageEvent = { type: 'message' } & Pick<Message, 'id' | 'conversation_id' | 'author_membership_id' | 'body' | 'created_at'>
