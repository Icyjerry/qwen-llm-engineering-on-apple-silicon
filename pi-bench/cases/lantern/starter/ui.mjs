import { createWorld, advance } from "./world.mjs";

const rows = ["########", "#@*!.|*#", "#......#", "########"];
let world = createWorld(rows);
const directions = { ArrowUp: "U", ArrowRight: "R", ArrowDown: "D", ArrowLeft: "L" };
function draw() {
  const view = world.board.map(row => [...row]);
  const [x,y] = world.player;
  view[y][x] = "@";
  document.querySelector("#board").textContent = view.map(row => row.join("")).join("\n");
  document.querySelector("#status").textContent = `光点 ${world.score} · 步数 ${world.moves}`;
}
document.addEventListener("keydown", event => {
  const d = directions[event.key];
  if (d) { event.preventDefault(); world = advance(world,d); draw(); }
});
draw();
