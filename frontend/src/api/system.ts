import { request } from './client'
import type { SystemInfo } from './types'

export async function getSystemInfo(): Promise<SystemInfo> {
  return request<SystemInfo>('/system/info')
}
