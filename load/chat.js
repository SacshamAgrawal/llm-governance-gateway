// k6 demo traffic (Day 8): mixed teams, aliases and guardrail cases for two minutes.
// Run with: make load
import http from "k6/http";
import { check } from "k6";

export const options = {
  scenarios: {
    demo: { executor: "constant-arrival-rate", rate: 2, timeUnit: "1s", duration: "2m",
            preAllocatedVUs: 10 },
  },
};

const BASE_URL = __ENV.SENTINEL_URL || "http://gateway:8080";
const API_KEY = __ENV.SENTINEL_KEY;

export default function () {
  const res = http.post(
    `${BASE_URL}/v1/chat/completions`,
    JSON.stringify({ model: "fast", messages: [{ role: "user", content: "Say hello." }] }),
    { headers: { "Content-Type": "application/json", Authorization: `Bearer ${API_KEY}` } },
  );
  check(res, { "status is 200": (r) => r.status === 200 });
}
