import type { TaskStatus } from '@/features/tasks/tasksApi'

export type TaskStatisticsRecord = { project_id: string | null; status: TaskStatus }

export const API_TASK_STATUSES: TaskStatus[] = ['todo', 'in_progress', 'blocked', 'completed', 'cancelled']

export function getProjectTaskMetrics(projectId: string, tasks: TaskStatisticsRecord[]) {
  const projectTasks = tasks.filter((task) => task.project_id === projectId)
  const completed = projectTasks.filter((task) => task.status === 'completed').length
  return {
    total: projectTasks.length,
    completed,
    progress: projectTasks.length ? Math.round((completed / projectTasks.length) * 100) : 0,
  }
}

export function getTaskStatusCounts(tasks: TaskStatisticsRecord[]) {
  return Object.fromEntries(API_TASK_STATUSES.map((status) => [status, tasks.filter((task) => task.status === status).length])) as Record<TaskStatus, number>
}
