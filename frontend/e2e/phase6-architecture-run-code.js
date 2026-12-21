async (page) => {
  const base = 'http://localhost:5173'
  const stamp = Date.now()
  const email = `phase6arch_${stamp}@example.com`
  const password = 'password123'
  const projectName = `Phase 6 Architecture ${stamp}`
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`Phase 6 Architecture E2E assertion failed: ${message}`)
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

  const nodes = () => page.locator('.react-flow__node')
  const edges = () => page.locator('.react-flow__edge')

  await page.goto(`${base}/login`)
  const registered = await call('/auth/register', {
    method: 'POST',
    body: { email, password, first_name: 'Phase', last_name: 'Six' },
  })
  assert([200, 201].includes(registered.status), `register returned ${registered.status}`)
  const token = (await call('/auth/login', { method: 'POST', body: { email, password } })).data
    .access_token
  const project = await call('/projects', {
    method: 'POST',
    token,
    body: {
      name: projectName,
      description: 'An online catalog where customers browse products and place orders.',
    },
  })
  assert(project.status === 201, `project create returned ${project.status}`)

  await page.context().clearCookies()
  await page.goto(`${base}/login`)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL(`${base}/`)

  await page.goto(`${base}/architecture`)
  await page.getByRole('heading', { name: 'Architecture', level: 1 }).waitFor()
  await page.getByText('No workflow runs yet').waitFor()
  steps.push('empty state before any run')

  const started = await call(`/projects/${project.data.id}/runs`, {
    method: 'POST',
    token,
    idempotencyKey: `phase6-arch-${stamp}`,
    body: { approval_mode: 'AUTOMATIC' },
  })
  assert(started.status === 202, `run start returned ${started.status}`)
  const runId = started.data.run_id
  let run = null
  for (let index = 0; index < 240; index += 1) {
    run = (await call(`/runs/${runId}`, { token })).data
    if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(run.status)) break
    await page.waitForTimeout(500)
  }
  assert(run.status === 'COMPLETED', `automatic run ended ${run.status}`)

  const results = await call(`/runs/${runId}/results`, { token })
  assert(results.status === 200, `results returned ${results.status}`)
  const stage = (key) => results.data.stages.find((item) => item.stage_key === key)
  const architecture = stage('ARCHITECTURE_DESIGN').content.generated_result
  const database = stage('DATABASE_DESIGN').content.generated_result
  assert(architecture.components.length > 0, 'architecture result has components')
  assert(database.entities.length > 0, 'database result has entities')
  steps.push(
    `run completed: ${architecture.components.length} components, ${database.entities.length} entities`,
  )

  await page.reload()
  await page.getByRole('combobox').first().waitFor()
  assert(
    (await page.getByRole('combobox').first().inputValue()) === project.data.id,
    'project select defaults to the project with a run',
  )
  await nodes().first().waitFor()
  assert(
    (await nodes().count()) === architecture.components.length,
    `diagram shows ${await nodes().count()} component nodes`,
  )
  await page.waitForFunction(
    (expected) => document.querySelectorAll('.react-flow__edge').length === expected,
    architecture.connections.length,
  )
  for (const component of architecture.components) {
    await nodes().filter({ hasText: component.name }).first().waitFor()
  }
  await page.getByText(architecture.architectural_style).first().waitFor()
  steps.push(`component diagram: ${architecture.components.length} nodes, ${await edges().count()} edges`)

  const connection = architecture.connections[0]
  const target = architecture.components.find(
    (item) => item.id === connection.target_component_id,
  )
  await nodes().filter({ hasText: target.name }).first().click()
  await page.locator('p.leading-relaxed', { hasText: target.responsibility }).waitFor()
  await page.getByText('Called by').waitFor()
  steps.push(`selecting "${target.name}" shows its responsibility and callers`)

  await page.getByRole('tab', { name: 'Database design' }).click()
  await page.waitForURL(/view=database/)
  await page.waitForFunction(
    (expected) => document.querySelectorAll('.react-flow__node').length === expected,
    database.entities.length,
  )
  for (const entity of database.entities) {
    await nodes().filter({ hasText: entity.name }).first().waitFor()
  }
  await page.getByText(database.database_technology).first().waitFor()
  for (const index of database.indexes) {
    await page.getByText(index, { exact: true }).first().waitFor()
  }
  const entity = database.entities[0]
  await nodes().filter({ hasText: entity.name }).first().click()
  await page.locator('p.leading-relaxed', { hasText: entity.purpose }).waitFor()
  steps.push(`ER diagram: ${database.entities.length} entities, indexes and entity details`)

  await page.goto(`${base}/workflow/${runId}`)
  await page.getByRole('link', { name: 'Diagrams' }).click()
  await page.waitForURL((url) =>
    url.pathname === '/architecture' &&
    url.searchParams.get('run') === runId &&
    url.searchParams.get('project') === project.data.id,
  )
  await nodes().first().waitFor()
  steps.push('run page "Diagrams" link opens this run\'s diagram')

  const foreign = await call('/auth/register', {
    method: 'POST',
    body: { email: `phase6arch_other_${stamp}@example.com`, password, first_name: 'O', last_name: 'T' },
  })
  assert([200, 201].includes(foreign.status), 'second user registers')
  const otherToken = (
    await call('/auth/login', {
      method: 'POST',
      body: { email: `phase6arch_other_${stamp}@example.com`, password },
    })
  ).data.access_token
  const leaked = await call(`/runs/${runId}/results`, { token: otherToken })
  assert(leaked.status === 404, `another user reading the results got ${leaked.status}`)
  steps.push('another user cannot read the run results (404)')

  for (const [width, height] of [
    [375, 812],
    [768, 1024],
  ]) {
    await page.setViewportSize({ width, height })
    await page.waitForTimeout(200)
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    assert(overflow <= 1, `architecture page overflows by ${overflow}px at ${width}px`)
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  steps.push('no horizontal overflow at 375 and 768 px')

  return { completed: steps.length, steps }
}
