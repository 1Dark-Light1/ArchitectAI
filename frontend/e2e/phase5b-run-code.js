async (page) => {
  const base = 'http://localhost:5173'
  const email = `phase5b_${Date.now()}@example.com`
  const password = 'password123'
  const projectName = `Phase 5B E2E ${Date.now()}`
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`Phase 5B E2E assertion failed: ${message}`)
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

  const waitForRun = async (runId, token, predicate, label) => {
    for (let index = 0; index < 320; index += 1) {
      const response = await call(`/runs/${runId}`, { token })
      if (response.status !== 200) {
        throw new Error(
          `GET run failed: ${response.status} ${JSON.stringify(response.data)}`,
        )
      }
      if (predicate(response.data)) return response.data
      await page.waitForTimeout(250)
    }
    throw new Error(`Run ${runId} did not reach: ${label}`)
  }

  const startManualViaUi = async (projectId) => {
    await page.goto(`${base}/projects/${projectId}`)
    await page.getByRole('button', { name: 'Start run' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Approval mode').selectOption('MANUAL')
    await dialog.getByRole('button', { name: 'Start run' }).click()
    await page.waitForURL('**/workflow/*')
    const runId = page.url().split('/').pop()
    assert(Boolean(runId), 'run URL must contain an id')
    await page.getByText('Stage timeline').waitFor()
    return runId
  }

  const startManualViaHub = async () => {
    await page.goto(`${base}/workflow`)
    await page.getByRole('button', { name: 'Start run' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Project').selectOption({ label: projectName })
    await dialog.getByLabel('Approval mode').selectOption('MANUAL')
    await dialog.getByRole('button', { name: 'Start run' }).click()
    await page.waitForURL('**/workflow/*')
    const runId = page.url().split('/').pop()
    assert(Boolean(runId), 'run URL must contain an id')
    await page.getByText('Stage timeline').waitFor()
    return runId
  }

  const stageLabels = [
    'Project analysis',
    'Technology selection',
    'Architecture design',
    'Database design',
    'API design',
    'Security analysis',
    'Development plan',
  ]

  const clickStage = async (index) => {
    await page
      .getByRole('button', { name: new RegExp(stageLabels[index]) })
      .first()
      .click()
  }

  const waitForStagePending = async (index) => {
    await page
      .getByRole('button', {
        name: new RegExp(`${stageLabels[index]}.*Completed.*Pending`),
      })
      .waitFor()
  }

  // Real UI registration and project creation.
  await page.context().clearCookies()
  await page.goto(`${base}/`)
  await page.waitForURL('**/login')
  await page.getByRole('link', { name: 'Create one' }).click()
  await page.getByLabel('First name').fill('Phase')
  await page.getByLabel('Last name').fill('FiveB')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByLabel('Confirm password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.waitForURL(`${base}/`)

  await page.goto(`${base}/projects`)
  await page.getByRole('button', { name: 'New project' }).first().click()
  await page.getByLabel('Project name').fill(projectName)
  await page
    .getByLabel('Description')
    .fill('A student event platform for Phase 5B E2E workflow controls.')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.waitForURL('**/projects/*')
  const projectId = page.url().split('/').pop()
  assert(Boolean(projectId), 'project URL must contain an id')
  steps.push('registered and created a project through the UI')

  const apiLogin = await call('/auth/login', {
    method: 'POST',
    body: { email, password },
  })
  assert(apiLogin.status === 200, `API login returned ${apiLogin.status}`)
  const token = apiLogin.data.access_token

  // Full MANUAL cycle: every stage requires approve + resume.
  const fullRunId = await startManualViaUi(projectId)
  await waitForRun(
    fullRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[0].approval_status === 'PENDING',
    'initial manual review',
  )

  for (let index = 0; index < stageLabels.length; index += 1) {
    await waitForStagePending(index)
    await clickStage(index)
    await page.getByRole('button', { name: 'Approve', exact: true }).waitFor()
    await page.getByRole('button', { name: 'Approve', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Approve stage' }).click()
    await page.getByRole('button', { name: 'Resume' }).waitFor()
    await page.getByRole('button', { name: 'Resume' }).click()

    if (index < stageLabels.length - 1) {
      await waitForRun(
        fullRunId,
        token,
        (run) =>
          run.status === 'NEEDS_REVIEW' &&
          run.stages[index + 1].approval_status === 'PENDING',
        `stage ${index + 2} review`,
      )
      await waitForStagePending(index + 1)
    }
  }

  const completed = await waitForRun(
    fullRunId,
    token,
    (run) => run.status === 'COMPLETED',
    'completed manual run',
  )
  assert(completed.stages.every((stage) => stage.approval_status === 'APPROVED'), 'all stages approved')
  steps.push('completed full MANUAL cycle: 7 approve + 7 resume')

  // Assert actual values from the real result payload, not just headings.
  const results = await call(`/runs/${fullRunId}/results`, { token })
  assert(results.status === 200, 'results endpoint must return 200')
  const byStage = (key) =>
    results.data.stages.find((stage) => stage.stage_key === key)?.content
      ?.generated_result ?? {}
  const values = [
    ['Project analysis', byStage('PROJECT_ANALYSIS').project_overview],
    ['Technology selection', byStage('TECHNOLOGY_SELECTION').overall_justification],
    ['Architecture design', byStage('ARCHITECTURE_DESIGN').architectural_style],
    ['Database design', byStage('DATABASE_DESIGN').database_technology],
    ['API design', byStage('API_DESIGN').endpoints?.[0]?.path],
    ['Security analysis', byStage('SECURITY_ANALYSIS').risks?.[0]?.title],
    ['Development plan', byStage('DEVELOPMENT_PLAN').phases?.[0]?.name],
  ]
  for (let index = 0; index < values.length; index += 1) {
    const [label, value] = values[index]
    assert(typeof value === 'string' && value.length > 0, `${label} value must exist`)
    await clickStage(index)
    await page.getByText(value, { exact: false }).first().waitFor()
  }
  steps.push('all seven renderers displayed values from the real API result')

  // Start a second MANUAL run from the Hub and verify hub polling from a second tab.
  const hubPage = await page.context().newPage()
  await hubPage.goto(`${base}/workflow`)
  await hubPage.getByText('Active workflows').waitFor()
  const rejectRunId = await startManualViaHub()
  await waitForRun(
    rejectRunId,
    token,
    (run) => run.status === 'NEEDS_REVIEW',
    'second manual review',
  )
  await hubPage.getByText('1 active').waitFor({ timeout: 20_000 })
  await hubPage.close()
  steps.push('hub polling picked up an active run from another tab')

  // Reject stage 1 -> PAUSED, Resume blocked.
  await page.goto(`${base}/workflow/${rejectRunId}`)
  await clickStage(0)
  await page.getByRole('button', { name: 'Reject', exact: true }).waitFor()
  await page.getByRole('button', { name: 'Reject', exact: true }).click()
  const rejectDialog = page.getByRole('dialog')
  await rejectDialog.getByLabel('Rejection comment').fill('Needs rework before continuing.')
  await rejectDialog.getByRole('button', { name: 'Reject stage' }).click()
  await waitForRun(rejectRunId, token, (run) => run.status === 'PAUSED', 'rejected pause')
  await page.getByText(/Edit or regenerate the stage before resuming/).waitFor()
  assert(
    (await page.getByRole('button', { name: 'Resume' }).count()) === 0,
    'Resume must be blocked after stage_rejected',
  )
  steps.push('reject transitioned the run to PAUSED and blocked Resume')

  // Start is hidden for an active project; 409 is checked through the real API.
  await page.goto(`${base}/projects/${projectId}`)
  await page.getByText('Open active run').waitFor()
  assert(
    (await page.getByRole('button', { name: 'Start run' }).count()) === 0,
    'Start must be hidden while a run is active',
  )
  const conflict = await call(`/projects/${projectId}/runs`, {
    method: 'POST',
    token,
    idempotencyKey: `phase5b-conflict-${Date.now()}`,
    body: { approval_mode: 'MANUAL' },
  })
  assert(conflict.status === 409, `expected 409, got ${conflict.status}`)
  assert(conflict.data.error.code === 'active_run_exists', 'expected active_run_exists')
  assert(conflict.data.error.details.run_id === rejectRunId, 'conflict run id mismatch')
  steps.push('active-run UI rule and 409 active_run_exists verified')

  // Cancel PAUSED run -> CANCELLED.
  await page.goto(`${base}/workflow/${rejectRunId}`)
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel run' }).click()
  await waitForRun(rejectRunId, token, (run) => run.status === 'CANCELLED', 'cancelled run')
  await page.getByText('Cancelled').first().waitFor()
  await page.getByRole('button', { name: 'Cancel' }).waitFor({ state: 'detached' })
  await page.getByRole('button', { name: 'Resume' }).waitFor({ state: 'detached' })
  assert(
    (await page.getByRole('button', { name: 'Resume' }).count()) === 0 &&
      (await page.getByRole('button', { name: 'Cancel' }).count()) === 0,
    'terminal run must have no workflow actions',
  )
  steps.push('cancel transitioned PAUSED to CANCELLED')

  // Start an AUTOMATIC run from the Hub after cancellation.
  await page.goto(`${base}/workflow`)
  await page.getByRole('button', { name: 'Start run' }).click()
  const startDialog = page.getByRole('dialog')
  await startDialog.getByLabel('Project').selectOption({ label: projectName })
  await startDialog.getByLabel('Approval mode').selectOption('AUTOMATIC')
  await startDialog.getByRole('button', { name: 'Start run' }).click()
  await page.waitForURL('**/workflow/*')
  const autoRunId = page.url().split('/').pop()
  assert(Boolean(autoRunId), 'automatic run URL must contain an id')
  await page.getByText('Stage timeline').waitFor()
  await waitForRun(autoRunId, token, (run) => run.status === 'COMPLETED', 'automatic run')
  steps.push('started AUTOMATIC run from the Hub and reached COMPLETED')

  // Responsive hub and completed run detail.
  const responsive = {}
  for (const [name, width, height] of [
    ['mobile', 390, 844],
    ['tablet', 820, 1180],
    ['desktop', 1440, 900],
  ]) {
    await page.setViewportSize({ width, height })
    await page.goto(`${base}/workflow`)
    await page.getByText('Active workflows').waitFor()
    const hub = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
    await page.goto(`${base}/workflow/${fullRunId}`)
    await page.getByText('Stage timeline').waitFor()
    const run = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
    responsive[name] = { hub, run }
  }
  for (const [name, values] of Object.entries(responsive)) {
    assert(values.hub === 0 && values.run === 0, `${name} has overflow`)
  }
  steps.push('responsive hub/run at 390/820/1440')

  return {
    email,
    project: projectName,
    fullRunId,
    cancelledRunId: rejectRunId,
    autoRunId,
    responsive,
    steps,
  }
}
