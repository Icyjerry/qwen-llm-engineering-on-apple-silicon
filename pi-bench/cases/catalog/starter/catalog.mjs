export function createCatalog(fetchProduct, options = {}) {
  return {
    async get(id) {
      return fetchProduct(id);
    },
  };
}
