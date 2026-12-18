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

export function RegisterPage() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setFormError(null)
    setErrors({})
    if (!email.trim() || !password) {
      setFormError('Enter an email and password.')
      return
    }
    if (password.length < 8) {
      setErrors({ password: 'Use at least 8 characters.' })
      setFormError('Please correct the highlighted fields.')
      return
    }
    if (password !== confirmPassword) {
      setErrors({ confirm_password: 'Passwords do not match.' })
      setFormError('Please correct the highlighted fields.')
      return
    }
    setSubmitting(true)
    try {
      await register({
        email: email.trim(),
        password,
        first_name: firstName.trim() || null,
        last_name: lastName.trim() || null,
      })
      navigate(target(location.state), { replace: true })
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 422) {
          setErrors(fieldErrors(error))
          setFormError('Please correct the highlighted fields.')
        } else if (error.status === 409) {
          setErrors({ email: 'An account with this email already exists.' })
          setFormError('Please use a different email address.')
        } else {
          setFormError(error.message)
        }
      } else {
        setFormError('Unable to create the account. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Create account"
      subtitle="Set up your ArchitectAI workspace."
      footer={
        <p className="text-center text-[12px] text-muted">
          Already have an account?{' '}
          <Link
            to="/login"
            state={location.state}
            className="font-medium text-primary hover:text-primary-600"
          >
            Sign in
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
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="First name" htmlFor="register-first-name" error={errors.first_name}>
            <Input
              id="register-first-name"
              type="text"
              autoComplete="given-name"
              placeholder="Artem"
              value={firstName}
              onChange={(event) => setFirstName(event.target.value)}
            />
          </Field>
          <Field label="Last name" htmlFor="register-last-name" error={errors.last_name}>
            <Input
              id="register-last-name"
              type="text"
              autoComplete="family-name"
              placeholder="Knysh"
              value={lastName}
              onChange={(event) => setLastName(event.target.value)}
            />
          </Field>
        </div>
        <Field label="Email" htmlFor="register-email" error={errors.email}>
          <Input
            id="register-email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </Field>
        <Field
          label="Password"
          htmlFor="register-password"
          hint="At least 8 characters."
          error={errors.password}
        >
          <Input
            id="register-password"
            type="password"
            autoComplete="new-password"
            placeholder="Choose a password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </Field>
        <Field
          label="Confirm password"
          htmlFor="register-confirm"
          error={errors.confirm_password}
        >
          <Input
            id="register-confirm"
            type="password"
            autoComplete="new-password"
            placeholder="Repeat the password"
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            required
          />
        </Field>
        <Button type="submit" className="w-full" loading={submitting}>
          Create account
        </Button>
      </form>
    </AuthLayout>
  )
}
