const delta = { U: [0, -1], R: [1, 0], D: [0, 1], L: [-1, 0] };

export function createWorld(rows) {
  const board = rows.map(row => [...row]);
  let player;
  for (let y = 0; y < board.length; y++) {
    const x = board[y].indexOf("@");
    if (x >= 0) { player = [x,y]; board[y][x] = "."; }
  }
  return { board: board.map(row => row.join("")), player, score: 0, moves: 0 };
}

export function advance(world, direction) {
  if (!delta[direction]) return world;
  const [dx,dy] = delta[direction], [x,y] = world.player;
  const nx=x+dx, ny=y+dy, cell=world.board[ny]?.[nx];
  if (!cell || cell === "#") return world;
  const next={ ...world, board:[...world.board], player:[nx,ny], moves:world.moves+1 };
  if (cell === "*") {
    next.score++;
    next.board[ny] = next.board[ny].slice(0,nx) + "." + next.board[ny].slice(nx+1);
  }
  return next;
}
