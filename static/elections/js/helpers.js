const SVG = "http://www.w3.org/2000/svg";

export function svg(name, attributes = {}, ...children) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  element.append(...children);
  return element;
}

export function readJson(id) {
  return JSON.parse(document.getElementById(id).textContent);
}

export function formatNumber(value) {
  return value.toLocaleString("en-IN");
}
