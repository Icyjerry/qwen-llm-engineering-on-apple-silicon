// Inserted beside the release draft_select_tree in the private greedy benchmark.
// kPiWeights and kPiMoves come from the training split and the frozen design.
inline void pi_rerank(threadgroup TreeRows &stock, threadgroup TreeLattice &lattice,
                      device const float *unary, device const uint *chain, device const float *rates,
                      constant DraftTreeParams &params, uint col) {
  if (params.lanes != 1 || params.temperature[0] != 0 || !params.children[0] ||
      params.depth[0] < 7 || stock.made < 8) return;
  constexpr uint none = 0xffffffffu;
  // Lane 'col' owns that candidate from each expanded parent. Lane 16 owns
  // a lookup-only token. Lane 17 supplies the softmax's unproposed mass.
  float frontier[7], mass[8], draft_q[8], original_q[7];
  uint child[7], child_pred[7], stock_child[7];
  bool chain_child[7], on_chain[8];
  uint token[8], parent[8], depth[8], pred[8], path[8], stock_id[8];
  token[0] = stock.token[0]; parent[0] = SPLASH_TREE_ROOT; depth[0] = pred[0] = stock_id[0] = 0;
  path[0] = 1; on_chain[0] = true; mass[0] = draft_q[0] = 1;
  uint spent = 0;
  for (uint r = 0; r < 7; ++r) {
    const uint d = depth[r], previous = pred[r];
    const bool has_chain = on_chain[r] && d < params.chain[0];
    const uint host = has_chain ? chain[d] : none;
    const float rate = has_chain ? clamp(tree_chain_rate(lattice, chain, rates, d), .001f, .999f) : 0.f;
    const float rate_logit = has_chain ? log(rate / (1.f - rate)) : 0.f;
    const uint i = min(col, 15u);
    const uint id = lattice.ids[d][i];
    const uint match = simd_min(col < 16 && id == host ? col : none);
    const bool draft = previous < 16;
    const bool external = has_chain && (!draft || match == none);
    float probability = 0.f, q = 0.f;
    if (draft) {
      const uint first = lattice.likeliest[d][previous][0], second = lattice.likeliest[d][previous][1];
      const float best = max(-18.f, log(lattice.probability[d][previous][first]));
      const float margin = min(6.f, best - max(-18.f, log(lattice.probability[d][previous][second])));
      q = lattice.probability[d][previous][i];
      const float lp = max(-18.f, log(q));
      const float u = unary[d * 16 + i];
      const float max_u = simd_max(col < 16 ? u : -INFINITY);
      const float log_total = log(simd_sum(col < 16 ? exp(u - max_u) : 0.f));
      const float lu = max(-18.f, (u - max_u) - log_total);
      float look = 0.f;
      if (d < 6) look = log(lattice.probability[d+1][i][lattice.likeliest[d+1][i][0]]);
      float z = -INFINITY;
      if (col < 16)
        z = kPiWeights[12+d] + kPiWeights[0]*lp + kPiWeights[1]*lu + kPiWeights[2]*(i==first) +
            kPiWeights[3]*(i==0) + kPiWeights[4]*look + kPiWeights[5]*(float(d)/6.f)*lp +
            (id==host ? kPiWeights[6]+kPiWeights[7]*rate_logit : 0.f) +
            (i==first ? kPiWeights[8]*margin : 0.f) + kPiWeights[9]*best;
      else if (col == 16 && external) z = kPiWeights[10] + kPiWeights[11]*rate_logit;
      else if (col == 17) z = 0.f;
      const float raw = exp(z - simd_max(z));
      probability = raw / simd_sum(raw);
    } else if (col == 16 && external) {
      probability = rate;
    }
    const uint item = draft && col < 16 ? id : col == 16 && external ? host : none;
    child[r] = item;
    child_pred[r] = col < 16 ? col : match;
    chain_child[r] = has_chain && item == host;
    original_q[r] = draft && col < 16 ? q : -1.f;
    stock_child[r] = none;
    for (uint old = 1; old < 8; ++old)
      if (stock.parent[old] == stock_id[r] && stock.token[old] == item) stock_child[r] = old;
    frontier[r] = item == none || stop_token(params.stop_tokens, item) || !(probability > 0.f) ?
                  -1.f : mass[r]*probability;
    float best_edge = -1.f;
    uint from = none;
    for (uint h = 0; h <= r; ++h)
      if ((spent < kPiMoves || stock_child[h] != none) && frontier[h] > best_edge) {
        best_edge = frontier[h]; from = h;
      }
    const float best = simd_max(best_edge);
    if (!(best >= 0.f)) return;  // No complete replacement tree; keep the release tree.
    const uint key = simd_min(best_edge == best ? from * 32 + col : none);
    const uint p = key / 32, c = key % 32;
    const uint at = r + 1;
    parent[at] = p; depth[at] = depth[p]+1; path[at] = path[p] | (1u << at); mass[at] = best;
    token[at] = simd_shuffle(child[p], ushort(c));
    pred[at] = simd_shuffle(child_pred[p], ushort(c));
    on_chain[at] = simd_shuffle(uint(chain_child[p]), ushort(c)) != 0;
    stock_id[at] = simd_shuffle(stock_child[p], ushort(c));
    draft_q[at] = simd_shuffle(original_q[p], ushort(c));
    spent += stock_id[at] == none;
    if (col == c) frontier[p] = -1.f;
  }
  // Keep the release row order exactly when the chosen path set is identical.
  if (!spent) return;
  // Full verification uses these paths and the target's own greedy selection.
  // Sampled lanes, which consume draws and residual distributions, never enter.
  if (col < 8) {
    stock.token[col] = token[col]; stock.parent[col] = ushort(parent[col]);
    stock.depth[col] = ushort(depth[col]); stock.ancestors[col] = path[col];
    stock.q[col] = draft_q[col]; stock.cap[col] = 1.f; stock.estimate[col] = mass[col];
    for (uint i = 0; i < kTreeChildren; ++i) stock.draw[col][i] = kNoCandidate;
    for (uint i = 0; i < 16; ++i) stock.next[col][i] = 0.f;
  }
  if (col == 0) stock.made = 8;
  simdgroup_barrier(mem_flags::mem_threadgroup);
}
