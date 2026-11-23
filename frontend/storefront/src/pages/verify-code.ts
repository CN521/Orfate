const alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const substitutions: Record<string,string> = {I:"1",L:"1",O:"0",U:"V"};
const aliases = ["code","random_code"];

export function normalizeCard(value: string) {
  return value.replace(/[\s-]/g,"").replace(/[a-z]/g, letter => letter.toUpperCase())
    .replace(/[ILOU]/g, letter => substitutions[letter] ?? letter);
}

export function formatCard(value: string) {
  return normalizeCard(value).match(/.{1,4}/gu)?.join("-") ?? "";
}

export function validCard(value: string) {
  const code = normalizeCard(value);
  if (code.length !== 12 || [...code].some(character => !alphabet.includes(character))) return false;
  let sum = 0;
  for (let index = 10; index >= 0; index--) {
    const position = alphabet.indexOf(code.charAt(index));
    const weighted = position * (index % 2 === 0 ? 2 : 1);
    sum += Math.floor(weighted / 32) + (weighted % 32);
  }
  return alphabet[(32 - sum % 32) % 32] === code.charAt(11);
}

export function normalizedPiece(value: string) {
  return value.replace(/\s/g,"").replace(/[‑–—−]/g,"-")
    .replace(/[a-z]/g, letter => letter.toUpperCase());
}

export function consumeQrCode(url: URL) {
  const fragment = new URLSearchParams(url.hash.slice(1));
  const values = aliases.flatMap(key => [
    ...url.searchParams.getAll(key), ...fragment.getAll(key),
  ]);
  if (!values.length) return null;
  const removeFragment = aliases.some(key => fragment.has(key));
  for (const key of aliases) {
    url.searchParams.delete(key);
    fragment.delete(key);
  }
  if (removeFragment) url.hash = fragment.toString();
  return {code:values.length === 1 ? values[0] ?? "" : "", url:url.pathname + url.search + url.hash};
}
