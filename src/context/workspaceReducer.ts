import type { Project, Task, Team } from '@/types/workspace'

export type WorkspaceState = { projects: Project[]; tasks: Task[]; teams: Team[] }

export type WorkspaceAction =
  | { type: 'project/add'; project: Project }
  | { type: 'task/add'; task: Task }
  | { type: 'task/update'; id: string; changes: Partial<Omit<Task, 'id'>> }
  | { type: 'task/toggle-completion'; id: string }
  | { type: 'task/delete'; id: string }
  | { type: 'team/add'; team: Team }

export function workspaceReducer(state: WorkspaceState, action: WorkspaceAction): WorkspaceState {
  switch (action.type) {
    case 'project/add':
      if (state.projects.some((project) => project.id === action.project.id)) return state
      return { ...state, projects: [action.project, ...state.projects] }
    case 'task/add':
      if (!state.projects.some((project) => project.id === action.task.projectId)) return state
      if (state.tasks.some((task) => task.id === action.task.id)) return state
      return { ...state, tasks: [action.task, ...state.tasks] }
    case 'task/update': {
      if ('projectId' in action.changes && !state.projects.some((project) => project.id === action.changes.projectId)) return state
      return { ...state, tasks: state.tasks.map((task) => task.id === action.id ? { ...task, ...action.changes } : task) }
    }
    case 'task/toggle-completion':
      return { ...state, tasks: state.tasks.map((task) => task.id === action.id ? { ...task, status: task.status === 'Completed' ? 'To do' : 'Completed' } : task) }
    case 'task/delete':
      return { ...state, tasks: state.tasks.filter((task) => task.id !== action.id) }
    case 'team/add':
      if (state.teams.some((team) => team.id === action.team.id)) return state
      return { ...state, teams: [action.team, ...state.teams] }
  }
}
