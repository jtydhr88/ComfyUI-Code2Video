import type { ComfyApp, IBaseWidget, LGraph, LGraphGroup, LGraphNode, NodeId, Subgraph } from '@comfyorg/comfyui-frontend-types'

import { api } from '../../scripts/api.js'
import { app } from '../../scripts/app.js'

export { api, app }

export type { ComfyApp, NodeId, Subgraph }
export type Widget = IBaseWidget
export type ComfyNode = LGraphNode
export type ComfyGroup = LGraphGroup
export type ComfyGraph = LGraph
export type WidgetConstructor = ComfyApp['widgets'][string]
export type OpenWorkflow = ComfyApp['extensionManager']['workflow']['openWorkflows'][number]
export type GraphJson = NonNullable<OpenWorkflow['activeState']>

export function chain<A extends unknown[]> (original: ((...args: A) => unknown) | undefined, extra: (...args: A) => unknown) {
  return function (this: unknown, ...args: A) {
    const r = original?.apply(this, args)
    extra.apply(this, args)
    return r
  }
}

export function setting<T> (id: string, fallback: T): T {
  return app.extensionManager.setting.get<T>(id) ?? fallback
}

export function tracker () {
  return app.extensionManager.workflow.activeWorkflow?.changeTracker
}

export function checkState (): void {
  tracker()?.captureCanvasState()
}
