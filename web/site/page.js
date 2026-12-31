// The menu: a drawing for each converter, that moves while it's pointed at.
import { drawDots } from "./shared.js?v={version}";

const NOTES = [[0, 5, 15], [6, 2, 12], [9, 2, 10], [12, 5, 7], [18, 2, 10], [21, 2, 12], [24, 7, 5],
  [0, 11, 20], [12, 11, 18], [24, 7, 22]];  // first column, columns and row of each one
const BAR = 32;  // columns of the tune, that repeats

/** Which dots are lit in each drawing, `time` seconds after it starts to move. */
const drawings = {
  song(columns, rows, time) {
    const lit = new Set(), moved = Math.floor(time * 16);
    for (let column = 0; column < columns; column++) {
      for (const [first, length, row] of NOTES) {
        if ((column + moved + BAR - first) % BAR < length && row < rows) lit.add(row * columns + column);
      }
    }
    return lit;
  },

  video(columns, rows, time) {
    const lit = new Set(), left = Math.floor((columns - 40) / 2), phase = (time / 2 + .1) % 1;
    const x = left + 20 + 11 * Math.cos(2 * Math.PI * phase), y = rows - 8.5 - 10 * Math.abs(Math.sin(4 * Math.PI * phase));
    for (let row = 0; row < rows - 1; row++) {
      for (let column = left; column < left + 40; column++) {
        const side = column === left || column === left + 39, end = row === 0 || row === rows - 2;
        if (side !== end || Math.hypot(column - x, row - y) < 4.3) lit.add(row * columns + column);
      }
    }
    return lit;
  },
};

for (const canvas of document.querySelectorAll("nav canvas")) {
  const link = canvas.parentElement, still = matchMedia("(prefers-reduced-motion: reduce)");
  let began = null, coming = 0;

  const draw = () => {
    const dot = parseFloat(getComputedStyle(canvas).getPropertyValue("--dot"));
    const columns = Math.floor(canvas.clientWidth / dot), rows = Math.floor(canvas.clientHeight / dot);
    canvas.width = canvas.clientWidth * devicePixelRatio;
    canvas.height = canvas.clientHeight * devicePixelRatio;
    const { color } = getComputedStyle(link), time = began === null ? 0 : (performance.now() - began) / 1000;
    drawDots(canvas.getContext("2d"), drawings[canvas.id](columns, rows, time), columns, rows, dot * devicePixelRatio, color,
      began === null ? undefined : "rgb(0 0 0 / .06)");
    if (began !== null && !still.matches) coming = requestAnimationFrame(draw);
  };
  const point = () => {
    began ??= performance.now();
    cancelAnimationFrame(coming);
    draw();
  };
  const leave = () => {
    if (link.matches(":hover, :focus-visible")) return;
    began = null;
    cancelAnimationFrame(coming);
    draw();
  };
  link.onpointerenter = link.onfocus = point;
  link.onpointerleave = link.onblur = leave;
  new ResizeObserver(draw).observe(canvas);
}
