PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS players (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  avatar TEXT NOT NULL,
  score INTEGER NOT NULL DEFAULT 0 CHECK (score >= 0),
  level INTEGER NOT NULL DEFAULT 1 CHECK (level >= 1),
  wins INTEGER NOT NULL DEFAULT 0 CHECK (wins >= 0),
  last_submit_at INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS players_score_idx
  ON players(score DESC, updated_at ASC);

CREATE TABLE IF NOT EXISTS presence (
  player_id TEXT PRIMARY KEY REFERENCES players(id) ON DELETE CASCADE,
  seen_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS presence_seen_idx ON presence(seen_at);

CREATE TABLE IF NOT EXISTS rounds (
  id TEXT PRIMARY KEY,
  player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
  seed INTEGER NOT NULL,
  phrase_index INTEGER NOT NULL,
  level INTEGER NOT NULL,
  is_daily INTEGER NOT NULL DEFAULT 0,
  max_earned INTEGER NOT NULL,
  started_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  submitted_at INTEGER,
  earned INTEGER
);

CREATE INDEX IF NOT EXISTS rounds_player_idx
  ON rounds(player_id, started_at DESC);

CREATE TABLE IF NOT EXISTS tournament_scores (
  cup_id TEXT NOT NULL,
  player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  avatar TEXT NOT NULL,
  score INTEGER NOT NULL DEFAULT 0 CHECK (score >= 0),
  wins INTEGER NOT NULL DEFAULT 0 CHECK (wins >= 0),
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (cup_id, player_id)
);

CREATE INDEX IF NOT EXISTS tournament_rank_idx
  ON tournament_scores(cup_id, score DESC, updated_at ASC);

CREATE TABLE IF NOT EXISTS receipts (
  player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
  round_id TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY (player_id, round_id)
);
