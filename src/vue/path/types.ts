import type { PathValue } from '../../core/pathEdit'
import type { MotionTiming } from '../../core/pathGeometry'

export interface PathStageInfo {
  width: number
  height: number
  duration?: number
  frameUrl?: ((t: number) => string) | null
  motion?: MotionTiming | null
  note?: string
}

export interface PathEditorProps {
  value: PathValue
  pointsMode?: boolean
  stage?: PathStageInfo
}
