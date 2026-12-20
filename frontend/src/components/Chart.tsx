import { BarChart, HeatmapChart, LineChart, ScatterChart } from 'echarts/charts'
import {
  GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent, VisualMapComponent,
} from 'echarts/components'
import { init, use, type EChartsCoreOption } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { ChartNoAxesColumn, Table2 } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Panel } from './ui'

use([BarChart, HeatmapChart, LineChart, ScatterChart, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent,
  TooltipComponent, VisualMapComponent, CanvasRenderer])

export const INK = { text: '#16201f', soft: '#55605c', grid: '#e8ece7', axis: '#c5cdc6' }
export const SERIES = { teal: '#00897b', neutral: '#c3ccc6', attention: '#c2570c', ink: '#3a4643' }
/** Échelles ordonnées, claires vers foncées : volume ou exposition. */
export const SCALE = { teal: ['#edf4f1', '#b5dad2', '#6ab6a9', '#23877b', '#0a564e'], warn: ['#faf3ec', '#f5d3b0', '#e8a267', '#c9651f', '#873a08'] }
export const ORDINAL = ['#0a564e', '#3c9f92', '#b5dad2']

/** Base commune : axes discrets, infobulle claire, aucune animation longue. */
export const baseOption: EChartsCoreOption = {
  textStyle: { fontFamily: "'Geist Variable', sans-serif", color: INK.soft, fontSize: 12 },
  animationDuration: 300,
  grid: { left: 4, right: 12, top: 34, bottom: 2, containLabel: true },
  legend: { icon: 'roundRect', left: 0, top: 0, itemWidth: 12, itemHeight: 8, itemGap: 16, textStyle: { color: '#3a4643', fontSize: 12.5 } },
}
export const tooltip = {
  trigger: 'axis', backgroundColor: '#fff', borderColor: '#dfe4de', borderWidth: 1, padding: [8, 10],
  textStyle: { color: INK.text, fontSize: 12.5 }, axisPointer: { type: 'line', lineStyle: { color: INK.axis } },
}
export const xAxis = {
  type: 'category', axisTick: { show: false }, axisLine: { lineStyle: { color: INK.axis } },
  axisLabel: { color: INK.soft, hideOverlap: true },
}
const plain = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 })
export const yAxis = {
  type: 'value', splitNumber: 4, splitLine: { lineStyle: { color: INK.grid } },
  axisLabel: { color: INK.soft, formatter: (v: number) => plain.format(v) },
}

export type Pick = (at: { index: number; name: string; value: unknown }) => void

function Canvas({ option, label, height, onPick }: { option: EChartsCoreOption; label: string; height: number; onPick?: Pick }) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<ReturnType<typeof init> | null>(null)
  useEffect(() => {
    const instance = init(box.current!)
    chart.current = instance
    const observer = new ResizeObserver(() => instance.resize())
    observer.observe(box.current!)
    return () => { observer.disconnect(); instance.dispose(); chart.current = null }
  }, [])
  useEffect(() => { chart.current?.setOption(option, { notMerge: true }) }, [option])
  const pick = useRef(onPick)
  pick.current = onPick
  useEffect(() => {
    const instance = chart.current!
    if (!onPick) return
    // Toute la colonne est cliquable, pas seulement la marque dessinée.
    const onClick = (e: { offsetX: number; offsetY: number }) => {
      const at = [e.offsetX, e.offsetY]
      const grid = [0, 1].find((i) => instance.containPixel({ gridIndex: i }, at))
      if (grid === undefined) return
      const [x] = instance.convertFromPixel({ gridIndex: grid }, at)
      pick.current?.({ index: Math.round(x), name: String(x), value: x })
    }
    instance.getZr().on('click', onClick)
    return () => { if (!instance.isDisposed()) instance.getZr().off('click', onClick) }
  }, [!!onPick])
  return <div ref={box} role="img" aria-label={label} style={{ height }} />
}

/** Graphique accompagné de ses données en tableau, accessibles au clavier et au lecteur d'écran. */
export function ChartPanel({ title, note, option, columns, rows, height = 220, summary, className, onPick, controls, children }: {
  title: string; note?: ReactNode; option: EChartsCoreOption; columns: string[]; rows: (string | number)[][]
  height?: number; summary: string; className?: string; onPick?: Pick; controls?: ReactNode; children?: ReactNode
}) {
  const [table, setTable] = useState(false)
  const Icon = table ? ChartNoAxesColumn : Table2
  return (
    <Panel stack={!!controls} title={title} note={note} className={className} action={<div className="flex items-center gap-1.5">{controls}
      <button onClick={() => setTable(!table)} aria-pressed={table}
        title={table ? 'Afficher le graphique' : 'Afficher les données'}
        aria-label={table ? 'Afficher le graphique' : 'Afficher les données'}
        className="grid size-7 shrink-0 place-items-center rounded-md text-ink-3 hover:bg-sunken hover:text-ink">
        <Icon size={15} aria-hidden="true" />
      </button></div>}>
      <div className="px-4 pb-4">
        {table ? (
          <div className="overflow-auto" style={{ height }} tabIndex={0}>
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-surface text-left text-ink-3">
                <tr>{columns.map((c, i) => <th key={c} className={`py-1.5 pr-3 font-medium ${i ? 'text-right' : ''}`}>{c}</th>)}</tr>
              </thead>
              <tbody>
                {rows.map((r, n) => (
                  <tr key={n} className="border-t border-line">
                    {r.map((v, i) => <td key={i} className={`py-1.5 pr-3 ${i ? 'text-right' : ''}`}>{v}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <Canvas option={option} label={summary} height={height} onPick={onPick} />}
        {children}
      </div>
    </Panel>
  )
}
