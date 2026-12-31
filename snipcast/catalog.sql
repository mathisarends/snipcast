BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS members (
    source TEXT NOT NULL,
    parent TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    child TEXT NOT NULL REFERENCES items(id),
    PRIMARY KEY (source, parent, ordinal)
);

CREATE TABLE IF NOT EXISTS progress (
    id TEXT PRIMARY KEY REFERENCES items(id),
    offset_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS playbacks (
    sequence INTEGER PRIMARY KEY,
    episode TEXT NOT NULL REFERENCES items(id),
    report TEXT NOT NULL,
    elapsed_ms INTEGER NOT NULL,
    UNIQUE (episode, report)
);

CREATE TABLE IF NOT EXISTS output_episodes (
    output TEXT PRIMARY KEY,
    episode TEXT NOT NULL REFERENCES items(id),
    session_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    value INTEGER NOT NULL
);

INSERT INTO revisions (id, value) VALUES (1, 0) ON CONFLICT (id) DO NOTHING;
