async (page) => {
  const base = 'http://localhost:5173'
  const email = `phase5a_${Date.now()}@example.com`
  const password = 'password123'
  const projectName = `Phase 5A E2E ${Date.now()}`
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`Phase 5A E2E assertion failed: ${message}`)
  }

  const call = async (path, { method = 'GET', token, body, idempotencyKey } = {}) => {
    return page.evaluate(
      async ({ path, method, token, body, idempotencyKey }) => {
        const response = await fetch(`/api/v1${path}`, {
          method,
          headers: {
            Accept: 'application/json',
            ...(body ? { 'Content-Type': 'application/json' } : {}),
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            // POST /projects/{id}/runs requires a fresh key per start attempt.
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
  }

  const waitForRun = async (runId, token, statuses) => {
    for (let index = 0; index < 240; index += 1) {
      const response = await call(`/runs/${runId}`, { token })
      if (response.status !== 200) {
        throw new Error(
          `GET run failed: ${response.status} ${JSON.stringify(response.data)}`,
        )
      }
      if (statuses.includes(response.data.status)) return response.data
      await page.waitForTimeout(500)
    }
    throw new Error(`Run ${runId} did not reach ${statuses.join('|')}`)
  }

  // 5A setup is deliberately API-only. No run is started through the UI.
  await page.goto(`${base}/login`)
  await page.waitForURL('**/login')

  const registered = await call('/auth/register', {
    method: 'POST',
    body: {
      email,
      password,
      first_name: 'Phase',
      last_name: 'Five',
    },
  })
  assert(
    [200, 201].includes(registered.status),
    `register returned ${registered.status}`,
  )

  const loggedIn = await call('/auth/login', {
    method: 'POST',
    body: { email, password },
  })
  assert(loggedIn.status === 200, `API login returned ${loggedIn.status}`)
  const token = loggedIn.data.access_token

  const project = await call('/projects', {
    method: 'POST',
    token,
    body: {
      name: projectName,
      description:
        'A student event platform with event browsing, registration and organizer tools.',
    },
  })
  assert(project.status === 201, `project create returned ${project.status}`)

  const auto = await call(`/projects/${project.data.id}/runs`, {
    method: 'POST',
    token,
    idempotencyKey: `phase5a-auto-${Date.now()}`,
    body: { approval_mode: 'AUTOMATIC' },
  })
  assert(auto.status === 202, `auto run returned ${auto.status}`)
  const completedRun = await waitForRun(auto.data.run_id, token, [
    'COMPLETED',
    'FAILED',
    'CANCELLED',
  ])
  assert(completedRun.status === 'COMPLETED', 'automatic run must complete')

  const manual = await call(`/projects/${project.data.id}/runs`, {
    method: 'POST',
    token,
    idempotencyKey: `phase5a-manual-${Date.now()}`,
    body: { approval_mode: 'MANUAL' },
  })
  assert(manual.status === 202, `manual run returned ${manual.status}`)
  const pausedRun = await waitForRun(manual.data.run_id, token, [
    'NEEDS_REVIEW',
    'PAUSED',
    'COMPLETED',
    'FAILED',
  ])
  steps.push('seeded completed and manual runs through the real API')

  await page.context().clearCookies()
  await page.goto(`${base}/login`)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL(`${base}/`)
  steps.push('signed in through the real UI')

  // Edit result/Regenerate belong to Phase 5C and are expected on completed
  // stages. 5A only verifies that run-level and approval controls stay hidden.
  const forbiddenControl = page.getByRole('button', {
    name: /^(Start run|Approve|Reject|Resume|Cancel)$/i,
  })

  await page.goto(`${base}/workflow`)
  await page.getByRole('heading', { name: 'AI Workflow', level: 1 }).waitFor()
  await page.getByText(projectName).first().waitFor()
  await page.getByText('Active workflows').waitFor()
  await page.getByText('Recent runs').waitFor()
  assert(
    (await page.getByRole('button', { name: 'Start run' }).count()) > 0,
    'workflow hub should expose the 5B start action',
  )
  steps.push('workflow hub shows active and recent runs and start action')

  await page.goto(`${base}/workflow/${auto.data.run_id}`)
  await page.getByText('Stage timeline').waitFor()
  await page.getByText('Run completed').waitFor()
  await page.getByText('Usage').waitFor()
  await page.getByText('Estimated', { exact: true }).waitFor()

  const rendererChecks = [
    ['Project analysis', 'Project overview'],
    ['Technology selection', 'Overall justification'],
    ['Architecture design', 'Architectural style'],
    ['Database design', 'Database technology'],
    ['API design', 'Endpoints'],
    ['Security analysis', 'Assessment summary'],
    ['Development plan', 'Implementation phases'],
  ]
  for (const [stage, heading] of rendererChecks) {
    await page.getByRole('button', { name: new RegExp(stage) }).first().click()
    await page.getByRole('heading', { name: heading }).waitFor()
  }
  steps.push('all seven stage result renderers opened with real API data')

  await page.getByRole('tab', { name: 'Validation' }).click()
  await page.getByRole('heading', { name: 'Summary' }).waitFor()
  await page.getByRole('heading', { name: 'Checks' }).waitFor()
  await page.getByRole('heading', { name: 'Findings' }).waitFor()
  steps.push('validation report rendered')

  await page.getByRole('tab', { name: /Attempts/ }).click()
  await page.getByRole('button', { name: 'View attempt' }).first().waitFor()
  await page.getByRole('button', { name: 'View attempt' }).first().click()
  await page.getByText('Analysis attempt').waitFor()
  await page.keyboard.press('Escape')
  steps.push('substage attempts and attempt detail rendered')

  await page.getByRole('tab', { name: /Versions/ }).click()
  await page.getByText('Version 1', { exact: true }).waitFor()
  await page.getByText('LLM').waitFor()
  steps.push('version metadata rendered')

  assert((await forbiddenControl.count()) === 0, 'run detail must be read-only')

  await page.goto(`${base}/projects/${project.data.id}`)
  await page.getByText('Open run timeline').waitFor()
  await page.getByText('Run history').waitFor()
  steps.push('project detail links to the read-only run timeline')

  await page.goto(`${base}/workflow/00000000-0000-0000-0000-000000000000`)
  await page.getByText('Workflow run not found').waitFor()
  steps.push('missing run renders a not-found state')

  const responsive = {}
  for (const [name, width, height] of [
    ['mobile', 390, 844],
    ['tablet', 820, 1180],
    ['desktop', 1440, 900],
  ]) {
    await page.setViewportSize({ width, height })
    await page.goto(`${base}/workflow`)
    await page.getByText('Active workflows').waitFor()
    const hubOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
    await page.goto(`${base}/workflow/${auto.data.run_id}`)
    await page.getByText('Stage timeline').waitFor()
    const runOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
    responsive[name] = { hub: hubOverflow, run: runOverflow }
  }
  for (const [name, overflow] of Object.entries(responsive)) {
    assert(
      overflow.hub === 0 && overflow.run === 0,
      `${name} has horizontal overflow ${JSON.stringify(overflow)}`,
    )
  }
  steps.push('workflow run page is responsive at mobile/tablet/desktop widths')

  return {
    email,
    project: projectName,
    autoRunId: auto.data.run_id,
    manualRunId: manual.data.run_id,
    manualStatus: pausedRun.status,
    responsive,
    steps,
  }
}
