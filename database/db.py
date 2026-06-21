import sqlite3
import json
from datetime import datetime
from pathlib import Path
from config import config


def get_db():
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    # ── Brand profiles ─────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS brands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            website_url TEXT,
            logo_path TEXT,
            brand_colors TEXT,          -- JSON array of hex colors
            voice_profile TEXT,         -- JSON object
            knowledge_summary TEXT,     -- Scraped/extracted summary
            icp TEXT,                   -- JSON: ideal customer profile
            services TEXT,              -- JSON array
            tone_formal INTEGER DEFAULT 50,     -- 0-100 slider
            tone_bold INTEGER DEFAULT 50,
            tone_detailed INTEGER DEFAULT 50,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Executive voice profiles ───────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS executive_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER REFERENCES brands(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            voice_description TEXT,
            sample_post TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Uploaded brand documents ────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS brand_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER REFERENCES brands(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            filepath TEXT NOT NULL,
            doc_type TEXT,
            extracted_content TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Generated content (all types) ──────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS content_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER REFERENCES brands(id) ON DELETE SET NULL,
            content_type TEXT NOT NULL,     -- text, image, carousel, document, video
            sub_type TEXT,                  -- linkedin_post, blog, pitch_deck, etc.
            title TEXT,
            content TEXT,                   -- JSON or text content
            file_path TEXT,                 -- for files (images, docs, videos)
            thumbnail_path TEXT,
            metadata TEXT,                  -- JSON: tone, audience, platform, etc.
            is_favourite INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # ── Trending topics cache ───────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS trending_topics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER REFERENCES brands(id) ON DELETE CASCADE,
            topic TEXT NOT NULL,
            url TEXT,
            summary TEXT,
            fetched_at TEXT DEFAULT (datetime('now'))
        )
    """)

    conn.commit()
    conn.close()
    print("[DB] Initialized successfully")


# ── CRUD helpers ───────────────────────────────────────────────────────

def get_active_brand():
    conn = get_db()
    row = conn.execute("SELECT * FROM brands ORDER BY updated_at DESC LIMIT 1").fetchone()
    conn.close()
    return dict(row) if row else None


def get_brand(brand_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM brands WHERE id=?", (brand_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def upsert_brand(data: dict) -> int:
    conn = get_db()
    existing = conn.execute("SELECT id FROM brands ORDER BY id LIMIT 1").fetchone()
    if existing:
        bid = existing["id"]
        cols = ", ".join(f"{k}=?" for k in data)
        vals = list(data.values()) + [bid]
        conn.execute(f"UPDATE brands SET {cols}, updated_at=datetime('now') WHERE id=?", vals)
    else:
        cols = ", ".join(data.keys())
        placeholders = ", ".join("?" * len(data))
        cur = conn.execute(f"INSERT INTO brands ({cols}) VALUES ({placeholders})", list(data.values()))
        bid = cur.lastrowid
    conn.commit()
    conn.close()
    return bid


def save_content(brand_id, content_type, sub_type, title, content,
                 file_path=None, thumbnail_path=None, metadata=None) -> int:
    conn = get_db()
    cur = conn.execute("""
        INSERT INTO content_items
            (brand_id, content_type, sub_type, title, content, file_path, thumbnail_path, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (brand_id, content_type, sub_type, title,
          content if isinstance(content, str) else json.dumps(content),
          file_path, thumbnail_path,
          json.dumps(metadata) if metadata else None))
    item_id = cur.lastrowid
    conn.commit()
    conn.close()
    return item_id


def get_library(brand_id=None, content_type=None, limit=100, offset=0):
    conn = get_db()
    query = "SELECT * FROM content_items WHERE 1=1"
    params = []
    if brand_id:
        query += " AND brand_id=?"
        params.append(brand_id)
    if content_type:
        query += " AND content_type=?"
        params.append(content_type)
    query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def toggle_favourite(item_id: int):
    conn = get_db()
    conn.execute("UPDATE content_items SET is_favourite = 1 - is_favourite WHERE id=?", (item_id,))
    conn.commit()
    conn.close()


def delete_content(item_id: int):
    conn = get_db()
    conn.execute("DELETE FROM content_items WHERE id=?", (item_id,))
    conn.commit()
    conn.close()


def get_library_stats(brand_id=None):
    conn = get_db()
    q = "SELECT content_type, COUNT(*) as cnt FROM content_items"
    p = []
    if brand_id:
        q += " WHERE brand_id=?"
        p.append(brand_id)
    q += " GROUP BY content_type"
    rows = conn.execute(q, p).fetchall()
    conn.close()
    return {r["content_type"]: r["cnt"] for r in rows}
