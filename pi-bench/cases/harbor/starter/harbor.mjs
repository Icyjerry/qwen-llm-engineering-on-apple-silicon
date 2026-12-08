const offsets = { U: [0, -1], R: [1, 0], D: [0, 1], L: [-1, 0] };

export function createGame(board, players) {
  return { board: [...board], players: structuredClone(players), score: 0, turn: 0 };
}

export function move(game, id, command) {
  const result = structuredClone(game);
  const position = game.players[id];
  const delta = offsets[command];
  if (!position || !delta) return result;
  const x = position[0] + delta[0], y = position[1] + delta[1];
  const cell = game.board[y]?.[x];
  if (cell && cell !== "#" && !Object.values(game.players).some(p => p[0] === x && p[1] === y)) {
    result.players[id] = [x, y];
  }
  return result;
}

export function render(game) {
  const rows = game.board.map(row => [...row]);
  for (const [id, [x, y]] of Object.entries(game.players)) rows[y][x] = id[0];
  return rows.map(row => row.join("")).join("\n");
}
