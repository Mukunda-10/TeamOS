import { test, expect, type Page } from '@playwright/test'

type SafeDiagnostics = {
  consoleErrors: string[]
  failedRequests: string[]
  expectedCancelledRequests: string[]
  expectedPostLogoutAuthRejections: string[]
  httpErrors: string[]
  logoutStarted: boolean
}

function collectSafeDiagnostics(page: Page): SafeDiagnostics {
  const diagnostics: SafeDiagnostics = {
    consoleErrors: [], failedRequests: [], expectedCancelledRequests: [],
    expectedPostLogoutAuthRejections: [], httpErrors: [], logoutStarted: false,
  }
  page.on('console', (message) => {
    if (message.type() === 'error') {
      const source = message.location().url
      const location = source ? new URL(source).pathname : '<unknown>'
      diagnostics.consoleErrors.push(`${location}: ${message.text().slice(0, 300)}`)
    }
  })
  page.on('requestfailed', (request) => {
    const pathname = new URL(request.url()).pathname
    const detail = `${request.method()} ${pathname} ${request.failure()?.errorText ?? ''}`.trim()
    // Navigating after a successful action may cancel in-flight assets or GETs.
    // Treat browser-level aborts as expected cancellations, but retain other failures.
    if (request.failure()?.errorText?.includes('ERR_ABORTED')) {
      diagnostics.expectedCancelledRequests.push(detail)
    } else diagnostics.failedRequests.push(detail)
  })
  page.on('response', (response) => {
    const pathname = new URL(response.url()).pathname
    if (response.status() === 401 && diagnostics.logoutStarted) {
      diagnostics.expectedPostLogoutAuthRejections.push(`${response.request().method()} ${pathname} 401`)
    } else if (response.status() >= 400 && !(pathname === '/api/v1/auth/refresh' && response.status() === 401)) {
      diagnostics.httpErrors.push(`${response.request().method()} ${pathname} ${response.status()}`)
    }
  })
  return diagnostics
}

test('database-backed API health is available', async ({ request }) => {
  const response = await request.get('http://127.0.0.1:8000/api/v1/health/db')
  expect(response.status()).toBe(200)
  expect(await response.json()).toEqual({ status: 'ok', database: 'ok' })
})

test('protected task route redirects to sign-in and login page renders cleanly', async ({ page }) => {
  const diagnostics = collectSafeDiagnostics(page)
  await page.goto('/tasks', { waitUntil: 'domcontentloaded' })
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  await expect(page.getByLabel('Work email')).toBeVisible()
  await expect(page.getByLabel('Password')).toBeVisible()
  expect(diagnostics.failedRequests).toEqual([])
  expect(diagnostics.httpErrors).toEqual([])
  expect(diagnostics.consoleErrors).toEqual([])
})

test('registration form and sign-in navigation render cleanly', async ({ page }) => {
  const diagnostics = collectSafeDiagnostics(page)
  await page.goto('/register', { waitUntil: 'domcontentloaded' })
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible()
  await expect(page.getByLabel('Full name')).toBeVisible()
  await expect(page.getByLabel('Work email')).toBeVisible()
  await expect(page.getByLabel('Password')).toBeVisible()
  await page.getByRole('link', { name: 'Sign in', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  expect(diagnostics.failedRequests).toEqual([])
  expect(diagnostics.httpErrors).toEqual([])
  expect(diagnostics.consoleErrors).toEqual([])
})

const ownerEmail = process.env.TEAMOS_QA_OWNER_EMAIL
const ownerPassword = process.env.TEAMOS_QA_OWNER_PASSWORD
const employeeEmail = process.env.TEAMOS_QA_EMPLOYEE_EMAIL
const employeePassword = process.env.TEAMOS_QA_EMPLOYEE_PASSWORD

test('existing Owner and Employee authentication plus task read-only workflow', async ({ browser }) => {
  test.skip(!ownerEmail || !ownerPassword || !employeeEmail || !employeePassword,
    'Set the four TEAMOS_QA_* account variables through the secure local environment to run authenticated QA.')

  const ownerContext = await browser.newContext()
  const ownerPage = await ownerContext.newPage()
  const ownerDiagnostics = collectSafeDiagnostics(ownerPage)
  await ownerPage.goto('http://localhost:5173/login', { waitUntil: 'domcontentloaded' })
  await ownerPage.getByLabel('Work email').fill(ownerEmail!)
  await ownerPage.getByLabel('Password').fill(ownerPassword!)
  await ownerPage.getByRole('button', { name: 'Sign in' }).click()
  await expect(ownerPage).toHaveURL('http://localhost:5173/')
  await expect(ownerPage.getByRole('heading', { name: /Good morning|Good afternoon|Good evening/ })).toBeVisible()
  await ownerPage.getByRole('button', { name: 'Open user profile' }).click()
  ownerDiagnostics.logoutStarted = true
  await ownerPage.getByRole('button', { name: 'Sign out' }).click()
  await expect(ownerPage).toHaveURL(/\/login$/)
  expect(ownerDiagnostics.failedRequests).toEqual([])
  expect(ownerDiagnostics.httpErrors).toEqual([])
  expect(ownerDiagnostics.consoleErrors).toEqual([])
  await ownerContext.close()

  const employeeContext = await browser.newContext()
  const employeePage = await employeeContext.newPage()
  const employeeDiagnostics = collectSafeDiagnostics(employeePage)
  await employeePage.goto('http://localhost:5173/login', { waitUntil: 'domcontentloaded' })
  await employeePage.getByLabel('Work email').fill(employeeEmail!)
  await employeePage.getByLabel('Password').fill(employeePassword!)
  await employeePage.getByRole('button', { name: 'Sign in' }).click()
  await expect(employeePage).toHaveURL('http://localhost:5173/')
  await employeePage.getByRole('link', { name: 'Tasks' }).click()
  await expect(employeePage.getByRole('heading', { name: 'Tasks' })).toBeVisible()
  await expect(employeePage.getByRole('alert').filter({ hasText: 'Permission denied' })).toHaveCount(0)
  await employeePage.reload()
  await expect(employeePage.getByRole('heading', { name: 'Tasks' })).toBeVisible()
  await employeePage.getByRole('button', { name: 'Open user profile' }).click()
  employeeDiagnostics.logoutStarted = true
  await employeePage.getByRole('button', { name: 'Sign out' }).click()
  await expect(employeePage).toHaveURL(/\/login$/)
  expect(employeeDiagnostics.failedRequests).toEqual([])
  expect(employeeDiagnostics.httpErrors).toEqual([])
  expect(employeeDiagnostics.consoleErrors).toEqual([])
  await employeeContext.close()
})
