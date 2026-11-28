export type Person = { name: string; initials: string; color: string; role?: string }

export type Project = {
  id: string
  name: string
  client: string
  color: string
  due: string
  status: 'On track' | 'At risk' | 'Completed'
  team: Person[]
}

export type Task = {
  id: string
  title: string
  projectId: string
  due: string
  priority: 'High' | 'Medium' | 'Low'
  status: 'To do' | 'In progress' | 'In review' | 'Completed'
  assignee: Person
}

export type Activity = {
  id: string
  person: Person
  action: string
  target: string
  time: string
  kind: 'task' | 'project' | 'comment' | 'document'
}

export type Meeting = {
  id: string
  title: string
  time: string
  duration: string
  location: string
  people: Person[]
  color: string
  dateLabel: string
}

export type Team = { id: string; name: string; description: string; members: Person[]; projects: number; color: string }

export type Conversation = {
  id: string
  name: string
  initials: string
  color: string
  kind: 'team' | 'direct'
  online?: boolean
  lastMessage: string
  time: string
  unread?: number
  messages: { id: string; author: string; initials: string; color: string; text: string; time: string; mine?: boolean }[]
}

export type WorkspaceDocument = { id: string; title: string; type: string; project: string; updated: string; owner: Person; size: string; color: string }
