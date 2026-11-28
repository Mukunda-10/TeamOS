import { test, expect, type Browser, type Page } from '@playwright/test'

const api = 'http://127.0.0.1:8000/api/v1'
const ownerAccount = { email: process.env.TEAMOS_QA_OWNER_EMAIL, password: process.env.TEAMOS_QA_OWNER_PASSWORD, name: 'TeamOS QA Owner' }
const employeeAccount = { email: process.env.TEAMOS_QA_EMPLOYEE_EMAIL, password: process.env.TEAMOS_QA_EMPLOYEE_PASSWORD, name: 'TeamOS QA Employee' }

async function login(browser: Browser, account: typeof ownerAccount) {
  const context = await browser.newContext()
  const page = await context.newPage()
  await page.goto('/login')
  await page.getByLabel('Work email').fill(account.email!)
  await page.getByLabel('Password').fill(account.password!)
  const responsePromise = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/v1/auth/login')
  await page.getByRole('button', { name: 'Sign in' }).click()
  const response = await responsePromise
  expect(response.status()).toBe(200)
  const { access_token: token } = await response.json() as { access_token: string }
  await expect(page.getByRole('button', { name: 'Open user profile' })).toBeVisible()
  return { context, page, token }
}

async function selectOrganization(page: Page, name: string) {
  const sidebar = page.locator('aside')
  await sidebar.getByRole('button').filter({ hasText: 'Workspace' }).first().click()
  await sidebar.getByRole('button').filter({ hasText: name }).last().click()
}

