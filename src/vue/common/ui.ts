import { cn } from '../cn'

export const btn = 'cv:relative cv:inline-flex cv:h-6 cv:min-w-6 cv:shrink-0 cv:cursor-pointer cv:items-center cv:justify-center cv:gap-1 cv:whitespace-nowrap cv:rounded-sm cv:border-none cv:bg-transparent cv:px-1.5 cv:text-xs cv:text-foreground cv:transition-colors cv:hover:bg-accent cv:focus-visible:ring-1 cv:focus-visible:ring-ring cv:focus-visible:outline-none cv:aria-pressed:bg-primary/25 cv:disabled:pointer-events-none cv:disabled:opacity-50'

export const iconBtn = cn(btn, 'cv:w-6 cv:px-0 cv:text-muted-foreground cv:hover:text-foreground cv:aria-pressed:text-foreground')

export const tab = cn(btn, 'cv:h-5 cv:text-muted-foreground cv:hover:text-foreground cv:aria-selected:bg-primary/25 cv:aria-selected:text-foreground cv:aria-pressed:text-foreground')

export const primaryBtn = cn(btn, 'cv:bg-primary cv:px-2 cv:text-primary-foreground cv:hover:bg-primary/90')

export const sep = 'cv:mx-1 cv:h-4 cv:w-px cv:shrink-0 cv:bg-node-border'

export const field = 'cv:flex cv:h-[var(--node-widget-height,1.5rem)] cv:w-full cv:min-w-0 cv:items-center cv:rounded-[var(--node-widget-radius,0.375rem)] cv:border-[length:var(--node-widget-border-width,0)] cv:border-node-border cv:bg-input cv:text-xs cv:text-node-foreground cv:focus-within:ring-1 cv:focus-within:ring-ring'

export const label = 'cv:min-w-0 cv:max-w-fit cv:flex-1 cv:truncate cv:pl-3 cv:text-node-foreground cv:select-none'

export const input = 'cv:h-6 cv:rounded-sm cv:border cv:border-node-border cv:bg-input cv:px-1.5 cv:text-xs cv:text-foreground cv:outline-none cv:focus:border-primary'
