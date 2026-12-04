import { drawChart } from "./charts.js";
import { drawMap } from "./map.js";

document.querySelectorAll("[data-chart]").forEach(drawChart);

document.querySelectorAll("[data-map]").forEach((container) => {
  drawMap(container).catch((error) => {
    console.error(error);
    container.querySelector(".map-view").textContent = "The map could not be loaded.";
  });
});

document.querySelectorAll("select[data-navigate]").forEach((select) => {
  select.addEventListener("change", () => {
    if (select.value) window.location.href = select.value;
  });
});
