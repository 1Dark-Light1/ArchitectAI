import type { ReactNode } from 'react'

import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'

type ConfirmRunActionDialogProps = {
  title: string
  description: string
  children: ReactNode
  confirmLabel: string
  loading?: boolean
  onClose: () => void
  onConfirm: () => void
}

export function ConfirmRunActionDialog({
  title,
  description,
  children,
  confirmLabel,
  loading = false,
  onClose,
  onConfirm,
}: ConfirmRunActionDialogProps) {
  return (
    <Modal
      open
      onClose={loading ? () => undefined : onClose}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button variant="danger" loading={loading} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      {children}
    </Modal>
  )
}