test('Owner and Employee use real private messaging, meetings, invitations and note ACLs', async ({ browser }) => {
  test.skip(!ownerAccount.email || !ownerAccount.password || !employeeAccount.email || !employeeAccount.password,
    'QA account credentials are loaded only by the secured local test process.')
  test.setTimeout(180_000)
  const owner = await login(browser, ownerAccount)
  const employee = await login(browser, employeeAccount)
  const headersOwner = { Authorization: `Bearer ${owner.token}` }
  const headersEmployee = { Authorization: `Bearer ${employee.token}` }
  const [ownerOrgsResponse, employeeOrgsResponse] = await Promise.all([
    owner.page.request.get(`${api}/organizations`, { headers: headersOwner }),
    employee.page.request.get(`${api}/organizations`, { headers: headersEmployee }),
  ])
  expect(ownerOrgsResponse.status()).toBe(200); expect(employeeOrgsResponse.status()).toBe(200)
  const ownerOrgs = await ownerOrgsResponse.json() as Array<{ id: string; name: string; created_at: string }>
  const employeeOrgs = await employeeOrgsResponse.json() as Array<{ id: string; name: string; created_at: string }>
  const employeeOrgIds = new Set(employeeOrgs.map((item) => item.id))
  const sharedOrganizations = ownerOrgs.filter((item) => employeeOrgIds.has(item.id)).sort((a, b) => b.created_at.localeCompare(a.created_at))
  const shared = sharedOrganizations[0]
  const alternateOrganization = sharedOrganizations[1]
  test.skip(!shared, 'The dedicated QA Owner and Employee do not currently share an organization.')
  await selectOrganization(owner.page, shared.name)
  await selectOrganization(employee.page, shared.name)

  const runId = `QA ${new Date().toISOString()} ${Math.random().toString(36).slice(2, 7)}`
  await owner.page.getByRole('link', { name: 'Messages', exact: true }).click()
  await owner.page.getByRole('button', { name: 'New message' }).click()
  await owner.page.getByLabel('Employee').selectOption({ label: `${employeeAccount.name} · Employee` }).catch(async () => {
    const select = owner.page.getByLabel('Employee')
    const value = await select.locator('option').evaluateAll((rows, name) => rows.find((row) => row.textContent?.includes(name))?.getAttribute('value') ?? '', employeeAccount.name)
    expect(value).not.toBe('')
    await select.selectOption(value)
  })
  const conversationResponsePromise = owner.page.waitForResponse((response) => {
    const request = response.request()
    return request.method() === 'POST' && new URL(response.url()).pathname === `/api/v1/organizations/${shared.id}/conversations`
  })
  await owner.page.getByRole('button', { name: 'Start chat' }).click()
  const conversationResponse = await conversationResponsePromise
  expect(conversationResponse.status()).toBe(201)
  const { id: conversationId } = await conversationResponse.json() as { id: string }
  await expect(owner.page.getByTestId('active-conversation')).toHaveAttribute('data-conversation-id', conversationId)
  const ownerMessage = `Owner message ${runId}`
  await owner.page.getByLabel('Write a message').fill(ownerMessage)
  const messageResponsePromise = owner.page.waitForResponse((response) => response.request().method() === 'POST'
    && new URL(response.url()).pathname === `/api/v1/organizations/${shared.id}/conversations/${conversationId}/messages`, { timeout: 15_000 })
  await owner.page.getByRole('button', { name: 'Send message' }).click()
  const messageResponse = await messageResponsePromise
  expect(messageResponse.status()).toBe(201)
  const postedMessage = await messageResponse.json() as { conversation_id: string; body: string }
  expect(postedMessage).toMatchObject({ conversation_id: conversationId, body: ownerMessage })
  await expect(owner.page.getByText(ownerMessage, { exact: true })).toBeVisible()

  const notificationsResponse = await employee.page.request.get(
    `${api}/organizations/${shared.id}/notifications?limit=100&offset=0`, { headers: headersEmployee },
  )
  expect(notificationsResponse.status()).toBe(200)
  const notifications = await notificationsResponse.json() as Array<{
    id: string; notification_type: string; target_type: string; target_id: string | null
  }>
  const messageNotifications = notifications.filter((item) => item.notification_type === 'message.new')
  const messageNotification = messageNotifications.find((item) => item.notification_type === 'message.new'
    && item.target_type === 'conversation' && item.target_id === conversationId)
  expect(messageNotification, `A message notification should target the conversation created by this test (${conversationId}); posted message target was ${postedMessage.conversation_id}.`).toBeDefined()
  await employee.page.getByRole('button', { name: 'Notifications' }).click()
  const notificationButton = employee.page.getByTestId(`notification-${messageNotification!.id}`)
  await expect(notificationButton).toBeVisible()
  await notificationButton.click()
  await expect(employee.page.getByTestId('active-conversation')).toHaveAttribute('data-conversation-id', conversationId)
  await expect(employee.page.getByText(ownerMessage, { exact: true })).toBeVisible()
  const ownerMessageRow = employee.page.getByText(ownerMessage, { exact: true }).locator('xpath=../..')
  await expect(ownerMessageRow.getByText(ownerAccount.name, { exact: true })).toBeVisible()
  const employeeMessage = `Employee reply ${runId}`
  await employee.page.getByLabel('Write a message').fill(employeeMessage)
  await employee.page.getByRole('button', { name: 'Send message' }).click()
  await expect(employee.page.getByText(employeeMessage, { exact: true })).toBeVisible()
  await expect(owner.page.getByText(employeeMessage, { exact: true })).toBeVisible({ timeout: 20000 })

  await owner.page.getByRole('link', { name: 'Meetings', exact: true }).click()
  await owner.page.getByRole('button', { name: 'Schedule meeting' }).click()
  const start = new Date(Date.now() + 48 * 60 * 60 * 1000)
  start.setSeconds(0, 0)
  const end = new Date(start.getTime() + 30 * 60 * 1000)
  const localInput = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}T${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
  const meetingTitle = `Meeting ${runId}`
  await owner.page.getByLabel('Title').fill(meetingTitle)
  await owner.page.getByLabel('Description').fill('Created through the TeamOS browser workflow.')
  await owner.page.getByLabel('Starts').fill(localInput(start))
  await owner.page.getByLabel('Ends').fill(localInput(end))
  const employeeCheckbox = owner.page.getByLabel(new RegExp(employeeAccount.name))
  await employeeCheckbox.check()
  await owner.page.getByRole('button', { name: 'Schedule meeting' }).last().click()
  await expect(owner.page.getByRole('heading', { name: meetingTitle, exact: true })).toBeVisible()

  await employee.page.reload()
  await selectOrganization(employee.page, shared.name)
  await employee.page.getByRole('button', { name: 'Notifications' }).click()
  const invitationNotification = employee.page.getByRole('button', { name: new RegExp(`Meeting invitation.*${meetingTitle}`) })
  await expect(invitationNotification).toBeVisible({ timeout: 15000 })
  await invitationNotification.click()
  await expect(employee.page.getByRole('dialog').getByRole('heading', { name: meetingTitle, exact: true })).toBeVisible()
  await expect(employee.page.getByRole('dialog').getByText(employeeAccount.name, { exact: true })).toBeVisible()
  await employee.page.getByRole('button', { name: 'Accept invitation' }).click()

  await owner.page.getByRole('heading', { name: meetingTitle, exact: true }).click()
  await owner.page.getByLabel('Add meeting notes').fill(`Creator-only notes ${runId}`)
  await owner.page.getByRole('button', { name: 'Save notes' }).click()
  await employee.page.reload()
  await selectOrganization(employee.page, shared.name)
  await employee.page.getByRole('link', { name: 'Meetings', exact: true }).click()
  await employee.page.getByRole('heading', { name: meetingTitle, exact: true }).click()
  await expect(employee.page.getByLabel('Add meeting notes')).toHaveCount(0)
  await expect(employee.page.getByText('Meeting notes are private to the creator unless attendee access is enabled.')).toBeVisible()

  await owner.page.getByRole('checkbox', { name: 'Allow accepted attendees to read these notes' }).check()
  await owner.page.getByLabel('Edit meeting notes').fill(`Shared notes ${runId}`)
  await owner.page.getByRole('button', { name: 'Save notes' }).click()
  await employee.page.reload()
  await selectOrganization(employee.page, shared.name)
  await employee.page.getByRole('link', { name: 'Meetings', exact: true }).click()
  await employee.page.getByRole('heading', { name: meetingTitle, exact: true }).click()
  await expect(employee.page.getByText(`Shared notes ${runId}`, { exact: true })).toBeVisible()
  if (alternateOrganization) {
    await owner.page.getByRole('button', { name: 'Close details' }).click()
    await employee.page.getByRole('button', { name: 'Close details' }).click()
    await selectOrganization(owner.page, alternateOrganization.name)
    await selectOrganization(employee.page, alternateOrganization.name)
    await owner.page.getByRole('link', { name: 'Messages', exact: true }).click()
    await employee.page.getByRole('link', { name: 'Messages', exact: true }).click()
    await expect(owner.page.getByText(ownerMessage, { exact: true })).toHaveCount(0)
    await expect(employee.page.getByText(ownerMessage, { exact: true })).toHaveCount(0)
    await owner.page.getByRole('link', { name: 'Meetings', exact: true }).click()
    await employee.page.getByRole('link', { name: 'Meetings', exact: true }).click()
    await expect(owner.page.getByText(meetingTitle, { exact: true })).toHaveCount(0)
    await expect(employee.page.getByText(meetingTitle, { exact: true })).toHaveCount(0)
    await selectOrganization(owner.page, shared.name)
    await selectOrganization(employee.page, shared.name)
    await owner.page.getByRole('link', { name: 'Messages', exact: true }).click()
    await expect(owner.page.getByText(ownerMessage, { exact: true })).toBeVisible()
  }
  await owner.context.close(); await employee.context.close()
})
