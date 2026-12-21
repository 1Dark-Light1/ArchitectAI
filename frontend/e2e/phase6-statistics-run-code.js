async (page) => {
  const base = 'http://localhost:5173'
  const stamp = Date.now()
  const email = `phase6stats_${stamp}@example.com`
  const otherEmail = `phase6stats_other_${stamp}@example.com`
  const password = 'password123'
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`Phase 6 Statistics E2E assertion failed: ${message}`)
  }

  const call = async (path, { method = 'GET', token, body, idempotencyKey } = {}) =>
    page.evaluate(
      async ({ path, method, token, body, idempotencyKey }) => {
        const response = await fetch(`/api/v1${path}`, {
          method,
          headers: {
            Accept: 'application/json',
            ...(body ? { 'Content-Type': 'application/json' } : {}),
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}),
          },
          body: body ? JSON.stringify(body) : undefined,
        })
        const text = await response.text()
        let data = null
        try {
          data = text ? JSON.parse(text) : null
        } catch {
          data = text
        }
        return { status: response.status, data }
      },
      { path, method, token, body, idempotencyKey },
    )

  const signUp = async (address) => {
    const registered = await call('/auth/register', {
      method: 'POST',
      body: { email: address, password, first_name: 'Phase', last_name: 'Six' },
    })
    assert([200, 201].includes(registered.status), `register returned ${registered.status}`)
    const login = await call('/auth/login', { method: 'POST', body: { email: address, password } })
    assert(login.status === 200, `login returned ${login.status}`)
    return login.data.access_token
  }

  await page.goto(`${base}/login`)
  const token = await signUp(email)
  const otherToken = await signUp(otherEmail)

  const project = await call('/projects', {
    method: 'POST',
    token,
    body: {
      name: `Phase 6 Statistics ${stamp}`,
      description: 'A booking tool for shared university study rooms with reminders.',
    },
  })
  assert(project.status === 201, `project create returned ${project.status}`)
  const started = await call(`/projects/${project.data.id}/runs`, {
    method: 'POST',
    token,
    idempotencyKey: `phase6-stats-${stamp}`,
    body: { approval_mode: 'AUTOMATIC' },
  })
  assert(started.status === 202, `run start returned ${started.status}`)
  let run = null
  for (let index = 0; index < 240; index += 1) {
    run = (await call(`/runs/${started.data.run_id}`, { token })).data
    if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(run.status)) break
    await page.waitForTimeout(500)
  }
  assert(run.status === 'COMPLETED', `automatic run ended ${run.status}`)
  steps.push('seeded one completed automatic run (fake provider)')

  const overview = await call('/statistics/overview?range=all', { token })
  assert(overview.status === 200, `overview returned ${overview.status}`)
  assert(overview.data.runs.total === 1, `owner sees ${overview.data.runs.total} runs`)
  assert(overview.data.runs.completed === 1, 'the run counts as completed')
  assert(overview.data.usage.requests >= 21, `expected >= 21 requests, got ${overview.data.usage.requests}`)
  const stagesApi = (await call('/statistics/stages?range=all', { token })).data.stages
  assert(stagesApi.length === 7, `stage statistics list ${stagesApi.length} stages`)
  const modelsApi = (await call('/statistics/models?range=all', { token })).data
  const timeseriesApi = await call('/statistics/timeseries?range=7d', { token })
  assert(timeseriesApi.status === 200, `timeseries returned ${timeseriesApi.status}`)
  steps.push(`statistics API: 1 run, ${overview.data.usage.requests} requests, 7 stages`)

  const isolated = await call('/statistics/overview?range=all', { token: otherToken })
  assert(isolated.data.runs.total === 0, 'another user must not see these runs')
  assert(isolated.data.usage.requests === 0, 'another user must not see this usage')
  const foreignProject = await call(
    `/statistics/overview?range=all&project_id=${project.data.id}`,
    { token: otherToken },
  )
  assert(foreignProject.status === 404, `foreign project filter returned ${foreignProject.status}`)
  const anonymous = await call('/statistics/overview?range=all')
  assert(anonymous.status === 401, `statistics without token returned ${anonymous.status}`)
  steps.push('statistics are per user: other user sees 0, foreign project 404, anonymous 401')

  await page.context().clearCookies()
  await page.goto(`${base}/login`)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL(`${base}/`)

  await page.goto(`${base}/statistics`)
  await page.getByRole('heading', { name: 'Statistics', level: 1 }).waitFor()
  const allTime = page.waitForResponse(
    (response) => response.url().includes('/statistics/overview?range=all') && response.ok(),
  )
  await page.getByRole('tab', { name: 'All time' }).click()
  await allTime
  await page.getByLabel('Workflow runs: 1').waitFor()
  await page
    .getByLabel(`LLM requests: ${overview.data.usage.requests}`)
    .waitFor()
  const success = await page.getByLabel(/^Success rate:/).getAttribute('aria-label')
  assert(success.includes('100'), `success rate KPI reads "${success}"`)
  steps.push('KPI cards match the API (runs, requests, success rate)')

  await page.getByText('Runs per day').waitFor()
  await page.getByText('Tokens per day').waitFor()
  assert(
    (await page.locator('.recharts-responsive-container').count()) >= 2,
    'both daily charts render',
  )
  const stageRows = page.locator('table').first().locator('tbody tr')
  await stageRows.first().waitFor()
  assert((await stageRows.count()) === 7, `stage table has ${await stageRows.count()} rows`)
  for (const model of modelsApi.models ?? []) {
    await page.getByText(model.display_name).first().waitFor()
  }
  steps.push('charts, 7-row stage table and models table render')

  const week = page.waitForResponse(
    (response) => response.url().includes('/statistics/overview?range=7d') && response.ok(),
  )
  await page.getByRole('tab', { name: '7 days' }).click()
  await week
  await page.getByLabel('Workflow runs: 1').waitFor()
  steps.push('range switch to 7 days refetches and keeps today\'s run')

  for (const [width, height] of [
    [375, 812],
    [768, 1024],
  ]) {
    await page.setViewportSize({ width, height })
    await page.waitForTimeout(200)
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    assert(overflow <= 1, `statistics page overflows by ${overflow}px at ${width}px`)
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  steps.push('no horizontal overflow at 375 and 768 px')

  return { completed: steps.length, steps }
}
