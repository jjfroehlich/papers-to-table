import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { RunLaunchSurface } from './RunLaunchSurface'

const mockPreflight = vi.fn()
const mockCreateRun = vi.fn()
const mockGetRun = vi.fn()
const mockStageInputFiles = vi.fn()

vi.mock('../api/client', () => ({
  api: {
    preflightRun: (...args: unknown[]) => mockPreflight(...args),
    createRun: (...args: Parameters<typeof mockCreateRun>) => mockCreateRun(...args),
    getRun: (...args: Parameters<typeof mockGetRun>) => mockGetRun(...args),
    stageInputFiles: (...args: Parameters<typeof mockStageInputFiles>) => mockStageInputFiles(...args),
  },
}))

describe('RunLaunchSurface', () => {
  beforeEach(() => {
    mockPreflight.mockResolvedValue({ readiness: { ok: true, errors: [], warnings: [] }, scope: {}, provider: {} })
    mockCreateRun.mockReset()
    mockGetRun.mockReset()
    mockStageInputFiles.mockReset()
  })

  it('uses staged handles for picker-driven overrides when creating a run', async () => {
    mockStageInputFiles.mockResolvedValueOnce({
      handle: 'staged_table_path_abc123',
      kind: 'table_path',
      logical_source: 'picked-table.xlsx',
      runtime_locator: '/tmp/staged/picked-table.xlsx',
    })
    mockCreateRun.mockResolvedValueOnce({ run_id: 'run_1', status: 'created', resolved_inputs: {} })
    mockGetRun.mockResolvedValueOnce({ run_id: 'run_1' })

    render(<RunLaunchSurface onRunCreated={vi.fn()} />)

    fireEvent.change(screen.getByPlaceholderText(/config\.json/i), {
      target: { value: '/tmp/config.json' },
    })

    const tableFileInput = document.querySelector('input[type="file"][accept=".xlsx,.csv"]') as HTMLInputElement
    fireEvent.change(tableFileInput, {
      target: { files: [new File(['fake'], 'picked-table.xlsx')] },
    })

    await waitFor(() => {
      expect(mockStageInputFiles).toHaveBeenCalledWith('table_path', expect.any(Array), './runs')
    })

    await waitFor(() => expect(screen.getByRole('button', { name: 'Check inputs' })).not.toBeDisabled())
    fireEvent.click(screen.getByRole('button', { name: 'Check inputs' }))
    await waitFor(() => expect(screen.getByRole('button', { name: /Start run/i })).not.toBeDisabled())
    fireEvent.click(screen.getByRole('button', { name: /Start run/i }))

    await waitFor(() => {
      expect(mockCreateRun).toHaveBeenCalledWith(
        expect.objectContaining({
          config_path: '/tmp/config.json',
          table_staged_handle: 'staged_table_path_abc123',
        })
      )
    })

    const request = mockCreateRun.mock.calls[0][0]
    expect(request.table_path).toBeUndefined()
  })

  it('shows Browse controls for selectable inputs', () => {
    render(<RunLaunchSurface onRunCreated={vi.fn()} />)

    expect(screen.getAllByRole('button', { name: 'Browse...' })).toHaveLength(3)
    expect(screen.getByPlaceholderText(/config\.json/i)).toBeInTheDocument()
  })

  it('keeps the config field text-editable', () => {
    render(<RunLaunchSurface onRunCreated={vi.fn()} />)

    const input = screen.getByPlaceholderText(/config\.json/i) as HTMLInputElement

    fireEvent.change(input, { target: { value: '/tmp/custom-config.json' } })
    expect(input.value).toBe('/tmp/custom-config.json')
  })
  it('ignores superseded uploads and blocks checks until every upload settles', async () => {
    let resolveOld!: (value: unknown) => void
    let resolveNew!: (value: unknown) => void
    mockStageInputFiles.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve }))
      .mockImplementationOnce(() => new Promise(resolve => { resolveNew = resolve }))
    render(<RunLaunchSurface onRunCreated={vi.fn()} />)
    const input = document.querySelector('input[type="file"][accept=".xlsx,.csv"]') as HTMLInputElement
    fireEvent.change(input, { target: { files: [new File(['old'], 'old.csv')] } })
    fireEvent.change(input, { target: { files: [new File(['new'], 'new.csv')] } })
    await act(async () => resolveNew({ handle: 'new', logical_source: 'new.csv' }))
    expect(screen.getByRole('button', { name: 'Check inputs' })).toBeDisabled()
    await act(async () => resolveOld({ handle: 'old', logical_source: 'old.csv' }))
    expect(screen.getByLabelText('Table')).toHaveValue('new.csv')
    expect(screen.getByRole('button', { name: 'Check inputs' })).not.toBeDisabled()
    expect(screen.getByRole('button', { name: /Start run/i })).toBeDisabled()
  })

  it('invalidates checks when an input changes and does not infer PDF matches', async () => {
    render(<RunLaunchSurface onRunCreated={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Check inputs' }))
    await waitFor(() => expect(screen.getByRole('button', { name: /Start run/i })).not.toBeDisabled())
    expect(screen.getByText(/PDF matching: Not checked until parsing/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Table'), { target: { value: 'different.csv' } })
    expect(screen.getByRole('button', { name: /Start run/i })).toBeDisabled()
  })

  it('downloads starter schema CSV with answer_mode column and concise + synthesis examples', async () => {
    let capturedBlob: Blob | null = null
    const originalCreateObjectURL = URL.createObjectURL
    const originalRevokeObjectURL = URL.revokeObjectURL
    URL.createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob
      return 'blob:starter-schema'
    }) as typeof URL.createObjectURL
    URL.revokeObjectURL = vi.fn()
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    try {
      render(<RunLaunchSurface onRunCreated={vi.fn()} />)
      fireEvent.click(screen.getByRole('button', { name: 'Download starter schema' }))

      expect(capturedBlob).not.toBeNull()
      const csvText = await capturedBlob!.text()
      expect(csvText).toContain('column_name,description,field_type,answer_mode')
      expect(csvText).toContain('Species,Species used in the reported experiments.,text,concise')
      expect(csvText).toContain(
        "Main author claim,Concise 1-3 sentence synthesis of the authors' primary conclusion and scope.,text,synthesis"
      )
    } finally {
      clickSpy.mockRestore()
      URL.createObjectURL = originalCreateObjectURL
      URL.revokeObjectURL = originalRevokeObjectURL
    }
  })

})
