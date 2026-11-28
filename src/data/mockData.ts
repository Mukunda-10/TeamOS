import type { Activity, Conversation, Meeting, Person, Project, Task, Team, WorkspaceDocument } from '@/types/workspace'

export const people: Person[] = [
  { name: 'Maya Patel', initials: 'MP', color: 'violet', role: 'Product Designer' },
  { name: 'Jordan Lee', initials: 'JL', color: 'blue', role: 'Product Manager' },
  { name: 'Sam Rivera', initials: 'SR', color: 'amber', role: 'Engineering Lead' },
  { name: 'Priya Sharma', initials: 'PS', color: 'rose', role: 'Marketing' },
  { name: 'Alex Morgan', initials: 'AM', color: 'teal', role: 'Design' },
  { name: 'Chris Wong', initials: 'CW', color: 'indigo', role: 'Engineering' },
  { name: 'Taylor Kim', initials: 'TK', color: 'orange', role: 'Operations' },
]

export const initialProjects: Project[] = [
  { id: 'p1', name: 'Website redesign', client: 'Brand & marketing', color: 'violet', due: '2026-11-24', status: 'On track', team: [people[0], people[1], people[4]] },
  { id: 'p2', name: 'Mobile app v2.0', client: 'Product & engineering', color: 'blue', due: '2026-12-02', status: 'On track', team: [people[2], people[5], people[0]] },
  { id: 'p3', name: 'Q4 campaign launch', client: 'Growth marketing', color: 'amber', due: '2026-11-18', status: 'At risk', team: [people[3], people[6], people[1]] },
  { id: 'p4', name: 'Customer insights hub', client: 'Customer experience', color: 'teal', due: '2026-12-16', status: 'On track', team: [people[1], people[4], people[5]] },
]

export const initialTasks: Task[] = [
  { id: 't1', title: 'Finalize homepage wireframes', projectId: 'p1', due: '2026-11-09', priority: 'High', status: 'In progress', assignee: people[0] },
  { id: 't2', title: 'Review Q4 campaign assets', projectId: 'p3', due: '2026-11-10', priority: 'High', status: 'In review', assignee: people[3] },
  { id: 't3', title: 'API integration requirements', projectId: 'p2', due: '2026-11-11', priority: 'Medium', status: 'To do', assignee: people[2] },
  { id: 't4', title: 'Update onboarding illustrations', projectId: 'p2', due: '2026-11-12', priority: 'Low', status: 'In progress', assignee: people[4] },
  { id: 't5', title: 'Share research highlights', projectId: 'p4', due: '2026-11-13', priority: 'Medium', status: 'To do', assignee: people[1] },
  { id: 't6', title: 'Accessibility audit notes', projectId: 'p1', due: '2026-11-14', priority: 'Low', status: 'Completed', assignee: people[5] },
  { id: 't7', title: 'Landing page copy review', projectId: 'p3', due: '2026-11-15', priority: 'Medium', status: 'In progress', assignee: people[3] },
]

export const initialActivity: Activity[] = [
  { id: 'a1', person: people[1], action: 'completed a task in', target: 'Website redesign', time: '12 min ago', kind: 'task' },
  { id: 'a2', person: people[4], action: 'left a comment on', target: 'Homepage concepts', time: '38 min ago', kind: 'comment' },
  { id: 'a3', person: people[3], action: 'uploaded a new file to', target: 'Q4 campaign launch', time: '1 hr ago', kind: 'document' },
  { id: 'a4', person: people[2], action: 'created a new task in', target: 'Mobile app v2.0', time: '2 hrs ago', kind: 'task' },
]

export const initialMeetings: Meeting[] = [
  { id: 'm1', title: 'Product weekly sync', time: '10:30 AM', duration: '30 min', location: 'Google Meet', people: [people[0], people[1], people[2], people[4]], color: 'violet', dateLabel: 'Today, Nov 9' },
  { id: 'm2', title: 'Q4 campaign review', time: '1:00 PM', duration: '45 min', location: 'Marketing room', people: [people[3], people[6], people[1]], color: 'amber', dateLabel: 'Today, Nov 9' },
  { id: 'm3', title: 'Design critique', time: '3:30 PM', duration: '30 min', location: 'Google Meet', people: [people[0], people[4], people[5]], color: 'blue', dateLabel: 'Today, Nov 9' },
  { id: 'm4', title: 'Customer interviews debrief', time: '11:00 AM', duration: '45 min', location: 'Zoom · Room 2', people: [people[1], people[4]], color: 'teal', dateLabel: 'Tomorrow, Nov 10' },
]

