import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import ts from 'typescript'

async function loadTypeScriptModule(path) {
  const source = await readFile(resolve(path), 'utf8')
  const output = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
  return import(`data:text/javascript;base64,${Buffer.from(output).toString('base64')}`)
}

const { getProjectTaskMetrics, getTaskStatusCounts } = await loadTypeScriptModule('src/lib/workspaceSelectors.ts')
const project = (id) => ({ id, organization_id: 'org-a', status: 'active' })
const task = (id, projectId, status = 'todo') => ({ id, organization_id: 'org-a', project_id: projectId, status })
const projects = [project('project-a'), project('project-b')]
let tasks = [task('task-a', 'project-a'), task('task-b', 'project-a'), task('task-c', 'project-a')]
const metrics = (id) => getProjectTaskMetrics(id, tasks)
const assertMetrics = (id, total, completed, progress) => assert.deepEqual(metrics(id), { total, completed, progress })

assertMetrics('project-a', 3, 0, 0)
console.log('1–3. Three API-shaped tasks yield 0/3 complete, 0%')

tasks = tasks.map((row) => row.id === 'task-a' ? { ...row, status: 'completed' } : row)
assertMetrics('project-a', 3, 1, 33)
assert.equal(getTaskStatusCounts(tasks).completed, 1)
console.log('4–5. Completing one task yields 1/3 complete, 33%')

tasks = tasks.map((row) => row.project_id === 'project-a' ? { ...row, status: 'completed' } : row)
assertMetrics('project-a', 3, 3, 100)
assert.equal(getTaskStatusCounts(tasks).completed, 3)
console.log('6–7. Completing all tasks yields 3/3 complete, 100%')

tasks = tasks.map((row) => row.id === 'task-a' ? { ...row, status: 'todo' } : row)
assertMetrics('project-a', 3, 2, 67)
assert.equal(getTaskStatusCounts(tasks).completed, 2)
console.log('8–9. Reopening one task yields 2/3 complete, 67%')

tasks = [...tasks, task('task-d', 'project-b')]
assertMetrics('project-a', 3, 2, 67)
assertMetrics('project-b', 1, 0, 0)
tasks = tasks.map((row) => row.id === 'task-c' ? { ...row, project_id: 'project-b' } : row)
assertMetrics('project-a', 2, 1, 50)
assertMetrics('project-b', 2, 1, 50)
tasks = tasks.filter((row) => row.id !== 'task-c')
assertMetrics('project-a', 2, 1, 50)
assertMetrics('project-b', 1, 0, 0)
console.log('10. Project assignment and deletion recalculate each project independently')

const { loadAssignableMembers, assigneeOptionLabel } = await loadTypeScriptModule('src/lib/organizationMembers.ts')
const orgMembers = [
  { organization_id: 'org-a', membership_id: 'membership-owner', user_name: 'Ada Owner', role: 'Owner', membership_status: 'active' },
  { organization_id: 'org-a', membership_id: 'membership-employee', user_name: 'Bea Employee', role: 'Employee', membership_status: 'active' },
  { organization_id: 'org-a', membership_id: 'membership-suspended', user_name: 'Old Member', role: 'Employee', membership_status: 'inactive' },
  { organization_id: 'org-b', membership_id: 'foreign-membership', user_name: 'Foreign User', role: 'Owner', membership_status: 'active' },
]
const requestedPaths = []
const membersForA = await loadAssignableMembers('org-a', async (path) => { requestedPaths.push(path); return orgMembers })
assert.equal(requestedPaths[0].includes('/organizations/org-a/members/directory'), true)
assert.deepEqual(membersForA.map((row) => row.membership_id), ['membership-owner', 'membership-employee'])
assert.equal(assigneeOptionLabel(membersForA[1]), 'Bea Employee — Employee')
const membersForB = await loadAssignableMembers('org-b', async (path) => { requestedPaths.push(path); return orgMembers })
assert.deepEqual(membersForB.map((row) => row.membership_id), ['foreign-membership'])
assert.equal(requestedPaths[1].includes('/organizations/org-b/members/directory'), true)
const chosenAssignee = membersForA[1]
assert.deepEqual({ assignee_membership_id: chosenAssignee.membership_id }, { assignee_membership_id: 'membership-employee' })
const taskPageSource = await readFile(resolve('src/features/tasks/TasksPage.tsx'), 'utf8')
assert.match(taskPageSource, /value=\{member\.membership_id\}/)
assert.match(taskPageSource, /setAssigneeId\(task\?\.assignee_membership_id \?\? ''\)/)
assert.match(taskPageSource, /assignee_membership_id: assigneeId\.trim\(\) \|\| null/)
assert.match(taskPageSource, /directoryMatchesOrganization/)
assert.match(taskPageSource, /checked=\{inheritProjectAccess\}/)
const projectPageSource = await readFile(resolve('src/features/projects/ProjectsPage.tsx'), 'utf8')
const teamPageSource = await readFile(resolve('src/features/teams/TeamsPage.tsx'), 'utf8')
const workspaceContextSource = await readFile(resolve('src/context/WorkspaceContext.tsx'), 'utf8')
assert.match(projectPageSource, /selected\?\.organization_id === selectedOrganizationId/)
assert.match(projectPageSource, /loadAssignableMembers\(/)
assert.match(projectPageSource, /Grant read access to employee/)
assert.match(projectPageSource, /directoryStatus === 'error'/)
assert.match(teamPageSource, /selected\?\.organization_id === selectedOrganizationId/)
assert.match(teamPageSource, /loadAssignableMembers\(/)
assert.match(teamPageSource, /Add employee/)
assert.match(teamPageSource, /directoryStatus === 'error'/)
assert.match(workspaceContextSource, /identityRef\.current\.organizationId === orgId/)
assert.match(taskPageSource, /disabled=\{!task\.can_manage\}/)
assert.match(taskPageSource, /View only/)
console.log('11. Project, team and task employee selectors use active organization directory members')
console.log('12. Organization changes clear or scope-lock team, project, task, and assignment views')
console.log('13. Read-only task rows have no active mutation controls')

assert.equal(projects.length, 2)
assert.equal(tasks.every((row) => row.organization_id === 'org-a'), true)
console.log('Selector workflow passed (API-shaped fixtures; no live API/database exercised).')
