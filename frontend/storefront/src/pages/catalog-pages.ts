import type {CatalogItem} from "./catalog-context";

export type Block = {key: string; title?: string; items: CatalogItem[]; disclosure?: boolean};
export type PagePart = Omit<Block, "title" | "disclosure"> & Pick<Block, "title" | "disclosure">;

export function pageShape(width: number, list: boolean) {
  if (list) return {columns:1, rows:50};
  if (width <= 640) return {columns:2, rows:25};
  if (width <= 899) return {columns:3, rows:16};
  if (width <= 1199) return {columns:4, rows:12};
  return {columns:5, rows:10};
}

export function paginate(blocks: Block[], columns: number, rows: number) {
  const pages: PagePart[][] = [[]];
  let used = 0;
  function nextPage() {pages.push([]); used = 0;}
  for (const block of blocks) {
    const divider = block.title || block.disclosure ? 1 : 0;
    if (!block.items.length && !divider) continue;
    if (used && used + divider + Number(block.items.length > 0) > rows) nextPage();
    let capacity = (rows - used - divider) * columns;
    let start = 0;
    do {
      const items = block.items.slice(start, start + capacity);
      pages.at(-1)!.push({
        key:block.key, items,
        ...(start === 0 ? {title:block.title, disclosure:block.disclosure} : {}),
      });
      used += Math.ceil(items.length / columns) + (start === 0 ? divider : 0);
      start += items.length;
      if (start < block.items.length) {
        nextPage();
        capacity = rows * columns;
      }
    } while (start < block.items.length);
  }
  return pages;
}
