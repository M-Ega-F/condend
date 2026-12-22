import test from "node:test";
import assert from "node:assert/strict";
import { allowedScopes, scopes, validScopes } from "../src/lib/public-api/catalog.ts";
import { makeForm, matchPath, readBody } from "../src/lib/public-api/validation.ts";

const id = "123e4567-e89b-12d3-a456-426614174000";
test("permissions cannot include admin scopes for ordinary users", () => {
  assert.deepEqual(allowedScopes(false, ["sources:read", "settings:write"]), ["sources:read"]);
  assert.deepEqual(allowedScopes(true, []), [...scopes]);
  assert.equal(validScopes(["sources:read", "sources:read"]), false);
  assert.equal(validScopes(["*"]), false);
  assert.equal(validScopes(["sources:read"]), true);
});
test("route matching rejects invalid identifiers and extra segments", () => {
  assert.deepEqual(matchPath("/jobs/{job_id}/retry", `/jobs/${id}/retry`), { job_id: id });
  assert.equal(matchPath("/jobs/{job_id}/retry", "/jobs/no/retry"), null);
  assert.equal(matchPath("/jobs/{job_id}/retry", `/jobs/${id}/retry/extra`), null);
});
test("body validation rejects unknown fields, wrong types and invalid ids", () => {
  const op = { fields: [{ name: "enabled", type: "boolean", required: true },
    { name: "article_id", required: true }] };
  const form = makeForm(op, { id }, { enabled: true, article_id: id });
  assert.equal(form.get("enabled"), "1");
  assert.equal(form.get("id"), id);
  assert.equal(makeForm(op, {}, { enabled: "true", article_id: id }), null);
  assert.equal(makeForm(op, {}, { enabled: true, article_id: "invalid" }), null);
  assert.equal(makeForm(op, {}, { enabled: true, article_id: id, admin: true }), null);
});
test("JSON body is bounded and must be an object", async () => {
  const request = body => new Request("https://example.invalid", { method: "POST", body });
  assert.deepEqual(await readBody(request('{"name":"test"}')), { name: "test" });
  await assert.rejects(readBody(request("[]")));
  await assert.rejects(readBody(request("x".repeat(65537))));
});
