import { useEffect, useRef } from 'react'
import { echarts, type ChartOption } from './echarts'

interface EChartProps {
  option: ChartOption
  className?: string
}

export function EChart({ option, className }: EChartProps) {
  const container = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts | null>(null)

  useEffect(() => {
    const element = container.current
    if (element === null) {
      return
    }
    const instance = echarts.init(element)
    chart.current = instance
    const observer = new ResizeObserver(() => {
      instance.resize()
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
      instance.dispose()
      chart.current = null
    }
  }, [])

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true })
  }, [option])

  return <div ref={container} className={className} />
}
