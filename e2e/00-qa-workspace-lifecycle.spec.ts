import { test, expect, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'

const owner = {
  email: process.env.TEAMOS_QA_OWNER_EMAIL,
  password: process.env.TEAMOS_QA_OWNER_PASSWORD,
  name: 'TeamOS QA Owner',
}
const employee = {
  email: process.env.TEAMOS_QA_EMPLOYEE_EMAIL,
  password: process.env.TEAMOS_QA_EMPLOYEE_PASSWORD,
  name: 'TeamOS QA Employee',
}
const api = 'http://127.0.0.1:8000/api/v1'

async function waitForWorkspaceState(page: Page) {
  const readyHeading = page.getByRole('heading', { name: 'Create or join a workspace' })
    .or(page.getByRole('heading', { name: /Good morning|Good afternoon|Good evening/ }))
  await expect(readyHeading).toBeVisible()
}

async function login(page: Page, account: typeof owner) {
  await page.goto('/login', { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Work email').fill(account.email!)
  await page.getByLabel('Password').fill(account.password!)
  const responsePromise = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Sign in' }).click()
  const response = await responsePromise
  if (response.status() !== 200) throw new Error(`Login returned HTTP ${response.status()}.`)
  const payload = await response.json() as { access_token: string }
  await waitForWorkspaceState(page)
  return payload.access_token
}

async function registerIfMissing(page: Page, account: typeof owner) {
  await page.goto('/login', { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Work email').fill(account.email!)
  await page.getByLabel('Password').fill(account.password!)
  const initialLogin = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Sign in' }).click()
  const initialResponse = await initialLogin
  if (initialResponse.status() === 200) {
    const payload = await initialResponse.json() as { access_token: string }
    await waitForWorkspaceState(page)
    return payload.access_token
  }
  if (initialResponse.status() !== 401) throw new Error(`Initial login returned HTTP ${initialResponse.status()}.`)
  await expect(page.getByRole('alert')).toContainText('Invalid email or password.')

  await page.goto('/register', { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Full name').fill(account.name)
  await page.getByLabel('Work email').fill(account.email!)
  await page.getByLabel('Password').fill(account.password!)
  const registration = page.waitForResponse((response) =>
    new URL(response.url()).pathname === '/api/v1/auth/register' && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Create account' }).click()
  const response = await registration
  if (response.status() === 409) {
    // A prior interrupted QA run may have created the account; only reuse it
    // when its credentials authenticate successfully.
    return login(page, account)
  }
  if (response.status() !== 201) throw new Error(`Registration returned HTTP ${response.status()}.`)
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('status')).toContainText('Your account is ready.')
  return login(page, account)
}

async function selectEmployee(select: ReturnType<Page['locator']>, employeeName: string) {
  const membershipId = await select.locator('option').evaluateAll((options, name) =>
    options.find((option) => option.textContent?.includes(name))?.getAttribute('value') ?? '', employeeName)
  expect(membershipId, 'active employee must appear in the organization directory dropdown').not.toBe('')
  await select.selectOption(membershipId)
}

async function selectOrganization(page: Page, organizationName: string) {
  const sidebar = page.locator('aside')
  await sidebar.getByRole('button').filter({ hasText: 'Workspace' }).first().click()
  await sidebar.getByRole('button').filter({ hasText: organizationName }).last().click()
}

test('dedicated Owner and Employee accounts complete organization, resource, tenant and session QA', async ({ browser }) => {
  test.skip(!owner.email || !owner.password || !employee.email || !employee.password,
    'Set the four TEAMOS_QA_* variables from the Git-ignored local credentials file.')
  test.setTimeout(180_000)

  const runTag = `${new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 12)}-${randomUUID().slice(0, 6)}`
  let orgA = `TeamOS QA Workspace A ${runTag}`
  let orgB = `TeamOS QA Workspace B ${runTag}`
  const teamName = `QA Team ${runTag}`
  const projectName = `QA Project ${runTag}`
  const taskTitle = `QA Assigned Task ${runTag}`

  const ownerContext = await browser.newContext()
  const ownerPage = await ownerContext.newPage()
  const ownerToken = await registerIfMissing(ownerPage, owner)
  const employeeContext = await browser.newContext()
  const employeePage = await employeeContext.newPage()
  const employeeToken = await registerIfMissing(employeePage, employee)

  const ownerNeedsOnboarding = await ownerPage.getByRole('heading', { name: 'Create or join a workspace' }).isVisible().catch(() => false)
  const employeeNeedsOnboarding = await employeePage.getByRole('heading', { name: 'Create or join a workspace' }).isVisible().catch(() => false)
  const ownerOrgResponse = await ownerPage.request.get(`${api}/organizations`, { headers: { Authorization: `Bearer ${ownerToken}` } })
  const employeeOrgResponse = await employeePage.request.get(`${api}/organizations`, { headers: { Authorization: `Bearer ${employeeToken}` } })
  expect(ownerOrgResponse.status()).toBe(200)
  expect(employeeOrgResponse.status()).toBe(200)
  let ownerOrganizations = await ownerOrgResponse.json() as Array<{ id: string; name: string; created_at?: string }>
  const employeeOrganizations = await employeeOrgResponse.json() as Array<{ id: string; name: string; created_at?: string }>
  const employeeOrganizationIds = new Set(employeeOrganizations.map((item) => item.id))
  const sharedOrganization = ownerOrganizations
    .filter((item) => employeeOrganizationIds.has(item.id))
    .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))[0]

  let organizationId: string
  let employeeAlreadyMember = false
  if (sharedOrganization) {
    orgA = sharedOrganization.name
    organizationId = sharedOrganization.id
    employeeAlreadyMember = true
    await selectOrganization(ownerPage, orgA)
  } else {
    if (ownerNeedsOnboarding) {
      await ownerPage.getByLabel('Organization name').fill(orgA)
      await ownerPage.getByRole('button', { name: /Create organization/ }).click()
    } else {
      const created = await ownerPage.request.post(`${api}/organizations`, {
        headers: { Authorization: `Bearer ${ownerToken}` }, data: { name: orgA },
      })
      expect(created.status()).toBe(201)
      await ownerPage.reload()
      await selectOrganization(ownerPage, orgA)
    }
    await expect(ownerPage).toHaveURL('http://localhost:5173/')
    await expect(ownerPage.getByRole('heading', { name: /Good morning|Good afternoon|Good evening/ })).toBeVisible()
    await expect(ownerPage.getByText(owner.name, { exact: true }).first()).toBeVisible()
    const ownerOrgs = await ownerPage.request.get(`${api}/organizations`, { headers: { Authorization: `Bearer ${ownerToken}` } })
    expect(ownerOrgs.status()).toBe(200)
    ownerOrganizations = await ownerOrgs.json() as Array<{ id: string; name: string; created_at?: string }>
    organizationId = ownerOrganizations.find((item) => item.name === orgA)!.id
  }

  await ownerPage.getByRole('link', { name: 'Organization settings' }).click()
  await expect(ownerPage.getByRole('heading', { name: 'Organization settings' })).toBeVisible()
  const organizationCode = (await ownerPage.locator('code').first().innerText()).trim()
  expect(organizationCode).toMatch(/^TM-[A-Z0-9]{12}$/)

  if (!employeeAlreadyMember) {
    if (employeeNeedsOnboarding) {
      await employeePage.getByLabel('Organization code').fill(organizationCode)
      await employeePage.getByRole('button', { name: 'Find organization' }).click()
      await expect(employeePage.getByText(orgA, { exact: true })).toBeVisible()
      await employeePage.getByRole('button', { name: 'Request to join' }).click()
      await expect(employeePage.getByText('pending', { exact: true })).toBeVisible()
    } else {
      const joinRequest = await employeePage.request.post(`${api}/organizations/join-requests`, {
        headers: { Authorization: `Bearer ${employeeToken}` }, data: { organization_code: organizationCode },
      })
      expect(joinRequest.status()).toBe(201)
    }
    await ownerPage.reload()
    await selectOrganization(ownerPage, orgA)
    await ownerPage.getByRole('link', { name: 'Organization settings' }).click()
    const applicant = ownerPage.getByText(employee.name, { exact: true })
    await expect(applicant).toBeVisible()
    await applicant.locator('xpath=../..').getByRole('button', { name: 'Approve' }).click()
    await expect(ownerPage.getByText(employee.name, { exact: true })).toHaveCount(0)
    await ownerPage.reload()
    await selectOrganization(ownerPage, orgA)
  }

  await ownerPage.getByRole('link', { name: 'Teams', exact: true }).click()
  await ownerPage.getByRole('button', { name: 'Create team' }).click()
  await ownerPage.getByLabel('Team name').fill(teamName)
  await ownerPage.getByLabel('Description').fill('Created by dedicated full-stack QA.')
  await ownerPage.getByRole('button', { name: 'Create team', exact: true }).last().click()
  await expect(ownerPage.getByText(teamName, { exact: true })).toBeVisible()
  await ownerPage.getByRole('button', { name: `View ${teamName}` }).click()
  const teamMemberSelect = ownerPage.getByLabel('Add employee to team')
  await expect(teamMemberSelect).toBeEnabled()
  await selectEmployee(teamMemberSelect, employee.name)
  await ownerPage.getByRole('button', { name: 'Add member', exact: true }).click()
  await expect(ownerPage.getByText(employee.name, { exact: true })).toBeVisible()
  await ownerPage.getByRole('button', { name: 'Close dialog' }).click().catch(() => undefined)

  await ownerPage.getByRole('link', { name: 'Projects', exact: true }).click()
  await ownerPage.getByRole('button', { name: 'New project' }).click()
  await ownerPage.getByLabel('Project name').fill(projectName)
  await ownerPage.getByLabel('Description').fill('Created by dedicated full-stack QA.')
  await ownerPage.getByLabel('Team (optional)').selectOption({ label: teamName })
  await ownerPage.getByRole('button', { name: 'Create project', exact: true }).click()
  await expect(ownerPage.getByText(projectName, { exact: true })).toBeVisible()
  await ownerPage.getByRole('button', { name: `Open ${projectName} details` }).click()
  const projectMemberSelect = ownerPage.getByLabel('Grant read access to employee')
  await expect(projectMemberSelect).toBeEnabled()
  await selectEmployee(projectMemberSelect, employee.name)
  await ownerPage.getByRole('button', { name: 'Grant access', exact: true }).click()
  await ownerPage.getByRole('button', { name: 'Close dialog' }).click()

  const projectsResponse = await ownerPage.request.get(`${api}/organizations/${organizationId}/projects`, {
    headers: { Authorization: `Bearer ${ownerToken}` },
  })
  expect(projectsResponse.status()).toBe(200)
  const qaProject = (await projectsResponse.json() as Array<{ id: string; name: string }>).find((item) => item.name === projectName)
  expect(qaProject).toBeTruthy()

  await ownerPage.getByRole('link', { name: 'Tasks', exact: true }).click()
  await ownerPage.getByRole('button', { name: 'New task' }).click()
  await ownerPage.getByLabel('Task title').fill(taskTitle)
  await ownerPage.getByRole('dialog').getByLabel(/^Project/).selectOption({ label: projectName })
  const assigneeSelect = ownerPage.getByLabel('Assign task to')
  await expect(assigneeSelect).toBeEnabled()
  await selectEmployee(assigneeSelect, employee.name)
  await expect(ownerPage.getByLabel(/Share with project readers/)).toBeChecked()
  await ownerPage.getByRole('button', { name: 'Create task', exact: true }).click()
  await expect(ownerPage.getByText(taskTitle, { exact: true })).toBeVisible()

  const tasksResponse = await ownerPage.request.get(`${api}/organizations/${organizationId}/tasks`, {
    headers: { Authorization: `Bearer ${ownerToken}` },
  })
  expect(tasksResponse.status()).toBe(200)
  const qaTask = (await tasksResponse.json() as Array<{ id: string; title: string }>).find((item) => item.title === taskTitle)
  expect(qaTask).toBeTruthy()

  const ownerOrgListResponse = await ownerPage.request.get(`${api}/organizations`, {
    headers: { Authorization: `Bearer ${ownerToken}` },
  })
  const employeeOrgListResponse = await employeePage.request.get(`${api}/organizations`, {
    headers: { Authorization: `Bearer ${employeeToken}` },
  })
  expect(ownerOrgListResponse.status()).toBe(200)
  expect(employeeOrgListResponse.status()).toBe(200)
  const allOwnerOrganizations = await ownerOrgListResponse.json() as Array<{ id: string; name: string; created_at?: string }>
  const allEmployeeOrganizations = await employeeOrgListResponse.json() as Array<{ id: string; name: string }>
  const employeeOrgIds = new Set(allEmployeeOrganizations.map((item) => item.id))
  const ownerOnlyQaOrganization = allOwnerOrganizations
    .filter((item) => item.name.startsWith('TeamOS QA Workspace B ') && !employeeOrgIds.has(item.id))
    .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''))[0]
  let secondOrgId: string
  let secondProjectName: string
  if (ownerOnlyQaOrganization) {
    orgB = ownerOnlyQaOrganization.name
    secondOrgId = ownerOnlyQaOrganization.id
    const existingProjects = await ownerPage.request.get(`${api}/organizations/${secondOrgId}/projects`, {
      headers: { Authorization: `Bearer ${ownerToken}` },
    })
    expect(existingProjects.status()).toBe(200)
    const rows = await existingProjects.json() as Array<{ name: string }>
    secondProjectName = rows[0]?.name ?? `${projectName} isolated`
    if (!rows.length) {
      const createdProject = await ownerPage.request.post(`${api}/organizations/${secondOrgId}/projects`, {
        headers: { Authorization: `Bearer ${ownerToken}` },
        data: { name: secondProjectName, description: null, team_id: null },
      })
      expect(createdProject.status()).toBe(201)
    }
  } else {
    const secondOrgResponse = await ownerPage.request.post(`${api}/organizations`, {
      headers: { Authorization: `Bearer ${ownerToken}` }, data: { name: orgB },
    })
    expect(secondOrgResponse.status()).toBe(201)
    const secondOrg = await secondOrgResponse.json() as { id: string }
    secondOrgId = secondOrg.id
    secondProjectName = `${projectName} isolated`
    const secondProjectResponse = await ownerPage.request.post(`${api}/organizations/${secondOrgId}/projects`, {
      headers: { Authorization: `Bearer ${ownerToken}` },
      data: { name: secondProjectName, description: null, team_id: null },
    })
    expect(secondProjectResponse.status()).toBe(201)
  }

  await ownerPage.reload()
  await ownerPage.getByRole('link', { name: 'Projects', exact: true }).click()
  await selectOrganization(ownerPage, orgB)
  await expect(ownerPage.getByText(secondProjectName, { exact: true })).toBeVisible()
  await selectOrganization(ownerPage, orgA)
  await expect(ownerPage.getByText(projectName, { exact: true })).toBeVisible()

  await employeePage.reload()
  await expect(employeePage).toHaveURL(/\/$/)
  await selectOrganization(employeePage, orgA)
  await employeePage.getByRole('link', { name: 'Teams', exact: true }).click()
  await expect(employeePage.getByText(teamName, { exact: true })).toBeVisible()
  await employeePage.getByRole('link', { name: 'Projects', exact: true }).click()
  await expect(employeePage.getByText(projectName, { exact: true })).toBeVisible()
  await employeePage.getByRole('link', { name: 'Tasks', exact: true }).click()
  await expect(employeePage.getByText(taskTitle, { exact: true })).toBeVisible()
  await expect(employeePage.getByRole('alert').filter({ hasText: 'Permission denied' })).toHaveCount(0)
  await expect(employeePage.getByRole('button', { name: `Complete ${taskTitle}` })).toBeDisabled()

  const outsiderRead = await employeePage.request.get(`${api}/organizations/${secondOrgId}/projects`, {
    headers: { Authorization: `Bearer ${employeeToken}` },
  })
  expect([403, 404]).toContain(outsiderRead.status())
  const employeeWrite = await employeePage.request.post(`${api}/organizations/${organizationId}/tasks`, {
    headers: { Authorization: `Bearer ${employeeToken}` },
    data: { title: `Unauthorized ${runTag}`, project_id: qaProject!.id },
  })
  expect(employeeWrite.status()).toBe(403)
  const employeeTeamWrite = await employeePage.request.post(`${api}/organizations/${organizationId}/teams`, {
    headers: { Authorization: `Bearer ${employeeToken}` }, data: { name: `Unauthorized team ${runTag}` },
  })
  expect(employeeTeamWrite.status()).toBe(403)
  const employeeProjectWrite = await employeePage.request.post(`${api}/organizations/${organizationId}/projects`, {
    headers: { Authorization: `Bearer ${employeeToken}` }, data: { name: `Unauthorized project ${runTag}` },
  })
  expect(employeeProjectWrite.status()).toBe(403)
  const employeeTaskUpdate = await employeePage.request.patch(`${api}/organizations/${organizationId}/tasks/${qaTask!.id}`, {
    headers: { Authorization: `Bearer ${employeeToken}` }, data: { status: 'completed' },
  })
  expect(employeeTaskUpdate.status()).toBe(403)

  await employeePage.reload()
  await selectOrganization(employeePage, orgA)
  await expect(employeePage.getByText(taskTitle, { exact: true })).toBeVisible()
  await employeePage.getByRole('button', { name: 'Open user profile' }).click()
  await employeePage.getByRole('button', { name: 'Sign out' }).click()
  await expect(employeePage).toHaveURL(/\/login$/)
  const revokedSession = await employeePage.request.get(`${api}/auth/me`, {
    headers: { Authorization: `Bearer ${employeeToken}` },
  })
  expect(revokedSession.status()).toBe(401)

  await ownerPage.getByRole('button', { name: 'Open user profile' }).click()
  await ownerPage.getByRole('button', { name: 'Sign out' }).click()
  await expect(ownerPage).toHaveURL(/\/login$/)
  await employeeContext.close()
  await ownerContext.close()
})
