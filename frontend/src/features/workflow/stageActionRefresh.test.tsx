import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import * as runsApi from '@/api/runs'
import type { RunResults } from '@/api/types'
import { StageResultView } from './StageResultView'
import { StageValidationView } from './StageValidationView'
import { useRunResults } from './hooks'
import { invalidateStageActionResult } from './stageActionCompletion'
import { makeRunResults } from '@/test/workflowFixtures'
import { renderWithProviders } from '@/test/render'

const RUN_ID = 'run-11111111-1111-1111-1111-111111111111'
const PROJECT_ID = 'project-11111111-1111-1111-1111-111111111111'
const stageKey = 'TECHNOLOGY_SELECTION'

function withStageValues(
  results: RunResults,
  justification: string,
  validationSummary: string,
): RunResults {
  return {
    ...results,
    stages: results.stages.map((stage) =>
      stage.stage_key === stageKey
        ? {
            ...stage,
            content: {
              ...stage.content,
              generated_result: {
                ...stage.content.generated_result,
                overall_justification: justification,
              },
            },
            validation: stage.validation
              ? { ...stage.validation, summary: validationSummary }
              : null,
          }
        : stage,
    ),
  }
}

function ResultsHarness() {
  const query = useRunResults(RUN_ID, false)
  if (!query.data) return <div>Loading results…</div>
  const stage = query.data.stages.find((item) => item.stage_key === stageKey)
  if (!stage) return <div>Missing stage</div>
  return (
    <div>
      <StageResultView stageKey={stageKey} content={stage.content} />
      <StageValidationView validation={stage.validation} />
    </div>
  )
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('background edit result refresh', () => {
  it('shows old data after the first refetch and new Result/Validation after completion', async () => {
    const oldResults = withStageValues(
      makeRunResults(),
      'Old justification from the first refetch.',
      'Old validation from the first refetch.',
    )
    const newResults = withStageValues(
      makeRunResults(),
      'New generated result after background completion.',
      'New validation after background completion.',
    )
    let calls = 0
    vi.spyOn(runsApi, 'getRunResults').mockImplementation(async () => {
      calls += 1
      return calls <= 2 ? oldResults : newResults
    })

    const { queryClient } = renderWithProviders(<ResultsHarness />)

    expect(
      await screen.findByText('Old justification from the first refetch.'),
    ).toBeInTheDocument()
    expect(await screen.findByText('Old validation from the first refetch.')).toBeInTheDocument()

    // First invalidation immediately after 202: the background operation has
    // not finished yet, so the refetch still contains the old payload.
    await queryClient.invalidateQueries({
      queryKey: queryKeys.runResults(RUN_ID),
    })
    await waitFor(() => expect(calls).toBe(2))
    expect(screen.getByText('Old justification from the first refetch.')).toBeInTheDocument()
    expect(screen.getByText('Old validation from the first refetch.')).toBeInTheDocument()

    // Completion signal: invalidate again. This refetch returns the final data.
    invalidateStageActionResult(queryClient, RUN_ID, PROJECT_ID, stageKey)

    expect(
      await screen.findByText('New generated result after background completion.'),
    ).toBeInTheDocument()
    expect(
      await screen.findByText('New validation after background completion.'),
    ).toBeInTheDocument()
  })
})
