"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { apiKeyMatches } = require("../auth");

test("matching key is accepted", () => {
  assert.equal(apiKeyMatches("abc123-secret", "abc123-secret"), true);
});

test("wrong key of the same length is rejected", () => {
  assert.equal(apiKeyMatches("abc123-secreX", "abc123-secret"), false);
});

test("wrong key of a different length is rejected without throwing", () => {
  assert.equal(apiKeyMatches("short", "abc123-secret"), false);
  assert.equal(apiKeyMatches("abc123-secret-and-more", "abc123-secret"), false);
});

test("empty or missing values are rejected", () => {
  assert.equal(apiKeyMatches("", "abc123-secret"), false);
  assert.equal(apiKeyMatches("abc123-secret", ""), false);
  assert.equal(apiKeyMatches(undefined, "abc123-secret"), false);
  assert.equal(apiKeyMatches("", ""), false);
});
