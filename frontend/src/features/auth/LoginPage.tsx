import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'

import { ApiError, fieldErrors } from '@/api/errors'
import { Button } from '@/components/ui/Button'
import { Field, Input } from '@/components/ui/Field'
import { AuthLayout } from './AuthLayout'
import { useAuth } from './authContext'

type LocationState = { from?: string } | null

function target(state: unknown): string {
  const from = (state as LocationState)?.from
  return typeof from === 'string' && from.startsWith('/') ? from : '/'
}

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFormError(null)
    setErrors({})
    if (!email.trim() || !password) {
      setFormError('Enter your email and password.')
      return
    }
    setSubmitting(true)
    try {
      await login(email.trim(), password)
      navigate(target(location.state), { replace: true })
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 422) {
          setErrors(fieldErrors(error))
          setFormError('Please correct the highlighted fields.')
        } else if (error.status === 401) {
          setFormError('Invalid email or password.')
        } else {
          setFormError(error.message)
        }
      } else {
        setFormError('Unable to sign in. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Sign in"
      subtitle="Continue to your architecture workspace."
      footer={
        <p className="text-center text-[12px] text-muted">
          No account yet?{' '}
          <Link
            to="/register"
            state={location.state}
            className="font-medium text-primary hover:text-primary-600"
          >
            Create one
          </Link>
        </p>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {formError ? (
          <div
            role="alert"
            className="rounded-[10px] border border-danger/15 bg-danger-50 px-3 py-2 text-[12px] text-danger"
          >
            {formError}
          </div>
        ) : null}
        <Field label="Email" htmlFor="login-email" error={errors.email}>
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </Field>
        <Field label="Password" htmlFor="login-password" error={errors.password}>
          <Input
            id="login-password"
            type="password"
            autoComplete="current-password"
            placeholder="Your password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </Field>
        <Button type="submit" className="w-full" loading={submitting}>
          Sign in
        </Button>
      </form>
    </AuthLayout>
  )
}
