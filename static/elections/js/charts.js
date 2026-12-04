import { formatNumber, readJson, svg } from "./helpers.js";
import { hideTooltip, showTooltip } from "./tooltip.js";

const SHAPES = {
  "half-doughnut": { viewBox: "-105 -105 210 112", start: -Math.PI / 2, sweep: Math.PI, inner: 55 },
  pie: { viewBox: "-105 -105 210 210", start: 0, sweep: 2 * Math.PI, inner: 0 },
};

/** Draw the slices listed in the JSON element named by data-slices. */
export function drawChart(figure) {
  const isPie = figure.dataset.chart === "pie";
  const shape = SHAPES[figure.dataset.chart];
  const slices = readJson(figure.dataset.slices);
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  if (!total) {
    figure.textContent = "No votes to show.";
    return;
  }
  const share = (slice) => `${((100 * slice.value) / total).toFixed(2)}%`;

  const chart = svg("svg", { viewBox: shape.viewBox });
  let angle = shape.start;
  for (const slice of slices) {
    const end = angle + (slice.value / total) * shape.sweep;
    const path = svg("path", { d: ring(angle, end, shape.inner), fill: slice.color });
    const detail = isPie ? `${formatNumber(slice.value)} votes (${share(slice)})` : `${slice.value} seats`;
    path.addEventListener("pointermove", (event) => showTooltip(event, slice.name, [detail]));
    path.addEventListener("pointerleave", hideTooltip);
    chart.append(path);
    angle = end;
  }
  if (figure.dataset.center) {
    chart.append(svg("text", { y: -8, "text-anchor": "middle" }, figure.dataset.center));
  }
  figure.append(legend(slices, isPie ? share : (slice) => slice.value), chart);
}

function ring(from, to, inner) {
  // A full circle cannot be drawn as a single arc.
  to = Math.min(to, from + 2 * Math.PI - 0.0001);
  const point = (angle, radius) => `${radius * Math.sin(angle)} ${-radius * Math.cos(angle)}`;
  const large = to - from > Math.PI ? 1 : 0;
  return `M${point(from, 100)}A100 100 0 ${large} 1 ${point(to, 100)}`
    + `L${point(to, inner)}A${inner} ${inner} 0 ${large} 0 ${point(from, inner)}Z`;
}

function legend(slices, valueOf) {
  const list = document.createElement("ul");
  list.className = "legend";
  for (const slice of slices) {
    const dot = document.createElement("i");
    dot.className = "dot";
    dot.style.background = slice.color;
    const value = document.createElement("b");
    value.textContent = valueOf(slice);
    const item = document.createElement("li");
    item.title = slice.name;
    item.append(dot, `${slice.label} `, value);
    list.append(item);
  }
  return list;
}
