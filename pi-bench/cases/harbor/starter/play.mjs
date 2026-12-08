import { readFileSync } from "node:fs";
import { createGame, move, render } from "./harbor.mjs";

const { board, players, moves = [] } = JSON.parse(readFileSync(0, "utf8"));
let game = createGame(board, players);
for (const [id, command] of moves) game = move(game, id, command);
console.log(JSON.stringify({ game, view: render(game) }));
