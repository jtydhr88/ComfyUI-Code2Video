import { type ClassValue, clsx } from 'clsx'
import { extendTailwindMerge } from 'tailwind-merge'

const merge = extendTailwindMerge({ prefix: 'cv' })

export function cn (...inputs: ClassValue[]): string {
  return merge(clsx(inputs))
}
