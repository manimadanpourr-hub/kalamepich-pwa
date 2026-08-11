import { getStore } from "@netlify/blobs";
import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";

const STORE = "kalm-pich-online";
const MAX_BOARD = 100;
const PRESENCE_MS = 120_000;
const CUP_MS = 72 * 60 * 60 * 1000;
const AVATARS = new Set(["🦊","🐯","🐼","🦁","🐸","🐨","🐧","🦄","🐙","🦋","🐺","🦅"]);

const headers = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "no-store",
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "content-type",
  "access-control-allow-methods": "GET,POST,OPTIONS"
};

const reply = (data, status = 200) => new Response(JSON.stringify(data), { status, headers });
const cleanName = value => String(value || "بازیکن").replace(/[<>]/g, "").trim().slice(0, 18) || "بازیکن";
const cleanAvatar = value => AVATARS.has(value) ? value : "🦊";
const validId = value => /^[a-f0-9-]{30,40}$/i.test(String(value || ""));
const validRound = value => /^[a-z0-9-]{12,64}$/i.test(String(value || ""));

function secret() {
  const value = Netlify.env.get("GAME_SECRET");
  if (!value || value.length < 24) throw new Error("GAME_SECRET is not configured");
  return value;
}

function sign(id) {
  return createHmac("sha256", secret()).update(id).digest("hex");
}

function authorized(id, token) {
  if (!validId(id) || !/^[a-f0-9]{64}$/i.test(String(token || ""))) return false;
  const expected = Buffer.from(sign(id), "hex");
  const actual = Buffer.from(token, "hex");
  return expected.length === actual.length && timingSafeEqual(expected, actual);
}

function cupAt(now = Date.now()) {
  const slot = Math.floor(now / CUP_MS);
  const startAt = slot * CUP_MS;
  return {
    id: `cup-${slot}`,
    title: "جام سه‌روزه کلم‌پیچ",
    startAt,
    endAt: startAt + CUP_MS,
    prize: "نشان قهرمان + ۵۰۰ اعتبار"
  };
}

async function readMany(store, prefix, limit = 300) {
  const { blobs } = await store.list({ prefix });
  const rows = await Promise.all(blobs.slice(0, limit).map(({ key }) => store.get(key, { type: "json" })));
  return rows.filter(Boolean);
}

async function publicState(store, playerId = "") {
  const now = Date.now();
  const cup = cupAt(now);
  const [players, presence, cupRows] = await Promise.all([
    readMany(store, "players/", 500),
    readMany(store, "presence/", 500),
    readMany(store, `tournaments/${cup.id}/`, 500)
  ]);
  const leaderboard = players
    .sort((a, b) => (b.score || 0) - (a.score || 0) || (a.updatedAt || 0) - (b.updatedAt || 0))
    .slice(0, MAX_BOARD)
    .map((p, index) => ({ rank: index + 1, id: p.id, name: p.name, avatar: p.avatar, score: p.score || 0, level: p.level || 1, wins: p.wins || 0 }));
  const tournament = cupRows
    .sort((a, b) => (b.score || 0) - (a.score || 0) || (a.updatedAt || 0) - (b.updatedAt || 0))
    .slice(0, MAX_BOARD)
    .map((p, index) => ({ rank: index + 1, id: p.id, name: p.name, avatar: p.avatar, score: p.score || 0, wins: p.wins || 0 }));
  const myRank = leaderboard.findIndex(p => p.id === playerId) + 1;
  const myCupRank = tournament.findIndex(p => p.id === playerId) + 1;
  return {
    ok: true,
    serverTime: now,
    online: presence.filter(p => now - Number(p.at || 0) < PRESENCE_MS).length,
    leaderboard,
    tournament,
    cup: { ...cup, myRank: myCupRank || null },
    myRank: myRank || null
  };
}