export const initialTeams: Team[] = [
  { id: 'team1', name: 'Product & Design', description: 'Building thoughtful experiences from discovery to delivery.', members: [people[0], people[1], people[4]], projects: 4, color: 'violet' },
  { id: 'team2', name: 'Engineering', description: 'Turning ambitious ideas into reliable, scalable products.', members: [people[2], people[5]], projects: 3, color: 'blue' },
  { id: 'team3', name: 'Marketing & Growth', description: 'Connecting our product with the people who need it.', members: [people[3], people[6], people[1]], projects: 2, color: 'amber' },
]

export const initialConversations: Conversation[] = [
  { id: 'c1', name: 'product-design', initials: 'PD', color: 'violet', kind: 'team', lastMessage: 'Maya: added the latest concepts', time: '9:42 AM', unread: 3, messages: [
    { id: 'cm1', author: 'Jordan Lee', initials: 'JL', color: 'blue', text: 'Quick update: the stakeholder review is now Thursday. Can we have the prototype ready by Wednesday afternoon?', time: '9:12 AM' },
    { id: 'cm2', author: 'Alex Morgan', initials: 'AM', color: 'teal', text: 'That works on my side. I’ll finish the interaction states this morning.', time: '9:24 AM' },
    { id: 'cm3', author: 'Maya Patel', initials: 'MP', color: 'violet', text: 'Perfect — I just added the latest concepts to the project board. Take a look when you have a moment ✨', time: '9:42 AM', mine: true },
  ] },
  { id: 'c2', name: 'Jordan Lee', initials: 'JL', color: 'blue', kind: 'direct', online: true, lastMessage: 'Sounds good, see you there!', time: '8:56 AM', messages: [
    { id: 'jm1', author: 'Jordan Lee', initials: 'JL', color: 'blue', text: 'Are we still on for the product sync this morning?', time: '8:48 AM' },
    { id: 'jm2', author: 'Maya Patel', initials: 'MP', color: 'violet', text: 'Absolutely, see you at 10:30!', time: '8:51 AM', mine: true },
    { id: 'jm3', author: 'Jordan Lee', initials: 'JL', color: 'blue', text: 'Sounds good, see you there!', time: '8:56 AM' },
  ] },
  { id: 'c3', name: 'announcements', initials: 'AN', color: 'rose', kind: 'team', lastMessage: 'Taylor: Town hall starts at 2 PM', time: 'Yesterday', messages: [] },
  { id: 'c4', name: 'Sam Rivera', initials: 'SR', color: 'amber', kind: 'direct', online: false, lastMessage: 'I pushed the API notes to the doc', time: 'Yesterday', messages: [] },
  { id: 'c5', name: 'marketing-team', initials: 'MT', color: 'orange', kind: 'team', lastMessage: 'Priya: campaign assets are ready for review', time: 'Mon', messages: [] },
]

export const initialDocuments: WorkspaceDocument[] = [
  { id: 'd1', title: 'Website redesign — creative brief', type: 'PDF', project: 'Website redesign', updated: 'Today, 9:20 AM', owner: people[0], size: '2.4 MB', color: 'rose' },
  { id: 'd2', title: 'Mobile app v2.0 product requirements', type: 'DOC', project: 'Mobile app v2.0', updated: 'Yesterday', owner: people[1], size: '840 KB', color: 'blue' },
  { id: 'd3', title: 'Q4 campaign media plan', type: 'SHEET', project: 'Q4 campaign launch', updated: 'Nov 6, 2026', owner: people[3], size: '1.1 MB', color: 'teal' },
  { id: 'd4', title: 'Customer interview synthesis', type: 'DOC', project: 'Customer insights hub', updated: 'Nov 5, 2026', owner: people[4], size: '640 KB', color: 'violet' },
  { id: 'd5', title: 'Brand guidelines 2026', type: 'PDF', project: 'Brand & marketing', updated: 'Nov 2, 2026', owner: people[3], size: '5.8 MB', color: 'amber' },
]

export const orgs = [
  { id: 'acme', name: 'Acme Studio', short: 'AS', color: 'violet' },
  { id: 'northstar', name: 'Northstar Labs', short: 'NL', color: 'blue' },
  { id: 'bright', name: 'Brightside Co.', short: 'BC', color: 'amber' },
]
