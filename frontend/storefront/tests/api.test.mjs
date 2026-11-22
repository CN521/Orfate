import assert from "node:assert/strict";
import { test } from "node:test";
import { loginReturnUrl, newRequestKey, proxyUrl, request, StorefrontError } from "../src/api.ts";

test("calls only Orfate proxy paths and reserves Shopify identity parameters", () => {
  assert.equal(proxyUrl("/catalog?cursor=next"), "/apps/orfate/v1/catalog?cursor=next");
  for (const path of ["//other.test", "/ping/..", "/ping/%2e%2e", "/ping?Shop=another", "/ping?logged_in_customer_id=123"]) {
    assert.throws(() => proxyUrl(path), TypeError);
  }
});

test("attaches the same idempotency key on an explicit retry", async context => {
  const fetch = context.mock.method(globalThis, "fetch", async () => Response.json({ok: true}));
  const idempotencyKey = newRequestKey();
  for (let attempt = 0; attempt < 2; attempt += 1) {
    assert.deepEqual(await request("/profile", {method: "PATCH", idempotencyKey, body: {display: "dark"}}), {ok:true});
  }
  for (const call of fetch.mock.calls) {
    const [url, options] = call.arguments;
    assert.equal(url, "/apps/orfate/v1/profile");
    assert.equal(options.headers.get("Idempotency-Key"), idempotencyKey);
    assert.equal(options.credentials, "same-origin");
    assert.deepEqual(JSON.parse(options.body), {display: "dark"});
  }
});

test("maps server errors to a customer-safe message", async context => {
  context.mock.method(globalThis, "fetch", async () =>
    Response.json({error:{code:"unexpected",message:"server trace"}}, {status:500}));
  await assert.rejects(request("/ping"), {
    name: "Error",
    code: "internal_error",
    status: 500,
    message: "Something went wrong. Please try again in a moment.",
  });
});

test("returns customers to the original same-origin storefront page", () => {
  const current = new URL("https://orfate.test/products/stone?q=1#section");
  const login = new URL(loginReturnUrl("/customer_authentication/login?locale=en", current));
  assert.equal(login.searchParams.get("locale"), "en");
  assert.equal(login.searchParams.get("return_to"), "/products/stone?q=1");
  assert.equal(loginReturnUrl("https://another.test/login", current), null);
});