async function register(store, body) {
  const now = Date.now();
  let id = String(body.id || "");
  let token = String(body.token || "");
  if (!authorized(id, token)) {
    id = randomUUID();
    token = sign(id);
  }
  const previous = await store.get(`players/${id}`, { type: "json" });
  const player = {
    id,
    name: cleanName(body.name),
    avatar: cleanAvatar(body.avatar),
    score: Number(previous?.score || 0),
    level: Math.max(1, Number(previous?.level || 1)),
    wins: Number(previous?.wins || 0),
    lastSubmitAt: Number(previous?.lastSubmitAt || 0),
    createdAt: Number(previous?.createdAt || now),
    updatedAt: now
  };
  await Promise.all([
    store.setJSON(`players/${id}`, player),
    store.setJSON(`presence/${id}`, { id, at: now })
  ]);
  return reply({ ok: true, player: { id, name: player.name, avatar: player.avatar, score: player.score, level: player.level, wins: player.wins }, token });
}

async function heartbeat(store, body) {
  if (!authorized(body.id, body.token)) return reply({ ok: false, error: "unauthorized" }, 401);
  await store.setJSON(`presence/${body.id}`, { id: body.id, at: Date.now() });
  return reply({ ok: true });
}

async function submit(store, body) {
  if (!authorized(body.id, body.token)) return reply({ ok: false, error: "unauthorized" }, 401);
  const earned = Math.round(Number(body.earned));
  const level = Math.round(Number(body.level));
  const roundId = String(body.roundId || "");
  if (!Number.isFinite(earned) || earned < 10 || earned > 2500 || !Number.isFinite(level) || level < 1 || level > 10000 || !validRound(roundId)) {
    return reply({ ok: false, error: "invalid_score" }, 400);
  }
  const receiptKey = `receipts/${body.id}/${roundId}`;
  if (await store.get(receiptKey)) return reply({ ok: false, error: "duplicate_round" }, 409);
  const key = `players/${body.id}`;
  const player = await store.get(key, { type: "json" });
  if (!player) return reply({ ok: false, error: "player_not_found" }, 404);
  const now = Date.now();
  if (now - Number(player.lastSubmitAt || 0) < 900) return reply({ ok: false, error: "too_fast" }, 429);
  player.score = Number(player.score || 0) + earned;
  player.level = Math.max(Number(player.level || 1), level);
  player.wins = Number(player.wins || 0) + 1;
  player.lastSubmitAt = now;
  player.updatedAt = now;
  const cup = cupAt(now);
  const cupKey = `tournaments/${cup.id}/${body.id}`;
  const cupPlayer = await store.get(cupKey, { type: "json" }) || { id: body.id, name: player.name, avatar: player.avatar, score: 0, wins: 0 };
  cupPlayer.name = player.name;
  cupPlayer.avatar = player.avatar;
  cupPlayer.score = Number(cupPlayer.score || 0) + earned;
  cupPlayer.wins = Number(cupPlayer.wins || 0) + 1;
  cupPlayer.updatedAt = now;
  await Promise.all([
    store.setJSON(key, player),
    store.setJSON(cupKey, cupPlayer),
    store.set(receiptKey, String(now)),
    store.setJSON(`presence/${body.id}`, { id: body.id, at: now })
  ]);
  return reply({ ok: true, score: player.score, tournamentScore: cupPlayer.score });
}

export default async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers });
  try {
    secret();
    const store = getStore({ name: STORE, consistency: "strong" });
    if (req.method === "GET") {
      const id = new URL(req.url).searchParams.get("player") || "";
      return reply(await publicState(store, id));
    }
    if (req.method !== "POST") return reply({ ok: false, error: "method_not_allowed" }, 405);
    const body = await req.json();
    if (body.action === "register") return register(store, body);
    if (body.action === "heartbeat") return heartbeat(store, body);
    if (body.action === "submit") return submit(store, body);
    return reply({ ok: false, error: "unknown_action" }, 400);
  } catch (error) {
    console.error("online function failed", error);
    return reply({ ok: false, error: "server_error" }, 500);
  }
};

export const config = {
  path: "/api/online",
  method: ["GET", "POST", "OPTIONS"]
};
