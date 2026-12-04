import { formatNumber, readJson, svg } from "./helpers.js";
import { hideTooltip, showTooltip } from "./tooltip.js";

const MAX_ZOOM = 40;
const DRAG_THRESHOLD = 8; // pixels the pointer may move and still count as a click

/** Load the constituency map into `container`, colour it and make it interactive. */
export async function drawMap(container) {
  const response = await fetch(container.dataset.map);
  if (!response.ok) throw new Error(`Map failed to load: ${response.status}`);
  const view = container.querySelector(".map-view");
  view.innerHTML = await response.text(); // our own static file

  const map = view.querySelector("svg");
  const seats = readJson(container.dataset.seats);
  const drawn = new Set();
  for (const path of map.querySelectorAll("[data-seat]")) {
    const seat = seats[path.dataset.seat];
    if (!seat) continue;
    drawn.add(path.dataset.seat);
    linkSeat(map, path, seat);
  }
  listUndrawn(container.parentElement.querySelector(".undrawn"), seats, drawn);
  enableZoom(container, map);
}

function linkSeat(map, path, seat) {
  if (seat.color) path.style.fill = seat.declared ? seat.color : hatching(map, seat.color);
  const link = svg("a", { href: seat.url, "aria-label": seat.name, tabindex: -1 });
  path.replaceWith(link);
  link.append(path);
  link.addEventListener("pointermove", (event) => showTooltip(event, seat.name, describe(seat)));
  link.addEventListener("pointerleave", hideTooltip);
}

function describe(seat) {
  if (!seat.leader) return ["No result yet"];
  if (!seat.runnerUp) return [`Won unopposed: ${seat.leader}`];
  return [
    `${seat.declared ? "Won" : "Leading"}: ${seat.leader}`,
    `Votes: ${formatNumber(seat.votes)}`,
    `Margin: ${formatNumber(seat.margin)}`,
    `Second: ${seat.runnerUp}`,
  ];
}

/** Striped fill for seats where counting is still going on. */
function hatching(map, color) {
  const id = `hatch-${color.slice(1)}`;
  if (!map.querySelector(`#${id}`)) {
    const size = 6;
    map.prepend(svg("pattern",
      { id, width: size, height: size, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      svg("rect", { width: size, height: size, fill: color }),
      svg("rect", { width: size / 3, height: size, fill: "#fff", opacity: 0.5 })));
  }
  return `url(#${id})`;
}

function listUndrawn(note, seats, drawn) {
  const missing = Object.entries(seats).filter(([key]) => !drawn.has(key));
  if (!missing.length) return;
  for (const [, seat] of missing) {
    const link = document.createElement("a");
    link.href = seat.url;
    link.textContent = seat.name;
    link.style.borderColor = seat.color;
    note.append(link, " ");
  }
  note.hidden = false;
}

/** Buttons and Ctrl + wheel zoom; dragging pans. */
function enableZoom(container, map) {
  const { x, y, width, height } = map.viewBox.baseVal;
  const home = { x, y, width, height };
  let box = home;

  const limit = (value, low, high) => Math.min(Math.max(value, low), high);
  const show = (next) => {
    box = {
      ...next,
      x: limit(next.x, home.x, home.x + home.width - next.width),
      y: limit(next.y, home.y, home.y + home.height - next.height),
    };
    map.setAttribute("viewBox", `${box.x} ${box.y} ${box.width} ${box.height}`);
  };
  const toMap = (event) =>
    new DOMPoint(event.clientX, event.clientY).matrixTransform(map.getScreenCTM().inverse());
  const zoom = (factor, center) => {
    const newWidth = limit(box.width / factor, home.width / MAX_ZOOM, home.width);
    const ratio = newWidth / box.width;
    show({
      x: center.x - (center.x - box.x) * ratio,
      y: center.y - (center.y - box.y) * ratio,
      width: newWidth,
      height: box.height * ratio,
    });
  };

  for (const button of container.querySelectorAll("[data-zoom]")) {
    button.addEventListener("click", () => {
      if (button.dataset.zoom === "reset") show(home);
      else zoom(Number(button.dataset.zoom), { x: box.x + box.width / 2, y: box.y + box.height / 2 });
    });
  }
  map.addEventListener("wheel", (event) => {
    if (!event.ctrlKey) return; // plain scrolling moves the page
    event.preventDefault();
    zoom(event.deltaY < 0 ? 1.25 : 0.8, toMap(event));
  }, { passive: false });

  let drag = null;
  let dragged = false;
  map.addEventListener("pointerdown", (event) => {
    dragged = false;
    if (event.button === 0) drag = { start: toMap(event), x: event.clientX, y: event.clientY };
  });
  window.addEventListener("pointermove", (event) => {
    if (!drag || box.width === home.width) return; // nothing to pan until zoomed in
    dragged ||= Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > DRAG_THRESHOLD;
    if (!dragged) return;
    const point = toMap(event);
    show({ ...box, x: box.x + drag.start.x - point.x, y: box.y + drag.start.y - point.y });
  });
  for (const type of ["pointerup", "pointercancel"]) {
    window.addEventListener(type, () => { drag = null; });
  }
  map.addEventListener("click", (event) => { if (dragged) event.preventDefault(); }, true);
  map.addEventListener("dragstart", (event) => event.preventDefault());
}
