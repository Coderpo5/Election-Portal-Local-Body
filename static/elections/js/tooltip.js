// One tooltip shared by the map and the charts.
const tip = document.createElement("div");
tip.className = "tooltip";
tip.hidden = true;
document.body.append(tip);

/** Show `title` and `lines` near the pointer. Text only, so names need no escaping. */
export function showTooltip(event, title, lines) {
  const heading = document.createElement("strong");
  heading.textContent = title;
  const rows = lines.map((text) => {
    const row = document.createElement("div");
    row.textContent = text;
    return row;
  });
  tip.replaceChildren(heading, ...rows);
  tip.hidden = false;

  const gap = 14;
  const { width, height } = tip.getBoundingClientRect();
  const flipX = event.clientX + gap + width > document.documentElement.clientWidth;
  const flipY = event.clientY + gap + height > window.innerHeight;
  tip.style.left = `${Math.max(4, flipX ? event.clientX - gap - width : event.clientX + gap)}px`;
  tip.style.top = `${Math.max(4, flipY ? event.clientY - gap - height : event.clientY + gap)}px`;
}

export function hideTooltip() {
  tip.hidden = true;
}

// Otherwise the Back button can bring the page back with the tooltip still showing.
window.addEventListener("pagehide", hideTooltip);
