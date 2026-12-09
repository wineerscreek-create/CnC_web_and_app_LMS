"use strict";

const crypto = require("crypto");

/**
 * Constant-time API key comparison.
 *
 * A plain `a !== b` stops at the first different character, so response timing
 * can leak how much of a guessed key is correct. Hashing both sides to a fixed
 * 32-byte SHA-256 digest gives equal-length buffers for crypto.timingSafeEqual
 * (which throws on different lengths) and hides the real key's length.
 */
function apiKeyMatches(provided, expected) {
  if (typeof provided !== "string" || typeof expected !== "string") return false;
  if (!provided || !expected) return false;
  const a = crypto.createHash("sha256").update(provided, "utf8").digest();
  const b = crypto.createHash("sha256").update(expected, "utf8").digest();
  return crypto.timingSafeEqual(a, b);
}

module.exports = { apiKeyMatches };
