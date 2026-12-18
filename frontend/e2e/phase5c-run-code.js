async (page) => {
  const base = 'http://localhost:5173'
  const email = `phase5c_${Date.now()}@example.com`
  const password = 'password123'
  const projectName = `Phase 5C E2E ${Date.now()}`
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`Phase 5C E2E assertion failed: ${message}`)
  }

  const call = async (path, { method = 'GET', token, body } = {}) => {
    return page.evaluate(
      async ({ path, method, token, body }) => {
        const response = await fetch(`/api/v1${path}`, {
          method,
          headers: {
            Accept: 'application/json',
            ...(body ? { 'Content-Type': 'application/json' } : {}),
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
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
      { path, method, token, body },
    )
  }

  const waitForRun = async (runId, token, predicate, label) => {
    for (let index = 0; index < 360; index += 1) {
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

  const startManual = async (projectId) => {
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

  const approveAndResume = async (stageIndex) => {
    await page
      .getByRole('button', { name: new RegExp(stageLabels[stageIndex]) })
      .first()
      .click()
    await page.getByRole('button', { name: 'Approve', exact: true }).waitFor()
    await page.getByRole('button', { name: 'Approve', exact: true }).click()
    const decision = page.getByRole('dialog')
    await decision.getByRole('button', { name: 'Approve stage' }).click()
    await page.getByRole('button', { name: 'Resume' }).waitFor()
    await page.getByRole('button', { name: 'Resume' }).click()
  }

  const rejectStage = async (stageIndex, comment) => {
    await page
      .getByRole('button', { name: new RegExp(stageLabels[stageIndex]) })
      .first()
      .click()
    await page.getByRole('button', { name: 'Reject', exact: true }).waitFor()
    await page.getByRole('button', { name: 'Reject', exact: true }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Rejection comment').fill(comment)
    await dialog.getByRole('button', { name: 'Reject stage' }).click()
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

  // Register and create a project through the UI.
  await page.context().clearCookies()
  await page.goto(`${base}/`)
  await page.waitForURL('**/login')
  await page.getByRole('link', { name: 'Create one' }).click()
  await page.getByLabel('First name').fill('Phase')
  await page.getByLabel('Last name').fill('FiveC')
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
    .fill('A Phase 5C project for result editing and regeneration recovery.')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.waitForURL('**/projects/*')
  const projectId = page.url().split('/').pop()
  assert(Boolean(projectId), 'project URL must contain an id')

  const apiLogin = await call('/auth/login', {
    method: 'POST',
    body: { email, password },
  })
  assert(apiLogin.status === 200, `API login returned ${apiLogin.status}`)
  const token = apiLogin.data.access_token

  // Reach stage 2 in a MANUAL run and reject it.
  const editRunId = await startManual(projectId)
  await waitForRun(
    editRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[0].approval_status === 'PENDING',
    'stage 1 review',
  )
  await approveAndResume(0)
  await waitForRun(
    editRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[1].approval_status === 'PENDING',
    'stage 2 review',
  )
  await rejectStage(1, 'Needs a corrected technology recommendation.')
  await waitForRun(editRunId, token, (run) => run.status === 'PAUSED', 'rejected run')
  steps.push('reached a rejected stage 2 in a MANUAL run')

  // Fetch the real current payload for a deterministic edit draft.
  const stageDetail = await call(
    `/runs/${editRunId}/stages/TECHNOLOGY_SELECTION`,
    { token },
  )
  assert(stageDetail.status === 200, 'stage detail must be available')
  const generated = stageDetail.data.content.generated_result
  assert(
    Array.isArray(generated.technologies) && generated.technologies.length > 0,
    'technology payload must exist',
  )
  const invalidPayload = {
    ...generated,
    technologies: [],
  }
  const validPayload = {
    ...generated,
    overall_justification: 'Edited by the Phase 5C E2E recovery scenario.',
  }

  // Edit result, first receive 422, verify draft preservation.
  await page
    .getByRole('button', { name: new RegExp(stageLabels[1]) })
    .first()
    .click()
  await page.getByRole('button', { name: 'Edit result' }).click()
  const editor = page.getByLabel('Generated result JSON')
  const commentField = page.getByLabel('Change comment (optional)')
  await editor.waitFor()
  await editor.fill(JSON.stringify(invalidPayload, null, 2))
  await commentField.fill('Phase 5C E2E draft comment')
  await page.getByRole('button', { name: 'Review and apply' }).click()
  await page
    .getByRole('button', { name: 'Apply and invalidate downstream' })
    .click()
  await page.getByText(/does not match|at least 1 item/i).first().waitFor()
  const preservedDraft = await editor.inputValue()
  const preservedComment = await commentField.inputValue()
  assert(
    preservedDraft.includes('"technologies": []'),
    '422 must preserve the entered JSON draft',
  )
  assert(
    preservedComment === 'Phase 5C E2E draft comment',
    '422 must preserve the entered comment draft',
  )
  steps.push('422 rejected an invalid Pydantic payload and preserved JSON and comment drafts')

  // Apply a valid edit after confirmation.
  await editor.fill(JSON.stringify(validPayload, null, 2))
  await page.getByRole('button', { name: 'Review and apply' }).click()
  await page
    .getByRole('button', { name: 'Apply and invalidate downstream' })
    .click()
  await waitForRun(
    editRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[1].version === 2 &&
      run.stages[1].approval_status === 'PENDING',
    'edited result revalidation',
  )
  const editEvents = await call(`/runs/${editRunId}/events?limit=50`, { token })
  assert(editEvents.status === 200, 'edit events must be available')
  assert(
    editEvents.data.items.some(
      (event) =>
        event.event_type === 'RESULT_REVALIDATED' &&
        event.stage_key === 'TECHNOLOGY_SELECTION',
    ),
    'RESULT_REVALIDATED must be persisted and exposed for the edited stage',
  )
  await page.getByRole('tab', { name: /Versions/ }).click()
  await page.getByText('Version 2', { exact: true }).waitFor()
  await page.getByText('User', { exact: true }).waitFor()
  await page.getByRole('tab', { name: /Result/ }).click()
  await page
    .getByText('Edited by the Phase 5C E2E recovery scenario.', { exact: true })
    .waitFor()
  steps.push('edited result created a USER version and refreshed Result content')

  // Approve/resume and verify the downstream stage actually runs again.
  await page.getByRole('button', { name: 'Approve', exact: true }).click()
  const editDecision = page.getByRole('dialog')
  await editDecision.getByRole('button', { name: 'Approve stage' }).click()
  await page.getByRole('button', { name: 'Resume' }).click()
  await waitForRun(
    editRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[2].approval_status === 'PENDING',
    'downstream stage review',
  )
  steps.push('resume continued the workflow after the edited result')

  // Stop the edited run, then start a fresh run for regeneration.
  await page.getByRole('button', { name: 'Cancel' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel run' }).click()
  await waitForRun(editRunId, token, (run) => run.status === 'CANCELLED', 'cancel edited run')

  const regenerateRunId = await startManual(projectId)
  await waitForRun(
    regenerateRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[0].approval_status === 'PENDING',
    'regenerate stage review',
  )
  await rejectStage(0, 'Regenerate this rejected result.')
  await waitForRun(regenerateRunId, token, (run) => run.status === 'PAUSED', 'regenerate rejected')

  await page
    .getByRole('button', { name: new RegExp(stageLabels[0]) })
    .first()
    .click()
  await page.getByRole('button', { name: 'Regenerate' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Regenerate stage' }).click()
  await waitForRun(
    regenerateRunId,
    token,
    (run) =>
      run.status === 'NEEDS_REVIEW' &&
      run.stages[0].execution_revision === 2 &&
      run.stages[0].approval_status === 'PENDING',
    'regenerated stage review',
  )
  await page.getByRole('tab', { name: /Versions/ }).click()
  await page.getByText(/Version \d+/).first().waitFor()
  steps.push('regenerate polled through the background state and returned to review')

  // Backend conflict and not-found contracts used by the UI error handling.
  const regenerateConflict = await call(
    `/runs/${regenerateRunId}/stages/TECHNOLOGY_SELECTION/regenerate`,
    { method: 'POST', token },
  )
  assert(
    regenerateConflict.status === 409,
    `regenerate on a non-rejected stage must return 409, got ${regenerateConflict.status}`,
  )
  const editConflict = await call(
    `/runs/${regenerateRunId}/stages/ARCHITECTURE_DESIGN`,
    {
      method: 'PATCH',
      token,
      body: { payload: {} },
    },
  )
  assert(
    editConflict.status === 409,
    `edit on a pending stage must return 409, got ${editConflict.status}`,
  )
  const missingRun = await call(
    '/runs/00000000-0000-0000-0000-000000000000',
    { token },
  )
  assert(
    missingRun.status === 404,
    `missing run must return 404, got ${missingRun.status}`,
  )
  steps.push('409 invalid-state and 404 not-found contracts verified')

  // Responsive check for the run/editor surfaces.
  const responsive = {}
  for (const [name, width, height] of [
    ['mobile', 390, 844],
    ['tablet', 820, 1180],
    ['desktop', 1440, 900],
  ]) {
    await page.setViewportSize({ width, height })
    await page.goto(`${base}/workflow/${regenerateRunId}`)
    await page.getByText('Stage timeline').waitFor()
    responsive[name] = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
  }
  for (const [name, overflow] of Object.entries(responsive)) {
    assert(overflow === 0, `${name} has horizontal overflow`)
  }
  steps.push('responsive run detail at 390/820/1440')

  return {
    email,
    project: projectName,
    editRunId,
    regenerateRunId,
    responsive,
    steps,
  }
}
