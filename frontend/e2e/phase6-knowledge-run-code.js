async (page) => {
  const base = 'http://localhost:5173'
  const email = `phase6kb_${Date.now()}@example.com`
  const password = 'password123'
  const steps = []

  const assert = (condition, message) => {
    if (!condition) throw new Error(`Phase 6 Knowledge E2E assertion failed: ${message}`)
  }

  const call = async (path, { method = 'GET', token, body } = {}) =>
    page.evaluate(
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

  const cards = () => page.locator('main button.rounded-card')
  const technologiesResponse = (predicate) =>
    page.waitForResponse(
      (response) =>
        response.url().includes('/api/v1/knowledge/technologies?') &&
        response.status() === 200 &&
        predicate(new URL(response.url()).searchParams),
    )

  await page.goto(`${base}/login`)
  const unauthenticated = await call('/knowledge/technologies?limit=1')
  assert(unauthenticated.status === 401, `catalog without token returned ${unauthenticated.status}`)

  const registered = await call('/auth/register', {
    method: 'POST',
    body: { email, password, first_name: 'Phase', last_name: 'Six' },
  })
  assert([200, 201].includes(registered.status), `register returned ${registered.status}`)
  const token = (await call('/auth/login', { method: 'POST', body: { email, password } })).data
    .access_token

  const categoriesResponse = await call('/knowledge/categories', { token })
  assert(categoriesResponse.status === 200, `categories returned ${categoriesResponse.status}`)
  const categories = { data: categoriesResponse.data.items }
  const catalogSize = categories.data.reduce((sum, item) => sum + item.technology_count, 0)
  assert(
    catalogSize > 0,
    'architectai_e2e has no catalog: run python -m backend.scripts.import_knowledge_catalog --role e2e',
  )
  const firstPage = await call('/knowledge/technologies?limit=18&offset=0', { token })
  assert(firstPage.data.total === catalogSize, 'technology total must match category counts')
  steps.push(`catalog API: ${catalogSize} technologies in ${categories.data.length} categories`)

  await page.context().clearCookies()
  await page.goto(`${base}/login`)
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL(`${base}/`)

  await page.goto(`${base}/knowledge`)
  await page.getByRole('heading', { name: 'Knowledge Base', level: 1 }).waitFor()
  await page
    .getByText(`${catalogSize} technologies in ${categories.data.length} categories`)
    .waitFor()
  await cards().first().waitFor()
  assert(
    (await cards().count()) === Math.min(18, catalogSize),
    `first page shows ${await cards().count()} cards`,
  )
  steps.push('catalog page renders the real counts and first page')

  if (catalogSize > 18) {
    const pager = page.getByRole('navigation', { name: 'Catalog pages' })
    const nextPage = technologiesResponse((params) => params.get('offset') === '18')
    await pager.getByRole('button', { name: 'Next' }).click()
    await nextPage
    await pager.getByRole('button', { name: 'Previous' }).waitFor()
    assert(
      await pager.getByRole('button', { name: 'Previous' }).isEnabled(),
      'Previous must be enabled on page 2',
    )
    steps.push('pagination requests offset 18')
  }

  const search = await call('/knowledge/technologies?limit=18&offset=0&q=postgres', { token })
  assert(search.data.total > 0, 'search for postgres must find something')
  const searched = technologiesResponse((params) => params.get('q') === 'postgres')
  await page.getByLabel('Search technologies').fill('postgres')
  await searched
  await page.waitForFunction(
    (expected) =>
      document.querySelectorAll('main button.rounded-card').length === expected,
    Math.min(18, search.data.total),
  )
  // A filter change after paging must start again from page 1.
  const searchPager = page.getByRole('navigation', { name: 'Catalog pages' })
  await searchPager.getByText(/page 1 of/).waitFor()
  assert(
    await searchPager.getByRole('button', { name: 'Previous' }).isDisabled(),
    'search results reset to the first page',
  )
  steps.push(`search "postgres" shows the ${search.data.total} API matches`)

  const target = search.data.items.find((item) => item.slug === 'postgresql') ?? search.data.items[0]
  const detail = await call(`/knowledge/technologies/${target.slug}`, { token })
  assert(detail.status === 200, `detail returned ${detail.status}`)
  await cards().filter({ hasText: target.name }).first().click()
  const dialog = page.getByRole('dialog', { name: target.name })
  await dialog.waitFor()
  for (const relation of detail.data.relations.slice(0, 3)) {
    await dialog.getByText(relation.technology.name, { exact: true }).first().waitFor()
  }
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'detached' })
  steps.push(`detail dialog for ${target.name} lists ${detail.data.relations.length} relations`)

  const missing = await call('/knowledge/technologies/does-not-exist-e2e', { token })
  assert(missing.status === 404, `unknown slug returned ${missing.status}`)

  const noMatch = technologiesResponse((params) => params.get('q') === 'zz-no-such-technology')
  await page.getByLabel('Search technologies').fill('zz-no-such-technology')
  await noMatch
  await page.getByText('No technologies match').waitFor()
  await page.getByRole('button', { name: 'Clear filters' }).first().click()
  await cards().first().waitFor()
  steps.push('no-match state and Clear filters')

  const category = categories.data.find((item) => item.technology_count > 0)
  const byCategory = await call(
    `/knowledge/technologies?limit=18&offset=0&category_id=${category.id}`,
    { token },
  )
  const filtered = technologiesResponse((params) => params.get('category_id') === category.id)
  await page.getByLabel('Category').selectOption(category.id)
  await filtered
  await page.waitForFunction(
    (expected) =>
      document.querySelectorAll('main button.rounded-card').length === expected,
    Math.min(18, byCategory.data.total),
  )
  steps.push(`category filter "${category.name}" shows ${byCategory.data.total} technologies`)

  for (const [width, height] of [
    [375, 812],
    [768, 1024],
  ]) {
    await page.setViewportSize({ width, height })
    await page.waitForTimeout(150)
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    assert(overflow <= 1, `knowledge page overflows by ${overflow}px at ${width}px`)
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  steps.push('no horizontal overflow at 375 and 768 px')

  return { completed: steps.length, steps }
}
