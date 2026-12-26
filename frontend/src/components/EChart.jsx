import { useEffect, useRef } from "react";
import { BarChart, GraphChart, LineChart, PieChart, RadarChart } from "echarts/charts";
import {
  GridComponent,
  MarkAreaComponent,
  TooltipComponent,
  RadarComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  RadarChart,
  RadarComponent,
  BarChart,
  GraphChart,
  PieChart,
  LineChart,
  GridComponent,
  MarkAreaComponent,
  TooltipComponent,
  CanvasRenderer,
]);

export default function EChart({ option, ariaLabel, onPoint, gridClick = false }) {
  const containerRef = useRef(null);
  const click = useRef(onPoint);
  click.current = onPoint;

  useEffect(() => {
    if (!containerRef.current) return undefined;

    const chart = echarts.init(containerRef.current);
    chart.setOption(option);
    if (gridClick) {
      // A time bucket can be narrower than a marker. Accept its whole vertical strip.
      chart.getZr().on("click", ({ offsetX, offsetY }) => {
        if (!chart.containPixel({ gridIndex: 0 }, [offsetX, offsetY])) return;
        const index = chart.convertFromPixel({ xAxisIndex: 0 }, offsetX);
        if (Number.isFinite(index)) click.current?.({ dataIndex: Math.round(index) });
      });
    } else {
      chart.on("click", (event) => click.current?.(event));
    }
    const resizeObserver = new ResizeObserver(() => chart.resize());
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.dispose();
    };
  }, [option, gridClick]);

  return <div className="chart" ref={containerRef} role="img" aria-label={ariaLabel} />;
}
