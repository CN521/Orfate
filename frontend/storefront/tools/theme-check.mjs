import { fileURLToPath } from "node:url";
import { check, Severity } from "@shopify/theme-check-node";

const theme = fileURLToPath(new URL("../theme", import.meta.url));
const offenses = await check(theme);
for (const entry of offenses) {
  console.log(`${entry.uri}:${entry.start.line + 1} ${entry.check} ${entry.message}`);
}
const errors = offenses.filter(entry => entry.severity === Severity.Error);
console.log(`Theme Check: ${errors.length} errors, ${offenses.length - errors.length} warnings or suggestions.`);
if (errors.length) process.exitCode = 1;
