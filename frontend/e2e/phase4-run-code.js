async (page) => {
  const base = 'http://localhost:5173'
  const email = `phase4_${Date.now()}@example.com`
  const password = 'password123'
  const projectA = 'E2E Alpha'
  const projectB = 'E2E Beta'
  const renamedA = 'E2E Alpha Renamed'
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`E2E assertion failed: ${message}`)
  }
  const heading = (name, level) =>
    page.getByRole('heading', { name, level })

  await page.context().clearCookies()
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`${base}/`)
  await page.waitForURL('**/login')

  await page.getByRole('link', { name: 'Create one' }).click()
  await page.getByLabel('First name').fill('Phase')
  await page.getByLabel('Last name').fill('Four')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.waitForURL(`${base}/`)
  await page.getByText('Create your first project').waitFor()
  steps.push('registered and saw the empty dashboard')

  await page.getByRole('link', { name: 'Projects', exact: true }).click()
  await page.waitForURL('**/projects')
  await page.getByText('No projects yet').waitFor()
  steps.push('projects empty state')

  await page.getByRole('button', { name: 'New project' }).first().click()
  await page.getByLabel('Project name').fill(projectA)
  await page
    .getByLabel('Description')
    .fill('Alpha project description for the Phase 4 E2E run.')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.waitForURL('**/projects/*')
  await heading(projectA, 1).waitFor()
  steps.push('created project A')

  await page.getByRole('link', { name: 'All projects' }).click()
  await page.waitForURL('**/projects')
  await page.getByRole('button', { name: 'New project' }).first().click()
  await page.getByLabel('Project name').fill(projectB)
  await page
    .getByLabel('Description')
    .fill('Beta project description for the Phase 4 E2E run.')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.waitForURL('**/projects/*')
  await heading(projectB, 1).waitFor()
  steps.push('created project B')

  await page.getByRole('button', { name: 'Edit' }).click()
  await page.getByLabel('Status').selectOption('ARCHIVED')
  await page.getByRole('button', { name: 'Save changes' }).click()
  await page.getByText('Archived').first().waitFor()
  steps.push('edited project B status to archived')

  await page.getByRole('link', { name: 'All projects' }).click()
  await page.waitForURL('**/projects')
  await page.getByLabel('Search projects').fill('Alpha')
  await heading(projectA).waitFor()
  await heading(projectB).waitFor({ state: 'detached' })
  steps.push('search filters by name')

  await page.getByLabel('Search projects').fill('')
  await page.getByRole('tab', { name: /Archived/ }).click()
  await heading(projectB).waitFor()
  await heading(projectA).waitFor({ state: 'detached' })
  await page.getByRole('tab', { name: /All/ }).click()
  steps.push('status filter works')

  await page.getByRole('button', { name: `Edit ${projectA}` }).click()
  await page.getByLabel('Project name').fill(renamedA)
  await page.getByRole('button', { name: 'Save changes' }).click()
  await heading(renamedA).waitFor()
  steps.push('edited project A name')

  await page.getByRole('link', { name: 'Dashboard', exact: true }).click()
  await page.waitForURL(`${base}/`)
  await page.locator('[aria-label="Projects: 2"]').waitFor()
  await page.locator('[aria-label="Workflow runs: 0"]').waitFor()
  await page.locator('[aria-label="Active runs: 0"]').waitFor()
  await page.locator('[aria-label="Success rate: —"]').waitFor()
  await page.getByText('No active workflow runs right now.').waitFor()
  steps.push('dashboard shows real counts')

  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.waitForURL('**/login')
  await page.reload()
  await page.getByRole('heading', { name: 'Sign in' }).waitFor()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL(`${base}/`)
  await page.locator('[aria-label="Projects: 2"]').waitFor()
  steps.push('signed out, reloaded and signed back in')

  await page.getByRole('link', { name: 'Projects', exact: true }).click()
  await page.waitForURL('**/projects')
  await heading(renamedA).click()
  await page.waitForURL('**/projects/*')
  await heading(renamedA, 1).waitFor()
  await page.reload()
  await heading(renamedA, 1).waitFor()
  assert(page.url().includes('/projects/'), 'project detail URL after reload')
  await page.getByText('No runs yet.').waitFor()
  steps.push('project detail survives reload')

  await page.getByRole('link', { name: 'All projects' }).click()
  await page.waitForURL('**/projects')
  await page.getByRole('button', { name: `Delete ${projectB}` }).click()
  await page.getByRole('button', { name: 'Delete project' }).click()
  await page.waitForURL('**/projects')
  await heading(projectB).waitFor({ state: 'detached' })
  steps.push('deleted project B after confirmation')

  const listRequests = /\/api\/v1\/projects\?limit=200/
  await page.route(listRequests, (route) =>
    route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({
        error: { code: 'internal_error', message: 'Simulated failure.' },
      }),
    }),
  )
  await page.reload()
  await page.getByText('Could not load projects').waitFor()
  await page.unroute(listRequests)
  await page.getByRole('button', { name: 'Retry' }).click()
  await heading(renamedA).waitFor()
  steps.push('backend error state and retry')

  return {
    email,
    project: renamedA,
    steps,
  }
}
