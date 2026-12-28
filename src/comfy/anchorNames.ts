import type { ComfyNode } from './app'
import { widgetOf } from './graph'
import { modelFile, regionNames } from './sources'
import { namesIn, type ModelNames } from './forms'
import { above } from './upstream'

const text = (node: ComfyNode, name: string) => String(widgetOf(node, name)?.value ?? '')
const upTo = (n: number, name: (i: number) => string) => Array.from({ length: Math.min(n, 60) }, (_, i) => name(i))

const CHART_MARKS: Record<string, string> = { bar: 'bar', hbar: 'bar', line: 'point', area: 'point' }

function chartAnchors (node: ComfyNode): string[] {
  const lines = text(node, 'data').trim().split('\n').filter((l) => l.trim())
  const columns = (lines[0]?.split(/[,;\t]/).length ?? 2) - 1
  const marks = CHART_MARKS[text(node, 'chart')]
  return Array.from({ length: Math.max(columns, 1) }, (_, s) => [
    ...upTo(lines.length - 1, (i) => `tip${s}_${i}`), ...(marks ? upTo(lines.length - 1, (i) => `${marks}${s}_${i}`) : []),
  ]).flat().concat('tooltip')
}

async function sceneAnchors (scene: ComfyNode): Promise<string[]> {
  const out: string[] = []
  for (const node of above(scene)) {
    const name = text(node, 'name').trim()
    if (!node.comfyClass?.startsWith('C2V_3D') || !name) continue
    const file = node.comfyClass === 'C2V_3DModel' ? modelFile(node) : ''
    const model = file ? await namesIn<ModelNames>('model', /^\w+:/.test(file) ? file : `input:${file}`) : null
    out.push(name, ...(model?.parts ?? []).map((p) => `${name}/${p}`))
  }
  return out
}

export async function anchorNames (node: ComfyNode): Promise<string[]> {
  switch (node.comfyClass) {
    case 'C2V_ShapeLayer': return ['head', 'tail']
    case 'C2V_RouteLayer': return ['head']
    case 'C2V_DeviceMockup': return ['screen']
    case 'C2V_TextLayer': return ['last', ...upTo(text(node, 'text').split('\n').length, (i) => `line${i}`), ...upTo([...text(node, 'text')].length, (i) => `char${i}`)]
    case 'C2V_ChartLayer': return chartAnchors(node)
    case 'C2V_RegionsLayer': return (await regionNames(node)).regions.map(([id]) => `region_${id}`)
    case 'C2V_3DScene': return sceneAnchors(node)
    default: return []
  }
}
