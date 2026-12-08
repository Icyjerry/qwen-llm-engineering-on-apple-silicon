export async function summarize(ids, catalog) {
  const products = await Promise.all(ids.map((id) => catalog.get(id)));
  return products.map((item) => item?.name ?? "(missing)");
}
